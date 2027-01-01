//! Live typing into the active application and voice commands. With the "live" insertion mode the words
//! the engine commits are typed into the focused window as they arrive (a typing thread keeps the capture
//! loop free). The text in the user's application is kept equal to the text the window shows: when that
//! text changes behind what was typed — a correction of the last words, a command, the beam-4 final pass —
//! the part that differs is erased with Backspace and typed again, so nothing wrong stays behind. Voice
//! commands such as "new line" or "comma" are removed from the transcript and acted on; the user's own
//! spoken phrases are replaced by their written form; numbers can be written as digits or as words. A
//! command word in a place where it can only be the word itself ("three dots", "the period of…") stays a
//! word.
use crate::settings::Settings;
use enigo::{Direction, Enigo, Key, Keyboard, Settings as EnigoSettings};
use serde_json::Value;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::Arc;
use std::time::Duration;

/// What the typing thread does next. The jobs are the keys as they are pressed, in order: a test reads
/// them from the channel instead of a keyboard.
#[derive(Debug, PartialEq, Eq)]
enum Job {
    Text(String),
    Enter,
    Backspace(usize),
    /// answered through `ack`: everything sent before it has been typed
    Marker,
}

pub struct Live {
    tx: Sender<Job>,
    /// the typing thread's answer to a marker
    ack: Receiver<()>,
    /// set by the typing thread when it could not type (no input library, or an error)
    failed: Arc<AtomicBool>,
    /// the text typed so far: the transcript is compared with it to type only what is new
    typed: String,
    /// the characters the user's application received (a line break counts once)
    typed_chars: usize,
}

impl Live {
    /// Starts the typing thread (the insertion mode "live").
    pub fn start() -> Live {
        let (live, (rx, ack)) = Live::channel();
        let flag = live.failed.clone();
        std::thread::Builder::new()
            .name("talky-live-type".into())
            .spawn(move || type_jobs(rx, ack, flag))
            .expect("cannot start the typing thread");
        live
    }

    /// Waits until everything sent before has been typed. Called before a recording is declared over:
    /// the window may then come back to the front, and a key that arrived after that would land in
    /// Talky itself (a space on the focused record button starts another recording).
    pub fn wait(&mut self) {
        if self.tx.send(Job::Marker).is_ok() {
            let _ = self.ack.recv_timeout(Duration::from_secs(30));
        }
    }

    /// The typer without its thread: the jobs pile up in the returned channel.
    fn channel() -> (Live, (Receiver<Job>, Sender<()>)) {
        let (tx, rx) = mpsc::channel::<Job>();
        let (ack, answers) = mpsc::channel::<()>();
        (Live { tx, ack: answers, failed: Arc::new(AtomicBool::new(false)), typed: String::new(), typed_chars: 0 }, (rx, ack))
    }

    /// True once the typing thread could not type; the text is then inserted another way at the end.
    pub fn failed(&self) -> bool {
        self.failed.load(Ordering::SeqCst)
    }

    /// Makes the text of the user's application equal to `text`, key by key: what is new is typed; when
    /// the text changed behind the typed part (a correction, a command, the final pass, a language
    /// switch), what the two no longer share is erased with Backspace and typed again. A line break is
    /// the Enter key, whichever way it got into the text.
    pub fn type_new(&mut self, text: &str) {
        if !text.starts_with(&self.typed) {
            let common = text.chars().zip(self.typed.chars()).take_while(|(a, b)| a == b).count();
            let stale = self.typed_chars.saturating_sub(common);
            self.typed = self.typed.chars().take(common).collect();
            self.typed_chars = common;
            if stale > 0 {
                eprintln!("talky: live typing: {stale} typed characters changed behind the text");
                let _ = self.tx.send(Job::Backspace(stale));
            }
        }
        let mut chunk = String::new();
        for c in text[self.typed.len()..].chars() {
            self.typed.push(c);
            self.typed_chars += 1;
            if c == '\n' {
                if !chunk.is_empty() {
                    let _ = self.tx.send(Job::Text(std::mem::take(&mut chunk)));
                }
                let _ = self.tx.send(Job::Enter);
            } else {
                chunk.push(c);
            }
        }
        if !chunk.is_empty() {
            let _ = self.tx.send(Job::Text(chunk));
        }
    }
}

/// Presses the keys of the jobs until the channel closes; the first failure marks the typer as failed.
fn type_jobs(rx: Receiver<Job>, ack: Sender<()>, failed: Arc<AtomicBool>) {
    let mut input = match Enigo::new(&EnigoSettings::default()) {
        Ok(i) => i,
        Err(e) => {
            eprintln!("live typing is not available: {e}");
            failed.store(true, Ordering::SeqCst);
            return;
        }
    };
    while let Ok(job) = rx.recv() {
        let marker = matches!(job, Job::Marker);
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
            Job::Marker => Ok(()),
        };
        if let Err(e) = result {
            eprintln!("live typing: {e}");
            failed.store(true, Ordering::SeqCst);
        }
        if marker {
            let _ = ack.send(());
        }
        std::thread::sleep(Duration::from_millis(2));
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Cmd {
    Newline,
    Next,
    Comma,
    Period,
    Question,
    Exclamation,
    Colon,
    Clear,
}

/// What a recognised command means for the live typing: a key (Enter, Backspace…) or text to say instead.
#[derive(Clone, Debug, PartialEq)]
pub enum Act {
    /// a command spoken at `at` seconds into the recording
    Key(Cmd, f64),
    Said(String),
}

impl Act {
    pub fn cmd(&self) -> Option<Cmd> {
        match self {
            Act::Key(c, _) => Some(*c),
            Act::Said(_) => None,
        }
    }
}

impl Cmd {
    pub const ALL: [Cmd; 8] = [Cmd::Newline, Cmd::Next, Cmd::Comma, Cmd::Period, Cmd::Question, Cmd::Exclamation, Cmd::Colon, Cmd::Clear];

    pub fn key(self) -> &'static str {
        match self {
            Cmd::Newline => "newline",
            Cmd::Next => "next",
            Cmd::Comma => "comma",
            Cmd::Period => "period",
            Cmd::Question => "question",
            Cmd::Exclamation => "exclamation",
            Cmd::Colon => "colon",
            Cmd::Clear => "clear",
        }
    }

    /// The sign put on the previous word (none for the line commands and "clear").
    fn sign(self, lang: &str) -> Option<&'static str> {
        match (self, lang) {
            (Cmd::Comma, "fa") => Some("،"),
            (Cmd::Question, "fa") => Some("؟"),
            (Cmd::Comma, _) => Some(","),
            (Cmd::Period, _) => Some("."),
            (Cmd::Question, _) => Some("?"),
            (Cmd::Exclamation, _) => Some("!"),
            (Cmd::Colon, _) => Some(":"),
            _ => None,
        }
    }

}

/// The signs a recogniser writes at the end of a word: one that was said replaces them.
const SIGN_CHARS: [char; 9] = ['.', ',', '!', '?', ':', ';', '،', '…', '؛'];

/// The phrases of the session's language (English for any other), with the user's replacements.
pub struct Commands {
    lang: String,
    /// (normalised phrase, command), longer phrases first
    phrases: Vec<(String, Cmd)>,
    /// the user's own (normalised spoken phrase, written text), longer phrases first
    custom: Vec<(String, String)>,
}

fn defaults(lang: &str) -> Vec<(&'static str, Cmd)> {
    match lang {
        "fa" => vec![
            ("خط جدید", Cmd::Newline),
            ("سطر جدید", Cmd::Newline),
            ("پاراگراف جدید", Cmd::Next),
            ("ویرگول", Cmd::Comma),
            ("نقطه", Cmd::Period),
            ("علامت سوال", Cmd::Question),
            ("علامت تعجب", Cmd::Exclamation),
            ("دو نقطه", Cmd::Colon),
            ("پاک کن", Cmd::Clear),
            ("پاک کردن", Cmd::Clear),
            ("بعدی", Cmd::Next),
        ],
        "ru" => vec![
            ("новая строка", Cmd::Newline),
            ("с новой строки", Cmd::Newline),
            ("новый абзац", Cmd::Next),
            ("запятая", Cmd::Comma),
            ("точка", Cmd::Period),
            ("вопросительный знак", Cmd::Question),
            ("восклицательный знак", Cmd::Exclamation),
            ("двоеточие", Cmd::Colon),
            ("очистить", Cmd::Clear),
            ("стереть всё", Cmd::Clear),
            ("дальше", Cmd::Next),
        ],
        _ => vec![
            ("new line", Cmd::Newline),
            ("next line", Cmd::Newline),
            ("new paragraph", Cmd::Next),
            ("comma", Cmd::Comma),
            ("period", Cmd::Period),
            ("full stop", Cmd::Period),
            ("question mark", Cmd::Question),
            ("exclamation mark", Cmd::Exclamation),
            ("exclamation point", Cmd::Exclamation),
            ("colon", Cmd::Colon),
            ("clear", Cmd::Clear),
            ("clear all", Cmd::Clear),
            ("delete all", Cmd::Clear),
            ("next paragraph", Cmd::Next),
            ("next", Cmd::Next),
        ],
    }
}

/// Words after which a command word is the word itself: "say period", "the word comma", "in that period".
fn literal_before(lang: &str) -> &'static [&'static str] {
    match lang {
        "fa" => &[
            "بگو", "بگویید", "بنویس", "بنویسید", "یعنی", "کلمه", "واژه", "حرف", "علامت", "در", "از", "تا", "به", "بر", "با", "برای", "هر", "این", "همین", "همان", "آن",
            "چند", "چندین", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه", "ده", "بدون", "مثل", "مانند", "شامل",
        ],
        "ru" => &[
            "скажи", "скажите", "напиши", "напишите", "слово", "слова", "слова", "знак", "в", "во", "на", "до", "с", "со", "из", "к", "по", "за", "под", "над", "о", "об",
            "этот", "эта", "это", "этого", "тот", "та", "то", "каждый", "каждая", "без", "один", "одна", "одно", "два", "две", "три", "четыре", "пять",
        ],
        _ => &[
            "say", "said", "saying", "write", "type", "word", "term", "mark", "sign", "the", "a", "an", "this", "that", "these", "those", "my", "your", "his", "her",
            "its", "our", "their", "in", "on", "at", "of", "to", "from", "with", "per", "each", "every", "any", "some", "next", "last", "previous", "following",
            "without", "like", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
        ],
    }
}

/// Words that make "period" (точка, نقطه) the noun when they follow it: "three dots", "точка зрения".
fn literal_after_period(lang: &str) -> &'static [&'static str] {
    match lang {
        "fa" => &[
            "شروع", "پایان", "ضعف", "قوت", "نظر", "چین", "عطف", "مقابل", "برخورد", "تلاقی", "ملاقات", "بالا", "پایین", "صفر", "ایست", "توپ", "مرکز", "اوج", "ذوب",
            "جوش", "انجماد", "اشباع", "کور", "هدف", "وثوق", "امید", "میانی", "لرزه", "آبی", "سیاه", "قرمز", "سبز", "زرد", "سفید", "نارنجی", "بنفش",
            "صورتی", "خاکستری", "قهوه ای", "طلایی", "نقره ای",
        ],
        "ru" => &["зрения", "отсчета", "кипения", "замерзания", "плавления", "роста", "пересечения", "бифуркации", "опоры", "сборки", "возврата", "росы"],
        _ => &["of", "in", "at", "on", "for", "since", "during", "time", "table", "group", "dot", "dots", "end", "mark", "point"],
    }
}

/// Words after which a user's own phrase is meant as words ("say my email", "the word …").
const QUOTED_AFTER: &[&str] = &[
    "کلمه", "واژه", "بگو", "بگویید", "بنویس", "بنویسید", "حرف", "word", "say", "said", "write", "type", "слово", "слова", "скажи", "скажите", "напиши", "напишите",
];

/// Words after which "clear" is the word ("it is clear", "make it clear").
fn literal_before_clear(lang: &str) -> &'static [&'static str] {
    match lang {
        "fa" => &["را", "را کردن", "خیلی", "بسیار", " کاملا"],
        "ru" => &["это", "было", "быть", "очень", "совсем", "совершенно"],
        _ => &["is", "was", "were", "are", "it's", "its", "very", "too", "quite", "perfectly", "completely", "make", "made", "makes", "crystal", "not", "the", "a", "to", "and", "but", "or"],
    }
}

fn is_mark(text: &str) -> bool {
    text == "\n" || text == "\n\n"
}

/// Whether the word before a command leaves the command as the first word of the text (the recogniser's
/// own punctuation does not count: "… a test. new line" is the usual place to say a command).
fn starts_text(prev: &str) -> bool {
    is_mark(prev) || prev.is_empty()
}

fn text_of(w: &Value) -> &str {
    w["text"].as_str().unwrap_or("")
}

/// The first phrase of `list` that starts at word `i` (its length in words and its value).
fn phrase_at<'a, T>(list: &'a [(String, T)], texts: &[String], i: usize) -> Option<(usize, &'a T)> {
    for (phrase, value) in list {
        let k = phrase.split(' ').count();
        if i + k > texts.len() {
            continue;
        }
        if texts[i..i + k].join(" ") == *phrase {
            return Some((k, value));
        }
    }
    None
}

impl Commands {
    /// The built-in phrases of the language (when voice commands are on), minus the commands the user
    /// replaced, plus their phrases; and the user's own spoken phrases.
    pub fn for_lang(lang: &str, settings: &Settings) -> Commands {
        let mut list: Vec<(String, Cmd)> = Vec::new();
        if settings.voice_cmds {
            list.extend(
                defaults(lang)
                    .into_iter()
                    .filter(|(_, c)| !settings.voice_cmd_phrases.contains_key(c.key()))
                    .map(|(p, c)| (crate::library::norm(p), c)),
            );
            for (cmd, custom) in &settings.voice_cmd_phrases {
                let Some(c) = Cmd::ALL.into_iter().find(|c| c.key() == cmd) else { continue };
                for p in custom.split('|').map(|p| crate::library::norm(p.trim())).filter(|p| !p.is_empty()) {
                    list.push((p, c));
                }
            }
        }
        // longer phrases first, so "clear all" wins over "clear"
        list.sort_by(|a, b| b.0.len().cmp(&a.0.len()));
        let mut custom: Vec<(String, String)> = settings
            .spoken_phrases
            .iter()
            .filter(|(say, _)| !say.trim().is_empty())
            .map(|(say, write)| (crate::library::norm(say), write.clone()))
            .filter(|(say, _)| !say.is_empty())
            .collect();
        custom.sort_by(|a, b| b.0.len().cmp(&a.0.len()));
        Commands { lang: lang.to_string(), phrases: list, custom }
    }

    /// Whether the command found at word `i` (covering `k` words) is in a place where it means the command:
    /// not at the start of a sentence, not after a word that makes it a noun ("the period"), not a noun
    /// with a complement ("three dots"), and the line commands only at the end (or before a line break).
    fn is_command(&self, words: &[Value], texts: &[String], i: usize, k: usize, cmd: Cmd) -> bool {
        if i == 0 || starts_text(text_of(&words[i - 1])) {
            return false; // the first word of the text (or of a line) is a word
        }
        let before = &texts[i - 1];
        if cmd == Cmd::Clear {
            return !literal_before_clear(&self.lang).contains(&before.as_str());
        }
        if cmd == Cmd::Period {
            let after = texts.get(i + k).map(|s| s.as_str()).unwrap_or("");
            if literal_after_period(&self.lang).contains(&after) {
                return false;
            }
        }
        if literal_before(&self.lang).contains(&before.as_str()) || crate::numbers::is_number_word(&self.lang, before) {
            return false;
        }
        // a bare "next" before other words is the word ("next week"); "new line" and the other phrases can
        // come anywhere
        if cmd == Cmd::Next && k == 1 {
            return Self::at_a_break(words, i, k);
        }
        true
    }

    /// Whether a phrase of `k` words ending here is at the end of the text or before a line break.
    fn at_a_break(words: &[Value], i: usize, k: usize) -> bool {
        let next = words.get(i + k).map(text_of).unwrap_or("");
        i + k == words.len() || is_mark(next)
    }

    /// The command phrase spoken at word `i`, whatever the place (the position rules are `is_command`).
    fn phrase_cmd_at(&self, texts: &[String], i: usize) -> Option<(usize, Cmd)> {
        phrase_at(&self.phrases, texts, i).map(|(k, c)| (k, *c))
    }

    /// The command spoken at word `i`, if it means the command there.
    fn command_at(&self, words: &[Value], texts: &[String], i: usize) -> Option<(usize, Cmd)> {
        let (k, cmd) = self.phrase_cmd_at(texts, i)?;
        self.is_command(words, texts, i, k, cmd).then_some((k, cmd))
    }

    /// The user's phrase spoken at word `i` (the same position rules, so a phrase said as words stays).
    fn custom_at(&self, texts: &[String], i: usize) -> Option<(usize, String)> {
        let (k, written) = phrase_at(&self.custom, texts, i)?;
        if i == 0 {
            return Some((k, written.clone())); // a phrase of the user's own is welcome at the start of a sentence
        }
        let before = &texts[i - 1];
        if QUOTED_AFTER.contains(&before.as_str()) {
            return None; // "say …", "the word …": the phrase is spoken as words
        }
        Some((k, written.clone()))
    }

    /// Puts a command's result in place of the words `i..i+k`.
    fn put(words: &mut Vec<Value>, i: usize, k: usize, cmd: Cmd, lang: &str) {
        let now = words.get(i).and_then(|w| w["end"].as_f64()).unwrap_or(0.0);
        let mark = |t: &str| serde_json::json!({ "text": t, "start": now, "end": now, "join": true });
        match cmd {
            Cmd::Clear => {
                words.drain(..i + k);
            }
            Cmd::Newline | Cmd::Next => {
                words.splice(i..i + k, [mark(if cmd == Cmd::Newline { "\n" } else { "\n\n" })]);
            }
            _ => {
                // the sign goes on the word before the command (not on a line break); a sign the
                // recogniser already wrote there gives way to the one that was said
                let sign = cmd.sign(lang).unwrap_or(".");
                words.drain(i..i + k);
                let last = if i > 0 { words.get_mut(i - 1) } else { None };
                match last.filter(|w| !is_mark(text_of(w))) {
                    Some(last) => {
                        let t = text_of(last).to_string();
                        let bare = t.trim_end_matches(|c: char| SIGN_CHARS.contains(&c));
                        if bare.len() == t.len() || !bare.is_empty() {
                            last["text"] = Value::String(format!("{bare}{sign}"));
                        }
                    }
                    None => {
                        let already = i > 0 && words.get(i - 1).map(|w| text_of(w).ends_with(sign) || text_of(w) == sign).unwrap_or(false);
                        if !already {
                            words.insert(i, mark(sign));
                        }
                    }
                }
            }
        }
    }

    /// The words of a written phrase: its line breaks become marks, a leading sign joins the previous word.
    fn written_words(written: &str, now: f64) -> Vec<Value> {
        let mark = |t: &str| serde_json::json!({ "text": t, "start": now, "end": now, "join": true });
        let word = |t: &str| serde_json::json!({ "text": t, "start": now, "end": now });
        let mut out = Vec::new();
        let mut rest = written;
        while let Some(p) = rest.find('\n') {
            let (head, tail) = rest.split_at(p);
            if !head.is_empty() {
                out.push(word(head));
            }
            out.push(mark("\n"));
            rest = &tail[1..];
        }
        if !rest.is_empty() {
            out.push(word(rest));
        }
        out
    }

    /// Looks for commands at the end of the words (up to three in a row); each phrase is removed from
    /// `words` and its mark put in place (a line break, a paragraph break or a punctuation sign on the
    /// previous word; "clear" empties the words; a user's phrase becomes its written text). Returns the
    /// actions in the order they were spoken.
    pub fn apply(&self, words: &mut Vec<Value>) -> Vec<Act> {
        let mut found = Vec::new();
        while found.len() < 3 {
            match self.apply_once(words) {
                Some(a) => found.push(a),
                None => break,
            }
        }
        found
    }

    fn apply_once(&self, words: &mut Vec<Value>) -> Option<Act> {
        let texts: Vec<String> = words.iter().map(|w| crate::library::norm(text_of(w))).collect();
        let n = words.len();
        for cut in n.saturating_sub(8)..n {
            // the longest phrase wins, whether it is a command or one of the user's
            let command = self.command_at(words, &texts, cut).filter(|(k, _)| cut + k == n);
            let custom = self.custom_at(&texts, cut).filter(|(k, _)| cut + k == n);
            match (command, custom) {
                (Some((k, _cmd)), Some((ck, written))) if ck > k => {
                    let now = words[cut]["end"].as_f64().unwrap_or(0.0);
                    let repl = Self::written_words(&written, now);
                    let act = Act::Said(written);
                    self.replace(words, cut, ck, repl);
                    return Some(act);
                }
                (Some((k, cmd)), _) => {
                    let at = words[cut + k - 1]["end"].as_f64().unwrap_or(0.0);
                    Self::put(words, cut, k, cmd, &self.lang);
                    return Some(Act::Key(cmd, at));
                }
                (None, Some((ck, written))) => {
                    let now = words[cut]["end"].as_f64().unwrap_or(0.0);
                    let repl = Self::written_words(&written, now);
                    let act = Act::Said(written);
                    self.replace(words, cut, ck, repl);
                    return Some(act);
                }
                (None, None) => {}
            }
        }
        None
    }

    /// Puts the words of a written phrase in place of `k` spoken words at `i`; a leading sign joins the
    /// word before it ("wow" + "!!" → "wow!!").
    fn replace(&self, words: &mut Vec<Value>, i: usize, k: usize, mut repl: Vec<Value>) {
        let leading_sign = repl.first().map(|w| text_of(w).starts_with(|c: char| !c.is_alphanumeric())).unwrap_or(false);
        if leading_sign && i > 0 {
            if let Some(prev) = words.get_mut(i - 1) {
                let t = text_of(prev).to_string();
                if !is_mark(&t) {
                    let sign = text_of(&repl[0]).to_string();
                    if !t.ends_with(&sign) {
                        prev["text"] = Value::String(format!("{t}{sign}"));
                    }
                    repl.remove(0);
                }
            }
        }
        words.splice(i..i + k, repl);
    }

    /// The whole text at the end of a recording: commands and phrases anywhere (the same position rules),
    /// numbers as the setting says. Returns the commands, in order.
    pub fn apply_all(&self, numbers: &str, applied: &[(f64, Cmd)], words: &mut Vec<Value>) -> Vec<Cmd> {
        let mut found = Vec::new();
        let mut i = 0;
        while i < words.len() {
            let texts: Vec<String> = words.iter().map(|w| crate::library::norm(text_of(w))).collect();
            // a command that was acted on while speaking is one whatever its place (the final pass hears it again)
            let at = words[i]["start"].as_f64().unwrap_or(0.0);
            let command = self.phrase_cmd_at(&texts, i).filter(|(k, cmd)| {
                if applied.iter().any(|(t, c)| c == cmd && (*t - at).abs() < 1.5) {
                    return true;
                }
                self.is_command(words, &texts, i, *k, *cmd)
            });
            let custom = self.custom_at(&texts, i);
            match (command, custom) {
                (Some((k, _cmd)), Some((ck, written))) if ck > k => {
                    let now = words[i]["end"].as_f64().unwrap_or(0.0);
                    let repl = Self::written_words(&written, now);
                    let inserted = repl.len();
                    self.replace(words, i, ck, repl);
                    i += inserted;
                    continue;
                }
                (Some((k, cmd)), _) => {
                    Self::put(words, i, k, cmd, &self.lang);
                    found.push(cmd);
                    if cmd == Cmd::Clear {
                        i = 0;
                    }
                    continue;
                }
                (None, Some((ck, written))) => {
                    let now = words[i]["end"].as_f64().unwrap_or(0.0);
                    let repl = Self::written_words(&written, now);
                    let inserted = repl.len();
                    self.replace(words, i, ck, repl);
                    i += inserted;
                    continue;
                }
                (None, None) => {}
            }
            i += 1;
        }
        apply_numbers(&self.lang, numbers, words);
        found
    }
}

/// Latin and Cyrillic text starts its sentences with a capital letter: the first word and the one after a
/// sentence end. Scripts without letter case (Persian, Arabic, …) are left alone. Returns how many words
/// changed (none the second time: an upper-case letter is left as it is).
pub fn capitalize(lang: &str, words: &mut Vec<Value>) -> usize {
    let base = lang.split('-').next().unwrap_or("");
    if matches!(base, "fa" | "ar" | "he" | "ur" | "ps" | "sd" | "ckb" | "ug" | "yi" | "dv" | "ku" | "ku-Sorani") {
        return 0;
    }
    let mut changed = 0;
    let mut start = true;
    for w in words.iter_mut() {
        let Some(t) = w["text"].as_str().map(str::to_string) else { continue };
        if is_mark(&t) {
            start = true;
            continue;
        }
        let mut chars = t.chars();
        let Some(first) = chars.next() else { continue };
        if start && first.is_lowercase() {
            let up = first.to_uppercase().next().unwrap_or(first);
            w["text"] = Value::String(up.to_string() + chars.as_str());
            changed += 1;
        }
        start = t.ends_with(|c: char| ".!?…".contains(c));
    }
    changed
}

/// Writes the numbers of the text as the setting says: "digits" (twenty-three → 23) or "words" (23 →
/// twenty-three); anything else leaves them as recognised.
pub fn apply_numbers(lang: &str, numbers: &str, words: &mut Vec<Value>) {
    if numbers != "digits" && numbers != "words" {
        return;
    }
    let mut i = 0;
    while i < words.len() {
        let mut run: Vec<String> = Vec::new();
        let mut j = i;
        if numbers == "digits" {
            while j < words.len() {
                let t = text_of(&words[j]).to_string();
                let core = t.trim_end_matches(|c: char| !c.is_alphanumeric());
                // "بیست و سه", "twenty and three": the connector between two number words belongs to the run
                let connector = !run.is_empty() && core == if lang == "fa" { "و" } else { "and" };
                let next_is_number = words.get(j + 1).map(|w| crate::numbers::is_number_word(lang, text_of(w).trim_end_matches(|c: char| !c.is_alphanumeric()))).unwrap_or(false);
                if is_mark(&t) || !(crate::numbers::is_number_word(lang, core) || (connector && next_is_number)) {
                    break;
                }
                run.push(t);
                j += 1;
            }
        } else if j < words.len() {
            let t = text_of(&words[j]).to_string();
            if !t.is_empty() && t.chars().all(|c| c.is_ascii_digit() || ('۰'..='۹').contains(&c)) {
                run.push(t);
                j += 1;
            }
        }
        let mut plain = run;
        let replaced = if numbers == "digits" { crate::numbers::to_digits(lang, &mut plain) } else { crate::numbers::to_words(lang, &mut plain) };
        if replaced > 0 && plain.len() == 1 {
            let start = words[i]["start"].as_f64().unwrap_or(0.0);
            let end = words[j - 1]["end"].as_f64().unwrap_or(0.0);
            let join = words[i]["join"].as_bool().unwrap_or(false);
            words.splice(i..j, [serde_json::json!({ "text": plain[0], "start": start, "end": end, "join": join })]);
            i += 1;
        } else {
            i = j.max(i + 1);
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn w(t: &str) -> Value {
        serde_json::json!({ "text": t, "start": 0.0, "end": 1.0 })
    }

    fn settings(phrases: &[(&str, &str)]) -> Settings {
        let mut s = Settings::default();
        s.spoken_phrases = phrases.iter().map(|(a, b)| (a.to_string(), b.to_string())).collect();
        s
    }

    #[test]
    fn a_command_at_the_end_is_removed_and_marked() {
        let c = Commands::for_lang("fa", &Settings::default());
        let mut words = vec![w("سلام"), w("خط"), w("جدید،"), w("دنیا")];
        assert!(c.apply(&mut words).is_empty());
        let mut words = vec![w("سلام"), w("خط"), w("جدید،")];
        assert_eq!(c.apply(&mut words)[0].cmd(), Some(Cmd::Newline));
        assert_eq!(crate::recorder::words_text(&words), "سلام\n");
        let mut words = vec![w("hello"), w("world"), w("comma")];
        assert!(c.apply(&mut words).is_empty());
        let c = Commands::for_lang("en", &Settings::default());
        let mut words = vec![w("hello"), w("world"), w("comma")];
        assert_eq!(c.apply(&mut words)[0].cmd(), Some(Cmd::Comma));
        assert_eq!(crate::recorder::words_text(&words), "hello world,");
        let mut words = vec![w("one"), w("clear"), w("two")];
        assert!(c.apply(&mut words).is_empty(), "a command in the middle is text");
        let mut words = vec![w("one"), w("clear"), w("all")];
        assert_eq!(c.apply(&mut words)[0].cmd(), Some(Cmd::Clear));
        assert!(words.is_empty());
    }

    #[test]
    fn custom_phrases_replace_the_built_in_ones() {
        let mut s = Settings::default();
        s.voice_cmd_phrases.insert("period".into(), "dot|نقطه".into());
        let c = Commands::for_lang("en", &s);
        let mut words = vec![w("stop"), w("dot")];
        assert_eq!(c.apply(&mut words)[0].cmd(), Some(Cmd::Period));
        assert_eq!(crate::recorder::words_text(&words), "stop.");
        let mut words = vec![w("end"), w("period")];
        assert!(c.apply(&mut words).is_empty(), "the built-in phrase gave way to the custom one");
    }

    #[test]
    fn the_whole_text_gets_its_commands_where_they_are_commands() {
        let c = Commands::for_lang("fa", &Settings::default());
        let mut words = vec![w("سلام"), w("دنیا"), w("نقطه"), w("این"), w("یک"), w("تست"), w("است"), w("نقطه")];
        let found = c.apply_all("", &[], &mut words);
        assert_eq!(found, vec![Cmd::Period, Cmd::Period]);
        assert_eq!(crate::recorder::words_text(&words), "سلام دنیا. این یک تست است.");
        // the word itself: "three dots", "the starting point", at the start of a sentence
        let mut words = vec![w("سه"), w("نقطه"), w("بگذار"), w("و"), w("نقطه"), w("شروع"), w("را"), w("یادت"), w("باشد")];
        assert!(c.apply_all("", &[], &mut words).is_empty(), "dots and the starting point are words");
        assert_eq!(crate::recorder::words_text(&words), "سه نقطه بگذار و نقطه شروع را یادت باشد");
        let mut words = vec![w("بگو"), w("نقطه")];
        assert!(c.apply_all("", &[], &mut words).is_empty(), "\"say period\" is the word");
        let mut words = vec![w("نقطه")];
        assert!(c.apply_all("", &[], &mut words).is_empty(), "a lone command word at the very start is the word");
        // the recogniser's own full stop before the phrase: the command still counts
        let mut words = vec![w("این"), w("یک"), w("تست."), w("خط"), w("جدید"), w("ادامه")];
        assert_eq!(c.apply_all("", &[], &mut words), vec![Cmd::Newline]);
        assert_eq!(crate::recorder::words_text(&words), "این یک تست.\nادامه");
        // "the new line" in the middle is a word; "new line" said on its own is a command anywhere
        let mut words = vec![w("در"), w("سطر"), w("جدید"), w("برو"), w("خط"), w("جدید")];
        assert_eq!(c.apply_all("", &[], &mut words), vec![Cmd::Newline]);
        assert_eq!(crate::recorder::words_text(&words), "در سطر جدید برو\n");
        let mut words = vec![w("این"), w("یک"), w("تست"), w("است"), w("خط"), w("جدید"), w("ادامه")];
        assert_eq!(c.apply_all("", &[], &mut words), vec![Cmd::Newline]);
        assert_eq!(crate::recorder::words_text(&words), "این یک تست است\nادامه");
        // Persian signs
        let mut words = vec![w("چطور"), w("هستی"), w("علامت"), w("سوال"), w("خوبم"), w("ویرگول"), w("ممنون")];
        assert_eq!(c.apply_all("", &[], &mut words), vec![Cmd::Question, Cmd::Comma]);
        assert_eq!(crate::recorder::words_text(&words), "چطور هستی؟ خوبم، ممنون");
        // clear in the middle of the final text: everything before it goes
        let mut words = vec![w("اول"), w("پاک"), w("کن"), w("دوم")];
        assert_eq!(c.apply_all("", &[], &mut words), vec![Cmd::Clear]);
        assert_eq!(crate::recorder::words_text(&words), "دوم");
        // English: "one of them", "a period of time", "the comma" stay words
        let e = Commands::for_lang("en", &Settings::default());
        let mut words = vec![w("One"), w("of"), w("them"), w("period"), w("A"), w("period"), w("of"), w("time"), w("the"), w("comma"), w("stops"), w("it"), w("period")];
        assert_eq!(e.apply_all("", &[], &mut words), vec![Cmd::Period, Cmd::Period]);
        assert_eq!(crate::recorder::words_text(&words), "One of them. A period of time the comma stops it.");
        let mut words = vec![w("one"), w("of"), w("them"), w("new"), w("line"), w("next"), w("week")];
        assert_eq!(e.apply_all("", &[], &mut words), vec![Cmd::Newline], "\"new line\" said on its own is a command; \"next\" before other words stays a word");
        assert_eq!(crate::recorder::words_text(&words), "one of them\nnext week");
        // a sign the recogniser already wrote is not doubled
        let mut words = vec![w("Hello,"), w("world,"), w("comma")];
        e.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "Hello, world,");
        // the sign that was said replaces the one the recogniser guessed
        let mut words = vec![w("Second"), w("line"), w("here,"), w("period")];
        e.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "Second line here.");
        let mut words = vec![w("done..."), w("period"), w("Go"), w("on")];
        e.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "done. Go on");
        let mut words = vec![w("Really"), w("done."), w("question"), w("mark")];
        e.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "Really done?");
    }

    #[test]
    fn the_users_phrases_are_written_their_way() {
        let c = Commands::for_lang("fa", &settings(&[("علامت تعجب دو", "!!"), ("ایمیل من", "me@example.com"), ("سطر خالی", "x\n\ny")]));
        let mut words = vec![w("بفرست"), w("به"), w("ایمیل"), w("من"), w("لطفا")];
        let found = c.apply_all("", &[], &mut words);
        assert!(found.is_empty());
        assert_eq!(crate::recorder::words_text(&words), "بفرست به me@example.com لطفا");
        let mut words = vec![w("عالی"), w("بود"), w("علامت"), w("تعجب"), w("دو")];
        c.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "عالی بود!!");
        let mut words = vec![w("ایمیل"), w("من"), w("را"), w("نوشت")];
        c.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "me@example.com را نوشت", "a phrase of the user's own works at the start of a sentence too");
        let mut words = vec![w("بگو"), w("ایمیل"), w("من")];
        c.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "بگو ایمیل من", "\"say …\" keeps the words");
        let mut words = vec![w("بین"), w("سطر"), w("خالی"), w("بگذار")];
        c.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "بین x\n\ny بگذار");
    }

    #[test]
    fn sentences_start_with_a_capital_in_scripts_that_have_one() {
        let mut words = vec![w("hello"), w("world"), w("this"), w("is"), w("talky"), w("não"), w("é"), w("bom")];
        capitalize("pt", &mut words);
        assert_eq!(crate::recorder::words_text(&words), "Hello world this is talky não é bom");
        let mut words = vec![w("hello"), w("world."), w("second"), w("sentence?"), w("yes"), w("É"), w("grades")];
        capitalize("en", &mut words);
        assert_eq!(crate::recorder::words_text(&words), "Hello world. Second sentence? Yes É grades");
        let mut words = vec![w("привет"), w("мир."), w("как"), w("дела")];
        capitalize("ru", &mut words);
        assert_eq!(crate::recorder::words_text(&words), "Привет мир. Как дела");
        let mut words = vec![w("سلام"), w("دنیا")];
        capitalize("fa", &mut words);
        assert_eq!(crate::recorder::words_text(&words), "سلام دنیا", "no letter case in Persian: untouched");
        let mut words = vec![w("23"), w("books"), w("\n"), w("and"), w("5"), w("pens")];
        words[2] = serde_json::json!({ "text": "\n", "start": 0.0, "end": 0.0, "join": true });
        capitalize("en", &mut words);
        assert_eq!(crate::recorder::words_text(&words), "23 books\nAnd 5 pens", "a number does not start a sentence; the word after a break does");
    }

    #[test]
    fn numbers_follow_the_setting() {
        let c = Commands::for_lang("fa", &Settings::default());
        let mut words = vec![w("من"), w("بیست"), w("و"), w("سه"), w("کتاب"), w("دارم")];
        c.apply_all("digits", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "من ۲۳ کتاب دارم");
        let mut words = vec![w("من"), w("23"), w("کتاب"), w("دارم")];
        c.apply_all("words", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "من بیست و سه کتاب دارم");
        let mut words = vec![w("من"), w("23"), w("کتاب"), w("دارم")];
        c.apply_all("", &[], &mut words);
        assert_eq!(crate::recorder::words_text(&words), "من 23 کتاب دارم", "unchanged by default");
    }

    #[test]
    fn live_typing_types_only_what_is_new_and_erases_what_changed() {
        let (mut l, (_rx, _ack)) = Live::channel();
        l.type_new("hello");
        l.type_new("hello world");
        l.type_new("help me");
        assert_eq!(l.typed, "help me");
        assert_eq!(l.typed_chars, "help me".chars().count());
        l.type_new("");
        assert_eq!(l.typed_chars, 0, "\"clear\" empties the user's text too");
        l.type_new("fresh");
        assert_eq!(l.typed, "fresh");
    }

    #[test]
    fn live_typing_presses_the_keys_of_the_text_in_order() {
        // a correction of the last words: the stale part is erased, the new one typed
        let (mut l, (rx, _ack)) = Live::channel();
        l.type_new("I have twenty three books");
        l.type_new("I have 23 books");
        assert_eq!(drain(&rx), vec![Job::Text("I have twenty three books".into()), Job::Backspace("twenty three books".chars().count()), Job::Text("23 books".into())]);
        // a line break is Enter wherever it comes from: a command, a time mark, the user's phrase
        let (mut l, (rx, _ack)) = Live::channel();
        l.type_new("hello world\nsecond\n\n[12:30]\nthird");
        assert_eq!(drain(&rx), vec![Job::Text("hello world".into()), Job::Enter, Job::Text("second".into()), Job::Enter, Job::Enter, Job::Text("[12:30]".into()), Job::Enter, Job::Text("third".into())]);
        assert_eq!(l.typed_chars, "hello world\nsecond\n\n[12:30]\nthird".chars().count());
        // an erased line break counts as one character
        l.type_new("hello world\nsecond");
        assert_eq!(drain(&rx), vec![Job::Backspace("\n\n[12:30]\nthird".chars().count())]);
        assert_eq!(l.typed_chars, "hello world\nsecond".chars().count());
        // a change in the middle: everything after it is erased and typed again
        let (mut l, (rx, _ack)) = Live::channel();
        l.type_new("one two three four");
        l.type_new("one 2 three four five");
        assert_eq!(drain(&rx), vec![Job::Text("one two three four".into()), Job::Backspace("two three four".chars().count()), Job::Text("2 three four five".into())]);
        // Persian letters are characters, not bytes
        let (mut l, (rx, _ack)) = Live::channel();
        l.type_new("سلام دنیا");
        l.type_new("سلام دنیای خوب");
        assert_eq!(drain(&rx), vec![Job::Text("سلام دنیا".into()), Job::Text("ی خوب".into())]);
    }

    fn drain(rx: &Receiver<Job>) -> Vec<Job> {
        let mut out = Vec::new();
        while let Ok(j) = rx.try_recv() {
            out.push(j);
        }
        out
    }

    #[test]
    fn capitals_are_counted_once() {
        let mut words = vec![w("hello"), w("world."), w("second")];
        assert_eq!(capitalize("en", &mut words), 2);
        assert_eq!(capitalize("en", &mut words), 0);
        assert_eq!(crate::recorder::words_text(&words), "Hello world. Second");
    }
}
