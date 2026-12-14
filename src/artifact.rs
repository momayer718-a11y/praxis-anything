//! Explicit, bounded Unix artifact storage, not automatic spill or legacy parity.
//!
//! `create` requires a NEW explicit directory (parent must exist). Existing roots
//! are never adopted or chmod'ed. Ownership is in-memory and scoped to one Store;
//! sharing through Arc is supported. Drop retains the directory and entries, and
//! restart does not recover ownership. Caller manages retained-directory cleanup.
//! Quotas count live owned logical bytes/entries, not filesystem blocks or old
//! stores. No TTL, eviction, global quota, cross-process coordination or sandbox.
//! A mutex serializes IO and quota accounting; filesystem calls can block. The
//! directory must not be concurrently mutated by other actors. Identity checks
//! reject observed replacements, but are not race-proof unlink/containment.
use sha2::{Digest, Sha256};
use std::collections::HashMap;
use std::ffi::{CString, OsString};
use std::fs::{self, OpenOptions};
use std::io::{self, Read, Write};
use std::os::unix::ffi::{OsStrExt, OsStringExt};
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};

pub const MAX_BYTES: usize = crate::atomic::MAX_BYTES;
#[derive(Debug, Clone, Copy)]
pub struct Limits {
    pub max_bytes: usize,
    pub max_entries: usize,
}
impl Default for Limits {
    fn default() -> Self {
        Self {
            max_bytes: 64 * 1024 * 1024,
            max_entries: 1024,
        }
    }
}
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Metadata {
    pub id: String,
    pub bytes: usize,
    /// SHA-256 of the original bytes, lowercase hexadecimal.
    pub sha256: String,
}
#[derive(Debug)]
pub struct Artifact {
    pub metadata: Metadata,
    pub bytes: Vec<u8>,
}
struct Entry {
    metadata: Metadata,
    dev: u64,
    ino: u64,
}
#[derive(Default)]
struct State {
    entries: HashMap<String, Entry>,
    bytes: usize,
    next: u64,
}
pub struct Store {
    root: PathBuf,
    limits: Limits,
    state: Mutex<State>,
}
/// Opt-in scoped storage in a newly created private temporary directory.
/// Only borrowed access is exposed; retained Store creation semantics are unchanged.
/// Drop is best effort and never recursive: unknown entries, observed replacements,
/// changed-size owned files, or a poisoned lock may leave the directory behind.
/// Identity checks are not race-proof against concurrent filesystem mutation;
/// callers must keep the canonical parent and created directory trusted.
pub struct EphemeralStore {
    store: Store,
    dev: u64,
    ino: u64,
}
impl EphemeralStore {
    pub fn create(parent: &Path, limits: Limits) -> io::Result<Self> {
        if limits.max_bytes == 0 || limits.max_entries == 0 {
            return Err(invalid("quotas must be positive"));
        }
        let parent = parent.canonicalize()?;
        let template = parent.join("praxis-artifacts-XXXXXX");
        let mut name = CString::new(template.as_os_str().as_bytes())
            .map_err(|_| invalid("temporary parent contains NUL"))?
            .into_bytes_with_nul();
        // mkdtemp atomically creates a new 0700 directory; it never adopts an
        // existing candidate. The writable template has a terminating NUL.
        let created = unsafe { libc::mkdtemp(name.as_mut_ptr().cast()) };
        if created.is_null() {
            return Err(io::Error::last_os_error());
        }
        name.pop();
        let root = PathBuf::from(OsString::from_vec(name));
        let meta = fs::symlink_metadata(&root)?;
        if !meta.is_dir() {
            return Err(io::Error::other("temporary directory identity unavailable"));
        }
        Ok(Self {
            store: Store {
                root,
                limits,
                state: Mutex::new(State::default()),
            },
            dev: meta.dev(),
            ino: meta.ino(),
        })
    }
    pub fn store(&self) -> &Store {
        &self.store
    }
    fn root_matches(&self) -> bool {
        fs::symlink_metadata(&self.store.root)
            .is_ok_and(|m| m.is_dir() && m.dev() == self.dev && m.ino() == self.ino)
    }
}
impl Drop for EphemeralStore {
    fn drop(&mut self) {
        if !self.root_matches() {
            return;
        }
        let Ok(state) = self.store.state.lock() else {
            return;
        };
        for (id, entry) in &state.entries {
            if !self.root_matches() {
                return;
            }
            let path = self.store.root.join(id);
            // Absolute owned path, confirmed root and entry identity. Refuse
            // observed symlinks, replacements and size changes. No recursive IO.
            if fs::symlink_metadata(&path).is_ok_and(|m| Store::check(&m, entry).is_ok()) {
                let _ = fs::remove_file(&path);
            }
        }
        if self.root_matches() {
            // Only succeeds when empty; unrelated entries are never removed.
            let _ = fs::remove_dir(&self.store.root);
        }
    }
}
fn invalid(message: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, message)
}
impl Store {
    pub fn create(root: &Path) -> io::Result<Self> {
        Self::with_limits(root, Limits::default())
    }
    /// Creates a private directory; refuses every existing entry, including
    /// symlinks. Zero quotas are invalid. No recursive parent creation.
    pub fn with_limits(root: &Path, limits: Limits) -> io::Result<Self> {
        if limits.max_bytes == 0 || limits.max_entries == 0 {
            return Err(invalid("quotas must be positive"));
        }
        let name = root
            .file_name()
            .ok_or_else(|| invalid("root needs a name"))?;
        let parent = root
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .unwrap_or(Path::new("."));
        let root = parent.canonicalize()?.join(name);
        fs::DirBuilder::new().mode(0o700).create(&root)?;
        // Newly created owned directory only; never changes existing root mode.
        fs::set_permissions(&root, fs::Permissions::from_mode(0o700))?;
        Ok(Self {
            root,
            limits,
            state: Mutex::new(State::default()),
        })
    }
    fn lock(&self) -> io::Result<MutexGuard<'_, State>> {
        self.state
            .lock()
            .map_err(|_| io::Error::other("artifact store lock poisoned"))
    }
    /// Writes at most 16 MiB, refusing any existing generated destination. Failed
    /// writes attempt cleanup and do not consume quota. IDs are monotonic opaque
    /// tokens, not secrets; they are valid only in this Store. File sync precedes
    /// registration; no directory sync/power-loss durability is promised.
    pub fn put(&self, bytes: &[u8]) -> io::Result<Metadata> {
        if bytes.len() > MAX_BYTES {
            return Err(invalid("artifact exceeds 16 MiB"));
        }
        let mut state = self.lock()?;
        let total = state
            .bytes
            .checked_add(bytes.len())
            .ok_or_else(|| invalid("quota overflow"))?;
        if total > self.limits.max_bytes || state.entries.len() >= self.limits.max_entries {
            return Err(io::Error::other("artifact quota exhausted"));
        }
        let id = format!("a{:016x}", state.next);
        state.next = state
            .next
            .checked_add(1)
            .ok_or_else(|| io::Error::other("id space exhausted"))?;
        let path = self.root.join(&id);
        let mut file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .open(&path)?;
        let meta = file.metadata()?;
        let result = (|| {
            file.set_permissions(fs::Permissions::from_mode(0o600))?;
            file.write_all(bytes)?;
            file.sync_all()
        })();
        if let Err(error) = result {
            // Absolute owned path; avoid knowingly deleting a replacement.
            if fs::symlink_metadata(&path)
                .is_ok_and(|m| m.is_file() && m.dev() == meta.dev() && m.ino() == meta.ino())
            {
                let _ = fs::remove_file(&path);
            }
            return Err(error);
        }
        let metadata = Metadata {
            id: id.clone(),
            bytes: bytes.len(),
            sha256: format!("{:x}", Sha256::digest(bytes)),
        };
        state.entries.insert(
            id,
            Entry {
                metadata: metadata.clone(),
                dev: meta.dev(),
                ino: meta.ino(),
            },
        );
        state.bytes = total;
        Ok(metadata)
    }
    fn entry<'a>(state: &'a State, id: &str) -> io::Result<&'a Entry> {
        // Lookup precedes path construction: arbitrary paths cannot become IDs.
        state
            .entries
            .get(id)
            .ok_or_else(|| io::Error::new(io::ErrorKind::NotFound, "artifact not owned"))
    }
    fn check(meta: &fs::Metadata, entry: &Entry) -> io::Result<()> {
        if !meta.is_file()
            || meta.dev() != entry.dev
            || meta.ino() != entry.ino
            || meta.len() != entry.metadata.bytes as u64
        {
            return Err(io::Error::other("artifact identity or size changed"));
        }
        Ok(())
    }
    /// Returns a complete artifact only if it fits the caller's byte budget.
    /// Never follows an entry symlink or reads a special file. Same-size content
    /// changes are rejected by hashing exactly the bytes read from this descriptor.
    /// This is content integrity, not a filesystem snapshot or containment proof.
    pub fn get(&self, id: &str, max_bytes: usize) -> io::Result<Artifact> {
        let state = self.lock()?;
        let entry = Self::entry(&state, id)?;
        if entry.metadata.bytes > max_bytes {
            return Err(invalid("read budget exceeded"));
        }
        let file = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_NONBLOCK)
            .open(self.root.join(id))?;
        Self::check(&file.metadata()?, entry)?;
        let mut bytes = Vec::new();
        file.take(entry.metadata.bytes as u64 + 1)
            .read_to_end(&mut bytes)?;
        if bytes.len() != entry.metadata.bytes {
            return Err(io::Error::other("artifact changed during read"));
        }
        if format!("{:x}", Sha256::digest(&bytes)) != entry.metadata.sha256 {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "artifact content digest changed",
            ));
        }
        Ok(Artifact {
            metadata: entry.metadata.clone(),
            bytes,
        })
    }
    /// Removes only an owned, observed-identical regular entry. Failed removal
    /// retains quota/ownership; successful removal frees both. No recursive delete.
    pub fn remove(&self, id: &str) -> io::Result<()> {
        let mut state = self.lock()?;
        let entry = Self::entry(&state, id)?;
        let path = self.root.join(id);
        Self::check(&fs::symlink_metadata(&path)?, entry)?;
        let bytes = entry.metadata.bytes;
        fs::remove_file(&path)?;
        state.entries.remove(id);
        state.bytes -= bytes;
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::unix::fs::symlink;
    use std::sync::{
        atomic::{AtomicU64, Ordering},
        Arc,
    };
    static NEXT: AtomicU64 = AtomicU64::new(0);
    struct Fixture(PathBuf);
    impl Fixture {
        fn new() -> Self {
            let path = std::env::temp_dir().join(format!(
                "praxis-artifacts-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }
        fn store(&self, bytes: usize, entries: usize) -> Store {
            Store::with_limits(
                &self.0.join("store"),
                Limits {
                    max_bytes: bytes,
                    max_entries: entries,
                },
            )
            .unwrap()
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
                .starts_with("praxis-artifacts-"));
            let _ = fs::remove_dir_all(&self.0);
        }
    }
    #[test]
    fn ephemeral_cleanup_and_unrelated_preservation() {
        let f = Fixture::new();
        let e = EphemeralStore::create(&f.0, Limits::default()).unwrap();
        let root = e.store().root.clone();
        assert_eq!(
            fs::metadata(&root).unwrap().permissions().mode() & 0o777,
            0o700
        );
        e.store().put(b"owned").unwrap();
        drop(e);
        assert!(!root.exists());
        let e = EphemeralStore::create(&f.0, Limits::default()).unwrap();
        let root = e.store().root.clone();
        let owned = e.store().put(b"owned").unwrap();
        fs::write(root.join("unrelated"), b"keep").unwrap();
        drop(e);
        assert!(!root.join(owned.id).exists());
        assert_eq!(fs::read(root.join("unrelated")).unwrap(), b"keep");
    }
    #[test]
    fn ephemeral_preserves_replaced_entry_and_root() {
        let f = Fixture::new();
        let e = EphemeralStore::create(&f.0, Limits::default()).unwrap();
        let root = e.store().root.clone();
        let m = e.store().put(b"owned").unwrap();
        let path = root.join(&m.id);
        assert!(path.is_absolute() && path.starts_with(&root));
        fs::rename(&path, root.join("original")).unwrap();
        fs::write(&path, b"other").unwrap();
        drop(e);
        assert_eq!(fs::read(path).unwrap(), b"other");
        let e = EphemeralStore::create(&f.0, Limits::default()).unwrap();
        let root = e.store().root.clone();
        let m = e.store().put(b"owned").unwrap();
        let moved = f.0.join("moved-root");
        assert!(root.is_absolute() && root.starts_with(f.0.canonicalize().unwrap()));
        assert!(moved.is_absolute() && moved.starts_with(&f.0));
        fs::rename(&root, &moved).unwrap();
        fs::create_dir(&root).unwrap();
        fs::write(root.join(&m.id), b"other").unwrap();
        drop(e);
        assert_eq!(fs::read(root.join(&m.id)).unwrap(), b"other");
        assert_eq!(fs::read(moved.join(&m.id)).unwrap(), b"owned");
    }
    #[test]
    fn bounded_roundtrip_modes_and_quota_release() {
        let f = Fixture::new();
        let s = f.store(3, 1);
        assert_eq!(
            fs::metadata(&s.root).unwrap().permissions().mode() & 0o777,
            0o700
        );
        let m = s.put(b"abc").unwrap();
        assert_eq!(
            fs::metadata(s.root.join(&m.id))
                .unwrap()
                .permissions()
                .mode()
                & 0o777,
            0o600
        );
        assert!(s.get(&m.id, 2).is_err());
        assert_eq!(s.get(&m.id, 3).unwrap().bytes, b"abc");
        assert!(s.put(b"").is_err());
        s.remove(&m.id).unwrap();
        assert!(s.put(b"").is_ok());
    }
    #[test]
    fn digest_roundtrip_and_same_size_mutation() {
        let f = Fixture::new();
        let s = f.store(3, 1);
        let m = s.put(b"abc").unwrap();
        assert_eq!(
            m.sha256,
            "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        );
        let artifact = s.get(&m.id, 3).unwrap();
        assert_eq!(artifact.metadata, m);
        assert_eq!(artifact.bytes, b"abc");
        // In-place write preserves inode and length: identity checks alone pass.
        fs::write(s.root.join(&m.id), b"abd").unwrap();
        assert_eq!(
            s.get(&m.id, 3).err().unwrap().kind(),
            io::ErrorKind::InvalidData
        );
        assert_eq!(s.lock().unwrap().bytes, 3);
        assert!(s.put(b"").is_err());
        // Integrity failure does not change ownership or prevent owned removal.
        s.remove(&m.id).unwrap();
        assert!(s.put(b"").is_ok());
    }
    #[test]
    fn concurrent_quota_is_exact() {
        let f = Fixture::new();
        let s = Arc::new(f.store(8, 100));
        let jobs: Vec<_> = (0..32)
            .map(|_| {
                let s = s.clone();
                std::thread::spawn(move || s.put(b"xx").is_ok())
            })
            .collect();
        assert_eq!(
            jobs.into_iter()
                .filter_map(|j| j.join().unwrap().then_some(()))
                .count(),
            4
        );
        assert_eq!(s.lock().unwrap().bytes, 8);
    }
    #[test]
    fn no_clobber_failure_preserves_quota_and_foreign_entry() {
        let f = Fixture::new();
        let s = f.store(2, 1);
        fs::write(s.root.join("a0000000000000000"), b"foreign").unwrap();
        assert!(s.put(b"ok").is_err());
        assert_eq!(s.lock().unwrap().bytes, 0);
        assert_eq!(
            fs::read(s.root.join("a0000000000000000")).unwrap(),
            b"foreign"
        );
        assert!(s.get("a0000000000000000", 100).is_err());
        assert!(s.remove("a0000000000000000").is_err());
        assert!(s.put(b"ok").is_ok());
    }
    #[test]
    fn traversal_and_replaced_symlink_special_are_rejected() {
        let f = Fixture::new();
        let s = f.store(10, 10);
        for id in ["../outside", "/tmp/anything", ".", ""] {
            assert!(s.get(id, 100).is_err());
            assert!(s.remove(id).is_err());
        }
        let m = s.put(b"ok").unwrap();
        let path = s.root.join(&m.id);
        assert!(path.starts_with(&s.root));
        fs::remove_file(&path).unwrap();
        symlink("../outside", &path).unwrap();
        assert!(s.get(&m.id, 2).is_err());
        assert!(s.remove(&m.id).is_err());
        fs::remove_file(&path).unwrap();
        fs::create_dir(&path).unwrap();
        assert!(s.get(&m.id, 2).is_err());
        assert!(s.remove(&m.id).is_err());
    }
    #[test]
    fn oversize_drop_restart_and_existing_roots() {
        let f = Fixture::new();
        let s = f.store(MAX_BYTES * 2, 3);
        assert!(s.put(&vec![0; MAX_BYTES + 1]).is_err());
        let m = s.put(b"retained").unwrap();
        let root = s.root.clone();
        drop(s);
        assert_eq!(fs::read(root.join(m.id)).unwrap(), b"retained");
        assert!(Store::create(&root).is_err());
        let link = f.0.join("link");
        symlink(&root, &link).unwrap();
        assert!(Store::create(&link).is_err());
    }
}
