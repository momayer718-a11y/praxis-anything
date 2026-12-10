//! Correctness-first Unix cache backend.
//!
//! Unlike ReadDirectoryChangesW, an asynchronous FSEvents/inotify callback is not
//! a synchronous freshness barrier. Until a recursive watcher with a suitable
//! validation protocol exists, directory snapshots and unchecked/bulk inserts
//! are deliberately disabled. Walks always enumerate the filesystem again.
//!
//! Content hits open the requested path and validate the opened file's device,
//! inode, length, nanosecond mtime AND ctime. Misses validate again after reading
//! before publication. Thus atomic replacements, symlink retargeting, hard-link
//! writes, and ordinary same-length writes (including restored mtime) do not rely
//! on event delivery. This is not a filesystem snapshot: concurrent writers can
//! race a read, and filesystems with coarse/stale metadata (e.g. some network
//! mounts) cannot provide this guarantee; use PRAXIS_NO_CACHE=1 on those mounts.

use std::collections::{HashMap, VecDeque};
use std::fs::{self, File};
use std::hash::{Hash, Hasher};
use std::io::{self, Read};
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::{Arc, OnceLock};
use std::time::{Instant, UNIX_EPOCH};

use parking_lot::Mutex;

const MAX_CACHE_CONTENT_BYTES: usize = 64 * 1024 * 1024;
pub(crate) const MAX_SINGLE_CACHED_FILE_BYTES: usize = 512 * 1024;
const SHARDS: usize = 16;
const MIN_ENTRY_COST: usize = 256;
const MAX_CLOCK_REF: u8 = 3;

type ByteBatch = Vec<(PathBuf, u64, u128, Arc<Vec<u8>>)>;

pub(crate) fn is_binary_sample(sample: &[u8]) -> bool {
    !sample.starts_with(b"\xFF\xFE")
        && !sample.starts_with(b"\xFE\xFF")
        && memchr::memchr(0, sample).is_some()
}

pub(crate) enum SearchReadResult {
    Bytes(Arc<Vec<u8>>),
    SkipBinary,
    StreamFromDisk,
}

#[derive(Clone, Debug)]
pub struct CachedFileEntry {
    pub abs_path: PathBuf,
    pub rel_path: String,
    pub file_name: String,
    pub ext_lower: String,
    pub is_dir: bool,
    pub is_file: bool,
    pub is_symlink: bool,
}

#[allow(dead_code)]
pub struct TreeRecord {
    pub root: PathBuf,
    pub hidden: bool,
    pub no_ignore: bool,
    pub max_depth: Option<usize>,
    pub entries: Arc<Vec<CachedFileEntry>>,
    pub skipped_ignored: usize,
    pub dirty: Arc<AtomicBool>,
    pub watcher_epoch: u64,
    pub built_at: Instant,
}

pub struct TreeBuildGuard;

impl Drop for TreeBuildGuard {
    fn drop(&mut self) {
        // Kept for the shared caller's explicit guard-release contract.
    }
}

#[allow(dead_code)]
pub enum TreeLookup {
    Hit(Arc<TreeRecord>),
    Lead(TreeBuildGuard),
    Bypass,
}

/// Compatibility ticket; never issued until Unix recursive validation exists.
pub struct DirWatcher {
    pub(crate) content_epoch: Arc<AtomicU64>,
}

impl DirWatcher {
    pub(crate) fn is_active(&self) -> bool {
        false
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct FileSignature {
    dev: u64,
    ino: u64,
    len: u64,
    mtime: i64,
    mtime_nsec: i64,
    ctime: i64,
    ctime_nsec: i64,
}

impl FileSignature {
    fn of(meta: &fs::Metadata) -> Self {
        Self {
            dev: meta.dev(),
            ino: meta.ino(),
            len: meta.len(),
            mtime: meta.mtime(),
            mtime_nsec: meta.mtime_nsec(),
            ctime: meta.ctime(),
            ctime_nsec: meta.ctime_nsec(),
        }
    }
}

#[derive(Clone)]
enum Payload {
    Bytes(Arc<Vec<u8>>),
    Binary,
}

impl Payload {
    fn cost(&self) -> usize {
        match self {
            Self::Bytes(bytes) => bytes.len().max(MIN_ENTRY_COST),
            Self::Binary => MIN_ENTRY_COST,
        }
    }
}

struct ContentEntry {
    signature: FileSignature,
    payload: Payload,
    referenced: u8,
}

/// Bounded second-chance CLOCK, with one queue entry per map entry.
struct ContentClock {
    map: HashMap<PathBuf, ContentEntry>,
    order: VecDeque<PathBuf>,
    bytes: usize,
    capacity: usize,
}

impl ContentClock {
    fn new(capacity: usize) -> Self {
        Self {
            map: HashMap::new(),
            order: VecDeque::new(),
            bytes: 0,
            capacity,
        }
    }

    fn remove(&mut self, key: &Path) {
        if let Some(old) = self.map.remove(key) {
            self.bytes -= old.payload.cost();
            self.order.retain(|p| p != key);
        }
    }

    fn get(&mut self, key: &Path, signature: FileSignature) -> Option<Payload> {
        if self.map.get(key)?.signature != signature {
            self.remove(key);
            return None;
        }
        let entry = self.map.get_mut(key)?;
        entry.referenced = entry.referenced.saturating_add(1).min(MAX_CLOCK_REF);
        Some(entry.payload.clone())
    }

    fn insert(&mut self, key: PathBuf, signature: FileSignature, payload: Payload) {
        self.remove(&key);
        let cost = payload.cost();
        if cost > self.capacity {
            return;
        }
        while self.bytes + cost > self.capacity {
            let Some(old_key) = self.order.pop_front() else {
                break;
            };
            let Some(entry) = self.map.get_mut(&old_key) else {
                continue;
            };
            if entry.referenced > 0 {
                entry.referenced -= 1;
                self.order.push_back(old_key);
            } else if let Some(entry) = self.map.remove(&old_key) {
                self.bytes -= entry.payload.cost();
            }
        }
        self.bytes += cost;
        self.order.push_back(key.clone());
        self.map.insert(
            key,
            ContentEntry {
                signature,
                payload,
                referenced: 0,
            },
        );
    }

    fn clear(&mut self) {
        self.map.clear();
        self.order.clear();
        self.bytes = 0;
    }
}

pub struct WorkspaceCache {
    enabled: AtomicBool,
    generation: AtomicU64,
    contents: [Mutex<ContentClock>; SHARDS],
    hits: AtomicU64,
    misses: AtomicU64,
}

static WORKSPACE_CACHE: OnceLock<WorkspaceCache> = OnceLock::new();

pub fn global() -> &'static WorkspaceCache {
    WORKSPACE_CACHE.get_or_init(|| {
        let disabled = std::env::var("PRAXIS_NO_CACHE")
            .ok()
            .is_some_and(|v| matches!(v.trim(), "1" | "true" | "TRUE" | "yes"));
        WorkspaceCache::with_capacity(!disabled, MAX_CACHE_CONTENT_BYTES)
    })
}

fn absolute_key(path: &Path) -> io::Result<PathBuf> {
    // PathBuf preserves case and arbitrary Unix bytes. Do not lexically fold
    // `..`: a preceding symlink can change its filesystem meaning.
    if path.is_absolute() {
        Ok(path.to_path_buf())
    } else {
        Ok(std::env::current_dir()?.join(path))
    }
}

fn open_for_probe(path: &Path) -> io::Result<File> {
    // A path may have been replaced by a FIFO since the walk. Probing must
    // neither wait for a writer nor assume the old regular-file type.
    File::options()
        .read(true)
        .custom_flags(libc::O_NONBLOCK)
        .open(path)
}

pub(crate) fn paths_equal_raw(a: &Path, b: &Path) -> bool {
    a == b
}

/// Historical API name; Unix comparisons must NOT fold case or backslashes.
pub(crate) fn paths_equal_ci(a: &Path, b: &Path) -> bool {
    match (fs::canonicalize(a), fs::canonicalize(b)) {
        (Ok(a), Ok(b)) => a == b,
        _ => a == b,
    }
}

/// Legacy walk signature; insufficient for Unix cache publication by itself.
pub(crate) fn metadata_sig(meta: &fs::Metadata) -> (u64, u128) {
    (
        meta.len(),
        meta.modified()
            .ok()
            .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
            .map(|d| d.as_nanos())
            .unwrap_or(0),
    )
}

impl WorkspaceCache {
    fn with_capacity(enabled: bool, capacity: usize) -> Self {
        Self {
            enabled: AtomicBool::new(enabled),
            generation: AtomicU64::new(0),
            contents: std::array::from_fn(|_| Mutex::new(ContentClock::new(capacity / SHARDS))),
            hits: AtomicU64::new(0),
            misses: AtomicU64::new(0),
        }
    }

    fn shard(&self, key: &Path) -> &Mutex<ContentClock> {
        let mut hash = std::collections::hash_map::DefaultHasher::new();
        key.hash(&mut hash);
        &self.contents[hash.finish() as usize % SHARDS]
    }

    pub fn is_enabled(&self) -> bool {
        self.enabled.load(Ordering::Acquire)
    }

    #[allow(dead_code)]
    pub fn set_enabled(&self, enabled: bool) {
        self.enabled.store(enabled, Ordering::Release);
        if !enabled {
            self.clear_all();
        }
    }

    pub fn clear_all(&self) {
        self.generation.fetch_add(1, Ordering::AcqRel);
        for shard in &self.contents {
            shard.lock().clear();
        }
    }

    pub fn unwatch_root(&self, _root: &Path) {
        self.clear_all();
    }

    pub fn invalidate_file_mutation(&self, _path: &Path, _created_or_deleted: bool) {
        // Conservatively clear all aliases, including hard links and paths
        // through symlinked parents; no canonicalization after unlink required.
        self.clear_all();
    }

    pub fn invalidate_tree(&self, _path: &Path) {
        self.clear_all();
    }

    pub fn begin_watched_walk(&self, _root: &Path) -> Option<(Arc<DirWatcher>, u64)> {
        None
    }

    pub fn get_tree(
        &self,
        _root: &Path,
        _hidden: bool,
        _no_ignore: bool,
        _max_depth: Option<usize>,
    ) -> Option<Arc<TreeRecord>> {
        None
    }

    pub fn get_or_lead_tree(
        &self,
        _root: &Path,
        _hidden: bool,
        _no_ignore: bool,
        _max_depth: Option<usize>,
        _abort_flag: Option<&AtomicBool>,
    ) -> TreeLookup {
        TreeLookup::Bypass
    }

    #[allow(clippy::too_many_arguments)]
    pub fn put_tree(
        &self,
        _root: &Path,
        _hidden: bool,
        _no_ignore: bool,
        _max_depth: Option<usize>,
        _entries: Vec<CachedFileEntry>,
        _skipped_ignored: usize,
        _walk_ticket: Option<(Arc<DirWatcher>, u64)>,
    ) {
        // No watcher ticket => no trustworthy directory snapshot.
    }

    fn lookup(&self, key: &Path, signature: FileSignature) -> Option<Payload> {
        self.shard(key).lock().get(key, signature)
    }

    fn publish(&self, key: PathBuf, signature: FileSignature, payload: Payload, generation: u64) {
        let mut shard = self.shard(&key).lock();
        if self.is_enabled() && self.generation.load(Ordering::Acquire) == generation {
            shard.insert(key, signature, payload);
        }
    }

    /// Opens/fstats even on hits, so stale permissions/aliases are never trusted.
    pub fn get_cached_bytes(&self, path: &Path) -> Option<Arc<Vec<u8>>> {
        if !self.is_enabled() {
            return None;
        }
        let key = absolute_key(path).ok()?;
        let file = open_for_probe(&key).ok()?;
        let meta = file.metadata().ok()?;
        if !meta.is_file() {
            return None;
        }
        if let Some(Payload::Bytes(bytes)) = self.lookup(&key, FileSignature::of(&meta)) {
            self.hits.fetch_add(1, Ordering::Relaxed);
            Some(bytes)
        } else {
            self.misses.fetch_add(1, Ordering::Relaxed);
            None
        }
    }

    pub fn read_file_verified(&self, path: &Path) -> io::Result<Arc<Vec<u8>>> {
        if !self.is_enabled() {
            return fs::read(path).map(Arc::new);
        }
        let generation = self.generation.load(Ordering::Acquire);
        let key = absolute_key(path)?;
        let mut file = File::open(&key)?;
        let meta = file.metadata()?;
        let signature = FileSignature::of(&meta);
        if meta.is_file() {
            if let Some(Payload::Bytes(bytes)) = self.lookup(&key, signature) {
                self.hits.fetch_add(1, Ordering::Relaxed);
                return Ok(bytes);
            }
        }
        self.misses.fetch_add(1, Ordering::Relaxed);
        let mut raw = Vec::new();
        file.read_to_end(&mut raw)?;
        let bytes = Arc::new(raw);
        let sample = &bytes[..bytes.len().min(8192)];
        if meta.is_file()
            && bytes.len() <= MAX_SINGLE_CACHED_FILE_BYTES
            && bytes.len() as u64 == signature.len
            && !is_binary_sample(sample)
            && FileSignature::of(&file.metadata()?) == signature
        {
            self.publish(key, signature, Payload::Bytes(bytes.clone()), generation);
        } else {
            self.shard(&key).lock().remove(&key);
        }
        Ok(bytes)
    }

    pub fn read_file_for_watched_walk(&self, path: &Path) -> io::Result<Arc<Vec<u8>>> {
        self.read_file_verified(path)
    }

    pub(crate) fn read_or_probe_for_search(
        &self,
        path: &Path,
        text_mode: bool,
    ) -> io::Result<SearchReadResult> {
        if !self.is_enabled() {
            return Ok(SearchReadResult::StreamFromDisk);
        }
        let generation = self.generation.load(Ordering::Acquire);
        let key = absolute_key(path)?;
        let mut file = open_for_probe(&key)?;
        let meta = file.metadata()?;
        if !meta.is_file() {
            return Ok(SearchReadResult::StreamFromDisk);
        }
        let signature = FileSignature::of(&meta);
        match self.lookup(&key, signature) {
            Some(Payload::Bytes(bytes)) => {
                self.hits.fetch_add(1, Ordering::Relaxed);
                return Ok(SearchReadResult::Bytes(bytes));
            }
            Some(Payload::Binary) if !text_mode => {
                self.hits.fetch_add(1, Ordering::Relaxed);
                return Ok(SearchReadResult::SkipBinary);
            }
            _ => {}
        }
        self.misses.fetch_add(1, Ordering::Relaxed);
        let large = signature.len > MAX_SINGLE_CACHED_FILE_BYTES as u64;
        if large && text_mode {
            return Ok(SearchReadResult::StreamFromDisk);
        }
        // take/read_to_end handles short reads, unlike a single read(probe).
        let limit = if large {
            8192
        } else {
            MAX_SINGLE_CACHED_FILE_BYTES + 1
        };
        let mut raw = Vec::new();
        Read::by_ref(&mut file)
            .take(limit as u64)
            .read_to_end(&mut raw)?;
        let binary = is_binary_sample(&raw[..raw.len().min(8192)]);
        let stable = FileSignature::of(&file.metadata()?) == signature;
        if binary && !text_mode {
            if stable {
                self.publish(key, signature, Payload::Binary, generation);
            }
            return Ok(SearchReadResult::SkipBinary);
        }
        if large || raw.len() > MAX_SINGLE_CACHED_FILE_BYTES {
            return Ok(SearchReadResult::StreamFromDisk);
        }
        let bytes = Arc::new(raw);
        if stable && bytes.len() as u64 == signature.len && !binary {
            self.publish(key, signature, Payload::Bytes(bytes.clone()), generation);
        }
        Ok(SearchReadResult::Bytes(bytes))
    }

    // The legacy batch contract provides only length/mtime, not a pre-read
    // inode/ctime signature. Accepting it would bless stale bytes with current
    // metadata. Do not publish those bytes or negative binary sentinels.
    pub fn put_file_bytes_batch(&self, _items: ByteBatch) {}

    pub(crate) fn put_watched_walk_bytes_batch(
        &self,
        _dw: &Arc<DirWatcher>,
        _ep_before: u64,
        _items: ByteBatch,
    ) {
    }

    pub(crate) fn put_watched_walk_binary_batch(
        &self,
        _dw: &Arc<DirWatcher>,
        _ep_before: u64,
        _items: Vec<(PathBuf, u64, u128)>,
    ) {
    }

    pub fn put_binary_batch(&self, _items: Vec<(PathBuf, u64, u128)>) {}

    pub fn stats_summary(&self) -> (usize, usize, usize, u64, u64) {
        let bytes = self.contents.iter().map(|s| s.lock().bytes).sum();
        (
            0,
            0,
            bytes,
            self.hits.load(Ordering::Relaxed),
            self.misses.load(Ordering::Relaxed),
        )
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ffi::OsString;
    use std::fs::FileTimes;
    use std::os::unix::ffi::OsStringExt;
    use std::os::unix::fs::symlink;

    struct TestDir(PathBuf);

    impl TestDir {
        fn new() -> Self {
            static NEXT: AtomicU64 = AtomicU64::new(0);
            let temp = fs::canonicalize(std::env::temp_dir()).unwrap();
            loop {
                let path = temp.join(format!(
                    "praxis-unix-cache-{}-{}",
                    std::process::id(),
                    NEXT.fetch_add(1, Ordering::Relaxed)
                ));
                match fs::create_dir(&path) {
                    Ok(()) => return Self(path),
                    Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
                    Err(e) => panic!("create test directory: {e}"),
                }
            }
        }

        fn path(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for TestDir {
        fn drop(&mut self) {
            // Only remove the exact absolute directory created by this fixture.
            assert!(self.0.is_absolute());
            assert!(self
                .0
                .file_name()
                .unwrap()
                .to_string_lossy()
                .starts_with("praxis-unix-cache-"));
            fs::remove_dir_all(&self.0).unwrap();
        }
    }

    fn cache() -> WorkspaceCache {
        WorkspaceCache::with_capacity(true, MAX_CACHE_CONTENT_BYTES)
    }

    #[test]
    fn unchanged_content_reuses_arc_and_same_length_write_is_immediate() {
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"before").unwrap();
        let cache = cache();
        let first = cache.read_file_verified(&path).unwrap();
        assert!(Arc::ptr_eq(
            &first,
            &cache.read_file_verified(&path).unwrap()
        ));
        fs::write(&path, b"after!").unwrap();
        assert_eq!(
            &*cache.read_file_for_watched_walk(&path).unwrap(),
            b"after!"
        );
    }

    #[test]
    fn restored_mtime_and_atomic_replacement_cannot_reuse_old_bytes() {
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"old").unwrap();
        let cache = cache();
        let old_meta = fs::metadata(&path).unwrap();
        cache.read_file_verified(&path).unwrap();
        fs::write(&path, b"new").unwrap();
        File::options()
            .write(true)
            .open(&path)
            .unwrap()
            .set_times(FileTimes::new().set_modified(old_meta.modified().unwrap()))
            .unwrap();
        assert_eq!(&*cache.read_file_verified(&path).unwrap(), b"new");
        let replacement = dir.path().join("replacement");
        fs::write(&replacement, b"end").unwrap();
        File::options()
            .write(true)
            .open(&replacement)
            .unwrap()
            .set_times(FileTimes::new().set_modified(old_meta.modified().unwrap()))
            .unwrap();
        fs::rename(&replacement, &path).unwrap();
        assert_eq!(&*cache.read_file_verified(&path).unwrap(), b"end");
    }

    #[test]
    fn symlink_retarget_parent_symlink_and_hardlink_mutation_are_validated() {
        let dir = TestDir::new();
        let first = dir.path().join("first");
        let second = dir.path().join("second");
        fs::create_dir(&first).unwrap();
        fs::create_dir(&second).unwrap();
        fs::write(first.join("data"), b"aaa").unwrap();
        fs::write(second.join("data"), b"bbb").unwrap();
        let link = dir.path().join("link");
        symlink(&first, &link).unwrap();
        let cache = cache();
        assert_eq!(
            &*cache.read_file_verified(&link.join("data")).unwrap(),
            b"aaa"
        );
        fs::remove_file(&link).unwrap();
        symlink(&second, &link).unwrap();
        assert_eq!(
            &*cache.read_file_verified(&link.join("data")).unwrap(),
            b"bbb"
        );
        let hardlink = dir.path().join("hardlink");
        fs::hard_link(second.join("data"), &hardlink).unwrap();
        fs::write(&hardlink, b"ccc").unwrap();
        assert_eq!(
            &*cache.read_file_verified(&link.join("data")).unwrap(),
            b"ccc"
        );
        cache.invalidate_file_mutation(&hardlink, false);
        assert_eq!(cache.stats_summary().2, 0);
    }

    #[test]
    fn unix_keys_preserve_case_backslash_and_non_utf8_bytes() {
        assert!(!paths_equal_raw(Path::new("A"), Path::new("a")));
        assert!(!paths_equal_raw(Path::new("a\\b"), Path::new("a/b")));
        use std::os::unix::ffi::OsStrExt;
        let dir = TestDir::new();
        let cache = cache();
        let regular = dir.path().join("signature");
        fs::write(&regular, b"key").unwrap();
        let signature = FileSignature::of(&fs::metadata(&regular).unwrap());
        let mut clock = ContentClock::new(2 * MIN_ENTRY_COST);
        let cases = [(vec![b'x', 0xfe], b"one"), (vec![b'x', 0xff], b"two")];
        for (name, value) in &cases {
            let path = dir.path().join(OsString::from_vec(name.clone()));
            let key = absolute_key(&path).unwrap();
            assert_eq!(key.file_name().unwrap().as_bytes(), name);
            clock.insert(key, signature, Payload::Bytes(Arc::new(value.to_vec())));
        }
        // Both lossy renderings would be identical. Verify native keys and
        // separate payloads even on APFS, which rejects non-UTF-8 filenames.
        assert_eq!(clock.map.len(), 2);
        for (name, value) in cases {
            let path = dir.path().join(OsString::from_vec(name));
            match clock.get(&path, signature).unwrap() {
                Payload::Bytes(bytes) => assert_eq!(bytes.as_slice(), value),
                Payload::Binary => panic!("expected distinct byte payload"),
            }
            match fs::write(&path, value) {
                Ok(()) => {
                    assert_eq!(cache.read_file_verified(&path).unwrap().as_slice(), value);
                    assert_eq!(cache.get_cached_bytes(&path).unwrap().as_slice(), value);
                }
                Err(err)
                    if cfg!(target_os = "macos")
                        && matches!(err.raw_os_error(), Some(libc::EILSEQ | libc::ENOTSUP)) =>
                {
                    eprintln!("filesystem rejects non-UTF-8 filename ({err}); native cache-key isolation verified");
                }
                Err(err) => panic!("unexpected non-UTF-8 filename write failure: {err}"),
            }
        }
    }

    #[test]
    fn binary_negative_cache_revalidates_and_text_mode_reads_bytes() {
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"a\0b").unwrap();
        let cache = cache();
        assert!(matches!(
            cache.read_or_probe_for_search(&path, false).unwrap(),
            SearchReadResult::SkipBinary
        ));
        match cache.read_or_probe_for_search(&path, true).unwrap() {
            SearchReadResult::Bytes(bytes) => assert_eq!(&*bytes, b"a\0b"),
            _ => panic!("text mode must bypass binary sentinel"),
        }
        fs::write(&path, b"abc").unwrap();
        match cache.read_or_probe_for_search(&path, false).unwrap() {
            SearchReadResult::Bytes(bytes) => assert_eq!(&*bytes, b"abc"),
            _ => panic!("binary rewrite must not hide new text"),
        }
        assert!(!is_binary_sample(b"\xFF\xFEa\0"));
        assert!(!is_binary_sample(b"\xFE\xFF\0a"));
    }

    #[test]
    fn large_file_probe_growth_deletion_and_disable_are_safe() {
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"abc").unwrap();
        let cache = cache();
        cache.read_file_verified(&path).unwrap();
        let mut large = vec![b'x'; MAX_SINGLE_CACHED_FILE_BYTES + 1];
        fs::write(&path, &large).unwrap();
        assert!(cache.get_cached_bytes(&path).is_none());
        assert!(matches!(
            cache.read_or_probe_for_search(&path, false).unwrap(),
            SearchReadResult::StreamFromDisk
        ));
        large[20] = 0;
        fs::write(&path, &large).unwrap();
        assert!(matches!(
            cache.read_or_probe_for_search(&path, false).unwrap(),
            SearchReadResult::SkipBinary
        ));
        assert!(matches!(
            cache.read_or_probe_for_search(&path, true).unwrap(),
            SearchReadResult::StreamFromDisk
        ));
        fs::remove_file(&path).unwrap();
        assert!(cache.get_cached_bytes(&path).is_none());
        assert!(cache.read_file_verified(&path).is_err());
        cache.set_enabled(false);
        assert_eq!(cache.stats_summary().2, 0);
        assert!(matches!(
            cache.read_or_probe_for_search(&path, false).unwrap(),
            SearchReadResult::StreamFromDisk
        ));
    }

    #[test]
    fn no_tree_or_unverified_bulk_snapshot_is_accepted() {
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"new").unwrap();
        let cache = cache();
        let (len, mtime) = metadata_sig(&fs::metadata(&path).unwrap());
        cache.put_file_bytes_batch(vec![(path.clone(), len, mtime, Arc::new(b"old".to_vec()))]);
        cache.put_binary_batch(vec![(path.clone(), len, mtime)]);
        assert!(cache.get_cached_bytes(&path).is_none());
        assert!(cache.begin_watched_walk(dir.path()).is_none());
        assert!(matches!(
            cache.get_or_lead_tree(dir.path(), false, false, None, None),
            TreeLookup::Bypass
        ));
        cache.put_tree(dir.path(), false, false, None, Vec::new(), 0, None);
        assert!(cache.get_tree(dir.path(), false, false, None).is_none());
        assert_eq!(&*cache.read_file_verified(&path).unwrap(), b"new");
    }

    #[test]
    fn clock_capacity_and_empty_file_accounting_are_bounded() {
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"").unwrap();
        let signature = FileSignature::of(&fs::metadata(&path).unwrap());
        let mut clock = ContentClock::new(2 * MIN_ENTRY_COST);
        clock.insert(
            "hot".into(),
            signature,
            Payload::Bytes(Arc::new(Vec::new())),
        );
        clock.insert("cold".into(), signature, Payload::Binary);
        assert!(clock.get(Path::new("hot"), signature).is_some());
        clock.insert("third".into(), signature, Payload::Binary);
        assert!(clock.map.contains_key(Path::new("hot")));
        assert!(!clock.map.contains_key(Path::new("cold")));
        for i in 0..100 {
            clock.insert(
                format!("entry{i}").into(),
                signature,
                Payload::Bytes(Arc::new(Vec::new())),
            );
            assert!(clock.bytes <= clock.capacity);
            assert_eq!(clock.map.len(), clock.order.len());
        }
    }

    #[test]
    fn invalidation_generation_rejects_inflight_publication() {
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"new").unwrap();
        let signature = FileSignature::of(&fs::metadata(&path).unwrap());
        let cache = cache();
        let generation = cache.generation.load(Ordering::Acquire);
        cache.invalidate_tree(dir.path());
        cache.publish(
            path.clone(),
            signature,
            Payload::Bytes(Arc::new(b"old".to_vec())),
            generation,
        );
        assert!(cache.get_cached_bytes(&path).is_none());
    }

    #[test]
    fn fifo_replacement_does_not_block_cache_probes() {
        use std::os::unix::ffi::OsStrExt;
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"regular").unwrap();
        let cache = cache();
        cache.read_file_verified(&path).unwrap();
        fs::remove_file(&path).unwrap();
        let name = std::ffi::CString::new(path.as_os_str().as_bytes()).unwrap();
        // SAFETY: name is a valid, NUL-terminated path throughout the call.
        assert_eq!(unsafe { libc::mkfifo(name.as_ptr(), 0o600) }, 0);
        assert!(cache.get_cached_bytes(&path).is_none());
        assert!(matches!(
            cache.read_or_probe_for_search(&path, false).unwrap(),
            SearchReadResult::StreamFromDisk
        ));
    }

    #[test]
    fn concurrent_reads_and_invalidations_remain_consistent() {
        let dir = TestDir::new();
        let path = dir.path().join("data");
        fs::write(&path, b"consistent").unwrap();
        let cache = cache();
        std::thread::scope(|scope| {
            for i in 0..8 {
                let cache = &cache;
                let path = &path;
                scope.spawn(move || {
                    for _ in 0..100 {
                        if i % 2 == 0 {
                            cache.invalidate_file_mutation(path, false);
                        }
                        assert_eq!(&*cache.read_file_verified(path).unwrap(), b"consistent");
                    }
                });
            }
        });
    }
}
