//! Read-only executable discovery, not a compatibility or sandbox audit.
use serde::Serialize;
use std::ffi::OsStr;
use std::path::{Path, PathBuf};

#[derive(Debug, Serialize)]
pub struct Executable {
    pub name: String,
    pub available: bool,
    /// Resolved executable file, never the full PATH environment value.
    pub path: Option<PathBuf>,
}

#[derive(Debug, Serialize)]
pub struct Report {
    pub schema_version: u32,
    pub os: &'static str,
    pub arch: &'static str,
    pub shell: Executable,
    pub tools: Vec<Executable>,
    pub limitations: Vec<&'static str>,
    pub pending: Vec<&'static str>,
}

fn executable_file(path: &Path) -> bool {
    let Ok(metadata) = path.metadata() else {
        return false;
    };
    if !metadata.is_file() {
        return false;
    }
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        // Permission bits are an availability hint, not an effective-access test:
        // ACLs, mount policy, interpreter availability and execution can still fail.
        metadata.permissions().mode() & 0o111 != 0
    }
    #[cfg(not(unix))]
    {
        false
    }
}

/// Explicit PATH input keeps tests independent from process-global environment.
/// Empty entries are skipped deliberately rather than searching the working
/// directory implicitly. Relative nonempty entries follow ordinary PATH lookup.
fn resolve(name: &str, search_path: Option<&OsStr>) -> Option<PathBuf> {
    let search_path = search_path?;
    for directory in std::env::split_paths(search_path) {
        if directory.as_os_str().is_empty() {
            continue;
        }
        let candidate = directory.join(name);
        if executable_file(&candidate) {
            if let Ok(resolved) = candidate.canonicalize() {
                return Some(resolved);
            }
        }
    }
    None
}

fn discovery(name: &str, path: Option<PathBuf>) -> Executable {
    Executable {
        name: name.to_owned(),
        available: path.is_some(),
        path,
    }
}

/// Inspect names and executable-file permission bits only. Does not execute
/// commands, access credentials, connect to services or mutate configuration.
pub fn inspect() -> Report {
    let search_path = std::env::var_os("PATH");
    let shell_path = Path::new("/bin/bash");
    let shell = discovery(
        "/bin/bash",
        executable_file(shell_path).then(|| shell_path.to_path_buf()),
    );
    let tools = [
        "rg", "fd", "jq", "python3", "git", "curl", "node", "npm", "cargo", "rustc",
    ]
    .into_iter()
    .map(|name| discovery(name, resolve(name, search_path.as_deref())))
    .collect();
    Report {
        schema_version: 2,
        os: std::env::consts::OS,
        arch: std::env::consts::ARCH,
        shell,
        tools,
        limitations: vec![
            "Executable discovery does not establish version compatibility or successful execution.",
            "Unix execute bits do not establish effective access under ACLs, mount policy or other OS restrictions.",
            "Shell availability does not imply filesystem or process sandboxing.",
            "Empty PATH entries are ignored; no implicit current-directory search is performed.",
            "Only Unix executable permission semantics are implemented; non-Unix results are unavailable.",
        ],
        pending: vec![
            "Legacy installer/client integration health and configuration checks are not implemented.",
            "Legacy hook activation and client-specific end-to-end checks are not implemented.",
            "External tool version and behavior compatibility checks are not performed.",
            "Network/service availability and model-provider authentication checks are intentionally not performed.",
        ],
    }
}

#[cfg(all(test, unix))]
mod tests {
    use super::*;
    use std::os::unix::fs::PermissionsExt;
    use std::sync::atomic::{AtomicU64, Ordering};

    static NEXT: AtomicU64 = AtomicU64::new(0);
    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            let root = std::env::temp_dir().join(format!(
                "praxis-doctor-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            std::fs::create_dir(&root).unwrap();
            Self(root)
        }
        fn file(&self, name: &str, mode: u32) -> PathBuf {
            let path = self.0.join(name);
            std::fs::write(&path, b"not executed").unwrap();
            std::fs::set_permissions(&path, std::fs::Permissions::from_mode(mode)).unwrap();
            path
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            // This fixture owns exactly this freshly-created directory.
            let _ = std::fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn explicit_path_resolves_executable_regular_file() {
        let fixture = Fixture::new();
        let path = fixture.file("tool", 0o700);
        assert_eq!(
            resolve("tool", Some(fixture.0.as_os_str())),
            Some(path.canonicalize().unwrap())
        );
    }

    #[test]
    fn rejects_missing_nonexecutable_and_directories() {
        let fixture = Fixture::new();
        fixture.file("plain", 0o600);
        std::fs::create_dir(fixture.0.join("directory")).unwrap();
        for name in ["missing", "plain", "directory"] {
            assert!(resolve(name, Some(fixture.0.as_os_str())).is_none());
        }
    }

    #[test]
    fn missing_empty_and_empty_component_paths_are_explicit() {
        assert!(resolve("anything", None).is_none());
        assert!(resolve("anything", Some(OsStr::new(""))).is_none());
        assert!(resolve("anything", Some(OsStr::new(":"))).is_none());
        let fixture = Fixture::new();
        let expected = fixture.file("tool", 0o700).canonicalize().unwrap();
        let path = std::env::join_paths([Path::new(""), &fixture.0, Path::new("")]).unwrap();
        assert_eq!(resolve("tool", Some(&path)), Some(expected));
    }

    #[test]
    fn skips_nonexecutable_earlier_match() {
        let first = Fixture::new();
        let second = Fixture::new();
        first.file("tool", 0o600);
        let expected = second.file("tool", 0o700).canonicalize().unwrap();
        let path = std::env::join_paths([&first.0, &second.0]).unwrap();
        assert_eq!(resolve("tool", Some(&path)), Some(expected));
    }
}
