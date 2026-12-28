//! Validate the complete batch before permitting any side effects.
use crate::contract::{RunRequest, ValidatedRun, Workspace};
use serde::Deserialize;
use std::collections::{BTreeMap, HashMap, HashSet};

pub const MAX_INPUT_BYTES: usize = 1024 * 1024;
pub const MAX_BATCH_INPUT_BYTES: usize = 8 * 1024 * 1024;
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash, Deserialize, schemars::JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum InputStream {
    Stdout,
    Stderr,
}
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq, Deserialize, schemars::JsonSchema)]
#[serde(rename_all = "snake_case")]
pub enum InputMode {
    #[default]
    Text,
    File,
}
#[derive(Debug, Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
pub struct InputBinding {
    pub job: String,
    pub stream: InputStream,
    #[serde(default)]
    pub mode: InputMode,
    /// Select a required string in one complete JSON document (RFC 6901).
    #[serde(default)]
    pub json_string: Option<String>,
}

#[derive(Debug)]
pub struct ResolvedInput {
    source: usize,
    stream: InputStream,
    mode: InputMode,
    json_string: Option<String>,
}

pub const MAX_JOBS: usize = 256;
#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JobRequest {
    pub id: String,
    pub run: RunRequest,
    #[serde(default)]
    pub after: Vec<String>,
    #[serde(default)]
    pub after_any: Vec<String>,
    /// Explicit data bindings, not shell text substitution or legacy OUT/FILE.
    /// Only these names are overridden; other inherited environment remains.
    #[serde(default)]
    pub inputs: BTreeMap<String, InputBinding>,
}
#[derive(Debug)]
pub struct Job {
    pub id: String,
    pub run: ValidatedRun,
    pub after: Vec<usize>,
    pub after_any: Vec<usize>,
    pub inputs: BTreeMap<String, ResolvedInput>,
}
#[derive(Debug)]
pub struct Plan {
    pub jobs: Vec<Job>,
    pub concurrency: usize,
}
impl Plan {
    pub fn validate(
        workspace: &Workspace,
        jobs: Vec<JobRequest>,
        concurrency: usize,
    ) -> Result<Self, String> {
        if jobs.is_empty() || jobs.len() > MAX_JOBS {
            return Err("batch must contain 1..=256 jobs".into());
        }
        if !(1..=32).contains(&concurrency) {
            return Err("concurrency must be 1..=32".into());
        }
        let mut ids = HashMap::new();
        for (i, job) in jobs.iter().enumerate() {
            if job.id.is_empty()
                || job.id.len() > 128
                || !job
                    .id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
            {
                return Err(
                    "job IDs must contain 1..=128 ASCII letters, digits, underscores or hyphens"
                        .into(),
                );
            }
            if ids.insert(job.id.clone(), i).is_some() {
                return Err(format!("duplicate job ID: {}", job.id));
            }
        }
        let mut validated = Vec::with_capacity(jobs.len());
        for job in jobs {
            let mut seen = HashSet::new();
            let mut resolve = |names: Vec<String>| -> Result<Vec<usize>, String> {
                names
                    .into_iter()
                    .map(|name| {
                        if !seen.insert(name.clone()) {
                            return Err(format!("repeated dependency: {name}"));
                        }
                        ids.get(&name)
                            .copied()
                            .ok_or_else(|| format!("unknown dependency: {name}"))
                    })
                    .collect()
            };
            let after = resolve(job.after)?;
            let mut after_any = resolve(job.after_any)?;
            if job.inputs.len() > 64 {
                return Err("at most 64 inputs per job".into());
            }
            let mut inputs = BTreeMap::new();
            for (name, binding) in job.inputs {
                if !name.starts_with("PRAXIS_INPUT_")
                    || name.len() <= 13
                    || name.len() > 128
                    || !name.bytes().all(|b| b.is_ascii_uppercase() || b == b'_')
                {
                    return Err(
                        "input names require PRAXIS_INPUT_ and uppercase ASCII letters/underscores"
                            .into(),
                    );
                }
                let index = *ids
                    .get(&binding.job)
                    .ok_or_else(|| format!("unknown input source: {}", binding.job))?;
                if !after.contains(&index) && !after_any.contains(&index) {
                    after_any.push(index);
                }
                if binding
                    .json_string
                    .as_ref()
                    .is_some_and(|p| p.len() > 4096 || !crate::jsonl::valid_pointer(p))
                {
                    return Err(format!("invalid json_string pointer for {name}"));
                }
                inputs.insert(
                    name,
                    ResolvedInput {
                        source: index,
                        stream: binding.stream,
                        mode: binding.mode,
                        json_string: binding.json_string,
                    },
                );
            }
            validated.push(Job {
                id: job.id,
                run: workspace.validate(job.run)?,
                after,
                after_any,
                inputs,
            });
        }
        // Conservative preflight: every binding reserves its source capture cap.
        // OS environment/argv limits may be smaller; spawn errors remain explicit.
        let mut input_budget = 0;
        for job in &validated {
            let budget: usize = job
                .inputs
                .values()
                .map(|input| validated[input.source].run.max_output_bytes)
                .sum();
            if budget > MAX_INPUT_BYTES {
                return Err("job input budget exceeds 1 MiB".into());
            }
            input_budget += budget;
        }
        if input_budget > MAX_BATCH_INPUT_BYTES {
            return Err("batch input budget exceeds 8 MiB".into());
        }
        let output_budget: usize = validated
            .iter()
            .map(|job| job.run.max_output_bytes * 2)
            .sum();
        if output_budget > 32 * 1024 * 1024 {
            return Err("aggregate batch output budget exceeds 32 MiB".into());
        }
        let mut ready = vec![false; validated.len()];
        for _ in 0..validated.len() {
            let mut progress = false;
            for (i, job) in validated.iter().enumerate() {
                if !ready[i] && job.after.iter().chain(&job.after_any).all(|&j| ready[j]) {
                    ready[i] = true;
                    progress = true;
                }
            }
            if ready.iter().all(|&x| x) {
                return Ok(Self {
                    jobs: validated,
                    concurrency,
                });
            }
            if !progress {
                break;
            }
        }
        Err("batch dependency cycle".into())
    }
}

#[cfg(unix)]
#[derive(Debug, serde::Serialize)]
#[serde(tag = "state", rename_all = "snake_case")]
pub enum JobOutcome {
    Completed { result: crate::contract::RunResult },
    Skipped { reason: String },
}
#[cfg(unix)]
impl JobOutcome {
    fn success(&self) -> bool {
        matches!(self, Self::Completed { result } if result.success())
    }
}
#[cfg(unix)]
#[derive(Debug, serde::Serialize)]
pub struct JobResult {
    pub id: String,
    #[serde(flatten)]
    pub outcome: JobOutcome,
}

#[cfg(unix)]
impl Plan {
    /// Independent jobs may run concurrently. Shared filesystem writes remain the caller's responsibility.
    pub fn execute(
        &self,
        cancel: &crate::process::Cancellation,
        fail_fast: bool,
    ) -> Vec<JobResult> {
        self.execute_with(cancel, fail_fast, &crate::process::run_with_inputs)
    }
    fn execute_with<F>(
        &self,
        cancel: &crate::process::Cancellation,
        fail_fast: bool,
        runner: &F,
    ) -> Vec<JobResult>
    where
        F: Fn(
                &ValidatedRun,
                &crate::process::Cancellation,
                &BTreeMap<String, String>,
            ) -> crate::contract::RunResult
            + Sync,
    {
        use std::sync::mpsc;
        use std::time::Duration;
        let mut results: Vec<Option<JobOutcome>> = (0..self.jobs.len()).map(|_| None).collect();
        let mut started = vec![false; self.jobs.len()];
        let mut active = 0;
        let mut failed = false;
        std::thread::scope(|scope| {
            let (tx, rx) = mpsc::channel();
            loop {
                for (i, job) in self.jobs.iter().enumerate() {
                    if started[i] || results[i].is_some() {
                        continue;
                    }
                    let reason =
                        if cancel.is_cancelled() {
                            Some("batch cancelled")
                        } else if fail_fast && failed {
                            Some("fail_fast")
                        } else if job.inputs.values().any(|input| {
                            results[input.source].as_ref().is_some_and(|r| !r.success())
                        }) {
                            Some("input_unavailable: source unsuccessful")
                        } else if job
                            .after
                            .iter()
                            .any(|&d| results[d].as_ref().is_some_and(|r| !r.success()))
                        {
                            Some("dependency failed")
                        } else {
                            None
                        };
                    if let Some(reason) = reason {
                        results[i] = Some(JobOutcome::Skipped {
                            reason: reason.into(),
                        });
                        continue;
                    }
                    if active >= self.concurrency
                        || !job
                            .after
                            .iter()
                            .chain(&job.after_any)
                            .all(|&d| results[d].is_some())
                    {
                        continue;
                    }
                    let mut inputs = BTreeMap::new();
                    let mut bytes = 0;
                    // Share a parse only within this consumer. Never conflate
                    // stderr and stdout, or retain documents across jobs.
                    let mut documents = HashMap::new();
                    let mut unavailable = false;
                    for (name, binding) in &job.inputs {
                        let Some(JobOutcome::Completed { result }) = &results[binding.source]
                        else {
                            unavailable = true;
                            break;
                        };
                        let capture = match binding.stream {
                            InputStream::Stdout => &result.stdout,
                            InputStream::Stderr => &result.stderr,
                        };
                        if !result.success() || capture.truncated || capture.lossy_utf8 {
                            unavailable = true;
                            break;
                        }
                        let value = if let Some(pointer) = &binding.json_string {
                            let doc = documents
                                .entry((binding.source, binding.stream))
                                .or_insert_with(|| {
                                    serde_json::from_str::<serde_json::Value>(&capture.text)
                                });
                            let Ok(doc) = doc else {
                                unavailable = true;
                                break;
                            };
                            let Some(text) = doc.pointer(pointer).and_then(|v| v.as_str()) else {
                                unavailable = true;
                                break;
                            };
                            text.to_owned()
                        } else {
                            capture.text.clone()
                        };
                        bytes += value.len();
                        if (binding.mode == InputMode::Text && value.contains('\0'))
                            || bytes > MAX_INPUT_BYTES
                        {
                            unavailable = true;
                            break;
                        }
                        inputs.insert(name.clone(), value);
                    }
                    if unavailable {
                        failed = true;
                        results[i] = Some(JobOutcome::Skipped {
                            reason: "input_unavailable: incomplete, invalid or over-budget data"
                                .into(),
                        });
                        continue;
                    }
                    let files = match InputFiles::materialize(&job.inputs, &mut inputs) {
                        Ok(files) => files,
                        Err(_) => {
                            failed = true;
                            results[i] = Some(JobOutcome::Skipped {
                                reason: "input_unavailable: file materialization failed".into(),
                            });
                            continue;
                        }
                    };
                    let tx = tx.clone();
                    started[i] = true;
                    active += 1;
                    scope.spawn(move || {
                        let result = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
                            runner(&job.run, cancel, &inputs)
                        }));
                        drop(files);
                        let _ = tx.send((i, result));
                    });
                }
                if results.iter().all(Option::is_some) {
                    break;
                }
                if active == 0 {
                    continue;
                } // skipped dependencies propagate on the next pass
                match rx.recv_timeout(Duration::from_millis(10)) {
                    Ok((i, result)) => {
                        active -= 1;
                        results[i] = Some(match result {
                            Ok(result) => {
                                failed |= !result.success();
                                JobOutcome::Completed { result }
                            }
                            Err(_) => {
                                failed = true;
                                JobOutcome::Skipped {
                                    reason: "worker panicked".into(),
                                }
                            }
                        });
                    }
                    Err(mpsc::RecvTimeoutError::Timeout) => (),
                    Err(mpsc::RecvTimeoutError::Disconnected) => {
                        unreachable!("scheduler retains sender")
                    }
                }
            }
        });
        self.jobs
            .iter()
            .zip(results)
            .map(|(job, result)| JobResult {
                id: job.id.clone(),
                outcome: result.expect("every validated job resolved"),
            })
            .collect()
    }
}

/// Scoped files, not persistent artifacts, raw binary capture, or a filesystem sandbox.
/// Cleanup is best effort: only recorded inode identities are unlinked, never
/// recursively traversed. Hostile same-user mutation can prevent cleanup.
#[cfg(unix)]
struct InputFiles {
    path: std::path::PathBuf,
    directory: std::fs::File,
    entries: Vec<(std::ffi::CString, u64, u64)>,
}
#[cfg(unix)]
impl InputFiles {
    fn materialize(
        bindings: &BTreeMap<String, ResolvedInput>,
        inputs: &mut BTreeMap<String, String>,
    ) -> std::io::Result<Option<Self>> {
        use std::io::Write;
        use std::os::unix::{
            ffi::{OsStrExt, OsStringExt},
            fs::{MetadataExt, OpenOptionsExt},
        };
        if !bindings.values().any(|input| input.mode == InputMode::File) {
            return Ok(None);
        }
        let base = std::fs::canonicalize(std::env::temp_dir())?;
        let mut template =
            std::ffi::CString::new(base.join("praxis-input-XXXXXX").as_os_str().as_bytes())?
                .into_bytes_with_nul();
        if unsafe { libc::mkdtemp(template.as_mut_ptr().cast()) }.is_null() {
            return Err(std::io::Error::last_os_error());
        }
        template.pop();
        let path = std::path::PathBuf::from(std::ffi::OsString::from_vec(template));
        // On failure, do not delete an entry whose identity was not established.
        let directory = std::fs::OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW)
            .open(&path)?;
        let mut owned = Self {
            path,
            directory,
            entries: Vec::new(),
        };
        for (name, binding) in bindings {
            if binding.mode != InputMode::File {
                continue;
            }
            let path = owned.path.join(name);
            use std::os::fd::{AsRawFd, FromRawFd};
            let entry = std::ffi::CString::new(name.as_bytes())?;
            let fd = unsafe {
                libc::openat(
                    owned.directory.as_raw_fd(),
                    entry.as_ptr(),
                    libc::O_WRONLY
                        | libc::O_CREAT
                        | libc::O_EXCL
                        | libc::O_CLOEXEC
                        | libc::O_NOFOLLOW,
                    0o600,
                )
            };
            if fd < 0 {
                return Err(std::io::Error::last_os_error());
            }
            let mut file = unsafe { std::fs::File::from_raw_fd(fd) };
            let metadata = file.metadata()?;
            owned.entries.push((entry, metadata.dev(), metadata.ino()));
            file.write_all(inputs[name].as_bytes())?;
            // API strings must represent the actual path exactly, not lossily.
            let value = path
                .to_str()
                .ok_or_else(|| std::io::Error::other("input path is not UTF-8"))?
                .to_owned();
            inputs.insert(name.clone(), value);
        }
        Ok(Some(owned))
    }
}
#[cfg(unix)]
impl Drop for InputFiles {
    fn drop(&mut self) {
        use std::os::{fd::AsRawFd, unix::fs::MetadataExt};
        let fd = self.directory.as_raw_fd();
        for (name, dev, ino) in &self.entries {
            let mut stat = std::mem::MaybeUninit::<libc::stat>::uninit();
            if unsafe {
                libc::fstatat(
                    fd,
                    name.as_ptr(),
                    stat.as_mut_ptr(),
                    libc::AT_SYMLINK_NOFOLLOW,
                )
            } == 0
            {
                let stat = unsafe { stat.assume_init() };
                #[allow(clippy::unnecessary_cast)]
                // libc inode/device widths differ by Unix target.
                let same = stat.st_dev as u64 == *dev && stat.st_ino as u64 == *ino;
                if same {
                    unsafe {
                        libc::unlinkat(fd, name.as_ptr(), 0);
                    }
                }
            }
        }
        if let (Ok(expected), Ok(current)) = (
            self.directory.metadata(),
            std::fs::symlink_metadata(&self.path),
        ) {
            if current.is_dir()
                && expected.dev() == current.dev()
                && expected.ino() == current.ino()
            {
                let _ = std::fs::remove_dir(&self.path);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[cfg(unix)]
    #[test]
    fn file_inputs_preserve_nul_and_cleanup_after_return_or_panic() {
        use std::os::unix::fs::PermissionsExt;
        let w = Workspace::new(&std::env::current_dir().unwrap()).unwrap();
        for panic_worker in [false, true] {
            let mut a = job("a", &[]);
            a.run.cmd = "printf 'a\\000b\\n'".into();
            let mut b = job("b", &[]);
            bind(&mut b, "a");
            b.inputs.get_mut("PRAXIS_INPUT_DATA").unwrap().mode = InputMode::File;
            b.run.cmd = "cat \"$PRAXIS_INPUT_DATA\"".into();
            let saved = std::sync::Mutex::new(None);
            let plan = Plan::validate(&w, vec![a, b], 2).unwrap();
            let results = plan.execute_with(&Default::default(), false, &|run, cancel, inputs| {
                if let Some(path) = inputs.get("PRAXIS_INPUT_DATA") {
                    let path = std::path::PathBuf::from(path);
                    assert!(path.is_absolute());
                    assert_eq!(std::fs::read(&path).unwrap(), b"a\0b\n");
                    assert_eq!(
                        std::fs::metadata(&path).unwrap().permissions().mode() & 0o777,
                        0o600
                    );
                    assert_eq!(
                        std::fs::metadata(path.parent().unwrap())
                            .unwrap()
                            .permissions()
                            .mode()
                            & 0o777,
                        0o700
                    );
                    *saved.lock().unwrap() = Some(path);
                    assert!(!panic_worker, "injected worker panic");
                }
                crate::process::run_with_inputs(run, cancel, inputs)
            });
            let path = saved.into_inner().unwrap().unwrap();
            assert!(!path.exists());
            assert!(!path.parent().unwrap().exists());
            if !panic_worker {
                let JobOutcome::Completed { result } = &results[1].outcome else {
                    panic!("skipped")
                };
                assert_eq!(result.stdout.text, "a\0b\n");
            } else {
                assert!(matches!(results[1].outcome, JobOutcome::Skipped { .. }));
            }
        }
    }
    #[test]
    fn binding_mode_defaults_text_and_rejects_unknown() {
        let binding: InputBinding =
            serde_json::from_str(r#"{"job":"a","stream":"stdout"}"#).unwrap();
        assert_eq!(binding.mode, InputMode::Text);
        let binding: InputBinding =
            serde_json::from_str(r#"{"job":"a","stream":"stdout","mode":"file"}"#).unwrap();
        assert_eq!(binding.mode, InputMode::File);
        assert!(serde_json::from_str::<InputBinding>(
            r#"{"job":"a","stream":"stdout","mode":"binary"}"#
        )
        .is_err());
    }
    fn bind(target: &mut JobRequest, source: &str) {
        target.inputs.insert(
            "PRAXIS_INPUT_DATA".into(),
            InputBinding {
                job: source.into(),
                stream: InputStream::Stdout,
                mode: InputMode::Text,
                json_string: None,
            },
        );
    }
    #[test]
    fn input_preflight_rejects_cycles_names_and_budgets() {
        let w = Workspace::new(&std::env::current_dir().unwrap()).unwrap();
        let mut a = job("a", &[]);
        let mut b = job("b", &[]);
        bind(&mut a, "b");
        bind(&mut b, "a");
        assert!(Plan::validate(&w, vec![a, b], 2).is_err());
        for name in [
            "PATH",
            "PRAXIS_INPUT_",
            "PRAXIS_INPUT_x",
            "PRAXIS_INPUT_A=BAD",
        ] {
            let a = job("a", &[]);
            let mut b = job("b", &[]);
            b.inputs.insert(
                name.into(),
                InputBinding {
                    job: "a".into(),
                    stream: InputStream::Stdout,
                    mode: InputMode::Text,
                    json_string: None,
                },
            );
            assert!(Plan::validate(&w, vec![a, b], 2).is_err());
        }
        let mut a = job("a", &[]);
        a.run.max_output_bytes = Some(MAX_INPUT_BYTES + 1);
        let mut b = job("b", &[]);
        bind(&mut b, "a");
        assert!(Plan::validate(&w, vec![a, b], 2)
            .unwrap_err()
            .contains("1 MiB"));
        let mut a = job("a", &[]);
        a.run.max_output_bytes = Some(MAX_INPUT_BYTES);
        let mut jobs = vec![a];
        for i in 0..9 {
            let mut b = job(&format!("b{i}"), &[]);
            bind(&mut b, "a");
            jobs.push(b);
        }
        assert!(Plan::validate(&w, jobs, 2).unwrap_err().contains("8 MiB"));
    }
    #[cfg(unix)]
    #[test]
    fn input_is_data_and_preserves_newlines() {
        let w = Workspace::new(&std::env::current_dir().unwrap()).unwrap();
        let mut a = job("a", &[]);
        a.run.cmd = "printf '%s\\n' '$(echo injected); `echo x` * \"quoted\"'".into();
        let mut b = job("b", &[]);
        bind(&mut b, "a");
        b.run.cmd = "printf '%s' \"$PRAXIS_INPUT_DATA\"".into();
        let results = Plan::validate(&w, vec![b, a], 2)
            .unwrap()
            .execute(&Default::default(), false);
        let JobOutcome::Completed { result: target } = &results[0].outcome else {
            panic!("target skipped")
        };
        let JobOutcome::Completed { result: source } = &results[1].outcome else {
            panic!("source skipped")
        };
        assert!(target.success());
        assert_eq!(target.stdout.text, source.stdout.text);
        assert!(target.stdout.text.ends_with('\n'));
        assert!(target.stdout.text.contains("$(echo injected)"));
    }
    #[cfg(unix)]
    #[test]
    fn unavailable_inputs_never_start_worker() {
        let w = Workspace::new(&std::env::current_dir().unwrap()).unwrap();
        for (cmd, cap) in [
            ("printf abc", 2),
            ("printf abc; exit 1", 100),
            ("printf '\\000'", 100),
            ("printf '\\377'", 100),
        ] {
            let mut a = job("a", &[]);
            a.run.cmd = cmd.into();
            a.run.max_output_bytes = Some(cap);
            let mut b = job("b", &[]);
            bind(&mut b, "a");
            b.run.cmd = "target must not execute".into();
            let plan = Plan::validate(&w, vec![a, b], 2).unwrap();
            let results =
                plan.execute_with(&Default::default(), false, &|request, cancel, inputs| {
                    assert_ne!(request.cmd, "target must not execute");
                    crate::process::run_with_inputs(request, cancel, inputs)
                });
            assert!(
                matches!(&results[1].outcome,JobOutcome::Skipped{reason} if reason.starts_with("input_unavailable"))
            );
        }
    }
    fn job(id: &str, after: &[&str]) -> JobRequest {
        JobRequest {
            id: id.into(),
            run: RunRequest {
                cmd: "true".into(),
                cwd: None,
                timeout_ms: None,
                max_output_bytes: None,
            },
            after: after.iter().map(|x| (*x).into()).collect(),
            after_any: vec![],
            inputs: BTreeMap::new(),
        }
    }
    fn ws() -> Workspace {
        Workspace::new(&std::env::current_dir().unwrap()).unwrap()
    }
    #[test]
    fn accepts_forward_dependencies_without_reordering_results() {
        let plan =
            Plan::validate(&ws(), vec![job("second", &["first"]), job("first", &[])], 2).unwrap();
        assert_eq!(plan.jobs[0].id, "second");
        assert_eq!(plan.jobs[0].after, vec![1]);
    }
    #[test]
    fn rejects_cycles_duplicates_unknowns_and_limits() {
        for jobs in [
            vec![job("a", &["b"]), job("b", &["a"])],
            vec![job("a", &["a"])],
            vec![job("a", &[]), job("a", &[])],
            vec![job("a", &["missing"])],
            vec![job("a", &["b", "b"]), job("b", &[])],
            vec![],
        ] {
            assert!(Plan::validate(&ws(), jobs, 1).is_err());
        }
        for concurrency in [0, 33, usize::MAX] {
            assert!(Plan::validate(&ws(), vec![job("a", &[])], concurrency).is_err());
        }
    }
    #[test]
    #[cfg(unix)]
    fn dependencies_fail_fast_and_cancellation_are_explicit() {
        use crate::process::Cancellation;
        let mut bad = job("bad", &[]);
        bad.run.cmd = "exit 3".into();
        let blocked = job("blocked", &["bad"]);
        let mut cleanup = job("cleanup", &[]);
        cleanup.after_any.push("bad".into());
        let plan = Plan::validate(&ws(), vec![bad, blocked, cleanup], 1).unwrap();
        let results = plan.execute(&Cancellation::default(), false);
        assert!(!results[0].outcome.success());
        assert!(matches!(results[1].outcome, JobOutcome::Skipped { .. }));
        assert!(results[2].outcome.success());
        let results = plan.execute(&Cancellation::default(), true);
        assert!(matches!(results[2].outcome, JobOutcome::Skipped { .. }));
        let c = Cancellation::default();
        c.cancel();
        assert!(plan
            .execute(&c, false)
            .iter()
            .all(|r| matches!(r.outcome, JobOutcome::Skipped { .. })));
    }
    #[test]
    #[cfg(unix)]
    fn executes_forward_dependency_and_returns_input_order() {
        let plan =
            Plan::validate(&ws(), vec![job("second", &["first"]), job("first", &[])], 2).unwrap();
        let results = plan.execute(&crate::process::Cancellation::default(), false);
        assert_eq!(results[0].id, "second");
        assert!(results.iter().all(|r| r.outcome.success()));
    }
    #[test]
    #[cfg(unix)]
    fn concurrency_limit_is_enforced_by_live_workers() {
        use std::sync::atomic::{AtomicUsize, Ordering};
        let plan = Plan::validate(
            &ws(),
            (0..12).map(|i| job(&format!("job{i}"), &[])).collect(),
            3,
        )
        .unwrap();
        let active = AtomicUsize::new(0);
        let peak = AtomicUsize::new(0);
        let barrier = std::sync::Barrier::new(3);
        let result = plan.execute_with(
            &crate::process::Cancellation::default(),
            false,
            &|request, cancel, _inputs| {
                let now = active.fetch_add(1, Ordering::SeqCst) + 1;
                peak.fetch_max(now, Ordering::SeqCst);
                assert!(now <= 3);
                barrier.wait();
                let result = crate::process::run(request, cancel);
                active.fetch_sub(1, Ordering::SeqCst);
                result
            },
        );
        assert_eq!(peak.load(Ordering::SeqCst), 3);
        assert!(result.iter().all(|r| r.outcome.success()));
    }
    #[test]
    #[cfg(unix)]
    fn panicking_worker_resolves_and_propagates_dependencies() {
        let mut plan = Plan::validate(
            &ws(),
            vec![
                job("panic", &[]),
                job("dependent", &["panic"]),
                job("independent", &[]),
            ],
            2,
        )
        .unwrap();
        plan.jobs[0].run.cmd = "injected-panic".into();
        let result = plan.execute_with(
            &crate::process::Cancellation::default(),
            false,
            &|request, cancel, _inputs| {
                if request.cmd == "injected-panic" {
                    panic!("injected worker panic");
                }
                crate::process::run(request, cancel)
            },
        );
        assert_eq!(result.len(), 3);
        assert!(
            matches!(&result[0].outcome, JobOutcome::Skipped {reason} if reason == "worker panicked")
        );
        assert!(
            matches!(&result[1].outcome, JobOutcome::Skipped {reason} if reason == "dependency failed")
        );
        assert!(result[2].outcome.success());
    }
    #[test]
    fn rejects_late_invalid_command_before_execution() {
        let mut invalid = job("b", &[]);
        invalid.run.cmd.clear();
        assert!(Plan::validate(&ws(), vec![job("a", &[]), invalid], 2).is_err());
    }
}
