//! Native Unix child driver. Each child owns a process group, not a security sandbox:
//! a descendant deliberately calling setsid/setpgid can leave that group.
use std::collections::HashMap;
use std::ffi::{OsStr, OsString};
use std::io::{self, Read, Write};
use std::os::fd::{AsRawFd, OwnedFd, RawFd};
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::UnixStream;
use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::thread;
use std::time::{Duration, Instant};

pub(crate) const MAX_PIPE_CAPTURE_BYTES: usize = 16 * 1024 * 1024;
const ORPHAN_PIPE_GRACE: Duration = Duration::from_millis(150);
const POLL_INTERVAL_MS: i32 = 10;

pub(crate) fn trim_truncated_utf8_tail(buf: &mut Vec<u8>) {
    if let Err(err) = std::str::from_utf8(buf) {
        if err.error_len().is_none() {
            buf.truncate(err.valid_up_to());
        }
    }
}

/// Compatibility handle; unlike Win32, process groups are not file descriptors.
pub enum OwnedHandle {
    Pipe {
        fd: OwnedFd,
        stopped: Arc<AtomicBool>,
    },
    Event {
        read: UnixStream,
        write: UnixStream,
    },
    Group {
        pgid: Mutex<Option<libc::pid_t>>,
        stopped: Arc<AtomicBool>,
    },
}

impl OwnedHandle {
    fn fd(&self) -> Option<RawFd> {
        match self {
            Self::Pipe { fd, .. } => Some(fd.as_raw_fd()),
            Self::Event { read, .. } => Some(read.as_raw_fd()),
            Self::Group { .. } => None,
        }
    }
}

impl Drop for OwnedHandle {
    fn drop(&mut self) {
        if matches!(self, Self::Group { .. }) {
            terminate_job(self, 1);
        }
    }
}

pub fn create_manual_reset_event() -> Result<OwnedHandle, String> {
    let (read, write) = UnixStream::pair().map_err(|e| e.to_string())?;
    read.set_nonblocking(true).map_err(|e| e.to_string())?;
    write.set_nonblocking(true).map_err(|e| e.to_string())?;
    Ok(OwnedHandle::Event { read, write })
}

pub fn signal_event(handle: &OwnedHandle) {
    if let OwnedHandle::Event { write, .. } = handle {
        // Never consume the byte: this is a manual-reset (latched) event.
        let mut socket = write;
        let _ = socket.write(&[1]);
    }
}

pub fn terminate_job(job: &OwnedHandle, _exit_code: u32) {
    if let OwnedHandle::Group { pgid, stopped } = job {
        stopped.store(true, Ordering::Release);
        // Consume the group id once; an old Session handle must never kill a reused PID.
        if let Some(pid) = pgid.lock().unwrap_or_else(|e| e.into_inner()).take() {
            // SAFETY: only a positive PID obtained from our process_group(0) child is stored.
            unsafe {
                libc::kill(-pid, libc::SIGKILL);
            }
        }
    }
}

pub fn cached_process_env_ref() -> &'static HashMap<OsString, OsString> {
    static ENV: OnceLock<HashMap<OsString, OsString>> = OnceLock::new();
    ENV.get_or_init(|| std::env::vars_os().collect())
}

pub fn cached_process_env() -> HashMap<OsString, OsString> {
    cached_process_env_ref().clone()
}

pub fn resolve_executable(
    cmd_name: &OsStr,
    cwd: &Path,
    env: &HashMap<OsString, OsString>,
) -> Result<PathBuf, String> {
    let bytes = cmd_name.as_bytes();
    let executable = |p: &Path| {
        std::fs::metadata(p).is_ok_and(|m| m.is_file() && m.permissions().mode() & 0o111 != 0)
    };
    let cwd = if cwd.is_absolute() {
        cwd.to_path_buf()
    } else {
        std::env::current_dir()
            .map_err(|e| e.to_string())?
            .join(cwd)
    };
    if !bytes.is_empty() && !bytes.contains(&0) {
        if bytes.contains(&b'/') {
            let path = cwd.join(cmd_name);
            if executable(&path) {
                return Ok(path);
            }
        } else {
            // Unix names and environment keys are case-sensitive. Do not implicitly search cwd.
            let path = env
                .get(OsStr::new("PATH"))
                .map(OsString::as_os_str)
                .unwrap_or_else(|| OsStr::new("/usr/bin:/bin"));
            for dir in std::env::split_paths(path) {
                let candidate = cwd.join(dir).join(cmd_name);
                if executable(&candidate) {
                    return Ok(candidate);
                }
            }
        }
    }
    Err(format!(
        "{}: command not found or not executable",
        cmd_name.to_string_lossy()
    ))
}

pub struct ExternalResult {
    pub stdout: Vec<u8>,
    pub stderr: Vec<u8>,
    pub exit_code: i32,
    pub reaped_helpers: usize,
    pub timed_out: bool,
}

pub(crate) type StreamChunkCb = Box<dyn FnMut(&[u8]) + Send>;
pub(crate) enum PipeSink {
    Capped {
        buf: Vec<u8>,
        max_bytes: usize,
        truncated: bool,
    },
    Stream(StreamChunkCb),
}

impl PipeSink {
    pub(crate) fn capped(max_bytes: usize) -> Self {
        Self::Capped {
            buf: Vec::new(),
            max_bytes,
            truncated: false,
        }
    }
    pub(crate) fn stream<F: FnMut(&[u8]) + Send + 'static>(f: F) -> Self {
        Self::Stream(Box::new(f))
    }
    fn push(&mut self, chunk: &[u8]) {
        match self {
            Self::Capped {
                buf,
                max_bytes,
                truncated,
            } => {
                let take = chunk.len().min(max_bytes.saturating_sub(buf.len()));
                buf.extend_from_slice(&chunk[..take]);
                *truncated |= take < chunk.len();
            }
            Self::Stream(cb) => cb(chunk),
        }
    }
    pub(crate) fn take_bytes(&mut self) -> Vec<u8> {
        match self {
            Self::Capped { buf, truncated, .. } => {
                let mut out = std::mem::take(buf);
                if *truncated {
                    trim_truncated_utf8_tail(&mut out);
                }
                out
            }
            Self::Stream(_) => Vec::new(),
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum ChildMode {
    OneShot,
    Session,
}
#[derive(Default)]
pub(crate) struct ChildHooks<'a> {
    pub(crate) on_primary_exit: Option<&'a mut (dyn FnMut(i32) + Send)>,
    pub(crate) on_stdout_eof: Option<&'a mut (dyn FnMut() + Send)>,
    pub(crate) on_stderr_eof: Option<&'a mut (dyn FnMut() + Send)>,
}
pub(crate) struct ChildOutcome {
    pub(crate) exit_code: i32,
    pub(crate) reaped_helpers: usize,
    pub(crate) timed_out: bool,
}

fn nonblocking(fd: RawFd) -> io::Result<()> {
    // SAFETY: fd is borrowed from a live owned descriptor.
    let flags = unsafe { libc::fcntl(fd, libc::F_GETFL) };
    if flags < 0 || unsafe { libc::fcntl(fd, libc::F_SETFL, flags | libc::O_NONBLOCK) } < 0 {
        return Err(io::Error::last_os_error());
    }
    Ok(())
}

// Observe without reaping: the primary's zombie reserves its PID/PGID throughout
// the orphan-pipe grace period, preventing a late group kill from hitting a reused ID.
fn observe_exit(pid: u32) -> io::Result<Option<i32>> {
    let mut info = std::mem::MaybeUninit::<libc::siginfo_t>::zeroed();
    let rc = unsafe {
        libc::waitid(
            libc::P_PID,
            pid as libc::id_t,
            info.as_mut_ptr(),
            libc::WEXITED | libc::WNOHANG | libc::WNOWAIT,
        )
    };
    if rc != 0 {
        let err = io::Error::last_os_error();
        return if err.kind() == io::ErrorKind::Interrupted {
            Ok(None)
        } else {
            Err(err)
        };
    }
    let info = unsafe { info.assume_init() };
    if unsafe { info.si_pid() } == 0 {
        return Ok(None);
    }
    let status = unsafe { info.si_status() };
    Ok(Some(if info.si_code == libc::CLD_EXITED {
        status
    } else {
        128 + status
    }))
}

fn poll_fd(fd: Option<RawFd>, events: i16) -> libc::pollfd {
    libc::pollfd {
        fd: fd.unwrap_or(-1),
        events,
        revents: 0,
    }
}

/// Nonblocking pipes plus bounded polling keep cancellation responsive even under output floods.
pub(crate) struct ManagedChild {
    child: Child,
    job: Arc<OwnedHandle>,
    stdin_write: Option<OwnedHandle>,
    stdout: Option<OwnedFd>,
    stderr: Option<OwnedFd>,
}

impl ManagedChild {
    pub(crate) fn spawn(
        program: &Path,
        args: &[OsString],
        cwd: &Path,
        env: &HashMap<OsString, OsString>,
    ) -> Result<Self, String> {
        let program = if program.is_absolute() {
            program.to_path_buf()
        } else {
            resolve_executable(program.as_os_str(), cwd, env)?
        };
        let child = Command::new(&program)
            .args(args)
            .current_dir(cwd)
            .env_clear()
            .envs(env)
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .process_group(0)
            .spawn()
            .map_err(|e| format!("spawn '{}': {e}", program.display()))?;
        let stopped = Arc::new(AtomicBool::new(false));
        let job = Arc::new(OwnedHandle::Group {
            pgid: Mutex::new(Some(child.id() as libc::pid_t)),
            stopped: stopped.clone(),
        });
        // Establish RAII before any fallible pipe setup, so every failure kills and reaps.
        let mut this = Self {
            child,
            job,
            stdin_write: None,
            stdout: None,
            stderr: None,
        };
        this.stdout = this.child.stdout.take().map(OwnedFd::from);
        this.stderr = this.child.stderr.take().map(OwnedFd::from);
        this.stdin_write = this.child.stdin.take().map(|p| OwnedHandle::Pipe {
            fd: p.into(),
            stopped,
        });
        for fd in [
            this.stdout.as_ref().map(AsRawFd::as_raw_fd),
            this.stderr.as_ref().map(AsRawFd::as_raw_fd),
            this.stdin_write.as_ref().and_then(OwnedHandle::fd),
        ]
        .into_iter()
        .flatten()
        {
            nonblocking(fd).map_err(|e| format!("configure child pipe: {e}"))?;
        }
        Ok(this)
    }

    pub(crate) fn spawn_cmd_raw(
        command: &str,
        cwd: &Path,
        env: &HashMap<OsString, OsString>,
    ) -> Result<Self, String> {
        Self::spawn(
            Path::new("/bin/sh"),
            &[OsString::from("-c"), OsString::from(command)],
            cwd,
            env,
        )
    }
    pub(crate) fn pid(&self) -> u32 {
        self.child.id()
    }
    pub(crate) fn job(&self) -> &Arc<OwnedHandle> {
        &self.job
    }
    pub(crate) fn take_stdin_write(&mut self) -> Option<OwnedHandle> {
        self.stdin_write.take()
    }

    fn terminate(&mut self, exit_code: u32) {
        terminate_job(&self.job, exit_code);
        // The primary may have moved itself out of its initial process group.
        // It remains our unreaped child, so this PID cannot have been reused.
        let _ = self.child.kill();
    }

    pub(crate) fn drive(
        &mut self,
        _mode: ChildMode,
        stdout_sink: &mut PipeSink,
        stderr_sink: &mut PipeSink,
        deadline: Option<Instant>,
        abort: (&AtomicBool, Option<&OwnedHandle>),
        mut hooks: ChildHooks<'_>,
    ) -> ChildOutcome {
        let mut exit_code = None;
        let mut drain_deadline = None;
        let mut timed_out = false;
        loop {
            let now = Instant::now();
            let mut event = poll_fd(abort.1.and_then(OwnedHandle::fd), libc::POLLIN);
            let event_set = unsafe { libc::poll(&mut event, 1, 0) } > 0 && event.revents != 0;
            if !timed_out
                && (abort.0.load(Ordering::Acquire)
                    || event_set
                    || deadline.is_some_and(|dl| now >= dl))
            {
                timed_out = true;
                self.terminate(124);
                drain_deadline = Some(now + ORPHAN_PIPE_GRACE);
            }
            if exit_code.is_none() {
                match observe_exit(self.child.id()) {
                    Ok(Some(status)) => {
                        let code = if timed_out { 124 } else { status };
                        exit_code = Some(code);
                        if let Some(cb) = hooks.on_primary_exit.as_mut() {
                            cb(code);
                        }
                        drain_deadline.get_or_insert(now + ORPHAN_PIPE_GRACE);
                    }
                    Ok(None) => {}
                    Err(_) => {
                        self.terminate(1);
                        let _ = self.child.wait();
                        exit_code = Some(if timed_out { 124 } else { 1 });
                        if let Some(cb) = hooks.on_primary_exit.as_mut() {
                            cb(exit_code.unwrap());
                        }
                        drain_deadline.get_or_insert(now + ORPHAN_PIPE_GRACE);
                    }
                }
            }
            drain_pipe(&mut self.stdout, stdout_sink, &mut hooks.on_stdout_eof);
            drain_pipe(&mut self.stderr, stderr_sink, &mut hooks.on_stderr_eof);
            if exit_code.is_some()
                && ((self.stdout.is_none() && self.stderr.is_none())
                    || drain_deadline.is_some_and(|dl| now >= dl))
            {
                break;
            }
            // No output or descendant can postpone the 150ms post-primary-exit cutoff.
            if timed_out && drain_deadline.is_some_and(|dl| now >= dl) {
                break;
            }
            let mut fds = [
                poll_fd(self.stdout.as_ref().map(AsRawFd::as_raw_fd), libc::POLLIN),
                poll_fd(self.stderr.as_ref().map(AsRawFd::as_raw_fd), libc::POLLIN),
                poll_fd(
                    abort.1.and_then(OwnedHandle::fd).filter(|_| !timed_out),
                    libc::POLLIN,
                ),
            ];
            let mut wait = POLL_INTERVAL_MS;
            for dl in [deadline.filter(|_| !timed_out), drain_deadline]
                .into_iter()
                .flatten()
            {
                wait = wait.min(
                    dl.saturating_duration_since(Instant::now())
                        .as_millis()
                        .clamp(1, POLL_INTERVAL_MS as u128) as i32,
                );
            }
            let rc = unsafe { libc::poll(fds.as_mut_ptr(), fds.len() as libc::nfds_t, wait) };
            if rc < 0 && io::Error::last_os_error().kind() != io::ErrorKind::Interrupted {
                self.terminate(1);
                break;
            }
        }
        self.terminate(1);
        self.stdin_write.take();
        let status = self.child.wait().ok();
        close_pipe(&mut self.stdout, &mut hooks.on_stdout_eof);
        close_pipe(&mut self.stderr, &mut hooks.on_stderr_eof);
        let code = if timed_out {
            124
        } else {
            exit_code.unwrap_or_else(|| {
                status
                    .map(|s| s.code().unwrap_or_else(|| 128 + s.signal().unwrap_or(0)))
                    .unwrap_or(1)
            })
        };
        if exit_code.is_none() {
            if let Some(cb) = hooks.on_primary_exit.as_mut() {
                cb(code);
            }
        }
        // Unix has no portable descendant enumeration/reaping API. Only the direct child is
        // waitable; process-group descendants are killed, then reaped by their OS parent.
        ChildOutcome {
            exit_code: code,
            reaped_helpers: 0,
            timed_out,
        }
    }
}

impl Drop for ManagedChild {
    fn drop(&mut self) {
        self.terminate(1);
        self.stdin_write.take();
        let _ = self.child.wait();
    }
}

fn close_pipe(pipe: &mut Option<OwnedFd>, hook: &mut Option<&mut (dyn FnMut() + Send)>) {
    if pipe.take().is_some() {
        if let Some(cb) = hook.as_mut() {
            cb();
        }
    }
}

fn drain_pipe(
    pipe: &mut Option<OwnedFd>,
    sink: &mut PipeSink,
    hook: &mut Option<&mut (dyn FnMut() + Send)>,
) {
    let Some(fd) = pipe.as_ref().map(AsRawFd::as_raw_fd) else {
        return;
    };
    let mut buf = [0u8; 16 * 1024];
    // Fairness budget prevents an infinite writer from starving stderr/cancellation.
    for _ in 0..16 {
        let n = unsafe { libc::read(fd, buf.as_mut_ptr().cast(), buf.len()) };
        if n > 0 {
            sink.push(&buf[..n as usize]);
        } else if n == 0 {
            close_pipe(pipe, hook);
            break;
        } else {
            match io::Error::last_os_error().kind() {
                io::ErrorKind::Interrupted => continue,
                io::ErrorKind::WouldBlock => break,
                _ => {
                    close_pipe(pipe, hook);
                    break;
                }
            }
        }
    }
}

pub fn write_all_handle(handle: &OwnedHandle, data: &[u8]) -> Result<(), String> {
    write_all_handle_cancel(handle, data, None, None)
}

pub(crate) fn write_all_handle_cancel(
    handle: &OwnedHandle,
    mut data: &[u8],
    cancel: Option<&AtomicBool>,
    deadline: Option<Instant>,
) -> Result<(), String> {
    let OwnedHandle::Pipe { fd, stopped } = handle else {
        return Err("not a stdin pipe".into());
    };
    // Rust's Unix runtime ignores SIGPIPE; EPIPE is returned instead of killing the server.
    while !data.is_empty() {
        if cancel.is_some_and(|c| c.load(Ordering::Acquire)) {
            return Err("session request cancelled".into());
        }
        if deadline.is_some_and(|dl| Instant::now() >= dl) {
            return Err("session stdin write timed out".into());
        }
        if stopped.load(Ordering::Acquire) {
            return Err("child stdin is closed".into());
        }
        let n = unsafe {
            libc::write(
                fd.as_raw_fd(),
                data.as_ptr().cast(),
                data.len().min(16 * 1024),
            )
        };
        if n > 0 {
            data = &data[n as usize..];
            continue;
        }
        if n == 0 {
            return Err("stdin write returned zero bytes".into());
        }
        let err = io::Error::last_os_error();
        match err.kind() {
            io::ErrorKind::Interrupted => continue,
            io::ErrorKind::WouldBlock => {
                let mut pfd = poll_fd(Some(fd.as_raw_fd()), libc::POLLOUT);
                let rc = unsafe { libc::poll(&mut pfd, 1, POLL_INTERVAL_MS) };
                if rc < 0 && io::Error::last_os_error().kind() != io::ErrorKind::Interrupted {
                    return Err(io::Error::last_os_error().to_string());
                }
            }
            _ => return Err(format!("write child stdin: {err}")),
        }
    }
    Ok(())
}

#[allow(clippy::too_many_arguments)]
pub fn run_external<R: Read + Send + 'static>(
    program: &Path,
    args: &[OsString],
    cwd: &Path,
    env: &HashMap<OsString, OsString>,
    stdin_reader: Option<R>,
    deadline: Option<Instant>,
    abort_flag: &AtomicBool,
    abort_event: Option<&OwnedHandle>,
) -> Result<ExternalResult, String> {
    if abort_flag.load(Ordering::Acquire) || deadline.is_some_and(|dl| Instant::now() >= dl) {
        return Ok(ExternalResult {
            stdout: Vec::new(),
            stderr: Vec::new(),
            exit_code: 124,
            reaped_helpers: 0,
            timed_out: true,
        });
    }
    let mut child = ManagedChild::spawn(program, args, cwd, env)?;
    let stdin = child.take_stdin_write().expect("piped stdin");
    let writer = if let Some(mut reader) = stdin_reader {
        Some(thread::spawn(move || {
            let mut buf = [0u8; 16 * 1024];
            loop {
                if let OwnedHandle::Pipe { stopped, .. } = &stdin {
                    if stopped.load(Ordering::Acquire) {
                        break;
                    }
                }
                match reader.read(&mut buf) {
                    Ok(0) => break,
                    Ok(n) => {
                        if write_all_handle(&stdin, &buf[..n]).is_err() {
                            break;
                        }
                    }
                    Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                    Err(_) => break,
                }
            }
        }))
    } else {
        drop(stdin);
        None
    };
    let mut stdout = PipeSink::capped(MAX_PIPE_CAPTURE_BYTES);
    let mut stderr = PipeSink::capped(MAX_PIPE_CAPTURE_BYTES);
    let outcome = child.drive(
        ChildMode::OneShot,
        &mut stdout,
        &mut stderr,
        deadline,
        (abort_flag, abort_event),
        ChildHooks::default(),
    );
    drop(child);
    // As on Windows, a generic Read may block forever upstream. Never join that read
    // on a timeout. Writes are cancellable; a blocked upstream read may retain a thread.
    if let Some(writer) = writer {
        if writer.is_finished() {
            let _ = writer.join();
        }
    }
    Ok(ExternalResult {
        stdout: stdout.take_bytes(),
        stderr: stderr.take_bytes(),
        exit_code: outcome.exit_code,
        reaped_helpers: outcome.reaped_helpers,
        timed_out: outcome.timed_out,
    })
}

#[cfg(target_os = "macos")]
pub fn inspect_volume(path: &Path) -> Option<(String, String, bool)> {
    let path = std::ffi::CString::new(path.as_os_str().as_bytes()).ok()?;
    let mut stat = std::mem::MaybeUninit::<libc::statfs>::uninit();
    if unsafe { libc::statfs(path.as_ptr(), stat.as_mut_ptr()) } != 0 {
        return None;
    }
    let stat = unsafe { stat.assume_init() };
    let mount = unsafe { std::ffi::CStr::from_ptr(stat.f_mntonname.as_ptr()) }
        .to_string_lossy()
        .into_owned();
    let fs = unsafe { std::ffi::CStr::from_ptr(stat.f_fstypename.as_ptr()) }
        .to_string_lossy()
        .into_owned();
    Some((mount, fs, false))
}
#[cfg(not(target_os = "macos"))]
pub fn inspect_volume(_path: &Path) -> Option<(String, String, bool)> {
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    fn run(script: &str, timeout: Duration) -> ExternalResult {
        run_external::<io::Empty>(
            Path::new("/bin/sh"),
            &["-c".into(), script.into()],
            &std::env::temp_dir(),
            cached_process_env_ref(),
            None,
            Some(Instant::now() + timeout),
            &AtomicBool::new(false),
            None,
        )
        .unwrap()
    }
    #[test]
    fn unix_captures_both_streams_and_exit_code() {
        let out = run(
            "printf 'héllo'; printf 'error' >&2; exit 7",
            Duration::from_secs(3),
        );
        assert_eq!(out.stdout, "héllo".as_bytes());
        assert_eq!(out.stderr, b"error");
        assert_eq!(out.exit_code, 7);
        assert!(!out.timed_out);
    }
    #[test]
    fn unix_stdin_roundtrip_and_eof() {
        let input = vec![b'x'; 256 * 1024];
        let out = run_external(
            Path::new("/bin/cat"),
            &[],
            &std::env::temp_dir(),
            cached_process_env_ref(),
            Some(io::Cursor::new(input.clone())),
            Some(Instant::now() + Duration::from_secs(3)),
            &AtomicBool::new(false),
            None,
        )
        .unwrap();
        assert_eq!(out.stdout, input);
        assert_eq!(out.exit_code, 0);
    }
    #[test]
    fn unix_timeout_kills_process_group() {
        let t = Instant::now();
        let out = run("sleep 30 & echo $!; wait", Duration::from_millis(150));
        assert!(out.timed_out);
        assert_eq!(out.exit_code, 124);
        assert!(t.elapsed() < Duration::from_secs(2));
        let pid: i32 = String::from_utf8(out.stdout)
            .unwrap()
            .trim()
            .parse()
            .unwrap();
        assert_process_gone(pid);
    }
    fn assert_process_gone(pid: i32) {
        let deadline = Instant::now() + Duration::from_secs(2);
        while unsafe { libc::kill(pid, 0) } == 0 && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(10));
        }
        assert_eq!(unsafe { libc::kill(pid, 0) }, -1, "process {pid} leaked");
        assert_eq!(io::Error::last_os_error().raw_os_error(), Some(libc::ESRCH));
    }
    #[test]
    fn unix_orphan_pipe_closes_after_grace_and_kills_helper() {
        let t = Instant::now();
        let out = run("sleep 30 & echo $!; exit 0", Duration::from_secs(3));
        assert_eq!(out.exit_code, 0);
        assert!(!out.timed_out);
        assert!(t.elapsed() >= Duration::from_millis(140));
        assert!(t.elapsed() < Duration::from_secs(2));
        assert_process_gone(
            String::from_utf8(out.stdout)
                .unwrap()
                .trim()
                .parse()
                .unwrap(),
        );
    }
    #[test]
    fn unix_event_cancels_without_setting_flag() {
        let event = Arc::new(create_manual_reset_event().unwrap());
        let sender = event.clone();
        let thread = thread::spawn(move || {
            thread::sleep(Duration::from_millis(80));
            signal_event(&sender);
        });
        let out = run_external::<io::Empty>(
            Path::new("/bin/sleep"),
            &["30".into()],
            &std::env::temp_dir(),
            cached_process_env_ref(),
            None,
            Some(Instant::now() + Duration::from_secs(3)),
            &AtomicBool::new(false),
            Some(&event),
        )
        .unwrap();
        thread.join().unwrap();
        assert!(out.timed_out);
        assert_eq!(out.exit_code, 124);
    }
    #[test]
    fn unix_output_flood_does_not_starve_timeout() {
        let t = Instant::now();
        let out = run(
            "while :; do printf '0123456789abcdef0123456789abcdef'; printf e >&2; done",
            Duration::from_millis(100),
        );
        assert!(out.timed_out);
        assert!(!out.stdout.is_empty() && !out.stderr.is_empty());
        assert!(t.elapsed() < Duration::from_secs(2));
    }
    #[test]
    fn unix_capped_sink_preserves_utf8_and_drains() {
        let mut sink = PipeSink::capped(4);
        sink.push("a你好".as_bytes());
        sink.push(b"discard");
        assert_eq!(sink.take_bytes(), "a你".as_bytes());
        let mut sink = PipeSink::capped(3);
        sink.push("a你好".as_bytes());
        assert_eq!(sink.take_bytes(), b"a");
    }
    #[test]
    fn unix_drop_kills_and_reaps_direct_child() {
        let child = ManagedChild::spawn(
            Path::new("/bin/sleep"),
            &["30".into()],
            &std::env::temp_dir(),
            cached_process_env_ref(),
        )
        .unwrap();
        let pid = child.pid() as i32;
        drop(child);
        assert_process_gone(pid);
        let mut status = 0;
        assert_eq!(
            unsafe { libc::waitpid(pid, &mut status, libc::WNOHANG) },
            -1
        );
        assert_eq!(
            io::Error::last_os_error().raw_os_error(),
            Some(libc::ECHILD)
        );
    }
    // Invoked as a separate test executable so no test dependency or fork-after-
    // threads hazard is needed to exercise a primary escaping its process group.
    #[test]
    fn unix_direct_child_escape_helper() {
        if std::env::var_os("FASTSH_TEST_ESCAPE_PRIMARY").is_none() {
            return;
        }
        let parent_group = unsafe { libc::getpgid(libc::getppid()) };
        assert!(parent_group > 0);
        assert_eq!(unsafe { libc::setpgid(0, parent_group) }, 0);
        println!("escaped-primary");
        thread::sleep(Duration::from_secs(5));
    }

    fn spawn_escaping_primary() -> ManagedChild {
        let full_name = concat!(module_path!(), "::unix_direct_child_escape_helper");
        let test_name = full_name.split_once("::").unwrap().1;
        let mut env = cached_process_env();
        env.insert("FASTSH_TEST_ESCAPE_PRIMARY".into(), "1".into());
        ManagedChild::spawn(
            &std::env::current_exe().unwrap(),
            &["--exact".into(), test_name.into(), "--nocapture".into()],
            &std::env::temp_dir(),
            &env,
        )
        .unwrap()
    }

    #[test]
    fn unix_timeout_kills_primary_that_escaped_its_group() {
        let mut child = spawn_escaping_primary();
        let pid = child.pid() as i32;
        let mut stdout = PipeSink::capped(4096);
        let mut stderr = PipeSink::capped(4096);
        let start = Instant::now();
        let out = child.drive(
            ChildMode::OneShot,
            &mut stdout,
            &mut stderr,
            Some(start + Duration::from_millis(500)),
            (&AtomicBool::new(false), None),
            ChildHooks::default(),
        );
        assert!(out.timed_out);
        assert_eq!(out.exit_code, 124);
        assert!(start.elapsed() < Duration::from_secs(2));
        assert!(String::from_utf8_lossy(&stdout.take_bytes()).contains("escaped-primary"));
        assert_process_gone(pid);
    }

    #[test]
    fn unix_drop_kills_primary_that_escaped_its_group() {
        let child = spawn_escaping_primary();
        let pid = child.pid() as i32;
        let parent_group = unsafe { libc::getpgrp() };
        let deadline = Instant::now() + Duration::from_secs(2);
        while unsafe { libc::getpgid(pid) } != parent_group && Instant::now() < deadline {
            thread::sleep(Duration::from_millis(5));
        }
        let escaped = unsafe { libc::getpgid(pid) } == parent_group;
        let start = Instant::now();
        drop(child);
        assert!(
            escaped,
            "helper must move out of its initial group before Drop"
        );
        assert!(start.elapsed() < Duration::from_secs(2));
        assert_process_gone(pid);
    }

    #[test]
    fn unix_resolution_obeys_path_case_and_executable_bits() {
        let mut env = HashMap::new();
        env.insert("PATH".into(), "/bin:/usr/bin".into());
        assert!(resolve_executable(OsStr::new("sh"), Path::new("/"), &env).is_ok());
        assert!(
            resolve_executable(OsStr::new("fastsh_no_such_command"), Path::new("/"), &env).is_err()
        );
        assert!(resolve_executable(OsStr::new("/etc/hosts"), Path::new("/"), &env).is_err());
        assert!(resolve_executable(OsStr::new("bad\0name"), Path::new("/"), &env).is_err());
    }
}
