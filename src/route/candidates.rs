//! Explicit key projection, independent of natural-language parsing. This
//! requires a full document grant. A match is evidence only for its own path.
use super::{json_len, open, reject, Options, JSON_LIMIT, MIB};
use serde::{de, Deserialize, Deserializer};
use serde_json::{json, Map, Value};
use std::{collections::HashSet, fmt, io::Read, path::Path};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    keys: Vec<String>,
    #[serde(default, deserialize_with = "positive")]
    position: Option<usize>,
}

fn positive<'de, D: Deserializer<'de>>(de: D) -> Result<Option<usize>, D::Error> {
    match usize::deserialize(de)? {
        pos @ 1..=10000 => Ok(Some(pos)),
        _ => Err(de::Error::custom("expected one positive position")),
    }
}

impl Request {
    fn valid(&self) -> bool {
        (1..=32).contains(&self.keys.len())
            && self.keys.iter().collect::<HashSet<_>>().len() == self.keys.len()
            && self.keys.iter().all(|key| {
                (1..=128).contains(&key.len())
                    && key.starts_with(|c: char| c.is_alphabetic() || c == '_')
                    && key
                        .chars()
                        .all(|c| c.is_alphanumeric() || matches!(c, '_' | '-'))
            })
    }
}

// A duplicate member, including an escaped spelling of the same key, must
// not silently pick a winner. Apply this rule to the entire input tree.
struct Unique(Value);

impl<'de> Deserialize<'de> for Unique {
    fn deserialize<D: Deserializer<'de>>(input: D) -> Result<Self, D::Error> {
        struct Tree;
        impl<'de> de::Visitor<'de> for Tree {
            type Value = Unique;
            fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str("JSON with unique keys")
            }
            fn visit_map<A: de::MapAccess<'de>>(self, mut map: A) -> Result<Unique, A::Error> {
                let mut obj = Map::new();
                while let Some(k) = map.next_key::<String>()? {
                    if obj.contains_key(&k) {
                        return Err(de::Error::custom("duplicate object member"));
                    }
                    obj.insert(k, map.next_value::<Unique>()?.0);
                }
                Ok(Unique(Value::Object(obj)))
            }
            fn visit_seq<A: de::SeqAccess<'de>>(self, mut seq: A) -> Result<Unique, A::Error> {
                let mut items = Vec::new();
                while let Some(v) = seq.next_element::<Unique>()? {
                    items.push(v.0);
                }
                Ok(Unique(Value::Array(items)))
            }
            fn visit_bool<E>(self, v: bool) -> Result<Unique, E> {
                Ok(Unique(v.into()))
            }
            fn visit_i64<E>(self, v: i64) -> Result<Unique, E> {
                Ok(Unique(v.into()))
            }
            fn visit_u64<E>(self, v: u64) -> Result<Unique, E> {
                Ok(Unique(v.into()))
            }
            fn visit_f64<E>(self, v: f64) -> Result<Unique, E> {
                Ok(Unique(v.into()))
            }
            fn visit_str<E>(self, v: &str) -> Result<Unique, E> {
                Ok(Unique(v.into()))
            }
            fn visit_unit<E>(self) -> Result<Unique, E> {
                Ok(Unique(Value::Null))
            }
        }
        input.deserialize_any(Tree)
    }
}

#[derive(Default)]
struct View {
    fields: Map<String, Value>,
    leaves: HashSet<String>,
    visited: usize,
    used_array: bool,
}

impl View {
    // Visit only explicitly named object edges. A position applies to one
    // array in the whole projection. Avoid returning unrelated root fields
    // when the request concerns a particular array element.
    fn walk(
        &mut self,
        req: &Request,
        value: &Value,
        path: &str,
        depth: usize,
        indexed: bool,
    ) -> Option<()> {
        self.visited += 1;
        if self.visited > 64 || depth > 6 {
            return None;
        }
        match value {
            Value::Object(obj) => {
                for key in &req.keys {
                    if let Some(child) = obj.get(key) {
                        self.walk(req, child, &format!("{path}/{key}"), depth + 1, indexed)?;
                    }
                }
            }
            Value::Array(items) => {
                if self.used_array {
                    return None;
                }
                self.used_array = true;
                let i = req.position? - 1;
                self.walk(req, items.get(i)?, &format!("{path}/{i}"), depth + 1, true)?;
            }
            _ if req.position.is_some() && !indexed => (),
            _ => {
                let leaf = path.rsplit('/').next()?;
                if !self.leaves.insert(leaf.to_owned())
                    || self.fields.len() >= 6
                    || value.is_f64()
                    || json_len(value).ok()? > 128
                {
                    return None;
                }
                self.fields.insert(path.to_owned(), value.clone());
            }
        }
        Some(())
    }
}

/// Select short, exact named scalar candidates in one authorized JSON object.
/// The output scope cannot establish a complete answer or prove absence.
pub fn project_candidates(
    path: &Path,
    request: &str,
    budget: usize,
) -> Result<(Value, i32), String> {
    if request.len() > 16384 || !(512..=MIB).contains(&budget) {
        return Err("invalid candidate request size or response budget".into());
    }
    let req: Request = serde_json::from_str(request)
        .map_err(|_| "expected keys and an optional one-based position".to_owned())?;
    if !req.valid() {
        return Err("expected 1..32 distinct simple keys".into());
    }
    let mut buf = Vec::new();
    open(path, &Options::default(), "route")?
        .take(JSON_LIMIT as u64 + 1)
        .read_to_end(&mut buf)
        .map_err(|e| e.to_string())?;
    if buf.len() > JSON_LIMIT {
        return Ok(reject("scan_limit", 3));
    }
    let Ok(Unique(doc)) = serde_json::from_slice::<Unique>(&buf) else {
        return Ok(reject("invalid_json", 1));
    };
    let mut view = View::default();
    if !doc.is_object() || view.walk(&req, &doc, "", 0, false).is_none() || view.fields.is_empty() {
        return Ok(reject("needs_query", 3));
    }
    let out = json!({
        "route":"candidates", "complete":true, "scope":"named_scalars", "fields":view.fields
    });
    if json_len(&out)? > budget.min(1024) {
        return Ok(reject("output_limit", 3));
    }
    Ok((out, 0))
}
