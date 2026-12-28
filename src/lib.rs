//! Execution, batch, session and file contracts for Praxis Anything.
#[cfg(unix)]
pub mod artifact;
#[cfg(unix)]
pub mod atomic;
pub mod batch;
#[cfg(unix)]
mod bounded_text;
pub mod client_config;
#[cfg(unix)]
pub mod compact;
#[cfg(unix)]
pub mod content_digest;
pub mod contract;
pub mod doctor;
#[cfg(unix)]
pub mod document;
#[cfg(unix)]
mod document_markdown;
#[cfg(unix)]
pub mod first_match;
pub mod jsonl;
#[cfg(unix)]
pub mod mcp;
#[cfg(unix)]
pub mod outline;
#[cfg(unix)]
pub mod process;
pub mod readiness;
#[cfg(unix)]
pub mod route;
#[cfg(unix)]
pub mod sessions;
pub mod shell_hook;
#[cfg(unix)]
pub mod slice;
#[cfg(unix)]
pub mod spill;
#[cfg(unix)]
pub mod stats;
#[cfg(unix)]
pub mod text_search;
