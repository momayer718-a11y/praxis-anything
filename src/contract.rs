use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};

pub const DEFAULT_TIMEOUT_MS: u64 = 30_000;
pub const MAX_TIMEOUT_MS: u64 = 3_600_000;
pub const DEFAULT_OUTPUT_BYTES: usize = 16_384;
pub const MAX_OUTPUT_BYTES: usize = 4 * 1024 * 1024;

#[derive(Debug, Clone, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct RunRequest {
    pub cmd: String,
    pub cwd: Option<PathBuf>,
    pub timeout_ms: Option<u64>,
    pub max_output_bytes: Option<usize>,
}

#[derive(Debug, Clone)]
pub struct ValidatedRun {
    pub cmd: String,
    pub cwd: PathBuf,
    pub timeout_ms: u64,
    pub max_output_bytes: usize,
}

/// Controls cwd selection only. This is NOT a filesystem or process sandbox.
#[derive(Debug, Clone)]
pub struct Workspace {
    root: PathBuf,
}
impl Workspace {
    pub fn new(root: &Path) -> Result<Self, String> {
        let root = root
            .canonicalize()
            .map_err(|e| format!("invalid root: {e}"))?;
        if !root.is_dir() {
            return Err("root must be a directory".into());
        }
        Ok(Self { root })
    }
    pub fn validate(&self, request: RunRequest) -> Result<ValidatedRun, String> {
        if request.cmd.trim().is_empty() || request.cmd.contains('\0') {
            return Err("command must be nonempty and contain no NUL".into());
        }
        if request.cmd.len() > 1024 * 1024 {
            return Err("command exceeds 1 MiB".into());
        }
        let timeout_ms = request.timeout_ms.unwrap_or(DEFAULT_TIMEOUT_MS);
        if timeout_ms > MAX_TIMEOUT_MS {
            return Err("timeout exceeds one hour".into());
        }
        let max_output_bytes = request.max_output_bytes.unwrap_or(DEFAULT_OUTPUT_BYTES);
        if max_output_bytes > MAX_OUTPUT_BYTES {
            return Err("output cap exceeds 4 MiB per stream".into());
        }
        let supplied = request.cwd.unwrap_or_else(|| self.root.clone());
        let cwd = if supplied.is_absolute() {
            supplied
        } else {
            self.root.join(supplied)
        }
        .canonicalize()
        .map_err(|e| format!("invalid cwd: {e}"))?;
        if !cwd.is_dir() || !cwd.starts_with(&self.root) {
            return Err("cwd must be a directory within the configured root".into());
        }
        Ok(ValidatedRun {
            cmd: request.cmd,
            cwd,
            timeout_ms,
            max_output_bytes,
        })
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Exited,
    Signaled,
    TimedOut,
    Cancelled,
    SpawnFailed,
    IoFailed,
}

#[derive(Debug, Serialize)]
pub struct CapturedStream {
    pub text: String,
    pub total_bytes: u64,
    pub retained_bytes: usize,
    pub truncated: bool,
    pub lossy_utf8: bool,
}
impl CapturedStream {
    pub fn from_bytes(bytes: &[u8], total_bytes: u64) -> Self {
        let text = String::from_utf8_lossy(bytes);
        Self {
            lossy_utf8: matches!(text, std::borrow::Cow::Owned(_)),
            text: text.into_owned(),
            total_bytes,
            retained_bytes: bytes.len(),
            truncated: total_bytes > bytes.len() as u64,
        }
    }
}

#[derive(Debug, Serialize)]
pub struct RunResult {
    pub schema_version: u32,
    pub outcome: Outcome,
    pub exit_code: Option<i32>,
    pub signal: Option<i32>,
    pub stdout: CapturedStream,
    pub stderr: CapturedStream,
    pub elapsed_ms: u64,
    pub error: Option<String>,
}
impl RunResult {
    pub fn success(&self) -> bool {
        self.outcome == Outcome::Exited && self.exit_code == Some(0) && self.error.is_none()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    fn request() -> RunRequest {
        RunRequest {
            cmd: "printf hello".into(),
            cwd: None,
            timeout_ms: None,
            max_output_bytes: None,
        }
    }
    #[test]
    fn rejects_invalid_requests_before_execution() {
        let workspace = Workspace::new(&std::env::current_dir().unwrap()).unwrap();
        for command in ["", "   ", "x\0y"] {
            let mut r = request();
            r.cmd = command.into();
            assert!(workspace.validate(r).is_err());
        }
        let mut r = request();
        r.timeout_ms = Some(u64::MAX);
        assert!(workspace.validate(r).is_err());
        let mut r = request();
        r.max_output_bytes = Some(usize::MAX);
        assert!(workspace.validate(r).is_err());
        let mut r = request();
        r.cwd = Some(PathBuf::from("/"));
        assert!(workspace.validate(r).is_err());
    }
    #[test]
    fn defaults_and_zero_budget_are_explicit() {
        let workspace = Workspace::new(&std::env::current_dir().unwrap()).unwrap();
        let normal = workspace.validate(request()).unwrap();
        assert_eq!(normal.timeout_ms, DEFAULT_TIMEOUT_MS);
        let mut r = request();
        r.timeout_ms = Some(0);
        r.max_output_bytes = Some(0);
        let zero = workspace.validate(r).unwrap();
        assert_eq!(zero.max_output_bytes, 0);
        assert_eq!(zero.timeout_ms, 0);
    }
    #[test]
    #[cfg(unix)]
    fn canonical_cwd_rejects_symlink_escape() {
        use std::os::unix::fs::symlink;
        let unique = format!(
            "praxis-contract-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        );
        let root = std::env::temp_dir().join(unique);
        std::fs::create_dir(&root).unwrap();
        let link = root.join("outside");
        symlink("/", &link).unwrap();
        let workspace = Workspace::new(&root).unwrap();
        let mut r = request();
        r.cwd = Some("outside".into());
        assert!(workspace.validate(r).is_err());
        // Only remove the exact fresh symlink and empty temporary directory.
        std::fs::remove_file(&link).unwrap();
        std::fs::remove_dir(&root).unwrap();
    }
    #[test]
    fn unknown_fields_fail_instead_of_silently_changing_behavior() {
        assert!(serde_json::from_str::<RunRequest>(r#"{"cmd":"echo ok","timeot_ms":1}"#).is_err());
    }
    #[test]
    fn successful_exit_with_capture_error_is_not_success() {
        let result = RunResult {
            schema_version: 2,
            outcome: Outcome::Exited,
            exit_code: Some(0),
            signal: None,
            stdout: CapturedStream::from_bytes(b"", 0),
            stderr: CapturedStream::from_bytes(b"", 0),
            elapsed_ms: 0,
            error: Some("incomplete output".into()),
        };
        assert!(!result.success());
    }
    #[test]
    fn output_reports_loss_and_truncation_without_hiding_them() {
        let s = CapturedStream::from_bytes(&[0xff, b'a'], 100);
        assert!(s.lossy_utf8 && s.truncated);
        assert_eq!(s.retained_bytes, 2);
        let s = CapturedStream::from_bytes("你好".as_bytes(), 6);
        assert!(!s.lossy_utf8 && !s.truncated);
        assert_eq!(s.text, "你好");
    }
}
