//! JSON output, written by hand (no serde): tiny, and byte-for-byte the shape of tinyasr's own C API
//! (`tinyasr_session_push` / `tinyasr_file_next`), so a host parses both the same way.
//!
//! - Events: `[{"type":"commit","words":[...]}, {"type":"partial","open":[...],"tail":[...]},
//!   {"type":"eou","at":3.10,"p":0.930}, {"type":"replace","words":[...]}]`
//! - A word: `{"text":"Hello,","start":0.52,"end":0.90}`, plus `"join":true` only when it is written without a space
//!   before it (Khmer syllables, Chinese characters, tinypar's `"\n"` / `"\n\n"` line breaks).
//! - Times have two decimals, probabilities three.

/// The events as a JSON array (the text `tc_session_push` / `tc_session_finish` return).
pub fn events_json(events: &[tinyasr::Event]) -> String {
    let mut o = String::from("[");
    for (i, e) in events.iter().enumerate() {
        if i > 0 {
            o.push(',');
        }
        match e {
            tinyasr::Event::Commit(w) => {
                o.push_str("{\"type\":\"commit\",\"words\":");
                words(w, &mut o);
                o.push('}');
            }
            tinyasr::Event::Replace(w) => {
                o.push_str("{\"type\":\"replace\",\"words\":");
                words(w, &mut o);
                o.push('}');
            }
            tinyasr::Event::Partial { open, tail } => {
                o.push_str("{\"type\":\"partial\",\"open\":");
                words(open, &mut o);
                o.push_str(",\"tail\":");
                words(tail, &mut o);
                o.push('}');
            }
            tinyasr::Event::Eou { at, p } => {
                o.push_str("{\"type\":\"eou\",\"at\":");
                push_fixed(&mut o, *at, 2);
                o.push_str(",\"p\":");
                push_fixed(&mut o, *p, 3);
                o.push('}');
            }
        }
    }
    o.push(']');
    o
}

/// Words as a JSON array (the text `tc_transcribe_file` returns).
pub fn words_json(ws: &[tinyasr::Word]) -> String {
    let mut o = String::new();
    words(ws, &mut o);
    o
}

/// A JSON array of strings: `["en","ru","uk"]`.
pub fn strings_json<S: AsRef<str>>(items: &[S]) -> String {
    let mut o = String::from("[");
    for (i, s) in items.iter().enumerate() {
        if i > 0 {
            o.push(',');
        }
        escape(s.as_ref(), &mut o);
    }
    o.push(']');
    o
}

/// `s` as a JSON string literal (with its quotes), appended to `o`: `"` and `\` are escaped, `\n` as `\n`, every other
/// control character below 0x20 as `\u00XX`; everything else (UTF-8 included) is written as is.
pub fn escape(s: &str, o: &mut String) {
    o.push('"');
    for c in s.chars() {
        match c {
            '"' => o.push_str("\\\""),
            '\\' => o.push_str("\\\\"),
            '\n' => o.push_str("\\n"),
            c if (c as u32) < 0x20 => {
                const HEX: &[u8; 16] = b"0123456789abcdef";
                let v = c as usize;
                o.push_str("\\u00");
                o.push(HEX[(v >> 4) & 15] as char);
                o.push(HEX[v & 15] as char);
            }
            c => o.push(c),
        }
    }
    o.push('"');
}

fn words(ws: &[tinyasr::Word], o: &mut String) {
    o.push('[');
    for (i, w) in ws.iter().enumerate() {
        if i > 0 {
            o.push(',');
        }
        o.push_str("{\"text\":");
        escape(&w.text, o);
        o.push_str(",\"start\":");
        push_fixed(o, w.start, 2);
        o.push_str(",\"end\":");
        push_fixed(o, w.end, 2);
        o.push_str(if w.join { ",\"join\":true}" } else { "}" });
    }
    o.push(']');
}

/// `v` with `dp` (2 or 3) decimals, rounded half away from zero; a value that is not finite is written as 0.
fn push_fixed(o: &mut String, v: f32, dp: u32) {
    if !v.is_finite() {
        o.push_str(if dp == 3 { "0.000" } else { "0.00" });
        return;
    }
    let scale = if dp == 3 { 1000.0f64 } else { 100.0f64 };
    let mut n = v as f64 * scale;
    if n < 0.0 {
        o.push('-');
        n = -n;
    }
    let scaled = (n + 0.5) as u64;
    let div = if dp == 3 { 1000 } else { 100 };
    push_u64(o, scaled / div);
    o.push('.');
    let frac = scaled % div;
    if dp == 3 {
        o.push((b'0' + (frac / 100) as u8) as char);
        o.push((b'0' + ((frac / 10) % 10) as u8) as char);
        o.push((b'0' + (frac % 10) as u8) as char);
    } else {
        o.push((b'0' + (frac / 10) as u8) as char);
        o.push((b'0' + (frac % 10) as u8) as char);
    }
}

fn push_u64(o: &mut String, mut n: u64) {
    let mut buf = [0u8; 20];
    let mut i = 20;
    loop {
        i -= 1;
        buf[i] = b'0' + (n % 10) as u8;
        n /= 10;
        if n == 0 {
            break;
        }
    }
    for &b in &buf[i..] {
        o.push(b as char);
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use tinyasr::{Event, Word};

    #[test]
    fn events_match_the_tinyasr_c_api_text() {
        let ev = [
            Event::Commit(vec![Word { text: "hi\t\"\\\n".into(), start: 0.0, end: 1.236, join: true }]),
            Event::Eou { at: 12.344, p: 0.9876 },
        ];
        assert_eq!(
            events_json(&ev),
            r#"[{"type":"commit","words":[{"text":"hi\u0009\"\\\n","start":0.00,"end":1.24,"join":true}]},{"type":"eou","at":12.34,"p":0.988}]"#
        );
    }

    #[test]
    fn every_event_type_and_a_plain_word() {
        let w = |t: &str, s: f32, e: f32| Word { text: t.into(), start: s, end: e, join: false };
        let ev = [
            Event::Partial { open: vec![w("Hello,", 0.52, 0.9), w("world.", 0.9, 1.25)], tail: vec![] },
            Event::Commit(vec![w("Hello,", 0.52, 0.9), w("world.", 0.9, 1.25)]),
            Event::Replace(vec![Word { text: "\n\n".into(), start: 1.25, end: 1.25, join: true }]),
        ];
        assert_eq!(
            events_json(&ev),
            r#"[{"type":"partial","open":[{"text":"Hello,","start":0.52,"end":0.90},{"text":"world.","start":0.90,"end":1.25}],"tail":[]},{"type":"commit","words":[{"text":"Hello,","start":0.52,"end":0.90},{"text":"world.","start":0.90,"end":1.25}]},{"type":"replace","words":[{"text":"\n\n","start":1.25,"end":1.25,"join":true}]}]"#
        );
        assert_eq!(words_json(&[]), "[]");
    }

    #[test]
    fn escaping_and_numbers() {
        let mut o = String::new();
        escape("a\u{1f}\u{7f}é\n\"\\", &mut o);
        // 0x1f is a control character (escaped); 0x7f is not; UTF-8 and the two-character escapes go through as is
        assert_eq!(o, "\"a\\u001f\u{7f}é\\n\\\"\\\\\"");
        assert_eq!(strings_json(&["en", "ru", "uk"]), r#"["en","ru","uk"]"#);
        assert_eq!(strings_json(&["a\"b"]), r#"["a\"b"]"#);
        let mut o = String::new();
        push_fixed(&mut o, f32::NAN, 2);
        push_fixed(&mut o, -0.005, 3);
        push_fixed(&mut o, 0.9999, 2);
        push_fixed(&mut o, 123.456, 2);
        assert_eq!(o, "0.00-0.0051.00123.46");
    }
}
