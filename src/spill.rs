//! Bridge bounded raw process capture and a caller-owned artifact store.
use crate::artifact::{Artifact, EphemeralStore, Limits, Metadata, Store};
use crate::contract::{RunResult, ValidatedRun};
use crate::process::{self, Cancellation, Spill};
use serde::Serialize;
use std::{io::Read, sync::Mutex};

#[derive(Debug, Serialize)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum SpillReceipt {
    NotNeeded,
    CaptureUnavailable,
    StorageUnavailable,
    Stored {
        id: String,
        bytes: usize,
        sha256: String,
    },
}

#[derive(Debug, Serialize)]
pub struct SpilledRun {
    pub run: RunResult,
    pub stdout_spill: SpillReceipt,
    pub stderr_spill: SpillReceipt,
}

impl From<Metadata> for SpillReceipt {
    fn from(metadata: Metadata) -> Self {
        Self::Stored {
            id: metadata.id,
            bytes: metadata.bytes,
            sha256: metadata.sha256,
        }
    }
}

fn publish(store: &Store, spill: Spill, cancel: &Cancellation) -> SpillReceipt {
    match spill {
        Spill::NotNeeded => SpillReceipt::NotNeeded,
        Spill::Unavailable => SpillReceipt::CaptureUnavailable,
        Spill::Complete(_) if cancel.is_cancelled() => SpillReceipt::StorageUnavailable,
        Spill::Complete(bytes) => store
            .put(&bytes)
            .map(SpillReceipt::from)
            .unwrap_or(SpillReceipt::StorageUnavailable),
    }
}

/// Runs once and independently publishes each complete overflowed stream. A
/// storage failure never changes the process outcome. Cancellation is checked
/// before each publication, but cannot interrupt or roll back an in-flight put.
/// The store owner is responsible for retrieval and cleanup. Dispatch to a
/// blocking worker: publication may perform blocking filesystem calls.
pub fn run(
    request: &ValidatedRun,
    cancel: &Cancellation,
    per_stream_bytes: usize,
    store: &Store,
) -> Result<SpilledRun, String> {
    let (run, spills) = process::run_with_spill(request, cancel, per_stream_bytes)?;
    Ok(SpilledRun {
        run,
        stdout_spill: publish(store, spills.stdout, cancel),
        stderr_spill: publish(store, spills.stderr, cancel),
    })
}

pub const TRANSPORT_MAX_BYTES: usize = 256 * 1024;
/// 32 hex characters of scope, a delimiter and a 17-character store ID.
pub const MAX_HANDLE_BYTES: usize = 50;
const TRANSPORT_LIMITS: Limits = Limits {
    max_bytes: 8 * 1024 * 1024,
    max_entries: 128,
};

struct TransportScope {
    namespace: String,
    files: EphemeralStore,
}
impl TransportScope {
    fn new() -> std::io::Result<Self> {
        use std::fmt::Write;
        let mut nonce = [0u8; 16];
        std::fs::File::open("/dev/urandom")?.read_exact(&mut nonce)?;
        let mut namespace = String::with_capacity(32);
        for byte in nonce {
            write!(namespace, "{byte:02x}").expect("formatting into String cannot fail");
        }
        Ok(Self {
            namespace,
            files: EphemeralStore::create(&std::env::temp_dir(), TRANSPORT_LIMITS)?,
        })
    }
    fn resolve<'a>(&self, handle: &'a str) -> Option<&'a str> {
        if handle.len() != MAX_HANDLE_BYTES {
            return None;
        }
        handle.strip_prefix(&self.namespace)?.strip_prefix(':')
    }
}

/// One per transport connection. No directory is created until a complete raw
/// candidate needs publishing. All methods that access the store may block.
#[derive(Default)]
pub(crate) struct TransportArtifacts(Mutex<Option<TransportScope>>);
impl TransportArtifacts {
    pub(crate) fn run(
        &self,
        request: &ValidatedRun,
        cancel: &Cancellation,
        max_spill_bytes: usize,
    ) -> Result<SpilledRun, String> {
        if !(1..=TRANSPORT_MAX_BYTES).contains(&max_spill_bytes) {
            return Err(format!("max_spill_bytes must be 1..={TRANSPORT_MAX_BYTES}"));
        }
        let (run, spills) = process::run_with_spill(request, cancel, max_spill_bytes)?;
        Ok(SpilledRun {
            run,
            stdout_spill: self.publish(spills.stdout, cancel),
            stderr_spill: self.publish(spills.stderr, cancel),
        })
    }
    fn publish(&self, spill: Spill, cancel: &Cancellation) -> SpillReceipt {
        match spill {
            Spill::NotNeeded => SpillReceipt::NotNeeded,
            Spill::Unavailable => SpillReceipt::CaptureUnavailable,
            Spill::Complete(bytes) => {
                let Ok(mut state) = self.0.lock() else {
                    return SpillReceipt::StorageUnavailable;
                };
                if cancel.is_cancelled() {
                    return SpillReceipt::StorageUnavailable;
                }
                if state.is_none() {
                    let Ok(scope) = TransportScope::new() else {
                        return SpillReceipt::StorageUnavailable;
                    };
                    *state = Some(scope);
                }
                let scope = state.as_ref().expect("scope was initialized");
                if cancel.is_cancelled() {
                    return SpillReceipt::StorageUnavailable;
                }
                match scope.files.store().put(&bytes) {
                    Ok(mut meta) => {
                        meta.id = format!("{}:{}", scope.namespace, meta.id);
                        meta.into()
                    }
                    Err(_) => SpillReceipt::StorageUnavailable,
                }
            }
        }
    }
    fn with_handle<T>(
        &self,
        handle: &str,
        f: impl FnOnce(&Store, &str) -> std::io::Result<T>,
    ) -> Result<T, String> {
        let state = self.0.lock().map_err(|_| "artifact store unavailable")?;
        let scope = state
            .as_ref()
            .ok_or("artifact not found in this connection")?;
        let id = scope
            .resolve(handle)
            .ok_or("artifact not found in this connection")?;
        f(scope.files.store(), id).map_err(|e| match e.kind() {
            std::io::ErrorKind::NotFound => "artifact not found in this connection".into(),
            std::io::ErrorKind::InvalidInput => "artifact exceeds the requested read budget".into(),
            _ => "artifact unavailable or integrity check failed".into(),
        })
    }
    pub(crate) fn read(&self, id: &str, max_bytes: usize) -> Result<Artifact, String> {
        if max_bytes > TRANSPORT_MAX_BYTES {
            return Err(format!("max_bytes must be at most {TRANSPORT_MAX_BYTES}"));
        }
        let mut artifact = self.with_handle(id, |store, local| store.get(local, max_bytes))?;
        artifact.metadata.id = id.into();
        Ok(artifact)
    }
    pub(crate) fn release(&self, id: &str) -> Result<(), String> {
        self.with_handle(id, Store::remove)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::artifact::{EphemeralStore, Limits};

    fn request(cmd: &str) -> ValidatedRun {
        ValidatedRun {
            cmd: cmd.into(),
            cwd: std::env::current_dir().unwrap(),
            timeout_ms: 1000,
            max_output_bytes: 1,
        }
    }

    #[test]
    fn overflow_roundtrips_binary_and_does_not_change_exit_status() {
        let scope = EphemeralStore::create(&std::env::temp_dir(), Limits::default()).unwrap();
        let store = scope.store();
        let cancel = Cancellation::default();
        let result = run(
            &request("printf 'a\\000\\377'; printf x >&2; exit 9"),
            &cancel,
            3,
            store,
        )
        .unwrap();
        assert_eq!(result.run.exit_code, Some(9));
        assert_eq!(result.run.stdout.text, "a");
        assert!(result.run.stdout.truncated);
        assert!(matches!(result.stderr_spill, SpillReceipt::NotNeeded));
        let SpillReceipt::Stored { id, bytes, sha256 } = result.stdout_spill else {
            panic!("expected stored receipt")
        };
        assert_eq!(bytes, 3);
        let artifact = store.get(&id, 3).unwrap();
        assert_eq!(artifact.bytes, b"a\0\xff");
        assert_eq!(artifact.metadata.sha256, sha256);
    }

    #[test]
    fn capture_and_quota_failures_are_explicit_and_not_process_failures() {
        let scope = EphemeralStore::create(
            &std::env::temp_dir(),
            Limits {
                max_bytes: 2,
                max_entries: 1,
            },
        )
        .unwrap();
        let cancel = Cancellation::default();
        let result = run(
            &request("printf ab; printf cd >&2"),
            &cancel,
            3,
            scope.store(),
        )
        .unwrap();
        assert!(result.run.success());
        assert!(matches!(result.stdout_spill, SpillReceipt::Stored { .. }));
        assert!(matches!(
            result.stderr_spill,
            SpillReceipt::StorageUnavailable
        ));

        let result = run(&request("printf abc"), &cancel, 2, scope.store()).unwrap();
        assert!(result.run.success());
        assert!(matches!(
            result.stdout_spill,
            SpillReceipt::CaptureUnavailable
        ));
    }
}
