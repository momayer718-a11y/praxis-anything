//! Read-only evidence routing for explicitly scoped requests. No shell source,
//! model inference, hidden retry, or automatic promotion of partial results.
use crate::{
    bounded_text::{json_len, open, Options},
    first_match, jsonl,
};
use serde::Deserialize;
use serde_json::{json, Value};
use std::{collections::HashSet, io::Read, path::Path};

mod candidates;
pub use candidates::project_candidates;

const MIB: usize = 1024 * 1024;
const JSON_LIMIT: usize = 4 * MIB;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ArrayCount {
    array: String,
    pointer: String,
    equals: Value,
}

#[derive(Debug, Deserialize)]
#[serde(tag = "op", rename_all = "snake_case", deny_unknown_fields)]
pub enum Need {
    Read {},
    First {
        literal: String,
    },
    Json {
        #[serde(default)]
        fields: Vec<String>,
        count: Option<ArrayCount>,
    },
    JsonlCount {
        pointer: String,
        equals: Value,
    },
}

fn check_pointer(p: &str) -> Result<(), String> {
    if p.len() > 4096 || !jsonl::valid_pointer(p) {
        return Err("invalid JSON pointer".into());
    }
    Ok(())
}
fn reject(reason: &str, code: i32) -> (Value, i32) {
    // A deterministic data error is terminal. A limited scan is inconclusive.
    if code == 1 {
        (json!({"terminal":true,"error":reason}), code)
    } else {
        (json!({"complete":false,"reason":reason}), code)
    }
}

enum Document {
    Parsed(Value),
    TooLarge,
    Invalid,
}

fn document(path: &Path, options: &Options) -> Result<Document, String> {
    let mut buf = Vec::new();
    open(path, options, "route")?
        .take(JSON_LIMIT as u64 + 1)
        .read_to_end(&mut buf)
        .map_err(|e| e.to_string())?;
    if buf.len() > JSON_LIMIT {
        return Ok(Document::TooLarge);
    }
    Ok(match serde_json::from_slice(&buf) {
        Ok(doc) => Document::Parsed(doc),
        Err(_) => Document::Invalid,
    })
}

/// A scoped overview returns all top-level scalar values and only the
/// pointers of containers. No partial lists and no guessed field names.
fn overview(path: &Path) -> Result<(Value, i32), String> {
    let defer = || reject("needs_query", 3);
    let Document::Parsed(Value::Object(root)) = document(path, &Options::default())? else {
        return Ok(defer());
    };
    if root.len() > 16 {
        return Ok(defer());
    }
    let mut fields = serde_json::Map::new();
    let mut containers = Vec::new();
    for (key, value) in root {
        if key.len() > 128 || key.chars().any(char::is_control) {
            return Ok(defer());
        }
        let pointer = format!("/{}", key.replace('~', "~0").replace('/', "~1"));
        if value.is_array() || value.is_object() {
            containers.push(pointer);
        } else {
            if json_len(&value)? > 128 {
                return Ok(defer());
            }
            fields.insert(pointer, value);
        }
    }
    if fields.is_empty() {
        return Ok(defer());
    }
    containers.sort_unstable();
    let report = json!({
        "route":"overview", "complete":true, "scope":"top_level_scalars",
        "fields":fields, "containers":containers
    });
    if json_len(&report)? > 512 {
        return Ok(defer());
    }
    Ok((report, 0))
}

/// A host with permission to read the entire document can ask for a small
/// set of shallow scalar leaves. A completed sample only proves those paths.
#[derive(Default)]
struct Sample {
    fields: serde_json::Map<String, Value>,
    skipped: Vec<String>,
    partial_arrays: Vec<String>,
    visited: usize,
}

impl Sample {
    fn visit(&mut self, v: &Value, path: String, depth: usize) -> Result<bool, String> {
        self.visited += 1;
        if self.visited > 48 {
            return Ok(false);
        }
        match v {
            Value::Object(map) if depth < 3 => {
                if map.len() > 16 {
                    return Ok(false);
                }
                for (key, item) in map {
                    if key.len() > 128 || key.chars().any(char::is_control) {
                        return Ok(false);
                    }
                    let part = key.replace('~', "~0").replace('/', "~1");
                    if !self.visit(item, format!("{path}/{part}"), depth + 1)? {
                        return Ok(false);
                    }
                }
            }
            Value::Array(items) if depth < 3 => {
                for (i, item) in items.iter().take(2).enumerate() {
                    if !self.visit(item, format!("{path}/{i}"), depth + 1)? {
                        return Ok(false);
                    }
                }
                if items.len() > 2 {
                    self.partial_arrays.push(path);
                }
            }
            Value::Object(_) | Value::Array(_) => self.skipped.push(path),
            _ if json_len(v)? > 128 => self.skipped.push(path),
            _ => {
                self.fields.insert(path, v.clone());
            }
        }
        Ok(true)
    }
}

fn sample(path: &Path, budget: usize) -> Result<(Value, i32), String> {
    let defer = || reject("needs_query", 3);
    let Document::Parsed(doc @ Value::Object(_)) = document(path, &Options::default())? else {
        return Ok(defer());
    };
    let mut view = Sample::default();
    if !view.visit(&doc, String::new(), 0)? || view.fields.is_empty() {
        return Ok(defer());
    }
    view.skipped.sort_unstable();
    view.partial_arrays.sort_unstable();
    let report = json!({
        "route":"sample", "complete":true, "scope":"sampled_scalars",
        "fields":view.fields, "skipped":view.skipped, "partial_arrays":view.partial_arrays
    });
    if json_len(&report)? > budget.min(1024) {
        return Ok(defer());
    }
    Ok((report, 0))
}

/// The bound is for the complete serialized response, including the envelope.
/// For whole reads and JSON, read at most one byte over the data cap for
/// detecting a longer file. Never treat a clipped but parseable prefix as EOF.
pub fn resolve(path: &Path, need: Need, max_output_bytes: usize) -> Result<(Value, i32), String> {
    if !(512..=MIB).contains(&max_output_bytes) {
        return Err("response budget must be 512..=1048576 bytes".into());
    }
    let options = Options {
        max_output_bytes,
        ..Default::default()
    };
    let report = match need {
        Need::First { literal } => {
            let (v, rc) = first_match::read_file(path, &literal, &options)?;
            if rc != 0 {
                return Ok(reject(
                    v["stop_reason"].as_str().unwrap_or("scan_error"),
                    rc,
                ));
            }
            json!({"complete":true,"route":"first","match":v["match"]})
        }
        Need::JsonlCount { pointer, equals } => {
            check_pointer(&pointer)?;
            let v = jsonl::scan(
                open(path, &options, "route")?,
                &jsonl::Options {
                    operation: jsonl::Operation::Count,
                    filter: Some(jsonl::Match { pointer, equals }),
                    limit: 100_000,
                    max_output_bytes,
                    ..Default::default()
                },
            )?;
            if v["complete"] != true {
                let reason = v["error"]["kind"]
                    .as_str()
                    .or(v["stop_reason"].as_str())
                    .unwrap_or("incomplete");
                return Ok(reject(reason, if v["error"].is_null() { 3 } else { 1 }));
            }
            json!({"complete":true,"route":"stream","count":v["records_matched"]})
        }
        Need::Read {} => {
            let mut text = Vec::new();
            open(path, &options, "route")?
                .take(max_output_bytes as u64 + 1)
                .read_to_end(&mut text)
                .map_err(|e| e.to_string())?;
            if text.len() > max_output_bytes {
                return Ok(reject("output_limit", 3));
            }
            let Ok(text) = String::from_utf8(text) else {
                return Ok(reject("invalid_utf8", 1));
            };
            json!({"complete":true,"route":"inline","text":text})
        }
        Need::Json { fields, count } => {
            if fields.len() > 16
                || (fields.is_empty() && count.is_none())
                || fields.iter().collect::<HashSet<_>>().len() != fields.len()
            {
                return Err("require a count or up to 16 distinct pointers".into());
            }
            for field in &fields {
                check_pointer(field)?;
            }
            if let Some(c) = &count {
                check_pointer(&c.array)?;
                check_pointer(&c.pointer)?;
            }
            let doc = match document(path, &options)? {
                Document::Parsed(data) => data,
                Document::TooLarge => return Ok(reject("scan_limit", 3)),
                Document::Invalid => return Ok(reject("invalid_json", 1)),
            };
            let route = match (count.is_some(), fields.is_empty()) {
                (true, false) => "fused",
                (true, true) => "count",
                (false, _) => "project",
            };
            let mut report = json!({"complete":true,"route":route});
            // Check before cloning individually selected values. Overlapping
            // ancestor/descendant requests must not multiply unbounded output.
            let mut left = max_output_bytes;
            for field in fields {
                let Some(value) = doc.pointer(&field) else {
                    return Ok(reject("missing_field", 1));
                };
                let Some(remaining) = left.checked_sub(json_len(value)?) else {
                    return Ok(reject("output_limit", 3));
                };
                left = remaining;
                report["fields"][field] = value.clone();
            }
            if let Some(c) = count {
                let Some(rows) = doc.pointer(&c.array).and_then(Value::as_array) else {
                    return Ok(reject("expected_array", 1));
                };
                report["count"] = json!(rows
                    .iter()
                    .filter(|r| r.pointer(&c.pointer) == Some(&c.equals))
                    .count());
            }
            report
        }
    };
    if json_len(&report)? > max_output_bytes {
        return Ok(reject("output_limit", 3));
    }
    Ok((report, 0))
}

/// Treat hints as candidate evidence for an already authorized document.
/// Never use prompt text to choose a path or construct a shell expression.
pub fn prefetch(
    path: &Path,
    task: &str,
    allow_inline: bool,
    budget: usize,
) -> Result<(Value, i32), String> {
    prefetch_with_options(
        path,
        task,
        HintOptions {
            allow_inline,
            ..Default::default()
        },
        budget,
    )
}

/// Every form of implicit access requires explicit consent from the host.
#[derive(Debug, Default, Clone, Copy)]
pub struct HintOptions {
    pub allow_inline: bool,
    pub allow_names: bool,
    pub allow_small_json: bool,
    pub allow_overview: bool,
    pub allow_sample: bool,
}

/// Keep the original entry point valid when additional options are absent.
pub fn prefetch_with_options(
    path: &Path,
    task: &str,
    options: HintOptions,
    budget: usize,
) -> Result<(Value, i32), String> {
    if options.allow_overview && options.allow_sample {
        return Err("select only one unmarked JSON projection".into());
    }
    if task.is_empty() || task.len() > 16384 || !(512..=MIB).contains(&budget) {
        return Err("expected a nonempty hint up to 16 KiB and a 512..=1048576 byte budget".into());
    }
    let ext = path
        .extension()
        .and_then(|s| s.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    if options.allow_inline && matches!(ext.as_str(), "txt" | "md") {
        // The actual read is bounded too, even if the file grows after stat.
        if path.metadata().map_err(|e| e.to_string())?.len() <= 512 {
            return resolve(path, Need::Read {}, 512);
        }
        return Ok(reject("needs_query", 3));
    }
    if ext == "json" && !task.contains('`') {
        if let Some(need) = options.allow_names.then(|| named_fields(task)).flatten() {
            let (result, code) = resolve(path, need, budget)?;
            // A failed selection never broadens into a full read.
            if code == 0
                && result["fields"].as_object().is_some_and(|fields| {
                    !fields.is_empty() && fields.values().all(|v| !v.is_array() && !v.is_object())
                })
            {
                return Ok((result, 0));
            }
            return Ok(reject("needs_query", 3));
        }
        // A separate full-document grant is needed for an unrecognized task.
        // Bound the actual read, validate the complete document and keep the
        // entire serialized envelope under the same 512-byte limit.
        if !options.allow_small_json && !options.allow_overview && !options.allow_sample {
            return Ok(reject("needs_query", 3));
        }
        let size = path.metadata().map_err(|e| e.to_string())?.len();
        if (513..=JSON_LIMIT as u64).contains(&size) {
            if options.allow_sample {
                return sample(path, budget);
            }
            if options.allow_overview {
                return overview(path);
            }
        }
        if options.allow_small_json && size <= 512 {
            let (result, code) = resolve(path, Need::Read {}, 512)?;
            if code == 0
                && result["text"]
                    .as_str()
                    .and_then(|s| serde_json::from_str::<Value>(s).ok())
                    .is_some_and(|v| v.is_object() || v.is_array())
            {
                return Ok((result, 0));
            }
        }
        return Ok(reject("needs_query", 3));
    }
    let Some(need) = infer(&ext, task) else {
        return Ok(reject("needs_query", 3));
    };
    resolve(path, need, budget)
}

/// Low-recall grammar for optional, unquoted identifiers. Only a complete
/// request for named scalar values is eligible. No schema search, fuzzy
/// matching, alias expansion or use of answer keys as source selectors.
fn named_fields(task: &str) -> Option<Need> {
    fn name(s: &str) -> bool {
        (1..=128).contains(&s.len())
            && s.as_bytes()[0].is_ascii_alphabetic()
            && s.bytes().all(|c| c.is_ascii_alphanumeric() || c == b'_')
    }
    let mut body = task.trim().trim_end_matches(['。', '.']).trim_end();
    if let Some((question, format)) = body.split_once('{') {
        if !format.ends_with('}')
            || format[..format.len() - 1].contains(['{', '}'])
            || !format.trim_start().starts_with('"')
            || format.contains(['\n', '\r'])
        {
            return None;
        }
        let q = question.trim_end();
        body = [
            "只返回",
            "请返回",
            "返回",
            "格式为",
            "格式",
            "Return",
            "Output",
        ]
        .iter()
        .find_map(|s| q.strip_suffix(s))?
        .trim_end_matches([' ', '，', '。', '？', '?', '.']);
    }
    body = body.trim_end_matches([' ', '。', '？', '?', '.']);
    let before = body;
    for prefix in [
        "请",
        "帮我",
        "查看",
        "读取",
        "提取",
        "获取",
        "查询",
        "给出",
        "取",
        "Read ",
        "Get ",
        "Extract ",
        "Show ",
        "What is ",
        "What are ",
        "the ",
        "JSON ",
        "配置中",
        "顶层的",
        "顶层",
        "字段",
    ] {
        if let Some(t) = body.strip_prefix(prefix) {
            body = t.trim_start();
        }
    }
    for suffix in [
        "分别是什么",
        "是什么",
        "是多少",
        "是多大",
        "的值",
        "分别为多少",
        "为多少",
    ] {
        if let Some(t) = body.strip_suffix(suffix) {
            body = t.trim_end();
            break;
        }
    }
    if before == body || body.contains(['\n', '\r']) {
        return None;
    }
    let mut parent = None;
    for sep in ["对象中的", "对象里的", "对象的", "中的", "里的"] {
        if let Some((object, rest)) = body.split_once(sep) {
            let key = object.trim();
            if !name(key) {
                return None;
            }
            parent = Some(key);
            body = rest.trim();
            break;
        }
    }
    let list = body
        .replace(" and ", ",")
        .replace(['和', '与', '及', '、', '，'], ",");
    let mut fields = Vec::new();
    for raw in list.split(',') {
        let key = raw.trim();
        if !name(key) || fields.len() >= 6 {
            return None;
        }
        let path = match parent {
            Some(object) => format!("/{object}/{key}"),
            None => format!("/{key}"),
        };
        if fields.contains(&path) {
            return None;
        }
        fields.push(path);
    }
    Some(Need::Json {
        fields,
        count: None,
    })
}

fn infer(ext: &str, task: &str) -> Option<Need> {
    let pieces: Vec<_> = task.split('`').collect();
    if pieces.len() < 3 || pieces.len() % 2 == 0 || pieces.len() > 35 {
        return None;
    }
    let mut literals = pieces.iter().skip(1).step_by(2).copied();
    let context = pieces
        .iter()
        .step_by(2)
        .copied()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    let mentions = |terms: &[&str]| terms.iter().any(|s| context.contains(s));
    if mentions(&[
        "不是", "不等", "排除", "不要", "最后", "末次", " != ", "!=", " not ", "last ", "except ",
        "exclude ",
    ]) {
        return None;
    }
    if ext == "log" {
        let literal = literals.next()?;
        if literals.next().is_some()
            || literal.is_empty()
            || literal.contains(['\r', '\n'])
            || !mentions(&["首次", "第一条", "第一行", "首个", "first "])
        {
            return None;
        }
        return Some(Need::First {
            literal: literal.into(),
        });
    }
    if !matches!(ext, "json" | "jsonl" | "ndjson") {
        return None;
    }
    let mut fields = Vec::new();
    let mut predicate = None;
    for selector in literals {
        if !selector.starts_with('/') || selector.len() > 4096 || selector.contains(['\r', '\n']) {
            return None;
        }
        if let Some((pointer, value)) = selector.split_once(" == ") {
            if predicate.is_some() {
                return None;
            }
            let equals: Value = serde_json::from_str(value).ok()?;
            if equals.is_array() || equals.is_object() {
                return None;
            }
            predicate = Some((pointer, equals));
        } else {
            if selector.contains(['*', '='])
                || !jsonl::valid_pointer(selector)
                || fields.iter().any(|s| s == selector)
            {
                return None;
            }
            fields.push(selector.to_owned());
        }
    }
    let wants_count = mentions(&["统计", "计数", "总数", "多少", "count ", "how many "]);
    if wants_count != predicate.is_some() || fields.len() > 16 {
        return None;
    }
    if ext != "json" {
        let (pointer, equals) = predicate?;
        if !fields.is_empty() || pointer.contains('*') || !jsonl::valid_pointer(pointer) {
            return None;
        }
        return Some(Need::JsonlCount {
            pointer: pointer.into(),
            equals,
        });
    }
    let count = if let Some((pointer, equals)) = predicate {
        let (array, leaf) = pointer.split_once("/*/")?;
        if array.contains('*') || leaf.contains('*') || !jsonl::valid_pointer(pointer) {
            return None;
        }
        Some(ArrayCount {
            array: array.into(),
            pointer: format!("/{leaf}"),
            equals,
        })
    } else {
        None
    };
    Some(Need::Json { fields, count })
}
