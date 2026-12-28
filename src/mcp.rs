//! Agent-facing stdio MCP adapter. All execution uses the new contract/core.
use crate::batch::{JobRequest, Plan};
use crate::contract::{RunRequest, Workspace};
use crate::process::Cancellation;
use rmcp::handler::server::router::tool::ToolRouter;
use rmcp::handler::server::wrapper::Parameters;
use rmcp::model::{CallToolResult, ContentBlock, ServerCapabilities, ServerConfig};
use rmcp::service::RequestContext;
use rmcp::{
    schemars, tool, tool_handler, tool_router, ErrorData as McpError, RoleServer, ServerHandler,
    ServiceExt,
};
use serde::{Deserialize, Serialize};
use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::{Arc, Mutex};
use tokio::sync::Notify;

#[derive(Debug, Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct RunArgs {
    cmd: String,
    cwd: Option<String>,
    timeout_ms: Option<u64>,
    max_output_bytes: Option<usize>,
    /// Opt-in raw overflow artifacts; 1..=262144 bytes per stream. Unset keeps RunResult shape.
    max_spill_bytes: Option<usize>,
}

#[derive(Debug, Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct ArtifactReadArgs {
    id: String,
    /// Complete-read limit, 1..=262144; omitted defaults to 262144.
    max_bytes: Option<usize>,
}
#[derive(Debug, Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct ArtifactReleaseArgs {
    id: String,
}

#[derive(Debug, Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct BatchJobArgs {
    id: String,
    cmd: String,
    cwd: Option<String>,
    timeout_ms: Option<u64>,
    #[serde(default)]
    after: Vec<String>,
    #[serde(default)]
    after_any: Vec<String>,
    /// Data-only PRAXIS_INPUT_* bindings: text by default, or mode=file for a temporary file path.
    #[serde(default)]
    inputs: std::collections::BTreeMap<String, crate::batch::InputBinding>,
}

#[derive(Debug, Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct BatchArgs {
    cmds: Option<Vec<String>>,
    jobs: Option<Vec<BatchJobArgs>>,
    cwd: Option<String>,
    timeout_ms: Option<u64>,
    /// Per-stream, per-job capture cap; aggregate budgets are validated before execution.
    max_output_bytes: Option<usize>,
    max_concurrency: Option<usize>,
    fail_fast: Option<bool>,
    /// Job IDs whose complete successful stdout should be omitted from the response only.
    #[serde(default)]
    omit_stdout: Vec<String>,
}

#[derive(Debug, Deserialize, schemars::JsonSchema)]
#[serde(deny_unknown_fields)]
struct SessionArgs {
    action: String,
    id: Option<u64>,
    cmd: Option<String>,
    cwd: Option<String>,
    input: Option<String>,
    /// Literal stdout pattern registered at start; 1..4096 UTF-8 bytes.
    readiness_pattern: Option<String>,
    wait_ms: Option<u64>,
    /// Total process lifetime deadline, not a readiness timeout.
    timeout_ms: Option<u64>,
}

const MAX_ACTIVE_REQUESTS: usize = 8;

#[derive(Default)]
struct ActiveState {
    next: u64,
    closing: bool,
    tasks: HashMap<u64, Cancellation>,
}

#[derive(Default)]
struct Active {
    state: Mutex<ActiveState>,
    changed: Notify,
}
impl Active {
    fn register(self: &Arc<Self>, cancel: Cancellation) -> Result<WorkerGuard, McpError> {
        let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
        if state.closing {
            return Err(McpError::internal_error("server is shutting down", None));
        }
        if state.tasks.len() >= MAX_ACTIVE_REQUESTS {
            return Err(McpError::internal_error(
                "active execution request limit reached (8); retry after a request completes",
                None,
            ));
        }
        state.next = state
            .next
            .checked_add(1)
            .ok_or_else(|| McpError::internal_error("execution request ID exhausted", None))?;
        let id = state.next;
        state.tasks.insert(id, cancel);
        Ok(WorkerGuard {
            active: self.clone(),
            id,
        })
    }

    async fn shutdown(&self) {
        {
            let mut state = self.state.lock().unwrap_or_else(|e| e.into_inner());
            state.closing = true;
            for cancel in state.tasks.values() {
                cancel.cancel();
            }
        }
        loop {
            let changed = self.changed.notified();
            if self
                .state
                .lock()
                .unwrap_or_else(|e| e.into_inner())
                .tasks
                .is_empty()
            {
                break;
            }
            changed.await;
        }
    }
}

struct WorkerGuard {
    active: Arc<Active>,
    id: u64,
}
impl Drop for WorkerGuard {
    fn drop(&mut self) {
        self.active
            .state
            .lock()
            .unwrap_or_else(|e| e.into_inner())
            .tasks
            .remove(&self.id);
        self.active.changed.notify_one();
    }
}

/// Cancels owned work if rmcp drops a request future, including peer disconnect.
struct RequestGuard {
    cancel: Cancellation,
    bridge: tokio::task::JoinHandle<()>,
}
impl Drop for RequestGuard {
    fn drop(&mut self) {
        self.cancel.cancel();
        self.bridge.abort();
    }
}

#[derive(Clone)]
struct Mcp {
    workspace: Workspace,
    active: Arc<Active>,
    sessions: Arc<crate::sessions::Sessions>,
    artifacts: Arc<crate::spill::TransportArtifacts>,
    tool_router: ToolRouter<Self>,
}
impl Mcp {
    fn new(
        workspace: Workspace,
        active: Arc<Active>,
        sessions: Arc<crate::sessions::Sessions>,
    ) -> Self {
        Self {
            workspace,
            active,
            sessions,
            artifacts: Arc::new(crate::spill::TransportArtifacts::default()),
            tool_router: Self::tool_router(),
        }
    }

    async fn execute<T, F>(&self, ctx: RequestContext<RoleServer>, work: F) -> Result<T, McpError>
    where
        T: Send + 'static,
        F: FnOnce(Cancellation) -> T + Send + 'static,
    {
        let cancel = Cancellation::default();
        if ctx.ct.is_cancelled() {
            cancel.cancel();
        }
        let worker_guard = self.active.register(cancel.clone())?;
        let bridge_cancel = cancel.clone();
        let bridge = tokio::spawn(async move {
            ctx.ct.cancelled().await;
            bridge_cancel.cancel();
        });
        let _request_guard = RequestGuard {
            cancel: cancel.clone(),
            bridge,
        };
        tokio::task::spawn_blocking(move || {
            let _worker_guard = worker_guard;
            work(cancel)
        })
        .await
        .map_err(|e| McpError::internal_error(format!("execution worker failed: {e}"), None))
    }
}

fn json_result<T: Serialize>(value: &T, failed: bool) -> Result<CallToolResult, McpError> {
    let text = serde_json::to_string(value)
        .map_err(|e| McpError::internal_error(format!("result serialization failed: {e}"), None))?;
    let content = vec![ContentBlock::text(text)];
    Ok(if failed {
        CallToolResult::error(content)
    } else {
        CallToolResult::success(content)
    })
}

fn validate_artifact_id(id: &str) -> Result<(), McpError> {
    if id.is_empty() || id.len() > crate::spill::MAX_HANDLE_BYTES {
        return Err(McpError::invalid_params(
            "invalid artifact handle length",
            None,
        ));
    }
    Ok(())
}
fn validate_transport_cap(cap: usize) -> Result<(), McpError> {
    if !(1..=crate::spill::TRANSPORT_MAX_BYTES).contains(&cap) {
        return Err(McpError::invalid_params(
            "byte budget must be 1..=262144",
            None,
        ));
    }
    Ok(())
}
// RFC 4648 standard alphabet, padded. Raw artifact bytes never pass through UTF-8.
fn base64(bytes: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut result = String::with_capacity(bytes.len().div_ceil(3) * 4);
    for chunk in bytes.chunks(3) {
        let a = chunk[0] as usize;
        let b = chunk.get(1).copied().unwrap_or(0) as usize;
        let c = chunk.get(2).copied().unwrap_or(0) as usize;
        result.push(TABLE[a >> 2] as char);
        result.push(TABLE[((a & 3) << 4) | (b >> 4)] as char);
        result.push(if chunk.len() > 1 {
            TABLE[((b & 15) << 2) | (c >> 6)] as char
        } else {
            '='
        });
        result.push(if chunk.len() > 2 {
            TABLE[c & 63] as char
        } else {
            '='
        });
    }
    result
}

#[tool_router]
impl Mcp {
    #[tool(
        description = "Read a connection-owned overflow artifact completely as padded base64 with byte count and SHA-256. max_bytes defaults to 262144; too-small budgets fail, never return partial data. Handles are not filesystem paths and expire on release or disconnect."
    )]
    async fn artifact_read(
        &self,
        Parameters(args): Parameters<ArtifactReadArgs>,
        ctx: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, McpError> {
        validate_artifact_id(&args.id)?;
        let max_bytes = args.max_bytes.unwrap_or(crate::spill::TRANSPORT_MAX_BYTES);
        validate_transport_cap(max_bytes)?;
        let artifacts = self.artifacts.clone();
        let artifact = self
            .execute(ctx, move |cancel| {
                if cancel.is_cancelled() {
                    return Err("request cancelled".to_string());
                }
                artifacts.read(&args.id, max_bytes)
            })
            .await?
            .map_err(|error| McpError::invalid_params(error, None))?;
        json_result(
            &serde_json::json!({"id":artifact.metadata.id,"bytes":artifact.metadata.bytes,"sha256":artifact.metadata.sha256,"base64":base64(&artifact.bytes)}),
            false,
        )
    }
    #[tool(
        description = "Release one connection-owned overflow artifact and its quota. Handles expire after release or disconnect; no persistent recovery or filesystem paths."
    )]
    async fn artifact_release(
        &self,
        Parameters(args): Parameters<ArtifactReleaseArgs>,
        ctx: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, McpError> {
        validate_artifact_id(&args.id)?;
        let artifacts = self.artifacts.clone();
        self.execute(ctx, move |cancel| {
            if cancel.is_cancelled() {
                return Err("request cancelled".to_string());
            }
            artifacts.release(&args.id)
        })
        .await?
        .map_err(|error| McpError::invalid_params(error, None))?;
        json_result(&serde_json::json!({"released":true}), false)
    }
    #[tool(
        description = "Manage bounded pipe sessions: start, read, write, wait_ready, kill, list, remove. timeout_ms is total lifetime. Register optional literal stdout readiness_pattern on start; wait_ready observes it without consuming output or killing on wait timeout (wait_ms 0..30000). read/write wait_ms is 0..10000. wait_for is unsupported. Read reports dropped bytes; write acknowledges queue acceptance only."
    )]
    async fn session(
        &self,
        Parameters(args): Parameters<SessionArgs>,
        ctx: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, McpError> {
        let invalid = |message: &str| McpError::invalid_params(message.to_string(), None);
        let wait_ms = args.wait_ms.unwrap_or(0);
        let max_wait = if args.action == "wait_ready" {
            crate::sessions::MAX_READY_WAIT_MS
        } else {
            10_000
        };
        if wait_ms > max_wait {
            return Err(invalid(
                "wait_ms exceeds action limit (read/write 10000; wait_ready 30000)",
            ));
        }
        if args.action != "start"
            && (args.cmd.is_some()
                || args.cwd.is_some()
                || args.timeout_ms.is_some()
                || args.readiness_pattern.is_some())
        {
            return Err(invalid(
                "cmd, cwd, timeout_ms and readiness_pattern are start-only",
            ));
        }
        if args.action != "write" && args.input.is_some() {
            return Err(invalid("input is write-only"));
        }
        if !matches!(args.action.as_str(), "read" | "write" | "wait_ready")
            && args.wait_ms.is_some()
        {
            return Err(invalid("wait_ms is read/write/wait_ready-only"));
        }
        if matches!(args.action.as_str(), "start" | "list") && args.id.is_some() {
            return Err(invalid("id is not accepted for start/list"));
        }
        if ctx.ct.is_cancelled() {
            return Err(invalid("request cancelled"));
        }
        match args.action.as_str() {
            "start" => {
                let request = self
                    .workspace
                    .validate(RunRequest {
                        cmd: args.cmd.ok_or_else(|| invalid("start requires cmd"))?,
                        cwd: args.cwd.map(PathBuf::from),
                        timeout_ms: args.timeout_ms,
                        max_output_bytes: Some(0),
                    })
                    .map_err(|e| invalid(&e))?;
                let info = match args.readiness_pattern {
                    Some(pattern) => self.sessions.start_with_readiness(request, &pattern),
                    None => self.sessions.start(request),
                }
                .map_err(|e| invalid(&e))?;
                json_result(&info, false)
            }
            "wait_ready" => {
                let id = args.id.ok_or_else(|| invalid("wait_ready requires id"))?;
                let sessions = self.sessions.clone();
                let result = self
                    .execute(ctx, move |cancel| sessions.wait_ready(id, wait_ms, &cancel))
                    .await?
                    .map_err(|e| invalid(&e))?;
                json_result(&result, false)
            }
            "list" => json_result(&self.sessions.list(), false),
            "kill" => {
                let info = self
                    .sessions
                    .kill(args.id.ok_or_else(|| invalid("kill requires id"))?)
                    .map_err(|e| invalid(&e))?;
                json_result(&info, false)
            }
            "remove" => {
                let id = args.id.ok_or_else(|| invalid("remove requires id"))?;
                self.sessions.remove(id).map_err(|e| invalid(&e))?;
                json_result(&serde_json::json!({"id": id, "removed": true}), false)
            }
            "read" | "write" => {
                let id = args.id.ok_or_else(|| invalid("read/write requires id"))?;
                if args.action == "write" {
                    let input = args.input.ok_or_else(|| invalid("write requires input"))?;
                    self.sessions
                        .write(id, input.as_bytes())
                        .map_err(|e| invalid(&e))?;
                }
                let deadline =
                    tokio::time::Instant::now() + std::time::Duration::from_millis(wait_ms);
                loop {
                    let output = self.sessions.read(id).map_err(|e| invalid(&e))?;
                    if !output.stdout.is_empty()
                        || !output.stderr.is_empty()
                        || output.stdout_dropped != 0
                        || output.stderr_dropped != 0
                        || output.info.state == crate::sessions::State::Exited
                        || tokio::time::Instant::now() >= deadline
                    {
                        let stdout = crate::contract::CapturedStream::from_bytes(
                            &output.stdout,
                            output.stdout.len() as u64 + output.stdout_dropped,
                        );
                        let stderr = crate::contract::CapturedStream::from_bytes(
                            &output.stderr,
                            output.stderr.len() as u64 + output.stderr_dropped,
                        );
                        return json_result(
                            &serde_json::json!({
                                "info": output.info, "stdout": stdout, "stderr": stderr,
                                "stdout_dropped_bytes": output.stdout_dropped,
                                "stderr_dropped_bytes": output.stderr_dropped,
                            }),
                            false,
                        );
                    }
                    tokio::select! {
                        _ = ctx.ct.cancelled() => return Err(invalid("request cancelled")),
                        _ = tokio::time::sleep(std::time::Duration::from_millis(10)) => (),
                    }
                }
            }
            _ => Err(invalid("unknown session action")),
        }
    }

    #[tool(
        description = "Execute a shell command with explicit per-stream output budgets and timeout. The workspace root constrains cwd, not filesystem access. Returns JSON RunResult by default. Optional max_spill_bytes (1..262144 per stream) opts into {run,stdout_spill,stderr_spill} with connection-scoped raw overflow handles; use artifact_read/release. No batch/session spill."
    )]
    async fn run(
        &self,
        Parameters(args): Parameters<RunArgs>,
        ctx: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, McpError> {
        if let Some(cap) = args.max_spill_bytes {
            validate_transport_cap(cap)?;
        }
        let request = self
            .workspace
            .validate(RunRequest {
                cmd: args.cmd,
                cwd: args.cwd.map(PathBuf::from),
                timeout_ms: args.timeout_ms,
                max_output_bytes: args.max_output_bytes,
            })
            .map_err(|e| McpError::invalid_params(e, None))?;
        if let Some(cap) = args.max_spill_bytes {
            let artifacts = self.artifacts.clone();
            let result = self
                .execute(ctx, move |cancel| artifacts.run(&request, &cancel, cap))
                .await?
                .map_err(|error| McpError::internal_error(error, None))?;
            return json_result(&result, !result.run.success());
        }
        let result = self
            .execute(ctx, move |cancel| crate::process::run(&request, &cancel))
            .await?;
        json_result(&result, !result.success())
    }

    #[tool(
        description = "Execute a fully validated batch of shell commands. Supply exactly one of cmds or jobs. after requires success; after_any waits for completion. Input json_string selects a required JSON string by pointer. omit_stdout lists job IDs to suppress complete lossless stdout only on full batch success. Results stay in input order."
    )]
    async fn run_batch(
        &self,
        Parameters(args): Parameters<BatchArgs>,
        ctx: RequestContext<RoleServer>,
    ) -> Result<CallToolResult, McpError> {
        let jobs = match (args.cmds, args.jobs) {
            (Some(cmds), None) => cmds
                .into_iter()
                .enumerate()
                .map(|(i, cmd)| BatchJobArgs {
                    id: format!("job_{i}"),
                    cmd,
                    cwd: None,
                    timeout_ms: None,
                    after: Vec::new(),
                    after_any: Vec::new(),
                    inputs: Default::default(),
                })
                .collect(),
            (None, Some(jobs)) => jobs,
            _ => {
                return Err(McpError::invalid_params(
                    "supply exactly one of cmds or jobs",
                    None,
                ))
            }
        };
        let requests = jobs
            .into_iter()
            .map(|job| JobRequest {
                id: job.id,
                run: RunRequest {
                    cmd: job.cmd,
                    cwd: job.cwd.or_else(|| args.cwd.clone()).map(PathBuf::from),
                    timeout_ms: job.timeout_ms.or(args.timeout_ms),
                    max_output_bytes: args.max_output_bytes,
                },
                after: job.after,
                after_any: job.after_any,
                inputs: job.inputs,
            })
            .collect();
        let concurrency = args
            .max_concurrency
            .unwrap_or_else(|| std::thread::available_parallelism().map_or(1, |n| n.get().min(32)));
        let plan = Plan::validate(&self.workspace, requests, concurrency)
            .map_err(|e| McpError::invalid_params(e, None))?;
        let omitted: std::collections::HashSet<_> = args.omit_stdout.into_iter().collect();
        if omitted
            .iter()
            .any(|id| !plan.jobs.iter().any(|job| &job.id == id))
        {
            return Err(McpError::invalid_params("unknown omit_stdout job", None));
        }
        let fail_fast = args.fail_fast.unwrap_or(false);
        let results = self
            .execute(ctx, move |cancel| plan.execute(&cancel, fail_fast))
            .await?;
        let failed = results.iter().any(|job| match &job.outcome {
            crate::batch::JobOutcome::Completed { result } => !result.success(),
            crate::batch::JobOutcome::Skipped { .. } => true,
        });
        if failed || omitted.is_empty() {
            return json_result(&results, failed);
        }
        // Never suppress a failed, truncated or lossy stream. Preserve all
        // other fields and distinguish omission from actual empty output.
        let rows: Vec<_> = results
            .into_iter()
            .map(|mut job| {
                let omit = match &mut job.outcome {
                    crate::batch::JobOutcome::Completed { result }
                        if omitted.contains(&job.id)
                            && result.success()
                            && !result.stdout.truncated
                            && !result.stdout.lossy_utf8 =>
                    {
                        result.stdout.text.clear();
                        true
                    }
                    _ => false,
                };
                let mut row = serde_json::to_value(job)?;
                if omit {
                    let stdout = &mut row["result"]["stdout"];
                    if let Some(fields) = stdout.as_object_mut() {
                        fields.remove("text");
                    }
                    stdout["omitted"] = true.into();
                }
                Ok::<_, serde_json::Error>(row)
            })
            .collect::<Result<_, _>>()
            .map_err(|e| McpError::internal_error(e.to_string(), None))?;
        json_result(&rows, failed)
    }
}

#[tool_handler(router = self.tool_router)]
impl ServerHandler for Mcp {
    fn get_info(&self) -> ServerConfig {
        ServerConfig::new(ServerCapabilities::builder().enable_tools().build())
            .with_instructions("Agent execution backend. Results are JSON text with explicit outcomes and capture metadata. cwd confinement is not a filesystem sandbox.")
    }
}

/// Observe transport EOF without implementing or intercepting MCP framing.
/// rmcp may drain in-flight requests before waiting() completes, so EOF must
/// cancel owned processes before awaiting that drain.
struct EofReader<R> {
    inner: R,
    eof: Arc<Notify>,
}
impl<R: tokio::io::AsyncRead + Unpin> tokio::io::AsyncRead for EofReader<R> {
    fn poll_read(
        mut self: std::pin::Pin<&mut Self>,
        cx: &mut std::task::Context<'_>,
        buf: &mut tokio::io::ReadBuf<'_>,
    ) -> std::task::Poll<std::io::Result<()>> {
        let before = buf.filled().len();
        let capacity = buf.remaining();
        let result = std::pin::Pin::new(&mut self.inner).poll_read(cx, buf);
        if matches!(result, std::task::Poll::Ready(Err(_)))
            || (matches!(result, std::task::Poll::Ready(Ok(())))
                && capacity > 0
                && buf.filled().len() == before)
        {
            self.eof.notify_one();
        }
        result
    }
}

/// Serve until transport shutdown, then cancel and join all owned blocking work.
/// At most eight run/run_batch requests execute concurrently; each batch may
/// contain up to 32 concurrent processes. This is not a global process cap.
/// Joining one-shot/batch workers has no artificial deadline: an uninterruptible
/// kernel wait can delay shutdown indefinitely rather than falsely report cleanup.
pub async fn serve(root: PathBuf) -> anyhow::Result<()> {
    let workspace = Workspace::new(&root).map_err(anyhow::Error::msg)?;
    let active = Arc::new(Active::default());
    let sessions = Arc::new(crate::sessions::Sessions::default());
    let server = Mcp::new(workspace, active.clone(), sessions.clone());
    // Install signal streams before starting the transport so initialization is covered too.
    let mut interrupt = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::interrupt())?;
    let mut terminate = tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())?;
    let eof = Arc::new(Notify::new());
    let (stdin, stdout) = rmcp::transport::stdio();
    let transport = (
        EofReader {
            inner: stdin,
            eof: eof.clone(),
        },
        stdout,
    );
    let service = tokio::select! {
        service = server.serve(transport) => service?,
        _ = interrupt.recv() => return Ok(()),
        _ = terminate.recv() => return Ok(()),
    };
    let transport_cancel = service.cancellation_token();
    let waiting = service.waiting();
    tokio::pin!(waiting);
    let result = tokio::select! {
        result = &mut waiting => Some(result),
        _ = eof.notified() => None,
        _ = interrupt.recv() => None,
        _ = terminate.recv() => None,
    };
    // Close registration and cancel all workers while simultaneously draining sessions.
    let cleanup_sessions = tokio::task::spawn_blocking(move || sessions.shutdown_all());
    active.shutdown().await;
    let detached = cleanup_sessions.await?;
    transport_cancel.cancel();
    if let Some(result) = result {
        result?;
    } else {
        waiting.await?;
    }
    anyhow::ensure!(
        detached == 0,
        "{detached} session workers exceeded shutdown deadline"
    );
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn artifact_encoding_and_preflight() {
        for (raw, encoded) in [
            (b"".as_slice(), ""),
            (b"f", "Zg=="),
            (b"fo", "Zm8="),
            (b"foo", "Zm9v"),
            (b"foobar", "Zm9vYmFy"),
            (&[255, 0, 128], "/wCA"),
        ] {
            assert_eq!(base64(raw), encoded);
        }
        assert!(validate_transport_cap(0).is_err());
        assert!(validate_transport_cap(crate::spill::TRANSPORT_MAX_BYTES).is_ok());
        assert!(validate_transport_cap(crate::spill::TRANSPORT_MAX_BYTES + 1).is_err());
        assert!(validate_artifact_id("").is_err());
        assert!(validate_artifact_id(&"x".repeat(crate::spill::MAX_HANDLE_BYTES + 1)).is_err());
        let args: RunArgs = serde_json::from_str(r#"{"cmd":"true"}"#).unwrap();
        assert_eq!(args.max_spill_bytes, None);
        assert!(
            serde_json::from_str::<ArtifactReleaseArgs>(r#"{"id":"x","max_bytes":1}"#).is_err()
        );
    }
    #[test]
    fn execution_admission_is_bounded_and_recovers() {
        let active = Arc::new(Active::default());
        let guards: Vec<_> = (0..MAX_ACTIVE_REQUESTS)
            .map(|_| active.register(Cancellation::default()).unwrap())
            .collect();
        assert!(active.register(Cancellation::default()).is_err());
        drop(guards);
        assert!(active.register(Cancellation::default()).is_ok());
        active.state.lock().unwrap().next = u64::MAX;
        assert!(active.register(Cancellation::default()).is_err());
    }
}
