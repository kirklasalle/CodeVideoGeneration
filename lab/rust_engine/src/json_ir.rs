//! Zero-crate recursive-descent JSON parser and typed Canonical Scene IR loader.

use std::collections::HashMap;

#[allow(dead_code)]
#[derive(Debug, Clone)]
pub enum JsonValue {
    Null,
    Bool(bool),
    Number(f64),
    Str(String),
    Array(Vec<JsonValue>),
    Object(HashMap<String, JsonValue>),
}

impl JsonValue {
    fn as_str(&self) -> Option<&str> {
        match self {
            Self::Str(s) => Some(s.as_str()),
            _ => None,
        }
    }

    fn as_f64(&self) -> Option<f64> {
        match self {
            Self::Number(n) => Some(*n),
            _ => None,
        }
    }

    fn as_array(&self) -> Option<&[JsonValue]> {
        match self {
            Self::Array(a) => Some(a.as_slice()),
            _ => None,
        }
    }

    fn as_object(&self) -> Option<&HashMap<String, JsonValue>> {
        match self {
            Self::Object(o) => Some(o),
            _ => None,
        }
    }

    fn get(&self, key: &str) -> Option<&JsonValue> {
        self.as_object()?.get(key)
    }
}

const MAX_DEPTH: usize = 64;

struct Parser<'a> {
    input: &'a str,
    bytes: &'a [u8],
    pos: usize,
    depth: usize,
}

impl<'a> Parser<'a> {
    fn new(input: &'a str) -> Self {
        Self {
            input,
            bytes: input.as_bytes(),
            pos: 0,
            depth: 0,
        }
    }

    fn skip_ws(&mut self) {
        while self.pos < self.bytes.len() {
            match self.bytes[self.pos] {
                b' ' | b'\t' | b'\r' | b'\n' => self.pos += 1,
                _ => break,
            }
        }
    }

    fn peek(&self) -> Option<u8> {
        self.bytes.get(self.pos).copied()
    }

    fn expect(&mut self, ch: u8) -> Result<(), String> {
        if self.peek() == Some(ch) {
            self.pos += 1;
            Ok(())
        } else {
            Err(format!("expected '{}' at byte {}", ch as char, self.pos))
        }
    }

    fn parse_value(&mut self) -> Result<JsonValue, String> {
        self.skip_ws();
        match self.peek() {
            Some(b'{') => self.parse_object(),
            Some(b'[') => self.parse_array(),
            Some(b'"') => self.parse_string().map(JsonValue::Str),
            Some(b't') => self.parse_literal(b"true", JsonValue::Bool(true)),
            Some(b'f') => self.parse_literal(b"false", JsonValue::Bool(false)),
            Some(b'n') => self.parse_literal(b"null", JsonValue::Null),
            Some(b'-') | Some(b'0'..=b'9') => self.parse_number(),
            Some(c) => Err(format!("unexpected byte '{}' at {}", c as char, self.pos)),
            None => Err("unexpected EOF".to_string()),
        }
    }

    fn parse_literal(&mut self, lit: &[u8], val: JsonValue) -> Result<JsonValue, String> {
        if self.bytes.get(self.pos..self.pos + lit.len()) == Some(lit) {
            self.pos += lit.len();
            Ok(val)
        } else {
            Err(format!("invalid literal at byte {}", self.pos))
        }
    }

    fn parse_hex4(&mut self) -> Result<u32, String> {
        let hex_bytes = self
            .bytes
            .get(self.pos..self.pos + 4)
            .ok_or_else(|| "short \\u escape".to_string())?;
        let hex_str = std::str::from_utf8(hex_bytes)
            .map_err(|_| "invalid utf8 in \\u escape".to_string())?;
        let code = u32::from_str_radix(hex_str, 16)
            .map_err(|_| "invalid hex in \\u escape".to_string())?;
        self.pos += 4;
        Ok(code)
    }

    fn parse_string(&mut self) -> Result<String, String> {
        self.expect(b'"')?;
        let mut out = String::new();
        while self.pos < self.bytes.len() {
            let b = self.bytes[self.pos];
            self.pos += 1;
            match b {
                b'"' => return Ok(out),
                0x00..=0x1F => {
                    return Err(format!("unescaped control byte 0x{b:02X} at {}", self.pos - 1));
                }
                b'\\' => {
                    if self.pos >= self.bytes.len() {
                        return Err("unterminated escape".to_string());
                    }
                    let esc = self.bytes[self.pos];
                    self.pos += 1;
                    match esc {
                        b'"' => out.push('"'),
                        b'\\' => out.push('\\'),
                        b'/' => out.push('/'),
                        b'b' => out.push('\u{0008}'),
                        b'f' => out.push('\u{000C}'),
                        b'n' => out.push('\n'),
                        b'r' => out.push('\r'),
                        b't' => out.push('\t'),
                        b'u' => {
                            let code = self.parse_hex4()?;
                            if (0xD800..=0xDBFF).contains(&code) {
                                // High surrogate: require matching low surrogate
                                if self.bytes.get(self.pos..self.pos + 2) != Some(b"\\u") {
                                    return Err("unpaired UTF-16 high surrogate".to_string());
                                }
                                self.pos += 2;
                                let low = self.parse_hex4()?;
                                if !(0xDC00..=0xDFFF).contains(&low) {
                                    return Err("invalid UTF-16 low surrogate".to_string());
                                }
                                let scalar = 0x10000 + (((code - 0xD800) << 10) | (low - 0xDC00));
                                out.push(char::from_u32(scalar).unwrap_or('?'));
                            } else if (0xDC00..=0xDFFF).contains(&code) {
                                return Err("unpaired UTF-16 low surrogate".to_string());
                            } else if let Some(ch) = char::from_u32(code) {
                                out.push(ch);
                            } else {
                                return Err("invalid Unicode scalar in \\u escape".to_string());
                            }
                        }
                        other => return Err(format!("invalid escape '\\{}'", other as char)),
                    }
                }
                c if c < 0x80 => out.push(c as char),
                _ => {
                    // O(1) UTF-8 decode: self.input is already validated UTF-8
                    let start = self.pos - 1;
                    let ch = self.input[start..]
                        .chars()
                        .next()
                        .ok_or_else(|| "unexpected EOF".to_string())?;
                    out.push(ch);
                    self.pos = start + ch.len_utf8();
                }
            }
        }
        Err("unterminated string".to_string())
    }

    fn parse_number(&mut self) -> Result<JsonValue, String> {
        let start = self.pos;
        if self.peek() == Some(b'-') {
            self.pos += 1;
        }
        match self.peek() {
            Some(b'0') => {
                self.pos += 1;
                if matches!(self.peek(), Some(b'0'..=b'9')) {
                    return Err(format!("leading zero in number at byte {start}"));
                }
            }
            Some(b'1'..=b'9') => {
                self.pos += 1;
                while let Some(b'0'..=b'9') = self.peek() {
                    self.pos += 1;
                }
            }
            _ => return Err(format!("invalid number at byte {start}")),
        }
        if self.peek() == Some(b'.') {
            self.pos += 1;
            let frac_start = self.pos;
            while let Some(b'0'..=b'9') = self.peek() {
                self.pos += 1;
            }
            if self.pos == frac_start {
                return Err(format!("missing fraction digits at byte {start}"));
            }
        }
        if matches!(self.peek(), Some(b'e') | Some(b'E')) {
            self.pos += 1;
            if matches!(self.peek(), Some(b'+') | Some(b'-')) {
                self.pos += 1;
            }
            let exp_start = self.pos;
            while let Some(b'0'..=b'9') = self.peek() {
                self.pos += 1;
            }
            if self.pos == exp_start {
                return Err(format!("missing exponent digits at byte {start}"));
            }
        }
        let s = &self.input[start..self.pos];
        let n = s
            .parse::<f64>()
            .map_err(|_| format!("invalid number '{s}'"))?;
        if !n.is_finite() {
            return Err(format!("non-finite number '{s}'"));
        }
        Ok(JsonValue::Number(n))
    }

    fn parse_array(&mut self) -> Result<JsonValue, String> {
        self.depth += 1;
        if self.depth > MAX_DEPTH {
            return Err(format!("JSON nesting depth exceeded {MAX_DEPTH}"));
        }
        self.expect(b'[')?;
        self.skip_ws();
        let mut items = Vec::new();
        if self.peek() == Some(b']') {
            self.pos += 1;
            self.depth -= 1;
            return Ok(JsonValue::Array(items));
        }
        loop {
            items.push(self.parse_value()?);
            self.skip_ws();
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b']') => {
                    self.pos += 1;
                    self.depth -= 1;
                    return Ok(JsonValue::Array(items));
                }
                _ => return Err(format!("expected ',' or ']' at byte {}", self.pos)),
            }
        }
    }

    fn parse_object(&mut self) -> Result<JsonValue, String> {
        self.depth += 1;
        if self.depth > MAX_DEPTH {
            return Err(format!("JSON nesting depth exceeded {MAX_DEPTH}"));
        }
        self.expect(b'{')?;
        self.skip_ws();
        let mut map = HashMap::new();
        if self.peek() == Some(b'}') {
            self.pos += 1;
            self.depth -= 1;
            return Ok(JsonValue::Object(map));
        }
        loop {
            self.skip_ws();
            let key = self.parse_string()?;
            self.skip_ws();
            self.expect(b':')?;
            let val = self.parse_value()?;
            map.insert(key, val);
            self.skip_ws();
            match self.peek() {
                Some(b',') => self.pos += 1,
                Some(b'}') => {
                    self.pos += 1;
                    self.depth -= 1;
                    return Ok(JsonValue::Object(map));
                }
                _ => return Err(format!("expected ',' or '}}' at byte {}", self.pos)),
            }
        }
    }
}

pub fn parse_json(input: &str) -> Result<JsonValue, String> {
    let mut p = Parser::new(input);
    let val = p.parse_value()?;
    p.skip_ws();
    if p.pos != p.bytes.len() {
        return Err(format!("trailing bytes at {}", p.pos));
    }
    Ok(val)
}

#[derive(Debug, Clone)]
pub struct MetricItem {
    pub label: String,
    pub value: String,
}

#[derive(Debug, Clone)]
pub struct BarItem {
    pub label: String,
    pub value: f64,
}

#[derive(Debug, Clone)]
pub struct ActIr {
    pub kind: String,
    pub title: String,
    pub subtitle: String,
    pub accent_rgb: (f32, f32, f32),
    pub source_path: Option<String>,
    pub metrics: Vec<MetricItem>,
    pub lines: Vec<String>,
    pub bars: Vec<BarItem>,
}

#[derive(Debug, Clone)]
pub struct SceneIr {
    pub seed_value: u64,
    pub act_duration_s: f64,
    pub audio_mode: String,
    pub acts: Vec<ActIr>,
}

impl SceneIr {
    pub fn from_json_str(text: &str) -> Result<Self, String> {
        let root = parse_json(text)?;
        let seed_hex = root
            .get("seed_hash")
            .and_then(|v| v.as_str())
            .unwrap_or("0123456789abcdef");
        let seed_prefix: String = seed_hex.chars().take(16).collect();
        let seed_value = u64::from_str_radix(&seed_prefix, 16).unwrap_or(42);
        let raw_act_dur = root
            .get("act_duration_s")
            .and_then(|v| v.as_f64())
            .unwrap_or(2.4);
        if !raw_act_dur.is_finite() {
            return Err("Scene IR 'act_duration_s' must be finite".to_string());
        }
        let act_duration_s = raw_act_dur.clamp(0.5, 600.0);
        let audio_mode = root
            .get("audio_mode")
            .and_then(|v| v.as_str())
            .unwrap_or("mix")
            .to_string();

        let raw_acts = root
            .get("acts")
            .and_then(|v| v.as_array())
            .ok_or_else(|| "Scene IR missing 'acts' array".to_string())?;

        let mut acts = Vec::with_capacity(raw_acts.len());
        for raw_act in raw_acts {
            let kind = raw_act
                .get("kind")
                .and_then(|v| v.as_str())
                .unwrap_or("binary")
                .to_string();
            let title = raw_act
                .get("title")
                .and_then(|v| v.as_str())
                .unwrap_or("ARTIFACT")
                .to_string();
            let subtitle = raw_act
                .get("subtitle")
                .and_then(|v| v.as_str())
                .unwrap_or("")
                .to_string();
            let accent_rgb = match raw_act.get("accent_rgb").and_then(|v| v.as_array()) {
                Some(arr) if arr.len() == 3 => (
                    arr[0].as_f64().unwrap_or(0.24) as f32,
                    arr[1].as_f64().unwrap_or(0.76) as f32,
                    arr[2].as_f64().unwrap_or(0.99) as f32,
                ),
                _ => (0.24, 0.76, 0.99),
            };

            let mut metrics = Vec::new();
            if let Some(arr) = raw_act.get("metrics").and_then(|v| v.as_array()) {
                for m in arr {
                    if let (Some(l), Some(val)) = (
                        m.get("label").and_then(|v| v.as_str()),
                        m.get("value").and_then(|v| v.as_str()),
                    ) {
                        metrics.push(MetricItem {
                            label: l.to_string(),
                            value: val.to_string(),
                        });
                    }
                }
            }

            let mut lines = Vec::new();
            if let Some(arr) = raw_act.get("lines").and_then(|v| v.as_array()) {
                for s in arr {
                    if let Some(st) = s.as_str() {
                        lines.push(st.to_string());
                    }
                }
            }

            let mut bars = Vec::new();
            if let Some(arr) = raw_act.get("bars").and_then(|v| v.as_array()) {
                for b in arr {
                    if let (Some(l), Some(val)) = (
                        b.get("label").and_then(|v| v.as_str()),
                        b.get("value").and_then(|v| v.as_f64()),
                    ) {
                        bars.push(BarItem {
                            label: l.to_string(),
                            value: val,
                        });
                    }
                }
            }

            let source_path = raw_act
                .get("source_path")
                .and_then(|v| v.as_str())
                .map(|s| s.to_string());

            acts.push(ActIr {
                kind,
                title,
                subtitle,
                accent_rgb,
                source_path,
                metrics,
                lines,
                bars,
            });
        }

        if acts.is_empty() {
            return Err("Scene IR 'acts' array is empty".to_string());
        }
        Ok(Self {
            seed_value,
            act_duration_s,
            audio_mode,
            acts,
        })
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn rejects_deep_nesting() {
        let deep = format!("{}{}", "[".repeat(MAX_DEPTH + 10), "]".repeat(MAX_DEPTH + 10));
        assert!(parse_json(&deep).is_err());
    }

    #[test]
    fn decodes_utf16_surrogate_pair() {
        let val = parse_json(r#""\uD83D\uDE00""#).expect("valid surrogate pair");
        assert_eq!(val.as_str(), Some("😀"));
    }

    #[test]
    fn rejects_non_finite_and_bad_numbers() {
        assert!(parse_json("1e999").is_err());
        assert!(parse_json("01").is_err());
        assert!(parse_json("1.").is_err());
        assert!(parse_json("1e").is_err());
        assert!(parse_json("-").is_err());
    }

    #[test]
    fn rejects_unescaped_control_char() {
        assert!(parse_json("\"hello\nworld\"").is_err());
    }

    #[test]
    fn handles_non_ascii_seed_hash_safely() {
        let ir = SceneIr::from_json_str(
            r#"{"seed_hash":"abcdef01234567é89","act_duration_s":2.0,"acts":[{"kind":"overview","title":"T"}]}"#,
        )
        .expect("should not panic on multi-byte seed_hash");
        assert_eq!(ir.acts.len(), 1);
        assert_eq!(ir.seed_value, 42);
    }

    #[test]
    fn parses_valid_scene_ir() {
        let ir = SceneIr::from_json_str(
            r#"{"seed_hash":"deadbeef01234567","act_duration_s":3.0,"audio_mode":"passthrough","acts":[{"kind":"data","title":"Bench","source_path":"a.wav","bars":[{"label":"A","value":-4.5}]}]}"#,
        )
        .expect("valid IR");
        assert_eq!(ir.seed_value, 0xdead_beef_0123_4567);
        assert_eq!(ir.audio_mode, "passthrough");
        assert_eq!(ir.acts[0].source_path.as_deref(), Some("a.wav"));
        assert_eq!(ir.acts[0].bars[0].value, -4.5);
    }
}
