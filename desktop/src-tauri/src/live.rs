//! Live typing into the active application and voice commands. With the "live" insertion mode the words
//! the engine commits are typed into the focused window as they arrive (a typing thread keeps the capture
//! loop free); voice commands such as "new line" or "comma" are removed from the transcript and acted on.
use crate::settings::Settings;
use enigo::{Direction, Enigo, Key, Keyboard, Settings as EnigoSettings};
use serde_json::Value;
use std::sync::mpsc::{self, Sender};
use std::time::Duration;

/// What the typing thread does next.
enum Job {
    Text(String),
    Enter,
    Backspace(usize),
}

pub struct Live {
    tx: Sender<Job>,
    /// the text typed so far (characters): the transcript is compared with it to type only what is new
    typed: String,
    typed_chars: usize,
}

impl Live {
    /// Starts the typing thread (the insertion mode "live").
    pub fn start() -> Live {
        let (tx, rx) = mpsc::channel::<Job>();
        std::thread::Builder::new()
            .name("talky-live-type".into())
            .spawn(move || {
                let mut input = match Enigo::new(&EnigoSettings::default()) {
                    Ok(i) => i,
                    Err(e) => {
                        eprintln!("live typing is not available: {e}");
                        return;
                    }
                };
                while let Ok(job) = rx.recv() {
                    let result = match job {
                        Job::Text(t) => input.text(&t).map_err(|e| e.to_string()),
                        Job::Enter => input.key(Key::Return, Direction::Click).map_err(|e| e.to_string()),
                        Job::Backspace(n) => {
                            let mut r = Ok(());
                            for _ in 0..n.min(20_000) {
                                r = input.key(Key::Backspace, Direction::Click).map_err(|e| e.to_string());
                                if r.is_err() {
                                    break;
                                }
                            }
                            r
                        }
                    };
                    if let Err(e) = result {
                        eprintln!("live typing: {e}");
                    }
                    std::thread::sleep(Duration::from_millis(2));
                }
            })
            .expect("cannot start the typing thread");
        Live { tx, typed: String::new(), typed_chars: 0 }
    }

    /// Types the part of `text` that is new (line breaks excepted: the commands send Enter themselves).
    pub fn type_new(&mut self, text: &str) -> bool {
        if !text.starts_with(&self.typed) {
            // the text changed behind the typed part (a language switch): keep what the two share
            let common = text.chars().zip(self.typed.chars()).take_while(|(a, b)| a == b).count();
            self.typed = self.typed.chars().take(common).collect();
        }
        let new = text[self.typed.len()..].to_string();
        self.typed.push_str(&new);
        let mut chunk = String::new();
        for c in new.chars() {
            self.typed_chars += 1;
            // line breaks were sent as Enter by the command that made them
            if c == '\n' {
                if !chunk.is_empty() {
                    let _ = self.tx.send(Job::Text(std::mem::take(&mut chunk)));
                }
            } else {
                chunk.push(c);
            }
        }
        if !chunk.is_empty() {
            let _ = self.tx.send(Job::Text(chunk));
        }
        true
    }

    /// The text so far was cleared: everything typed in this session is removed with Backspace.
    pub fn clear(&mut self) {
        let n = self.typed_chars;
        self.typed.clear();
        self.typed_chars = 0;
        if n > 0 {
            let _ = self.tx.send(Job::Backspace(n));
        }
    }

    pub fn enter(&mut self) {
        self.typed.push('\n');
        self.typed_chars += 1;
        let _ = self.tx.send(Job::Enter);
    }

    pub fn text(&mut self, s: &str) {
        self.typed.push_str(s);
        self.typed_chars += s.chars().count();
        let _ = self.tx.send(Job::Text(s.to_string()));
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cmd {
    Newline,
    Comma,
    Period,
    Clear,
    Next,
}

impl Cmd {
    fn key(self) -> &'static str {
        match self {
            Cmd::Newline => "newline",
            Cmd::Comma => "comma",
            Cmd::Period => "period",
            Cmd::Clear => "clear",
            Cmd::Next => "next",
        }
    }
}

/// The phrases of the session's language (English for any other), with the user's replacements.
pub struct Commands {
    /// (normalised phrase, command)
    phrases: Vec<(String, Cmd)>,
}

fn defaults(lang: &str) -> Vec<(&'static str, Cmd)> {
    match lang {
        "fa" => vec![
            ("خط جدید", Cmd::Newline),
            ("سطر جدید", Cmd::Newline),
            ("ویرگول", Cmd::Comma),
            ("نقطه", Cmd::Period),
            ("پاک کن", Cmd::Clear),
            ("پاک کردن", Cmd::Clear),
            ("بعدی", Cmd::Next),
        ],
        "ru" => vec![
            ("новая строка", Cmd::Newline),
            ("с новой строки", Cmd::Newline),
            ("запятая", Cmd::Comma),
            ("точка", Cmd::Period),
            ("очистить", Cmd::Clear),
            ("стереть всё", Cmd::Clear),
            ("дальше", Cmd::Next),
        ],
        _ => vec![
            ("new line", Cmd::Newline),
            ("next line", Cmd::Newline),
            ("comma", Cmd::Comma),
            ("period", Cmd::Period),
            ("full stop", Cmd::Period),
            ("clear", Cmd::Clear),
            ("clear all", Cmd::Clear),
            ("delete all", Cmd::Clear),
            ("next", Cmd::Next),
        ],
    }
}

impl Commands {
    /// The built-in phrases of the language, minus the commands the user replaced, plus their phrases.
    pub fn for_lang(lang: &str, settings: &Settings) -> Commands {
        let mut list: Vec<(String, Cmd)> = defaults(lang)
            .into_iter()
            .filter(|(_, c)| !settings.voice_cmd_phrases.contains_key(c.key()))
            .map(|(p, c)| (crate::library::norm(p), c))
            .collect();
        for (cmd, custom) in &settings.voice_cmd_phrases {
            let Some(c) = [Cmd::Newline, Cmd::Comma, Cmd::Period, Cmd::Clear, Cmd::Next].into_iter().find(|c| c.key() == cmd) else { continue };
            for p in custom.split('|').map(|p| crate::library::norm(p.trim())).filter(|p| !p.is_empty()) {
                list.push((p, c));
            }
        }
        // longer phrases first, so "clear all" wins over "clear"
        list.sort_by(|a, b| b.0.len().cmp(&a.0.len()));
        Commands { phrases: list }
    }

    /// Looks for commands at the end of the words (up to three in a row); each phrase is removed from
    /// `words` and its mark put in place (a line break, a paragraph break or a punctuation sign on the
    /// previous word; "clear" empties the words). Returns the commands in the order they were spoken.
    pub fn apply(&self, words: &mut Vec<Value>) -> Vec<Cmd> {
        let mut found = Vec::new();
        while found.len() < 3 {
            match self.apply_once(words) {
                Some(c) => found.push(c),
                None => break,
            }
        }
        found
    }

    fn apply_once(&self, words: &mut Vec<Value>) -> Option<Cmd> {
        let texts: Vec<String> = words.iter().map(|w| crate::library::norm(w["text"].as_str().unwrap_or(""))).collect();
        let n = words.len();
        for (phrase, cmd) in &self.phrases {
            // the phrase must cover the last words: find where it starts
            for cut in n.saturating_sub(8)..=n {
                let joined = texts[cut..].join(" ");
                if joined != *phrase {
                    continue;
                }
                let now = words.last().and_then(|w| w["end"].as_f64()).unwrap_or(0.0);
                let mark = |t: &str| serde_json::json!({ "text": t, "start": now, "end": now, "join": true });
                words.truncate(cut);
                match cmd {
                    Cmd::Clear => words.clear(),
                    Cmd::Newline => words.push(mark("\n")),
                    Cmd::Next => words.push(mark("\n\n")),
                    Cmd::Comma | Cmd::Period => {
                        let sign = if *cmd == Cmd::Comma { "," } else { "." };
                        if let Some(last) = words.last_mut() {
                            let t = last["text"].as_str().unwrap_or("");
                            if t != "\n" && t != "\n\n" && !t.ends_with(sign) {
                                last["text"] = Value::String(format!("{t}{sign}"));
                            }
                        }
                    }
                }
                return Some(*cmd);
            }
        }
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn w(t: &str) -> Value {
        serde_json::json!({ "text": t, "start": 0.0, "end": 1.0 })
    }

    #[test]
    fn a_command_at_the_end_is_removed_and_marked() {
        let c = Commands::for_lang("fa", &Settings::default());
        let mut words = vec![w("سلام"), w("خط"), w("جدید،"), w("دنیا")];
        assert!(c.apply(&mut words).is_empty());
        let mut words = vec![w("سلام"), w("خط"), w("جدید،")];
        assert_eq!(c.apply(&mut words), vec![Cmd::Newline]);
        assert_eq!(crate::recorder::words_text(&words), "سلام\n");
        let mut words = vec![w("hello"), w("world"), w("comma")];
        assert!(c.apply(&mut words).is_empty());
        let c = Commands::for_lang("en", &Settings::default());
        assert_eq!(c.apply(&mut words), vec![Cmd::Comma]);
        assert_eq!(crate::recorder::words_text(&words), "hello world,");
        let mut words = vec![w("one"), w("clear"), w("two")];
        assert!(c.apply(&mut words).is_empty(), "a command in the middle is text");
        let mut words = vec![w("one"), w("clear"), w("all")];
        assert_eq!(c.apply(&mut words), vec![Cmd::Clear]);
        assert!(words.is_empty());
    }

    #[test]
    fn custom_phrases_replace_the_built_in_ones() {
        let mut s = Settings::default();
        s.voice_cmd_phrases.insert("period".into(), "dot|نقطه".into());
        let c = Commands::for_lang("en", &s);
        let mut words = vec![w("stop"), w("dot")];
        assert_eq!(c.apply(&mut words), vec![Cmd::Period]);
        assert_eq!(crate::recorder::words_text(&words), "stop.");
        let mut words = vec![w("end"), w("period")];
        assert!(c.apply(&mut words).is_empty(), "the built-in phrase gave way to the custom one");
    }

    #[test]
    fn live_typing_types_only_what_is_new() {
        let mut l = Live::start();
        assert!(l.type_new("hello"));
        assert!(l.type_new("hello world"));
        assert!(l.type_new("help me"), "the text changed behind the typed part: only the difference is typed");
        assert_eq!(l.typed, "help me");
        l.clear();
        assert!(l.type_new("fresh"));
    }
}
