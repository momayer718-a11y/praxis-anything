//! Unix process ownership. No shell emulation and no claim of filesystem isolation.
use crate::contract::{CapturedStream, Outcome, RunResult, ValidatedRun};
use std::io::{self, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::process::{Child, Command, Stdio};
use std::sync::{
    atomic::{AtomicBool, Ordering},
    Arc,
};
use std::time::{Duration, Instant};

#[derive(Clone, Default)]
pub struct Cancellation(Arc<AtomicBool>);
impl Cancellation {
    pub fn cancel(&self) {
        self.0.store(true, Ordering::Release);
    }
    pub fn is_cancelled(&self) -> bool {
        self.0.load(Ordering::Acquire)
    }
}

struct OwnedChild {
    child: Child,
    group: Option<i32>,
    reaped: bool,
}
impl OwnedChild {
    fn new(child: Child) -> Self {
        let group = Some(child.id() as i32);
        Self {
            child,
            group,
            reaped: false,
        }
    }
    fn terminate(&mut self) {
        // Consume ownership before signalling. The primary has NOT been reaped,
        // so its PID still reserves this PGID even if it exited naturally.
        if let Some(group) = self.group.take() {
            unsafe {
                libc::kill(-group, libc::SIGKILL);
            }
            let _ = self.child.kill();
        }
    }
    fn observe_exit(&mut self) -> io::Result<bool> {
        let mut info = std::mem::MaybeUninit::<libc::siginfo_t>::zeroed();
        let rc = unsafe {
            libc::waitid(
                libc::P_PID,
                self.child.id() as libc::id_t,
                info.as_mut_ptr(),
                libc::WEXITED | libc::WNOHANG | libc::WNOWAIT,
            )
        };
        if rc != 0 {
            let error = io::Error::last_os_error();
            if error.kind() == io::ErrorKind::Interrupted {
                return Ok(false);
            }
            if error.raw_os_error() == Some(libc::ECHILD) {
                // An unexpected external reaper invalidates our PID ownership.
                // Do not signal an identifier that may now have been reused.
                self.group = None;
                self.reaped = true;
            }
            return Err(error);
        }
        Ok(unsafe { info.assume_init().si_pid() } != 0)
    }
    fn reap(&mut self) -> io::Result<std::process::ExitStatus> {
        self.terminate();
        let status = self.child.wait();
        if status.is_ok() {
            self.reaped = true;
        }
        status
    }
}
impl Drop for OwnedChild {
    fn drop(&mut self) {
        if !self.reaped {
            let _ = self.reap();
        }
    }
}

/// A wakeup source only: ownership and exit status remain with waitid(WNOWAIT).
/// NOTE_EXIT is one-shot and consumed after polling, so no persistent ready fd
/// can spin once the child exits. Other platforms retain the bounded poll path.
#[cfg(target_os = "macos")]
struct ExitWake(std::os::fd::OwnedFd);
#[cfg(target_os = "macos")]
impl ExitWake {
    fn new(pid: u32) -> io::Result<Self> {
        use std::os::fd::FromRawFd;
        let raw = unsafe { libc::kqueue() };
        if raw < 0 {
            return Err(io::Error::last_os_error());
        }
        let fd = unsafe { std::os::fd::OwnedFd::from_raw_fd(raw) };
        // Darwin kqueues are not inherited across fork; also explicitly prevent
        // survival across exec. OwnedFd closes every registration/error path.
        if unsafe { libc::fcntl(raw, libc::F_SETFD, libc::FD_CLOEXEC) } < 0 {
            return Err(io::Error::last_os_error());
        }
        let change = libc::kevent {
            ident: pid as libc::uintptr_t,
            filter: libc::EVFILT_PROC,
            flags: libc::EV_ADD | libc::EV_ONESHOT,
            fflags: libc::NOTE_EXIT,
            data: 0,
            udata: std::ptr::null_mut(),
        };
        if unsafe { libc::kevent(raw, &change, 1, std::ptr::null_mut(), 0, std::ptr::null()) } < 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(Self(fd))
    }
    fn consume(&self) -> io::Result<()> {
        let mut event = std::mem::MaybeUninit::<libc::kevent>::zeroed();
        let timeout = libc::timespec {
            tv_sec: 0,
            tv_nsec: 0,
        };
        let n = unsafe {
            libc::kevent(
                self.0.as_raw_fd(),
                std::ptr::null(),
                0,
                event.as_mut_ptr(),
                1,
                &timeout,
            )
        };
        if n < 0 {
            return Err(io::Error::last_os_error());
        }
        if n > 0 && unsafe { event.assume_init().flags } & libc::EV_ERROR != 0 {
            return Err(io::Error::other("exit notification failed"));
        }
        Ok(())
    }
}

pub const MAX_SPILL_BYTES: usize = 16 * 1024 * 1024;
#[derive(Debug, PartialEq, Eq)]
pub enum Spill {
    NotNeeded,
    Complete(Vec<u8>),
    Unavailable,
}
#[derive(Debug)]
pub struct Spills {
    pub stdout: Spill,
    pub stderr: Spill,
}

/// Exact retained prefixes, independently capped by the normal capture budget.
pub struct RetainedBytes {
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
}

struct Supervised {
    result: RunResult,
    spills: Spills,
    retained: RetainedBytes,
}

struct RawCapture {
    cap: usize,
    bytes: Option<Vec<u8>>,
}

struct Capture {
    raw: Option<RawCapture>,
    bytes: Vec<u8>,
    total: u64,
    cap: usize,
    eof: bool,
    observer: Option<(Arc<dyn ProcessObserver>, bool)>,
}
impl Capture {
    fn new(cap: usize) -> Self {
        Self {
            bytes: Vec::new(),
            raw: None,
            total: 0,
            cap,
            eof: false,
            observer: None,
        }
    }
    fn drain(&mut self, pipe: &mut impl Read) -> io::Result<()> {
        let mut buf = [0; 8192];
        // Bounded work per iteration so unlimited producers cannot starve cancellation.
        for _ in 0..32 {
            match pipe.read(&mut buf) {
                Ok(0) => {
                    self.eof = true;
                    break;
                }
                Ok(n) => {
                    if let Some((observer, stderr)) = &self.observer {
                        observer.output(*stderr, &buf[..n]);
                    }
                    if let Some(raw) = &mut self.raw {
                        if let Some(bytes) = &mut raw.bytes {
                            if n > raw.cap.saturating_sub(bytes.len()) {
                                raw.bytes = None;
                            } else {
                                let required = bytes.len() + n;
                                if required > bytes.capacity() {
                                    let target = raw.cap.min(
                                        bytes.capacity().saturating_mul(2).max(8192).max(required),
                                    );
                                    bytes.reserve_exact(target - bytes.len());
                                }
                                bytes.extend_from_slice(&buf[..n]);
                            }
                        }
                    }
                    self.total = self.total.saturating_add(n as u64);
                    let keep = n.min(self.cap.saturating_sub(self.bytes.len()));
                    self.bytes.extend_from_slice(&buf[..keep]);
                }
                Err(e) if e.kind() == io::ErrorKind::WouldBlock => break,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
            }
        }
        Ok(())
    }
    fn spill(&mut self, valid: bool) -> Spill {
        if self.total <= self.bytes.len() as u64 {
            return Spill::NotNeeded;
        }
        if valid && self.eof {
            if let Some(bytes) = self.raw.take().and_then(|raw| raw.bytes) {
                if bytes.len() as u64 == self.total {
                    return Spill::Complete(bytes);
                }
            }
        }
        Spill::Unavailable
    }
    fn result(&self) -> CapturedStream {
        CapturedStream::from_bytes(&self.bytes, self.total)
    }
}
fn nonblocking(pipe: &impl AsRawFd) -> io::Result<()> {
    let fd = pipe.as_raw_fd();
    let flags = unsafe { libc::fcntl(fd, libc::F_GETFL) };
    if flags < 0 || unsafe { libc::fcntl(fd, libc::F_SETFL, flags | libc::O_NONBLOCK) } < 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

/// Runs synchronously; async callers must dispatch on a blocking worker.
/// Detached descendants may escape the group; an OS sandbox is a separate concern.
pub trait ProcessObserver: Send + Sync {
    fn started(&self, pid: u32);
    fn output(&self, stderr: bool, bytes: &[u8]);
}
pub(crate) struct SessionIo {
    pub input: std::sync::mpsc::Receiver<Vec<u8>>,
    pub observer: Arc<dyn ProcessObserver>,
}
pub fn run(request: &ValidatedRun, cancel: &Cancellation) -> RunResult {
    supervise(request, cancel, None)
}

/// One-shot run with exact prefixes for byte-oriented CLI sinks. The receipt
/// still describes the same bytes, with lossily decoded text for JSON callers.
pub fn run_with_retained(
    request: &ValidatedRun,
    cancel: &Cancellation,
) -> (RunResult, RetainedBytes) {
    let output = supervise_core(request, cancel, None, &Default::default(), None);
    (output.result, output.retained)
}

pub(crate) fn run_with_inputs(
    request: &ValidatedRun,
    cancel: &Cancellation,
    inputs: &std::collections::BTreeMap<String, String>,
) -> RunResult {
    supervise_with_inputs(request, cancel, None, inputs)
}
pub(crate) fn supervise(
    request: &ValidatedRun,
    cancel: &Cancellation,
    session: Option<SessionIo>,
) -> RunResult {
    supervise_with_inputs(request, cancel, session, &Default::default())
}
/// Optional bounded raw capture; no disk writes or artifact publication.
/// Complete requires normal exit/signal, no I/O error, and observed stream EOF.
/// Timeout/cancellation never produce Complete, even if EOF was observed.
/// Nonzero normal exit is allowed; an untruncated inline stream is NotNeeded.
pub fn run_with_spill(
    request: &ValidatedRun,
    cancel: &Cancellation,
    max_spill_bytes: usize,
) -> Result<(RunResult, Spills), String> {
    if !(1..=MAX_SPILL_BYTES).contains(&max_spill_bytes) {
        return Err("spill budget must be 1..=16 MiB per stream".into());
    }
    let output = supervise_core(
        request,
        cancel,
        None,
        &Default::default(),
        Some(max_spill_bytes),
    );
    Ok((output.result, output.spills))
}

fn supervise_with_inputs(
    request: &ValidatedRun,
    cancel: &Cancellation,
    session: Option<SessionIo>,
    inputs: &std::collections::BTreeMap<String, String>,
) -> RunResult {
    supervise_core(request, cancel, session, inputs, None).result
}
fn supervise_core(
    request: &ValidatedRun,
    cancel: &Cancellation,
    session: Option<SessionIo>,
    inputs: &std::collections::BTreeMap<String, String>,
    spill_cap: Option<usize>,
) -> Supervised {
    let started = Instant::now();
    let mut output = Capture::new(request.max_output_bytes);
    let mut errors = Capture::new(request.max_output_bytes);
    for capture in [&mut output, &mut errors] {
        // If the raw budget cannot exceed inline, a truncated stream must
        // already exceed the raw budget and cannot yield Complete.
        capture.raw = spill_cap
            .filter(|cap| *cap > request.max_output_bytes)
            .map(|cap| RawCapture {
                cap,
                bytes: Some(Vec::new()),
            });
    }
    let finish = |result: RunResult, mut output: Capture, mut errors: Capture| {
        let valid =
            matches!(result.outcome, Outcome::Exited | Outcome::Signaled) && result.error.is_none();
        let spills = Spills {
            stdout: output.spill(valid),
            stderr: errors.spill(valid),
        };
        Supervised {
            result,
            spills,
            retained: RetainedBytes {
                stdout: output.bytes,
                stderr: errors.bytes,
            },
        }
    };
    if let Some(io) = &session {
        output.observer = Some((io.observer.clone(), false));
        errors.observer = Some((io.observer.clone(), true));
        output.cap = 0;
        errors.cap = 0;
    }
    let mut result = RunResult {
        schema_version: 2,
        outcome: Outcome::SpawnFailed,
        exit_code: None,
        signal: None,
        stdout: output.result(),
        stderr: errors.result(),
        elapsed_ms: 0,
        error: None,
    };
    if cancel.is_cancelled() || request.timeout_ms == 0 {
        result.outcome = if cancel.is_cancelled() {
            Outcome::Cancelled
        } else {
            Outcome::TimedOut
        };
        return finish(result, output, errors);
    }
    let child = Command::new("/bin/bash")
        .args(["--noprofile", "--norc", "-c", &request.cmd])
        .env_remove("BASH_ENV")
        .env_remove("ENV")
        .envs(inputs)
        .current_dir(&request.cwd)
        .stdin(if session.is_some() {
            Stdio::piped()
        } else {
            Stdio::null()
        })
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .process_group(0)
        .spawn();
    let mut child = match child {
        Ok(child) => OwnedChild::new(child),
        Err(e) => {
            result.error = Some(e.to_string());
            return finish(result, output, errors);
        }
    };
    let mut stdin = child.child.stdin.take();
    if let Some(pipe) = &stdin {
        if let Err(error) = nonblocking(pipe) {
            result.outcome = Outcome::IoFailed;
            result.error = Some(format!("stdin configuration failed: {error}"));
            return finish(result, output, errors);
        }
    }
    if let Some(io) = &session {
        io.observer.started(child.child.id());
    }
    let mut pending_input: Option<(Vec<u8>, usize)> = None;
    let mut stdout = child.child.stdout.take().expect("piped stdout");
    let mut stderr = child.child.stderr.take().expect("piped stderr");
    if let Err(e) = nonblocking(&stdout).and_then(|_| nonblocking(&stderr)) {
        result.outcome = Outcome::IoFailed;
        result.error = Some(format!("pipe configuration failed: {e}"));
        return finish(result, output, errors);
    }
    #[cfg(target_os = "macos")]
    let mut exit_wake = ExitWake::new(child.child.id()).ok();
    let mut stopped_at = None;
    let mut exited = false;
    let mut forced = None;
    loop {
        if let (Some(io), Some(pipe)) = (&session, stdin.as_mut()) {
            if pending_input.is_none() {
                match io.input.try_recv() {
                    Ok(bytes) => pending_input = Some((bytes, 0)),
                    Err(std::sync::mpsc::TryRecvError::Disconnected) => (),
                    Err(std::sync::mpsc::TryRecvError::Empty) => (),
                }
            }
            if let Some((bytes, offset)) = &mut pending_input {
                match pipe.write(&bytes[*offset..]) {
                    Ok(0) => {
                        result.error = Some("stdin write returned zero".into());
                        break;
                    }
                    Ok(n) => {
                        *offset += n;
                        if *offset == bytes.len() {
                            pending_input = None;
                        }
                    }
                    Err(e)
                        if matches!(
                            e.kind(),
                            io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                        ) => {}
                    Err(e) if e.kind() == io::ErrorKind::BrokenPipe => {
                        pending_input = None;
                        stdin = None;
                    }
                    Err(e) => {
                        result.error = Some(format!("stdin write failed: {e}"));
                        break;
                    }
                }
            }
        }
        if let Err(e) = output
            .drain(&mut stdout)
            .and_then(|_| errors.drain(&mut stderr))
        {
            result.error = Some(format!("output capture failed: {e}"));
            child.terminate();
            break;
        }
        if !exited {
            match child.observe_exit() {
                Ok(true) => {
                    exited = true;
                    stopped_at.get_or_insert_with(Instant::now);
                    child.terminate();
                }
                Ok(false) => (),
                Err(e) => {
                    result.error = Some(format!("wait observation failed: {e}"));
                    break;
                }
            }
        }
        if exited && output.eof && errors.eof {
            break;
        }
        if forced.is_none() && !exited {
            forced = if cancel.is_cancelled() {
                Some(Outcome::Cancelled)
            } else if started.elapsed() >= Duration::from_millis(request.timeout_ms) {
                Some(Outcome::TimedOut)
            } else {
                None
            };
            if forced.is_some() {
                child.terminate();
                stopped_at = Some(Instant::now());
            }
        }
        if stopped_at.is_some_and(|t| t.elapsed() >= Duration::from_millis(200)) {
            result.error =
                Some("output drain deadline reached; inherited pipes may still be open".into());
            break;
        }
        #[cfg(target_os = "macos")]
        let wake_fd = exit_wake.as_ref().map_or(-1, |wake| wake.0.as_raw_fd());
        #[cfg(not(target_os = "macos"))]
        let wake_fd = -1;
        let mut fds = [
            libc::pollfd {
                fd: stdout.as_raw_fd(),
                events: libc::POLLIN,
                revents: 0,
            },
            libc::pollfd {
                fd: stderr.as_raw_fd(),
                events: libc::POLLIN,
                revents: 0,
            },
            libc::pollfd {
                fd: wake_fd,
                events: libc::POLLIN,
                revents: 0,
            },
        ];
        for (fd, eof) in fds.iter_mut().zip([output.eof, errors.eof]) {
            if eof {
                fd.fd = -1;
            }
        }
        let polled = unsafe { libc::poll(fds.as_mut_ptr(), fds.len() as libc::nfds_t, 5) };
        #[cfg(target_os = "macos")]
        if fds[2].revents != 0 {
            // Drain once then drop even if notification delivery failed. No
            // readiness is interpreted as exit; the next waitid confirms it.
            if let Some(wake) = exit_wake.take() {
                let _ = wake.consume();
            }
            fds[2].revents = 0;
        }
        if polled < 0 {
            let error = io::Error::last_os_error();
            if error.kind() != io::ErrorKind::Interrupted {
                result.error = Some(format!("pipe poll failed: {error}"));
                break;
            }
        }
        if fds.iter().any(|fd| fd.revents & libc::POLLNVAL != 0) {
            result.error = Some("pipe poll returned an invalid descriptor".into());
            break;
        }
    }
    let status = match child.reap() {
        Ok(status) => Some(status),
        Err(error) => {
            result
                .error
                .get_or_insert_with(|| format!("reap failed: {error}"));
            None
        }
    };
    result.exit_code = status.and_then(|s| s.code());
    result.signal = status.and_then(|s| s.signal());
    result.outcome = forced.unwrap_or(if result.error.is_some() {
        Outcome::IoFailed
    } else if result.signal.is_some() {
        Outcome::Signaled
    } else {
        Outcome::Exited
    });
    result.stdout = output.result();
    result.stderr = errors.result();
    result.elapsed_ms = started.elapsed().as_millis().min(u64::MAX as u128) as u64;
    finish(result, output, errors)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn req(cmd: &str) -> ValidatedRun {
        ValidatedRun {
            cmd: cmd.into(),
            cwd: std::env::current_dir().unwrap(),
            timeout_ms: 2000,
            max_output_bytes: 1024,
        }
    }
    #[test]
    fn raw_spill_binary_limits_and_default() {
        let mut request = req("printf '\\377\\000abc'; printf err >&2; exit 7");
        for inline in [0, 2, 5] {
            request.max_output_bytes = inline;
            let (result, spills) = run_with_spill(&request, &Cancellation::default(), 5).unwrap();
            assert_eq!(result.exit_code, Some(7));
            assert_eq!(
                spills.stdout,
                if inline < 5 {
                    Spill::Complete(vec![255, 0, b'a', b'b', b'c'])
                } else {
                    Spill::NotNeeded
                }
            );
            assert_eq!(
                spills.stderr,
                if inline < 3 {
                    Spill::Complete(b"err".to_vec())
                } else {
                    Spill::NotNeeded
                }
            );
            let regular = run(&request, &Cancellation::default());
            assert_eq!(regular.stdout.text, result.stdout.text);
            assert_eq!(regular.stdout.total_bytes, result.stdout.total_bytes);
        }
        request.max_output_bytes = 0;
        let (_, spills) = run_with_spill(&request, &Cancellation::default(), 4).unwrap();
        assert_eq!(spills.stdout, Spill::Unavailable);
        assert_eq!(spills.stderr, Spill::Complete(b"err".to_vec()));
        assert!(run_with_spill(&request, &Cancellation::default(), 0).is_err());
        assert!(run_with_spill(&request, &Cancellation::default(), MAX_SPILL_BYTES + 1).is_err());
        let mut raw = Capture::new(0);
        raw.raw = Some(RawCapture {
            cap: 4,
            bytes: Some(Vec::new()),
        });
        raw.drain(&mut &b"12345"[..]).unwrap();
        assert!(raw.raw.as_ref().unwrap().bytes.is_none());
        assert!(Capture::new(10).raw.is_none());
    }
    #[test]
    fn raw_spill_requires_normal_outcome_and_eof() {
        let mut request = req("printf abc; exec 1>&- 2>&-; sleep 30");
        request.max_output_bytes = 0;
        request.timeout_ms = 30;
        let (result, spills) = run_with_spill(&request, &Cancellation::default(), 3).unwrap();
        assert_eq!(result.outcome, Outcome::TimedOut);
        assert_eq!(spills.stdout, Spill::Unavailable);
        assert_eq!(spills.stderr, Spill::NotNeeded);
        let cancel = Cancellation::default();
        cancel.cancel();
        let (_, spills) = run_with_spill(&request, &cancel, 3).unwrap();
        assert_eq!(spills.stdout, Spill::NotNeeded);
        let mut capture = Capture::new(0);
        capture.total = 3;
        capture.raw = Some(RawCapture {
            cap: 3,
            bytes: Some(b"abc".to_vec()),
        });
        assert_eq!(capture.spill(true), Spill::Unavailable); // no EOF
        capture.eof = true;
        capture.total = 4;
        assert_eq!(capture.spill(true), Spill::Unavailable); // incomplete raw
    }
    #[test]
    fn separates_streams_and_preserves_exit() {
        let r = run(
            &req("printf '你好'; printf problem >&2; exit 7"),
            &Cancellation::default(),
        );
        assert_eq!(r.exit_code, Some(7));
        assert!(!r.success());
        assert_eq!(r.stdout.text, "你好");
        assert_eq!(r.stderr.text, "problem");
    }
    #[test]
    fn early_eof_still_obeys_timeout_and_cancel() {
        let mut request = req("exec 1>&- 2>&-; sleep 30");
        request.timeout_ms = 30;
        let r = run(&request, &Cancellation::default());
        assert_eq!(r.outcome, Outcome::TimedOut);
        assert!(r.elapsed_ms < 1000);
        request.timeout_ms = 2000;
        let c = Cancellation::default();
        let other = c.clone();
        let thread = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(30));
            other.cancel();
        });
        let r = run(&request, &c);
        thread.join().unwrap();
        assert_eq!(r.outcome, Outcome::Cancelled);
        assert!(r.elapsed_ms < 1000);
    }
    #[test]
    fn ordinary_and_early_eof_exit_registration_races() {
        for _ in 0..30 {
            for cmd in ["exit 0", "printf done", "exec 1>&- 2>&-; exit 0"] {
                let r = run(&req(cmd), &Cancellation::default());
                assert!(r.success(), "{r:?}");
            }
        }
    }
    #[cfg(target_os = "macos")]
    #[test]
    fn exit_wakeup_is_cloexec_oneshot_and_does_not_reap() {
        let child = Command::new("/bin/bash")
            .args(["-c", "sleep 0.02"])
            .process_group(0)
            .spawn()
            .unwrap();
        let mut child = OwnedChild::new(child);
        let wake = ExitWake::new(child.child.id()).unwrap();
        assert_ne!(
            unsafe { libc::fcntl(wake.0.as_raw_fd(), libc::F_GETFD) } & libc::FD_CLOEXEC,
            0
        );
        let mut fd = libc::pollfd {
            fd: wake.0.as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        };
        assert_eq!(unsafe { libc::poll(&mut fd, 1, 2000) }, 1);
        wake.consume().unwrap();
        assert_eq!(unsafe { libc::poll(&mut fd, 1, 0) }, 0);
        assert!(child.observe_exit().unwrap());
        assert!(child.group.is_some());
        assert!(!child.reaped);
        assert!(child.reap().unwrap().success());
        assert!(ExitWake::new(child.child.id()).is_err());
    }
    #[test]
    fn captures_shell_semantics() {
        let r = run(
            &req("x=abc; printf '%s' \"$x\" | tr a-z A-Z"),
            &Cancellation::default(),
        );
        assert!(r.success());
        assert_eq!(r.stdout.text, "ABC");
    }
    #[test]
    fn large_streams_are_drained_not_blocked() {
        let r = run(
            &req("/usr/bin/yes x | /usr/bin/head -c 100000"),
            &Cancellation::default(),
        );
        assert!(r.success());
        assert!(r.stdout.truncated);
        assert_eq!(r.stdout.total_bytes, 100000);
        assert_eq!(r.stdout.retained_bytes, 1024);
    }
    #[test]
    fn timeout_and_precancel_are_distinct() {
        let mut request = req("sleep 30");
        request.timeout_ms = 30;
        let r = run(&request, &Cancellation::default());
        assert_eq!(r.outcome, Outcome::TimedOut);
        assert!(r.elapsed_ms < 1000);
        let c = Cancellation::default();
        c.cancel();
        let r = run(&request, &c);
        assert_eq!(r.outcome, Outcome::Cancelled);
    }
    #[test]
    fn cancellation_interrupts_a_running_process() {
        let c = Cancellation::default();
        let other = c.clone();
        let thread = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(30));
            other.cancel();
        });
        let r = run(&req("sleep 30"), &c);
        thread.join().unwrap();
        assert_eq!(r.outcome, Outcome::Cancelled);
        assert!(r.elapsed_ms < 1000);
    }
    #[test]
    fn background_pipe_does_not_hang() {
        let r = run(&req("sleep 30 & printf done"), &Cancellation::default());
        assert!(r.success());
        assert_eq!(r.stdout.text, "done");
        assert!(r.elapsed_ms < 1000);
    }
    #[test]
    fn dual_stream_flood_is_bounded_and_fully_drained() {
        let r = run(&req("(/usr/bin/yes o | /usr/bin/head -c 1000000) & (/usr/bin/yes e | /usr/bin/head -c 1000000 >&2) & wait"), &Cancellation::default());
        assert!(r.success(), "{r:?}");
        for stream in [&r.stdout, &r.stderr] {
            assert_eq!(stream.total_bytes, 1_000_000);
            assert_eq!(stream.retained_bytes, 1024);
            assert!(stream.truncated);
        }
    }
    #[test]
    fn exit_cancellation_races_have_consistent_results() {
        for delay in [0, 1, 5, 10, 20] {
            let c = Cancellation::default();
            let other = c.clone();
            let thread = std::thread::spawn(move || {
                std::thread::sleep(Duration::from_millis(delay));
                other.cancel();
            });
            let r = run(&req("printf done"), &c);
            thread.join().unwrap();
            assert!(
                matches!(r.outcome, Outcome::Exited | Outcome::Cancelled),
                "{r:?}"
            );
            assert!(r.error.is_none(), "{r:?}");
            assert_eq!(r.success(), r.outcome == Outcome::Exited);
        }
    }
    #[test]
    fn group_ownership_is_consumed_before_reap_and_not_reused() {
        let child = Command::new("/bin/bash")
            .args(["-c", "exit 0"])
            .process_group(0)
            .spawn()
            .unwrap();
        let mut child = OwnedChild::new(child);
        let deadline = Instant::now() + Duration::from_secs(2);
        while !child.observe_exit().unwrap() {
            assert!(Instant::now() < deadline);
            std::thread::sleep(Duration::from_millis(1));
        }
        assert!(child.group.is_some());
        assert!(!child.reaped);
        child.terminate();
        assert!(child.group.is_none());
        child.terminate();
        assert!(child.reap().unwrap().success());
        assert!(child.reaped);
        child.terminate();
        assert!(child.group.is_none());
    }
    #[test]
    fn error_results_never_report_success() {
        let mut r = run(&req("exit 0"), &Cancellation::default());
        assert!(r.success());
        r.error = Some("capture failed".into());
        assert!(!r.success());
        r.outcome = Outcome::IoFailed;
        assert!(!r.success());
        let mut request = req("exit 0");
        request.cwd = std::path::PathBuf::from("/dev/null/not-a-directory");
        let r = run(&request, &Cancellation::default());
        assert_eq!(r.outcome, Outcome::SpawnFailed);
        assert!(!r.success());
        assert!(r.error.is_some());
    }
    #[test]
    fn signal_is_not_a_normal_exit() {
        let r = run(&req("kill -TERM $$"), &Cancellation::default());
        assert_eq!(r.outcome, Outcome::Signaled);
        assert_eq!(r.signal, Some(libc::SIGTERM));
    }
}
