//! A small JSON reader for the tests, the same as `talky-core`'s (`core/talky-core/tests/support/mod.rs`): the core writes
//! JSON by hand, and these checks read it the way the Kotlin app does with `org.json`.

#[derive(Debug, Clone, PartialEq)]
pub enum J {
    Null,
    Bool(bool),
    Num(f64),
    Str(String),
    Arr(Vec<J>),
    Obj(Vec<(String, J)>),
}

impl J {
    pub fn get(&self, key: &str) -> Option<&J> {
        match self {
            J::Obj(m) => m.iter().find(|(k, _)| k == key).map(|(_, v)| v),
            _ => None,
        }
    }

    pub fn as_str(&self) -> &str {
        match self {
            J::Str(s) => s,
            other => panic!("not a string: {other:?}"),
        }
    }

    pub fn as_num(&self) -> f64 {
        match self {
            J::Num(n) => *n,
            other => panic!("not a number: {other:?}"),
        }
    }
}

/// Parses a JSON document; panics on anything malformed (that is the test).
pub fn parse(s: &str) -> J {
    let b = s.as_bytes();
    let mut i = 0;
    let v = value(b, &mut i);
    ws(b, &mut i);
    assert_eq!(i, b.len(), "trailing bytes after the JSON");
    v
}

fn ws(b: &[u8], i: &mut usize) {
    while *i < b.len() && matches!(b[*i], b' ' | b'\t' | b'\n' | b'\r') {
        *i += 1;
    }
}

fn expect(b: &[u8], i: &mut usize, word: &[u8]) {
    assert_eq!(&b[*i..*i + word.len()], word, "bad JSON at {i}");
    *i += word.len();
}

fn value(b: &[u8], i: &mut usize) -> J {
    ws(b, i);
    match b.get(*i).copied().unwrap_or(0) {
        b'[' => {
            *i += 1;
            let mut a = Vec::new();
            ws(b, i);
            if b[*i] == b']' {
                *i += 1;
                return J::Arr(a);
            }
            loop {
                a.push(value(b, i));
                ws(b, i);
                match b[*i] {
                    b',' => *i += 1,
                    b']' => {
                        *i += 1;
                        return J::Arr(a);
                    }
                    c => panic!("bad JSON at {i}: {c}"),
                }
            }
        }
        b'{' => {
            *i += 1;
            let mut m = Vec::new();
            ws(b, i);
            if b[*i] == b'}' {
                *i += 1;
                return J::Obj(m);
            }
            loop {
                ws(b, i);
                let k = string(b, i);
                ws(b, i);
                assert_eq!(b[*i], b':');
                *i += 1;
                m.push((k, value(b, i)));
                ws(b, i);
                match b[*i] {
                    b',' => *i += 1,
                    b'}' => {
                        *i += 1;
                        return J::Obj(m);
                    }
                    c => panic!("bad JSON at {i}: {c}"),
                }
            }
        }
        b'"' => J::Str(string(b, i)),
        b't' => {
            expect(b, i, b"true");
            J::Bool(true)
        }
        b'f' => {
            expect(b, i, b"false");
            J::Bool(false)
        }
        b'n' => {
            expect(b, i, b"null");
            J::Null
        }
        _ => {
            let start = *i;
            while *i < b.len() && matches!(b[*i], b'-' | b'+' | b'.' | b'e' | b'E' | b'0'..=b'9') {
                *i += 1;
            }
            J::Num(std::str::from_utf8(&b[start..*i]).unwrap().parse().unwrap())
        }
    }
}

fn string(b: &[u8], i: &mut usize) -> String {
    assert_eq!(b[*i], b'"');
    *i += 1;
    let mut out = Vec::new();
    loop {
        let c = b[*i];
        if c == b'"' {
            *i += 1;
            break;
        }
        if c != b'\\' {
            out.push(c);
            *i += 1;
            continue;
        }
        *i += 1;
        let e = b[*i];
        *i += 1;
        match e {
            b'"' => out.push(b'"'),
            b'\\' => out.push(b'\\'),
            b'/' => out.push(b'/'),
            b'n' => out.push(b'\n'),
            b't' => out.push(b'\t'),
            b'r' => out.push(b'\r'),
            b'b' => out.push(8),
            b'f' => out.push(12),
            b'u' => {
                let mut cp = u32::from_str_radix(std::str::from_utf8(&b[*i..*i + 4]).unwrap(), 16).unwrap();
                *i += 4;
                if (0xD800..0xDC00).contains(&cp) {
                    expect(b, i, b"\\u");
                    let lo = u32::from_str_radix(std::str::from_utf8(&b[*i..*i + 4]).unwrap(), 16).unwrap();
                    *i += 4;
                    cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                }
                let mut buf = [0u8; 4];
                out.extend_from_slice(char::from_u32(cp).unwrap_or('\u{FFFD}').encode_utf8(&mut buf).as_bytes());
            }
            c => panic!("bad escape {c}"),
        }
    }
    String::from_utf8(out).unwrap()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn reads_what_the_core_writes() {
        let j = parse(r#"{"type":"partial","open":[{"text":"a\"b\\c\n\u0009é😀","start":0.52,"end":0.90,"join":true}],"tail":[]}"#);
        assert_eq!(j.get("type"), Some(&J::Str("partial".into())));
        let open = j.get("open").unwrap();
        let word = match open {
            J::Arr(a) => &a[0],
            other => panic!("{other:?}"),
        };
        assert_eq!(word.get("text").unwrap().as_str(), "a\"b\\c\n\té😀");
        assert_eq!(word.get("start").unwrap().as_num(), 0.52);
        assert_eq!(word.get("join"), Some(&J::Bool(true)));
        assert_eq!(parse("[]"), J::Arr(vec![]));
        assert_eq!(parse(" [1, -2.5e1, true, null] "), J::Arr(vec![J::Num(1.0), J::Num(-25.0), J::Bool(true), J::Null]));
        assert_eq!(parse(r#"["en","ru"]"#), J::Arr(vec![J::Str("en".into()), J::Str("ru".into())]));
    }
}
