//! Bounded pipe sessions using the same process supervisor as one-shot runs.
use crate::contract::{Outcome, RunResult, ValidatedRun};
use crate::process::{self, Cancellation, ProcessObserver, SessionIo};
use serde::Serialize;
use std::collections::{HashMap, VecDeque};
use std::sync::{mpsc, Arc, Condvar, Mutex};
use std::thread::JoinHandle;

pub const MAX_SESSIONS: usize = 32;
pub const MAX_INPUT_BYTES: usize = 64 * 1024;
pub const OUTPUT_BYTES_PER_STREAM: usize = 1024 * 1024;
const INPUT_QUEUE: usize = 4;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum State {
    Starting,
    Running,
    Stopping,
    Exited,
}
pub const MAX_READY_WAIT_MS: u64 = 30_000;
#[derive(Debug, Clone, Serialize)]
pub struct ReadinessInfo {
    pub matched_offset: Option<u64>,
    pub bytes_seen: u64,
    pub error: Option<String>,
}
#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ReadyStatus {
    Ready,
    Exited,
    TimedOut,
    Cancelled,
    Error,
}
#[derive(Debug, Serialize)]
pub struct ReadyResult {
    pub status: ReadyStatus,
    pub info: SessionInfo,
}
#[derive(Debug, Clone, Serialize)]
pub struct SessionInfo {
    pub id: u64,
    pub state: State,
    pub pid: Option<u32>,
    pub outcome: Option<Outcome>,
    pub exit_code: Option<i32>,
    pub signal: Option<i32>,
    pub error: Option<String>,
    pub readiness: Option<ReadinessInfo>,
}
#[derive(Debug, Serialize)]
pub struct SessionRead {
    pub info: SessionInfo,
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
    pub stdout_dropped: u64,
    pub stderr_dropped: u64,
}
#[derive(Default)]
struct Buffer {
    bytes: VecDeque<u8>,
    dropped: u64,
}
impl Buffer {
    fn append(&mut self, bytes: &[u8]) {
        for &byte in bytes {
            if self.bytes.len() == OUTPUT_BYTES_PER_STREAM {
                self.bytes.pop_front();
                self.dropped += 1;
            }
            self.bytes.push_back(byte);
        }
    }
    fn take(&mut self) -> (Vec<u8>, u64) {
        (
            self.bytes.drain(..).collect(),
            std::mem::take(&mut self.dropped),
        )
    }
}
struct Shared {
    info: SessionInfo,
    stdout: Buffer,
    stderr: Buffer,
    matcher: Option<crate::readiness::Matcher>,
}
struct Observer(Arc<Mutex<Shared>>, Arc<Condvar>);
impl ProcessObserver for Observer {
    fn started(&self, pid: u32) {
        let mut shared = self.0.lock().unwrap_or_else(|e| e.into_inner());
        shared.info.pid = Some(pid);
        if shared.info.state == State::Starting {
            shared.info.state = State::Running;
        }
    }
    fn output(&self, stderr: bool, bytes: &[u8]) {
        let mut shared = self.0.lock().unwrap_or_else(|e| e.into_inner());
        if stderr {
            shared.stderr.append(bytes);
        } else {
            if let Some(matcher) = &mut shared.matcher {
                let error = matcher.feed(bytes).err().map(|e| e.to_string());
                let snapshot = ReadinessInfo {
                    matched_offset: matcher.matched_offset(),
                    bytes_seen: matcher.bytes_seen(),
                    error,
                };
                if shared
                    .info
                    .readiness
                    .as_ref()
                    .is_none_or(|r| r.error.is_none())
                {
                    shared.info.readiness = Some(snapshot);
                }
            }
            shared.stdout.append(bytes);
        }
        self.1.notify_all();
    }
}
struct Session {
    shared: Arc<Mutex<Shared>>,
    changed: Arc<Condvar>,
    cancel: Cancellation,
    input: mpsc::SyncSender<Vec<u8>>,
    worker: Option<JoinHandle<()>>,
}
impl Session {
    fn join_until(&mut self, deadline: std::time::Instant) -> bool {
        self.cancel.cancel();
        if let Some(worker) = self.worker.take() {
            while !worker.is_finished() {
                if std::time::Instant::now() >= deadline {
                    // Rust cannot terminate a thread blocked in kernel wait.
                    // Detach; it still owns the child and will reap when possible.
                    return false;
                }
                std::thread::sleep(std::time::Duration::from_millis(2));
            }
            let _ = worker.join();
        }
        true
    }
}
impl Drop for Session {
    fn drop(&mut self) {
        self.join_until(std::time::Instant::now() + std::time::Duration::from_secs(2));
    }
}
struct Registry {
    closed: bool,
    next_id: u64,
    sessions: HashMap<u64, Session>,
}
pub struct Sessions {
    registry: Mutex<Registry>,
}
impl Default for Sessions {
    fn default() -> Self {
        Self {
            registry: Mutex::new(Registry {
                closed: false,
                next_id: 1,
                sessions: HashMap::new(),
            }),
        }
    }
}
impl Sessions {
    /// Cancel all sessions and join for at most two seconds in total.
    /// Returns the number of workers detached because kernel wait did not finish.
    /// This permanently closes the registry to new sessions.
    pub fn shutdown_all(&self) -> usize {
        let mut registry = self.registry.lock().unwrap_or_else(|e| e.into_inner());
        registry.closed = true;
        let mut sessions = std::mem::take(&mut registry.sessions);
        drop(registry);
        for session in sessions.values() {
            session.cancel.cancel();
        }
        let deadline = std::time::Instant::now() + std::time::Duration::from_secs(2);
        sessions
            .values_mut()
            .map(|session| usize::from(!session.join_until(deadline)))
            .sum()
    }
    /// Starts asynchronously. Read/list exposes Starting, spawn errors, and final status.
    /// timeout_ms is the total lifetime deadline, not a readiness timeout.
    pub fn start(&self, request: ValidatedRun) -> Result<SessionInfo, String> {
        self.start_inner(request, None)
    }
    /// Matches a literal UTF-8 pattern (1..=4096 bytes) in all raw stdout bytes,
    /// across chunks, independently of consuming reads or buffer eviction. Not a
    /// regex, stderr matcher, service health check, or promise of continued life.
    pub fn start_with_readiness(
        &self,
        request: ValidatedRun,
        pattern: &str,
    ) -> Result<SessionInfo, String> {
        let matcher =
            crate::readiness::Matcher::new(pattern.as_bytes()).map_err(|e| e.to_string())?;
        self.start_inner(request, Some(matcher))
    }
    fn start_inner(
        &self,
        request: ValidatedRun,
        matcher: Option<crate::readiness::Matcher>,
    ) -> Result<SessionInfo, String> {
        let mut registry = self.registry.lock().unwrap_or_else(|e| e.into_inner());
        if registry.closed {
            return Err("session registry is shut down".into());
        }
        if registry.sessions.len() >= MAX_SESSIONS {
            return Err("session limit reached; remove an exited session".into());
        }
        let id = registry.next_id;
        registry.next_id = registry
            .next_id
            .checked_add(1)
            .ok_or("session id exhausted")?;
        let info = SessionInfo {
            id,
            state: State::Starting,
            pid: None,
            outcome: None,
            exit_code: None,
            signal: None,
            error: None,
            readiness: matcher.as_ref().map(|_| ReadinessInfo {
                matched_offset: None,
                bytes_seen: 0,
                error: None,
            }),
        };
        let shared = Arc::new(Mutex::new(Shared {
            info: info.clone(),
            stdout: Buffer::default(),
            stderr: Buffer::default(),
            matcher,
        }));
        let changed = Arc::new(Condvar::new());
        let worker_changed = changed.clone();
        let observer = Arc::new(Observer(shared.clone(), changed.clone()));
        let cancel = Cancellation::default();
        let worker_cancel = cancel.clone();
        let worker_shared = shared.clone();
        let (input, receiver) = mpsc::sync_channel(INPUT_QUEUE);
        let worker = std::thread::Builder::new()
            .name(format!("praxis-session-{id}"))
            .spawn(move || {
                let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                    process::supervise(
                        &request,
                        &worker_cancel,
                        Some(SessionIo {
                            input: receiver,
                            observer,
                        }),
                    )
                }));
                match result {
                    Ok(result) => finish(&worker_shared, result),
                    Err(_) => {
                        let mut shared = worker_shared.lock().unwrap_or_else(|e| e.into_inner());
                        shared.info.state = State::Exited;
                        shared.info.outcome = Some(Outcome::IoFailed);
                        shared.info.error = Some("session worker panicked".into());
                    }
                }
                worker_changed.notify_all();
            })
            .map_err(|e| format!("session worker spawn failed: {e}"))?;
        registry.sessions.insert(
            id,
            Session {
                shared,
                changed,
                cancel,
                input,
                worker: Some(worker),
            },
        );
        Ok(info)
    }
    /// Synchronous bounded wait; dispatch to a blocking worker in async callers.
    /// Timeout/cancellation affects this wait only, not the session. Zero polls.
    /// A sticky match wins even after exit or cancellation; otherwise cancellation
    /// wins over exit, and exit wins over timeout. Registry lock is never held
    /// while waiting. External cancellation is observed within 10ms plus scheduling.
    pub fn wait_ready(
        &self,
        id: u64,
        wait_ms: u64,
        cancel: &Cancellation,
    ) -> Result<ReadyResult, String> {
        if wait_ms > MAX_READY_WAIT_MS {
            return Err("readiness wait exceeds 30000 ms".into());
        }
        let (shared, changed) = {
            let registry = self.registry.lock().unwrap_or_else(|e| e.into_inner());
            let session = registry.sessions.get(&id).ok_or("unknown session")?;
            (session.shared.clone(), session.changed.clone())
        };
        let deadline = std::time::Instant::now() + std::time::Duration::from_millis(wait_ms);
        let mut shared = shared.lock().unwrap_or_else(|e| e.into_inner());
        loop {
            let readiness = shared
                .info
                .readiness
                .as_ref()
                .ok_or("session has no readiness pattern")?;
            let status = if readiness.matched_offset.is_some() {
                Some(ReadyStatus::Ready)
            } else if cancel.is_cancelled() {
                Some(ReadyStatus::Cancelled)
            } else if readiness.error.is_some() {
                Some(ReadyStatus::Error)
            } else if shared.info.state == State::Exited {
                Some(ReadyStatus::Exited)
            } else if std::time::Instant::now() >= deadline {
                Some(ReadyStatus::TimedOut)
            } else {
                None
            };
            if let Some(status) = status {
                return Ok(ReadyResult {
                    status,
                    info: shared.info.clone(),
                });
            }
            let remaining = deadline
                .saturating_duration_since(std::time::Instant::now())
                .min(std::time::Duration::from_millis(10));
            shared = changed
                .wait_timeout(shared, remaining)
                .unwrap_or_else(|e| e.into_inner())
                .0;
        }
    }
    pub fn read(&self, id: u64) -> Result<SessionRead, String> {
        let registry = self.registry.lock().unwrap_or_else(|e| e.into_inner());
        let session = registry.sessions.get(&id).ok_or("unknown session")?;
        let mut shared = session.shared.lock().unwrap_or_else(|e| e.into_inner());
        let (stdout, stdout_dropped) = shared.stdout.take();
        let (stderr, stderr_dropped) = shared.stderr.take();
        Ok(SessionRead {
            info: shared.info.clone(),
            stdout,
            stderr,
            stdout_dropped,
            stderr_dropped,
        })
    }
    /// Enqueues input; success means accepted, not yet delivered to the child.
    /// At most four queued chunks plus one in-flight chunk are retained.
    pub fn write(&self, id: u64, bytes: &[u8]) -> Result<(), String> {
        if bytes.len() > MAX_INPUT_BYTES {
            return Err("input exceeds 64 KiB".into());
        }
        let registry = self.registry.lock().unwrap_or_else(|e| e.into_inner());
        let session = registry.sessions.get(&id).ok_or("unknown session")?;
        let shared = session.shared.lock().unwrap_or_else(|e| e.into_inner());
        if matches!(shared.info.state, State::Stopping | State::Exited) {
            return Err("session is not writable".into());
        }
        if bytes.is_empty() {
            return Ok(());
        }
        session
            .input
            .try_send(bytes.to_vec())
            .map_err(|e| format!("input not accepted: {e}"))
    }
    /// Idempotent nonblocking cancellation. Read/list observes eventual Exited.
    pub fn kill(&self, id: u64) -> Result<SessionInfo, String> {
        let registry = self.registry.lock().unwrap_or_else(|e| e.into_inner());
        let session = registry.sessions.get(&id).ok_or("unknown session")?;
        let mut shared = session.shared.lock().unwrap_or_else(|e| e.into_inner());
        if shared.info.state != State::Exited {
            shared.info.state = State::Stopping;
            session.cancel.cancel();
        }
        Ok(shared.info.clone())
    }
    pub fn list(&self) -> Vec<SessionInfo> {
        let registry = self.registry.lock().unwrap_or_else(|e| e.into_inner());
        let mut result: Vec<_> = registry
            .sessions
            .values()
            .map(|s| {
                s.shared
                    .lock()
                    .unwrap_or_else(|e| e.into_inner())
                    .info
                    .clone()
            })
            .collect();
        result.sort_by_key(|s| s.id);
        result
    }
    pub fn remove(&self, id: u64) -> Result<(), String> {
        let mut registry = self.registry.lock().unwrap_or_else(|e| e.into_inner());
        let session = registry.sessions.get(&id).ok_or("unknown session")?;
        if session
            .shared
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .info
            .state
            != State::Exited
        {
            return Err("kill and await exit before removal".into());
        }
        let session = registry.sessions.remove(&id);
        drop(registry);
        drop(session);
        Ok(())
    }
}
impl Drop for Sessions {
    fn drop(&mut self) {
        let _ = self.shutdown_all();
    }
}
fn finish(shared: &Mutex<Shared>, result: RunResult) {
    let mut shared = shared.lock().unwrap_or_else(|e| e.into_inner());
    shared.info.state = State::Exited;
    shared.info.outcome = Some(result.outcome);
    shared.info.exit_code = result.exit_code;
    shared.info.signal = result.signal;
    shared.info.error = result.error;
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{Duration, Instant};
    #[test]
    fn readiness_split_survives_consuming_reads() {
        let sessions = Sessions::default();
        let info = sessions
            .start_with_readiness(
                request("printf re; read -r line; printf ady; read -r line"),
                "ready",
            )
            .unwrap();
        let deadline = Instant::now() + Duration::from_secs(2);
        let mut consumed = Vec::new();
        while consumed.len() < 2 {
            consumed.extend(sessions.read(info.id).unwrap().stdout);
            assert!(Instant::now() < deadline);
            std::thread::yield_now();
        }
        assert_eq!(consumed, b"re");
        assert_eq!(
            sessions
                .wait_ready(info.id, 0, &Cancellation::default())
                .unwrap()
                .status,
            ReadyStatus::TimedOut
        );
        sessions.write(info.id, b"go\n").unwrap();
        let ready = sessions
            .wait_ready(info.id, 2000, &Cancellation::default())
            .unwrap();
        assert_eq!(ready.status, ReadyStatus::Ready);
        assert_eq!(ready.info.readiness.unwrap().matched_offset, Some(0));
        assert_eq!(sessions.read(info.id).unwrap().stdout, b"ady");
    }
    #[test]
    fn readiness_survives_output_eviction() {
        let sessions = Sessions::default();
        let cmd = format!(
            "printf 'xready'; /usr/bin/head -c {} /dev/zero",
            OUTPUT_BYTES_PER_STREAM
        );
        let info = sessions
            .start_with_readiness(request(&cmd), "ready")
            .unwrap();
        let output = exited(&sessions, info.id);
        let ready = sessions
            .wait_ready(info.id, 0, &Cancellation::default())
            .unwrap();
        assert_eq!(ready.status, ReadyStatus::Ready);
        let readiness = ready.info.readiness.unwrap();
        assert_eq!(readiness.matched_offset, Some(1));
        assert_eq!(readiness.bytes_seen, OUTPUT_BYTES_PER_STREAM as u64 + 6);
        assert_eq!(output.stdout.len(), OUTPUT_BYTES_PER_STREAM);
        assert!(output.stdout.iter().all(|&b| b == 0));
        assert_eq!(output.stdout_dropped, 6);
    }
    #[test]
    fn readiness_sticky_after_exit_and_unmatched_exit() {
        let sessions = Sessions::default();
        let info = sessions
            .start_with_readiness(request("printf 'xready'; exit 7"), "ready")
            .unwrap();
        exited(&sessions, info.id);
        let cancel = Cancellation::default();
        cancel.cancel();
        let ready = sessions.wait_ready(info.id, 0, &cancel).unwrap();
        assert_eq!(ready.status, ReadyStatus::Ready);
        assert_eq!(ready.info.exit_code, Some(7));
        assert_eq!(ready.info.readiness.unwrap().matched_offset, Some(1));
        let info = sessions
            .start_with_readiness(request("printf ready >&2"), "ready")
            .unwrap();
        assert_eq!(
            sessions
                .wait_ready(info.id, 2000, &Cancellation::default())
                .unwrap()
                .status,
            ReadyStatus::Exited
        );
    }
    #[test]
    fn readiness_timeout_and_cancel_do_not_kill() {
        let sessions = Sessions::default();
        let info = sessions
            .start_with_readiness(request("read -r line; printf ready; read -r line"), "ready")
            .unwrap();
        assert_eq!(
            sessions
                .wait_ready(info.id, 5, &Cancellation::default())
                .unwrap()
                .status,
            ReadyStatus::TimedOut
        );
        let cancel = Cancellation::default();
        std::thread::scope(|scope| {
            let waiter = scope.spawn(|| sessions.wait_ready(info.id, 2000, &cancel).unwrap());
            cancel.cancel();
            assert_eq!(waiter.join().unwrap().status, ReadyStatus::Cancelled);
        });
        sessions.write(info.id, b"go\n").unwrap();
        assert_eq!(
            sessions
                .wait_ready(info.id, 2000, &Cancellation::default())
                .unwrap()
                .status,
            ReadyStatus::Ready
        );
    }
    #[test]
    fn readiness_validates_before_start_and_bounds_wait() {
        let sessions = Sessions::default();
        assert!(sessions.start_with_readiness(request("true"), "").is_err());
        assert!(sessions
            .start_with_readiness(request("true"), &"x".repeat(4097))
            .is_err());
        assert!(sessions.list().is_empty());
        let info = sessions.start(request("true")).unwrap();
        assert!(sessions
            .wait_ready(info.id, 0, &Cancellation::default())
            .is_err());
        assert!(sessions
            .wait_ready(info.id, 30001, &Cancellation::default())
            .is_err());
        assert!(sessions
            .wait_ready(u64::MAX, 0, &Cancellation::default())
            .is_err());
    }
    fn request(cmd: &str) -> ValidatedRun {
        ValidatedRun {
            cmd: cmd.into(),
            cwd: std::env::current_dir().unwrap(),
            timeout_ms: 5000,
            max_output_bytes: 1024,
        }
    }
    fn exited(sessions: &Sessions, id: u64) -> SessionRead {
        let deadline = Instant::now() + Duration::from_secs(3);
        loop {
            if sessions
                .list()
                .iter()
                .any(|s| s.id == id && s.state == State::Exited)
            {
                return sessions.read(id).unwrap();
            }
            assert!(Instant::now() < deadline, "session did not exit");
            std::thread::sleep(Duration::from_millis(5));
        }
    }
    #[test]
    fn input_output_and_incremental_read() {
        let sessions = Sessions::default();
        let id = sessions
            .start(request(
                "read line; printf '%s' \"$line\"; printf error >&2",
            ))
            .unwrap()
            .id;
        sessions.write(id, b"hello\n").unwrap();
        let r = exited(&sessions, id);
        assert_eq!(r.stdout, b"hello");
        assert_eq!(r.stderr, b"error");
        assert_eq!(r.info.exit_code, Some(0));
        assert!(sessions.read(id).unwrap().stdout.is_empty());
        sessions.remove(id).unwrap();
        assert!(sessions.list().is_empty());
    }
    #[test]
    fn bounded_output_reports_dropped_bytes() {
        let sessions = Sessions::default();
        let id = sessions
            .start(request("/usr/bin/yes x | /usr/bin/head -c 2000000"))
            .unwrap()
            .id;
        let r = exited(&sessions, id);
        assert_eq!(r.stdout.len(), OUTPUT_BYTES_PER_STREAM);
        assert_eq!(r.stdout_dropped, 2_000_000 - OUTPUT_BYTES_PER_STREAM as u64);
    }
    #[test]
    fn blocked_stdin_and_concurrent_kill_do_not_deadlock() {
        let sessions = Arc::new(Sessions::default());
        let id = sessions.start(request("sleep 30")).unwrap().id;
        let bytes = vec![b'x'; MAX_INPUT_BYTES];
        assert!(sessions.write(id, &vec![0; MAX_INPUT_BYTES + 1]).is_err());
        let mut full = false;
        for _ in 0..20 {
            if sessions.write(id, &bytes).is_err() {
                full = true;
                break;
            }
        }
        assert!(full);
        let threads: Vec<_> = (0..8)
            .map(|_| {
                let s = sessions.clone();
                std::thread::spawn(move || s.kill(id).unwrap())
            })
            .collect();
        for t in threads {
            t.join().unwrap();
        }
        let r = exited(&sessions, id);
        assert_eq!(r.info.outcome, Some(Outcome::Cancelled));
        assert!(sessions.write(id, b"x").is_err());
    }
    #[test]
    fn session_limit_and_shutdown_are_explicit() {
        let sessions = Sessions::default();
        for _ in 0..MAX_SESSIONS {
            sessions.start(request("sleep 30")).unwrap();
        }
        assert!(sessions.start(request("exit 0")).is_err());
        assert_eq!(sessions.shutdown_all(), 0);
        assert!(sessions.list().is_empty());
        assert!(sessions.start(request("exit 0")).is_err());
        assert_eq!(sessions.shutdown_all(), 0);
    }
    #[test]
    fn spawn_failure_has_terminal_state() {
        let sessions = Sessions::default();
        let mut req = request("exit 0");
        req.cwd = std::path::PathBuf::from("/dev/null/not-a-directory");
        let id = sessions.start(req).unwrap().id;
        let result = exited(&sessions, id);
        assert_eq!(result.info.outcome, Some(Outcome::SpawnFailed));
        assert!(result.info.error.is_some());
    }
    #[test]
    fn drop_cleans_up_running_child() {
        let sessions = Sessions::default();
        let id = sessions.start(request("sleep 30")).unwrap().id;
        let deadline = Instant::now() + Duration::from_secs(2);
        let pid = loop {
            if let Some(pid) = sessions.list().iter().find(|s| s.id == id).unwrap().pid {
                break pid;
            }
            assert!(Instant::now() < deadline);
            std::thread::sleep(Duration::from_millis(2));
        };
        drop(sessions);
        assert_eq!(unsafe { libc::kill(pid as i32, 0) }, -1);
        assert_eq!(
            std::io::Error::last_os_error().raw_os_error(),
            Some(libc::ESRCH)
        );
    }
}
