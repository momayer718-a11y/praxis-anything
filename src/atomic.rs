//! Mac-first atomic publication of bounded bytes; not an OS sandbox.
//! Parent must exist and is canonicalized, never created. Canonical paths do not
//! pin directory identity: hostile concurrent directory replacement is outside
//! this contract. Existing symlink/non-regular targets are rejected at preflight.
//! Overwrite rename can race with target replacement (including a new symlink);
//! rename replaces the directory entry rather than following its target.
//! Unlike legacy atomic_fs: no mkdir, root fence, cache invalidation, Windows
//! retry, streaming writer, permission preservation or automatic configuration.
use serde::Serialize;
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

static SEQUENCE: AtomicU64 = AtomicU64::new(0);
pub const MAX_BYTES: usize = 16 * 1024 * 1024;
#[derive(Debug, Clone, Default)]
pub struct Options {
    /// Default false: atomic hard-link publication fails if any target exists.
    pub overwrite: bool,
}
#[derive(Debug, Serialize)]
pub struct Receipt {
    pub schema_version: u8,
    pub path: PathBuf,
    pub bytes_written: usize,
    pub publication: &'static str,
    pub file_synced: bool,
    /// Publication has already happened even if directory sync failed. This is
    /// not a promise of hardware power-loss durability (no F_FULLFSYNC).
    pub parent_synced: bool,
    pub warning: Option<String>,
}
struct Temporary {
    path: PathBuf,
    dev: u64,
    ino: u64,
    armed: bool,
}
impl Temporary {
    fn cleanup(&mut self) -> io::Result<()> {
        if !self.armed {
            return Ok(());
        }
        let meta = fs::symlink_metadata(&self.path)?;
        // Never knowingly remove a different entry. This check is not a secure
        // unlink primitive against an adversary changing the directory.
        if meta.dev() != self.dev || meta.ino() != self.ino || !meta.is_file() {
            return Err(io::Error::other("temporary entry identity changed"));
        }
        fs::remove_file(&self.path)?;
        self.armed = false;
        Ok(())
    }
}
impl Drop for Temporary {
    fn drop(&mut self) {
        let _ = self.cleanup();
    }
}
fn destination(path: &Path) -> io::Result<PathBuf> {
    let name = path
        .file_name()
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidInput, "target needs a filename"))?;
    let parent = path
        .parent()
        .filter(|p| !p.as_os_str().is_empty())
        .unwrap_or(Path::new("."));
    let parent = parent.canonicalize()?;
    if !parent.is_dir() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "parent is not a directory",
        ));
    }
    Ok(parent.join(name))
}
/// Before publication, failures return Err and owned temp cleanup is attempted.
/// After publication, cleanup/directory-sync failure returns a receipt warning,
/// not Err, so callers do not mistake a committed write for a safe retry.
pub fn write_file(path: &Path, bytes: &[u8], options: &Options) -> io::Result<Receipt> {
    write_inner(path, bytes, options, || Ok(()))
}
fn write_inner<F: FnOnce() -> io::Result<()>>(
    path: &Path,
    bytes: &[u8],
    options: &Options,
    before_publish: F,
) -> io::Result<Receipt> {
    if bytes.len() > MAX_BYTES {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "input exceeds 16 MiB",
        ));
    }
    let target = destination(path)?;
    match fs::symlink_metadata(&target) {
        Ok(meta) if !meta.is_file() || meta.file_type().is_symlink() => {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "target must not be a symlink or special file",
            ))
        }
        Ok(_) if !options.overwrite => {
            return Err(io::Error::new(
                io::ErrorKind::AlreadyExists,
                "target exists",
            ))
        }
        Ok(_) => (),
        Err(e) if e.kind() == io::ErrorKind::NotFound => (),
        Err(e) => return Err(e),
    }
    let parent = target.parent().expect("canonical parent");
    let mut created = None;
    for _ in 0..32 {
        let temp = parent.join(format!(
            ".praxis-write-{}-{}",
            std::process::id(),
            SEQUENCE.fetch_add(1, Ordering::Relaxed)
        ));
        match OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&temp)
        {
            Ok(file) => {
                created = Some((temp, file));
                break;
            }
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e),
        }
    }
    let (temp, mut file) = created.ok_or_else(|| {
        io::Error::new(
            io::ErrorKind::AlreadyExists,
            "temporary name attempts exhausted",
        )
    })?;
    let metadata = match file.metadata() {
        Ok(metadata) => metadata,
        Err(error) => {
            // This absolute same-directory path was just exclusively created.
            drop(file);
            let _ = fs::remove_file(&temp);
            return Err(error);
        }
    };
    let mut guard = Temporary {
        path: temp,
        dev: metadata.dev(),
        ino: metadata.ino(),
        armed: true,
    };
    // Creation mode is restricted by umask; restore exact private mode on the
    // owned descriptor without changing the process-global umask.
    file.set_permissions(fs::Permissions::from_mode(0o600))?;
    file.write_all(bytes)?;
    file.sync_all()?;
    drop(file);
    before_publish()?;
    if options.overwrite {
        fs::rename(&guard.path, &target)?;
        guard.armed = false;
    } else {
        fs::hard_link(&guard.path, &target)?;
    }
    let cleanup = guard.cleanup().err();
    let sync = File::open(parent).and_then(|file| file.sync_all());
    let warning = match (cleanup, sync.as_ref().err()) {
        (None, None) => None,
        (cleanup, sync) => Some(format!(
            "published; temp cleanup: {}; parent sync: {}",
            cleanup
                .map(|e| e.to_string())
                .unwrap_or_else(|| "ok".into()),
            sync.map(|e| e.to_string()).unwrap_or_else(|| "ok".into())
        )),
    };
    Ok(Receipt {
        schema_version: 2,
        path: target,
        bytes_written: bytes.len(),
        publication: if options.overwrite {
            "rename"
        } else {
            "hard_link"
        },
        file_synced: true,
        parent_synced: sync.is_ok(),
        warning,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::{symlink, PermissionsExt};
    struct Dir(PathBuf);
    impl Dir {
        fn new() -> Self {
            let path = std::env::temp_dir().join(format!(
                "praxis-atomic-{}-{}",
                std::process::id(),
                SEQUENCE.fetch_add(1, Ordering::Relaxed)
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }
    }
    impl Drop for Dir {
        fn drop(&mut self) {
            assert!(self.0.is_absolute());
            assert!(self
                .0
                .file_name()
                .unwrap()
                .to_string_lossy()
                .starts_with("praxis-atomic-"));
            let _ = fs::remove_dir_all(&self.0);
        }
    }
    #[test]
    fn preserves_existing_and_overwrite_is_explicit() {
        let dir = Dir::new();
        let p = dir.0.join("file");
        fs::write(&p, b"old").unwrap();
        assert!(write_file(&p, b"new", &Options::default()).is_err());
        assert_eq!(fs::read(&p).unwrap(), b"old");
        let r = write_file(&p, b"new", &Options { overwrite: true }).unwrap();
        assert_eq!(r.publication, "rename");
        assert_eq!(fs::read(&p).unwrap(), b"new");
        assert_eq!(
            fs::metadata(&p).unwrap().permissions().mode() & 0o777,
            0o600
        );
    }
    #[test]
    fn concurrent_no_clobber_has_one_winner() {
        let dir = Dir::new();
        let p = dir.0.join("file");
        let barrier = std::sync::Barrier::new(8);
        let wins = std::thread::scope(|scope| {
            let threads: Vec<_> = (0..8)
                .map(|n| {
                    let p = &p;
                    let barrier = &barrier;
                    scope.spawn(move || {
                        barrier.wait();
                        write_file(p, &[n], &Options::default()).is_ok()
                    })
                })
                .collect();
            threads
                .into_iter()
                .filter_map(|t| t.join().ok())
                .filter(|v| *v)
                .count()
        });
        assert_eq!(wins, 1);
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
    }
    #[test]
    fn failure_cleans_temporary_and_missing_parent_stays_missing() {
        let dir = Dir::new();
        let p = dir.0.join("file");
        assert!(
            write_inner(&p, b"abc", &Options::default(), || Err(io::Error::other(
                "injected prepublish failure"
            )))
            .is_err()
        );
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 0);
        assert!(write_file(&dir.0.join("missing/file"), b"", &Options::default()).is_err());
        assert!(!dir.0.join("missing").exists());
    }
    #[test]
    fn publish_race_preserves_winner_and_cleans_temp() {
        let dir = Dir::new();
        let p = dir.0.join("file");
        let error = write_inner(&p, b"loser", &Options::default(), || {
            fs::write(&p, b"winner")
        })
        .unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::AlreadyExists);
        assert_eq!(fs::read(&p).unwrap(), b"winner");
        assert_eq!(fs::read_dir(&dir.0).unwrap().count(), 1);
    }
    #[test]
    fn empty_symlink_and_budget() {
        let dir = Dir::new();
        let p = dir.0.join("file");
        let r = write_file(&p, b"", &Options::default()).unwrap();
        assert_eq!(r.bytes_written, 0);
        let link = dir.0.join("link");
        symlink(&p, &link).unwrap();
        assert!(write_file(&link, b"x", &Options { overwrite: true }).is_err());
        assert!(write_file(&dir.0, b"x", &Options { overwrite: true }).is_err());
        assert!(write_file(
            &dir.0.join("huge"),
            &vec![0; MAX_BYTES + 1],
            &Options::default()
        )
        .is_err());
    }
}
