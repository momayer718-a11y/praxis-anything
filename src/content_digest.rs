//! Bounded Unix file-content SHA-256, NOT legacy document summarization digest.
//! This is local content hashing, not a security audit or filesystem sandbox.
//! Symlinks are followed. Only the opened regular file is hashed; path replacement
//! after open does not retarget the descriptor. Metadata checks detect common
//! concurrent changes, but do not provide an atomic snapshot or adversarial
//! integrity guarantee. Blocking storage IO has no wall-clock deadline.
use serde::Serialize;
use sha2::{Digest as _, Sha256};
use std::fs::{self, OpenOptions};
use std::io::{self, Read};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::Path;

pub const DEFAULT_MAX_BYTES: u64 = 16 * 1024 * 1024;
pub const MAX_SCAN_BYTES: u64 = 256 * 1024 * 1024;
const BUFFER_BYTES: usize = 64 * 1024;
#[derive(Debug, Serialize)]
pub struct Digest {
    pub schema_version: u8,
    pub bytes_hashed: u64,
    pub sha256: String,
}
fn invalid(message: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, message)
}
fn unchanged(a: &fs::Metadata, b: &fs::Metadata) -> bool {
    b.is_file()
        && a.dev() == b.dev()
        && a.ino() == b.ino()
        && a.len() == b.len()
        && a.mtime() == b.mtime()
        && a.mtime_nsec() == b.mtime_nsec()
        && a.ctime() == b.ctime()
        && a.ctime_nsec() == b.ctime_nsec()
}
/// Hashes a complete regular file, never a successful partial prefix. `max_bytes`
/// must be <=256 MiB; zero accepts empty files. Uses a fixed 64 KiB buffer and at
/// most max_bytes+1 physical bytes (one EOF probe). O_NONBLOCK prevents FIFO open
/// from hanging; metadata rejects directories/devices/FIFOs before any read.
/// Errors include oversized input, read errors, and detectable file mutation.
/// Atime is deliberately ignored because our own read can change it.
pub fn digest_file(path: &Path, max_bytes: u64) -> io::Result<Digest> {
    digest_inner(path, max_bytes, || {})
}
fn digest_inner(path: &Path, max_bytes: u64, before_finish: impl FnOnce()) -> io::Result<Digest> {
    if max_bytes > MAX_SCAN_BYTES {
        return Err(invalid("scan budget exceeds 256 MiB"));
    }
    let mut file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NONBLOCK)
        .open(path)?;
    let initial = file.metadata()?;
    if !initial.is_file() {
        return Err(invalid("content digest requires a regular file"));
    }
    if initial.len() > max_bytes {
        return Err(invalid("file exceeds scan budget"));
    }
    let mut hash = Sha256::new();
    let mut buffer = [0u8; BUFFER_BYTES];
    let mut bytes_hashed = 0u64;
    while bytes_hashed < max_bytes {
        let limit = (max_bytes - bytes_hashed).min(BUFFER_BYTES as u64) as usize;
        let n = match file.read(&mut buffer[..limit]) {
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            result => result?,
        };
        if n == 0 {
            break;
        }
        hash.update(&buffer[..n]);
        bytes_hashed += n as u64;
    }
    if bytes_hashed == max_bytes {
        let mut probe = [0u8; 1];
        loop {
            match file.read(&mut probe) {
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Ok(0) => break,
                Ok(_) => return Err(invalid("file exceeds scan budget")),
                Err(e) => return Err(e),
            }
        }
    }
    before_finish();
    if bytes_hashed != initial.len() || !unchanged(&initial, &file.metadata()?) {
        return Err(io::Error::other("file changed while hashing"));
    }
    Ok(Digest {
        schema_version: 2,
        bytes_hashed,
        sha256: format!("{:x}", hash.finalize()),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicU64, Ordering};
    static NEXT: AtomicU64 = AtomicU64::new(0);
    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            let path = std::env::temp_dir().join(format!(
                "praxis-content-digest-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }
        fn file(&self, bytes: &[u8]) -> PathBuf {
            let path = self.0.join("input");
            fs::write(&path, bytes).unwrap();
            path
        }
    }
    impl Drop for Fixture {
        fn drop(&mut self) {
            assert!(self.0.is_absolute());
            assert!(self
                .0
                .file_name()
                .unwrap()
                .to_string_lossy()
                .starts_with("praxis-content-digest-"));
            let _ = fs::remove_dir_all(&self.0);
        }
    }
    #[test]
    fn known_vectors_and_multichunk() {
        let f = Fixture::new();
        for (bytes, expected) in [
            (
                Vec::new(),
                "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
            ),
            (
                b"abc".to_vec(),
                "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad",
            ),
            (
                vec![b'a'; 1_000_000],
                "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0",
            ),
        ] {
            let result = digest_file(&f.file(&bytes), DEFAULT_MAX_BYTES).unwrap();
            assert_eq!(result.schema_version, 2);
            assert_eq!(result.bytes_hashed, bytes.len() as u64);
            assert_eq!(result.sha256, expected);
        }
    }
    #[test]
    fn exact_over_zero_and_limit() {
        let f = Fixture::new();
        let p = f.file(b"abc");
        assert!(digest_file(&p, 3).is_ok());
        assert!(digest_file(&p, 2).is_err());
        assert!(digest_file(&p, 0).is_err());
        assert!(digest_file(&p, MAX_SCAN_BYTES + 1).is_err());
        assert_eq!(digest_file(&f.file(b""), 0).unwrap().bytes_hashed, 0);
    }
    #[test]
    fn rejects_special_and_allows_symlinks() {
        use std::os::unix::fs::symlink;
        let f = Fixture::new();
        let p = f.file(b"abc");
        let link = f.0.join("link");
        symlink(&p, &link).unwrap();
        assert_eq!(
            digest_file(&p, 3).unwrap().sha256,
            digest_file(&link, 3).unwrap().sha256
        );
        assert!(digest_file(&f.0, 10).is_err());
        assert!(digest_file(Path::new("/dev/null"), 10).is_err());
        let fifo = f.0.join("fifo");
        use std::os::unix::ffi::OsStrExt;
        let name = std::ffi::CString::new(fifo.as_os_str().as_bytes()).unwrap();
        assert_eq!(unsafe { libc::mkfifo(name.as_ptr(), 0o600) }, 0);
        assert!(digest_file(&fifo, 10).is_err());
    }
    #[test]
    fn detectable_changes_never_report_complete() {
        let f = Fixture::new();
        let p = f.file(b"abc");
        assert!(digest_inner(&p, 10, || fs::write(&p, b"abcd").unwrap()).is_err());
        let p = f.file(b"abc");
        assert!(digest_inner(&p, 10, || fs::write(&p, b"a").unwrap()).is_err());
    }
}
