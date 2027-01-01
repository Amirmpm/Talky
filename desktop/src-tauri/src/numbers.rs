//! Spoken numbers: "twenty-three" <-> 23, in Persian, English and Russian.
//!
//! The transcript's words (split on whitespace) go through [`to_digits`] or [`to_words`], so the user can
//! read numbers the way they prefer. The rule throughout is to be conservative: a run of words that is not
//! one plain number from 0 to 999,999,999 stays exactly as it was.
//!
//! * Words are only ever matched, never rewritten: a run becomes one token, with the punctuation of its
//!   first and last word kept in place («بیست و سه کتاب،» -> «۲۳ کتاب،»). Matching uses a normalised form
//!   (lower case, Persian Yeh and Ke unified, ZWNJ and hyphens read as spaces: «بیست‌وسه» is «بیست و سه»).
//! * Digits come out in the script of the language («۲۳» for Persian, "23" otherwise); `to_words` reads
//!   both scripts and leaves tokens with separators ("10:30", "3.5", "2026-01-01") alone.
//! * A lone "one" («یک», "one", «один» and its forms) is usually an article or a pronoun, so `to_digits`
//!   leaves it as a word unless it is part of a longer number («یکصد», «یک هزار», "one hundred").

const MAX: u64 = 999_999_999;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Lang {
    Fa,
    En,
    Ru,
}

impl Lang {
    /// "fa", "en" or "ru" (a region tag such as "fa-IR" is accepted); anything else is none of them.
    fn parse(code: &str) -> Option<Lang> {
        let base = code.trim().split(['-', '_']).next().unwrap_or("").to_ascii_lowercase();
        match base.as_str() {
            "fa" => Some(Lang::Fa),
            "en" => Some(Lang::En),
            "ru" => Some(Lang::Ru),
            _ => None,
        }
    }
}

/// One word of a number. The parser sees only these, so it is the same for the three languages.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Atom {
    Zero,
    /// 1..=9
    Unit(u64),
    /// 10..=19
    Teen(u64),
    /// 20, 30, .. 90
    Ten(u64),
    /// a hundreds word that takes no multiplier («دویست», «сто»)
    Hundreds(u64),
    /// «صد» and "hundred": alone (100) or after a unit («یک صد», "two hundred")
    Hundred,
    /// thousand, million, billion; the flag says it may stand for one («هزار», «тысяча»)
    Scale(u64, bool),
    /// «و» and "and", between the parts of a number
    Connective,
    /// English "a", only in front of "hundred" or a scale
    Article,
}

impl Atom {
    /// A word with a value or a scale of its own («و» and "a" only join other words).
    fn is_number(self) -> bool {
        !matches!(self, Atom::Connective | Atom::Article)
    }
}

/// The atom a word of the language's number lexicon stands for.
fn lexicon(lang: Lang, word: &str) -> Option<Atom> {
    match lang {
        Lang::Fa => match word {
            "صفر" => Some(Atom::Zero),
            "یک" => Some(Atom::Unit(1)),
            "دو" => Some(Atom::Unit(2)),
            "سه" => Some(Atom::Unit(3)),
            "چهار" => Some(Atom::Unit(4)),
            "پنج" => Some(Atom::Unit(5)),
            "شش" | "شیش" => Some(Atom::Unit(6)),
            "هفت" => Some(Atom::Unit(7)),
            "هشت" => Some(Atom::Unit(8)),
            "نه" => Some(Atom::Unit(9)),
            "ده" => Some(Atom::Teen(10)),
            "یازده" => Some(Atom::Teen(11)),
            "دوازده" => Some(Atom::Teen(12)),
            "سیزده" => Some(Atom::Teen(13)),
            "چهارده" => Some(Atom::Teen(14)),
            "پانزده" => Some(Atom::Teen(15)),
            "شانزده" => Some(Atom::Teen(16)),
            "هفده" => Some(Atom::Teen(17)),
            "هجده" => Some(Atom::Teen(18)),
            "نوزده" => Some(Atom::Teen(19)),
            "بیست" => Some(Atom::Ten(20)),
            "سی" => Some(Atom::Ten(30)),
            "چهل" => Some(Atom::Ten(40)),
            "پنجاه" => Some(Atom::Ten(50)),
            "شصت" => Some(Atom::Ten(60)),
            "هفتاد" => Some(Atom::Ten(70)),
            "هشتاد" => Some(Atom::Ten(80)),
            "نود" => Some(Atom::Ten(90)),
            "صد" => Some(Atom::Hundred),
            "یکصد" => Some(Atom::Hundreds(100)),
            "دویست" => Some(Atom::Hundreds(200)),
            "سیصد" => Some(Atom::Hundreds(300)),
            "چهارصد" => Some(Atom::Hundreds(400)),
            "پانصد" => Some(Atom::Hundreds(500)),
            "ششصد" => Some(Atom::Hundreds(600)),
            "هفتصد" => Some(Atom::Hundreds(700)),
            "هشتصد" => Some(Atom::Hundreds(800)),
            "نهصد" => Some(Atom::Hundreds(900)),
            "هزار" => Some(Atom::Scale(1_000, true)),
            "میلیون" => Some(Atom::Scale(1_000_000, true)),
            "میلیارد" => Some(Atom::Scale(1_000_000_000, true)),
            "و" => Some(Atom::Connective),
            _ => None,
        },
        Lang::En => match word {
            "zero" => Some(Atom::Zero),
            "one" => Some(Atom::Unit(1)),
            "two" => Some(Atom::Unit(2)),
            "three" => Some(Atom::Unit(3)),
            "four" => Some(Atom::Unit(4)),
            "five" => Some(Atom::Unit(5)),
            "six" => Some(Atom::Unit(6)),
            "seven" => Some(Atom::Unit(7)),
            "eight" => Some(Atom::Unit(8)),
            "nine" => Some(Atom::Unit(9)),
            "ten" => Some(Atom::Teen(10)),
            "eleven" => Some(Atom::Teen(11)),
            "twelve" => Some(Atom::Teen(12)),
            "thirteen" => Some(Atom::Teen(13)),
            "fourteen" => Some(Atom::Teen(14)),
            "fifteen" => Some(Atom::Teen(15)),
            "sixteen" => Some(Atom::Teen(16)),
            "seventeen" => Some(Atom::Teen(17)),
            "eighteen" => Some(Atom::Teen(18)),
            "nineteen" => Some(Atom::Teen(19)),
            "twenty" => Some(Atom::Ten(20)),
            "thirty" => Some(Atom::Ten(30)),
            "forty" => Some(Atom::Ten(40)),
            "fifty" => Some(Atom::Ten(50)),
            "sixty" => Some(Atom::Ten(60)),
            "seventy" => Some(Atom::Ten(70)),
            "eighty" => Some(Atom::Ten(80)),
            "ninety" => Some(Atom::Ten(90)),
            "hundred" => Some(Atom::Hundred),
            "thousand" => Some(Atom::Scale(1_000, true)),
            "million" => Some(Atom::Scale(1_000_000, true)),
            "billion" => Some(Atom::Scale(1_000_000_000, true)),
            "and" => Some(Atom::Connective),
            "a" => Some(Atom::Article),
            _ => None,
        },
        Lang::Ru => match word {
            "ноль" | "нуль" => Some(Atom::Zero),
            "один" | "одна" | "одно" | "одну" => Some(Atom::Unit(1)),
            "два" | "две" => Some(Atom::Unit(2)),
            "три" => Some(Atom::Unit(3)),
            "четыре" => Some(Atom::Unit(4)),
            "пять" => Some(Atom::Unit(5)),
            "шесть" => Some(Atom::Unit(6)),
            "семь" => Some(Atom::Unit(7)),
            "восемь" => Some(Atom::Unit(8)),
            "девять" => Some(Atom::Unit(9)),
            "десять" => Some(Atom::Teen(10)),
            "одиннадцать" => Some(Atom::Teen(11)),
            "двенадцать" => Some(Atom::Teen(12)),
            "тринадцать" => Some(Atom::Teen(13)),
            "четырнадцать" => Some(Atom::Teen(14)),
            "пятнадцать" => Some(Atom::Teen(15)),
            "шестнадцать" => Some(Atom::Teen(16)),
            "семнадцать" => Some(Atom::Teen(17)),
            "восемнадцать" => Some(Atom::Teen(18)),
            "девятнадцать" => Some(Atom::Teen(19)),
            "двадцать" => Some(Atom::Ten(20)),
            "тридцать" => Some(Atom::Ten(30)),
            "сорок" => Some(Atom::Ten(40)),
            "пятьдесят" => Some(Atom::Ten(50)),
            "шестьдесят" => Some(Atom::Ten(60)),
            "семьдесят" => Some(Atom::Ten(70)),
            "восемьдесят" => Some(Atom::Ten(80)),
            "девяносто" => Some(Atom::Ten(90)),
            "сто" => Some(Atom::Hundreds(100)),
            "двести" => Some(Atom::Hundreds(200)),
            "триста" => Some(Atom::Hundreds(300)),
            "четыреста" => Some(Atom::Hundreds(400)),
            "пятьсот" => Some(Atom::Hundreds(500)),
            "шестьсот" => Some(Atom::Hundreds(600)),
            "семьсот" => Some(Atom::Hundreds(700)),
            "восемьсот" => Some(Atom::Hundreds(800)),
            "девятьсот" => Some(Atom::Hundreds(900)),
            "тысяча" => Some(Atom::Scale(1_000, true)),
            "тысячи" | "тысяч" | "тысячу" => Some(Atom::Scale(1_000, false)),
            "миллион" => Some(Atom::Scale(1_000_000, true)),
            "миллиона" | "миллионов" => Some(Atom::Scale(1_000_000, false)),
            "миллиард" => Some(Atom::Scale(1_000_000_000, true)),
            "миллиарда" | "миллиардов" => Some(Atom::Scale(1_000_000_000, false)),
            _ => None,
        },
    }
}

/// The form words are matched in: lower case, with the Arabic Yeh and Ke written the Persian way.
fn normalise(lang: Lang, word: &str) -> String {
    let lowered = word.to_lowercase();
    if lang == Lang::Fa {
        lowered.replace('ي', "ی").replace('ك', "ک")
    } else {
        lowered
    }
}

/// The atoms of one piece of a word (pieces are separated by ZWNJ or a hyphen); `None` if it is not
/// a number word. Persian glues «و» to what follows it («وسه», «صدوبیست»): that «و» is a connective.
fn resolve(lang: Lang, piece: &str) -> Option<Vec<Atom>> {
    let word = normalise(lang, piece);
    if let Some(atom) = lexicon(lang, &word) {
        return Some(vec![atom]);
    }
    if lang != Lang::Fa {
        return None;
    }
    if let Some(atom) = word.strip_prefix('و').and_then(|rest| lexicon(lang, rest)) {
        return Some(vec![Atom::Connective, atom]);
    }
    for (at, c) in word.char_indices() {
        if c != 'و' || at == 0 {
            continue;
        }
        let left = lexicon(lang, &word[..at]);
        let tail = resolve(lang, &word[at + 'و'.len_utf8()..]);
        if let (Some(left), Some(mut tail)) = (left, tail) {
            let mut atoms = vec![left, Atom::Connective];
            atoms.append(&mut tail);
            return Some(atoms);
        }
    }
    None
}

/// Punctuation that clings to a word (the transcript's commas, full stops, quotes and the like).
fn is_punct(c: char) -> bool {
    matches!(
        c,
        '.' | ',' | '!' | '?' | ';' | ':' | '(' | ')' | '[' | ']' | '{' | '}' | '"' | '\'' | '-'
            | '،' | '؛' | '؟' | '«' | '»' | '—' | '–' | '…' | '‘' | '’' | '“' | '”'
    )
}

/// A token split into the punctuation in front of it, the word itself and the punctuation after it.
fn split_punct(token: &str) -> (&str, &str, &str) {
    let start = token.char_indices().find(|(_, c)| !is_punct(*c)).map_or(token.len(), |(at, _)| at);
    let end = token[start..]
        .char_indices()
        .rev()
        .find(|(_, c)| !is_punct(*c))
        .map_or(start, |(at, c)| start + at + c.len_utf8());
    (&token[..start], &token[start..end], &token[end..])
}

/// A token that consists only of number words (and «و», "and", "a").
struct Analysed<'a> {
    lead: &'a str,
    trail: &'a str,
    atoms: Vec<Atom>,
    /// at least one word with a value or a scale of its own (not just «و», "and", "a")
    number: bool,
}

fn analyse<'a>(lang: Lang, token: &'a str) -> Option<Analysed<'a>> {
    let (lead, core, trail) = split_punct(token);
    let mut atoms = Vec::new();
    for piece in core.split(['\u{200C}', '-']) {
        if !piece.is_empty() {
            atoms.extend(resolve(lang, piece)?);
        }
    }
    if atoms.is_empty() {
        return None; // only punctuation, or nothing at all
    }
    let number = atoms.iter().any(|atom| atom.is_number());
    Some(Analysed { lead, trail, atoms, number })
}

/// How much of a group (less than a thousand) is in.
#[derive(Clone, Copy, PartialEq, Eq)]
enum Stage {
    /// nothing yet
    Empty,
    /// the hundreds
    Hundreds,
    /// a ten, which a unit may follow
    Tens,
    /// nothing more may be added
    Closed,
}

/// The value of a run of atoms, if they form one plain number (at most `MAX`).
fn value_of(lang: Lang, atoms: &[Atom]) -> Option<u64> {
    match atoms {
        [Atom::Zero] => return Some(0),
        [] => return None,
        _ => {}
    }
    if atoms.contains(&Atom::Zero) {
        return None;
    }
    let mut total = 0; // the groups already multiplied by their scale
    let mut group: u64 = 0; // the group being read
    let mut stage = Stage::Empty;
    let mut connective_ok = false; // a «و»/"and" may come here: after the hundreds or after a scale
    let mut article = false; // "a" is waiting for "hundred" or a scale
    let mut last_scale = u64::MAX;
    for (i, &atom) in atoms.iter().enumerate() {
        match atom {
            Atom::Zero => return None,
            Atom::Article => {
                if i != 0 {
                    return None;
                }
                article = true;
                continue;
            }
            Atom::Connective => {
                if !connective_ok {
                    return None;
                }
                connective_ok = false;
                continue;
            }
            _ => {}
        }
        if article && !matches!(atom, Atom::Hundred | Atom::Scale(..)) {
            return None;
        }
        connective_ok = false;
        match atom {
            Atom::Unit(v) => match stage {
                Stage::Empty => {
                    group = v;
                    stage = Stage::Closed;
                }
                Stage::Hundreds | Stage::Tens => {
                    group += v;
                    stage = Stage::Closed;
                }
                Stage::Closed => return None,
            },
            Atom::Teen(v) => match stage {
                Stage::Empty | Stage::Hundreds => {
                    group += v;
                    stage = Stage::Closed;
                }
                Stage::Tens | Stage::Closed => return None,
            },
            Atom::Ten(v) => match stage {
                Stage::Empty | Stage::Hundreds => {
                    group += v;
                    stage = Stage::Tens;
                    // «بیست و سه» joins the two with «و»; English ("twenty-three") and Russian do not
                    connective_ok = lang == Lang::Fa;
                }
                Stage::Tens | Stage::Closed => return None,
            },
            Atom::Hundreds(v) => {
                if stage != Stage::Empty {
                    return None;
                }
                group = v;
                stage = Stage::Hundreds;
                connective_ok = true;
            }
            Atom::Hundred => {
                if stage == Stage::Empty && group == 0 {
                    group = 100;
                } else if stage == Stage::Closed && group < 10 {
                    group *= 100; // «یک صد», "two hundred": the lone unit before it is the count
                } else {
                    return None;
                }
                stage = Stage::Hundreds;
                connective_ok = true;
            }
            Atom::Scale(scale, bare) => {
                if scale >= last_scale {
                    return None;
                }
                if group == 0 {
                    if !bare && !article {
                        return None;
                    }
                    group = 1;
                }
                total += group * scale;
                last_scale = scale;
                group = 0;
                stage = Stage::Empty;
                connective_ok = true;
            }
            // Zero, Connective and Article never get here
            _ => {}
        }
        article = false;
    }
    if article {
        return None;
    }
    let value = total + group;
    (value <= MAX).then_some(value)
}

const FA_DIGITS: [char; 10] = ['۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹'];

/// The value in the digits of the language: Persian digits for Persian, ASCII digits otherwise.
fn digits(lang: Lang, value: u64) -> String {
    let ascii = value.to_string();
    if lang != Lang::Fa {
        return ascii;
    }
    ascii.chars().map(|c| FA_DIGITS[(c as u8 - b'0') as usize]).collect()
}

/// The value of a token made of digits only (ASCII or Persian), if it is a count: a leading zero marks a
/// code or a phone number ("007"), and so does anything beyond `MAX`.
fn value_of_digits(core: &str) -> Option<u64> {
    let mut value: u64 = 0;
    let mut count = 0;
    for c in core.chars() {
        let digit = match c {
            '0'..='9' => c as u64 - '0' as u64,
            '۰'..='۹' => c as u64 - '۰' as u64,
            '٠'..='٩' => c as u64 - '٠' as u64,
            _ => return None,
        };
        value = value * 10 + digit;
        if value > MAX {
            return None;
        }
        count += 1;
    }
    let leading_zero = matches!(core.chars().next(), Some('0' | '۰' | '٠'));
    (count == 1 || (count > 1 && !leading_zero)).then_some(value)
}

const FA_UNDER_20: [&str; 20] = [
    "صفر", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه", "ده", "یازده", "دوازده", "سیزده", "چهارده",
    "پانزده", "شانزده", "هفده", "هجده", "نوزده",
];
const FA_TENS: [&str; 10] = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"];
const FA_HUNDREDS: [&str; 10] = ["", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"];

fn fa_under_100(n: u64) -> String {
    if n < 20 {
        FA_UNDER_20[n as usize].to_owned()
    } else if n % 10 == 0 {
        FA_TENS[n as usize / 10].to_owned()
    } else {
        format!("{} و {}", FA_TENS[n as usize / 10], FA_UNDER_20[n as usize % 10])
    }
}

fn fa_group(n: u64) -> String {
    let mut parts = Vec::new();
    if n >= 100 {
        parts.push(FA_HUNDREDS[n as usize / 100].to_owned());
    }
    if n % 100 > 0 {
        parts.push(fa_under_100(n % 100));
    }
    parts.join(" و ")
}

/// «صد و پنج», «هزار و صد», «دو هزار و بیست و شش» (a thousand alone is «هزار»).
fn spell_fa(value: u64) -> String {
    if value == 0 {
        return FA_UNDER_20[0].to_owned();
    }
    let (millions, thousands, rest) = (value / 1_000_000, value / 1_000 % 1_000, value % 1_000);
    let mut parts = Vec::new();
    if millions > 0 {
        parts.push(format!("{} میلیون", fa_group(millions)));
    }
    if thousands > 0 {
        parts.push(if thousands == 1 { "هزار".to_owned() } else { format!("{} هزار", fa_group(thousands)) });
    }
    if rest > 0 {
        parts.push(fa_group(rest));
    }
    parts.join(" و ")
}

const EN_UNDER_20: [&str; 20] = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
    "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
];
const EN_TENS: [&str; 10] = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];

fn en_under_100(n: u64) -> String {
    if n < 20 {
        EN_UNDER_20[n as usize].to_owned()
    } else if n % 10 == 0 {
        EN_TENS[n as usize / 10].to_owned()
    } else {
        format!("{}-{}", EN_TENS[n as usize / 10], EN_UNDER_20[n as usize % 10])
    }
}

fn en_group(n: u64) -> String {
    let mut parts = Vec::new();
    if n >= 100 {
        parts.push(format!("{} hundred", EN_UNDER_20[n as usize / 100]));
    }
    if n % 100 > 0 {
        parts.push(en_under_100(n % 100));
    }
    parts.join(" ")
}

/// "one hundred five", "one thousand one hundred", "two thousand twenty-six" (no "and").
fn spell_en(value: u64) -> String {
    if value == 0 {
        return EN_UNDER_20[0].to_owned();
    }
    let (millions, thousands, rest) = (value / 1_000_000, value / 1_000 % 1_000, value % 1_000);
    let mut parts = Vec::new();
    if millions > 0 {
        parts.push(format!("{} million", en_group(millions)));
    }
    if thousands > 0 {
        parts.push(format!("{} thousand", en_group(thousands)));
    }
    if rest > 0 {
        parts.push(en_group(rest));
    }
    parts.join(" ")
}

const RU_UNDER_20: [&str; 20] = [
    "ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять", "десять", "одиннадцать",
    "двенадцать", "тринадцать", "четырнадцать", "пятнадцать", "шестнадцать", "семнадцать", "восемнадцать",
    "девятнадцать",
];
const RU_TENS: [&str; 10] = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят", "девяносто"];
const RU_HUNDREDS: [&str; 10] = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот", "девятьсот"];

/// «двадцать один», but «двадцать одна» before «тысяча», which is feminine.
fn ru_under_100(n: u64, feminine: bool) -> String {
    match (n, feminine) {
        (1, true) => "одна".to_owned(),
        (2, true) => "две".to_owned(),
        _ if n < 20 => RU_UNDER_20[n as usize].to_owned(),
        _ if n % 10 == 0 => RU_TENS[n as usize / 10].to_owned(),
        _ => format!("{} {}", RU_TENS[n as usize / 10], ru_under_100(n % 10, feminine)),
    }
}

fn ru_group(n: u64, feminine: bool) -> String {
    let mut parts = Vec::new();
    if n >= 100 {
        parts.push(RU_HUNDREDS[n as usize / 100].to_owned());
    }
    if n % 100 > 0 {
        parts.push(ru_under_100(n % 100, feminine));
    }
    parts.join(" ")
}

/// The case a count word takes: «тысяча», «тысячи» or «тысяч» after a given count.
fn ru_form(count: u64, one: &'static str, few: &'static str, many: &'static str) -> &'static str {
    let (tens, digit) = (count % 100, count % 10);
    if (11..=14).contains(&tens) {
        many
    } else if digit == 1 {
        one
    } else if (2..=4).contains(&digit) {
        few
    } else {
        many
    }
}

/// «две тысячи», «пять тысяч», «двадцать одна тысяча», «два миллиона».
fn spell_ru(value: u64) -> String {
    if value == 0 {
        return RU_UNDER_20[0].to_owned();
    }
    let (millions, thousands, rest) = (value / 1_000_000, value / 1_000 % 1_000, value % 1_000);
    let mut parts = Vec::new();
    if millions > 0 {
        parts.push(format!("{} {}", ru_group(millions, false), ru_form(millions, "миллион", "миллиона", "миллионов")));
    }
    if thousands > 0 {
        parts.push(format!("{} {}", ru_group(thousands, true), ru_form(thousands, "тысяча", "тысячи", "тысяч")));
    }
    if rest > 0 {
        parts.push(ru_group(rest, false));
    }
    parts.join(" ")
}

fn spell(lang: Lang, value: u64) -> String {
    match lang {
        Lang::Fa => spell_fa(value),
        Lang::En => spell_en(value),
        Lang::Ru => spell_ru(value),
    }
}

/// Words to digits: `["I", "have", "twenty-three", "books."]` becomes `["I", "have", "23", "books."]`.
///
/// Each run of number words becomes one token in the digits of the language (Persian digits for `"fa"`,
/// ASCII for `"en"` and `"ru"`), with the punctuation of the run's first and last word kept in place.
/// Numbers from 0 to 999,999,999 are handled; a run that is not one plain number, and a lone "one"
/// («یک», "one", «один» and its forms), is left as it was. Returns the number of runs replaced; an
/// unknown `lang` changes nothing and returns 0.
pub fn to_digits(lang: &str, words: &mut Vec<String>) -> usize {
    let Some(lang) = Lang::parse(lang) else { return 0 };
    let analysed: Vec<Option<Analysed>> = words.iter().map(|word| analyse(lang, word)).collect();
    let tok = |at: usize| analysed.get(at).and_then(|t| t.as_ref());
    let bare = |t: &Analysed| t.atoms.iter().all(|atom| *atom == Atom::Connective);
    let mut out: Vec<String> = Vec::with_capacity(words.len());
    let mut replaced = 0;
    let mut i = 0;
    while i < words.len() {
        if tok(i).is_none() {
            out.push(words[i].clone());
            i += 1;
            continue;
        }
        // the longest run of number words from here: punctuation after a word or in front of one ends it
        let mut end = i;
        while tok(end).is_some_and(|t| t.trail.is_empty()) && tok(end + 1).is_some_and(|t| t.lead.is_empty()) {
            end += 1;
        }
        let run: Vec<&Analysed> = analysed[i..=end].iter().filter_map(|t| t.as_ref()).collect();
        // a bare «و»/"and" at either end of the run belongs to the words around it («بیست و سه و کتاب»)
        let span = run.iter().position(|t| !bare(t)).zip(run.iter().rposition(|t| !bare(t)));
        let number = span.and_then(|(first, last)| {
            let atoms: Vec<Atom> = run[first..=last].iter().flat_map(|t| t.atoms.iter().copied()).collect();
            Some((first, last, value_of(lang, &atoms)?))
        });
        let lone_one = matches!(number, Some((first, last, 1)) if first == last);
        match number {
            Some((first, last, value)) if !lone_one => {
                let (lead, trail) = (run[first].lead, run[last].trail);
                // the bare «و»/"and" at the edges of the run stay where they were
                out.extend(words[i..i + first].iter().cloned());
                out.push(format!("{lead}{}{trail}", digits(lang, value)));
                out.extend(words[i + last + 1..=end].iter().cloned());
                replaced += 1;
            }
            _ => out.extend(words[i..=end].iter().cloned()),
        }
        i = end + 1;
    }
    *words = out;
    replaced
}

/// Digits to words: `["I", "have", "23", "books."]` becomes `["I", "have", "twenty-three", "books."]`.
///
/// Each token made of digits (ASCII or Persian), from 0 to 999,999,999, becomes the spelled-out number as
/// one token («بیست و سه», "twenty-three", «двадцать три»), with its punctuation kept in place. Tokens
/// with separators ("10:30", "3.5", "2026-01-01", "3-4"), codes with a leading zero ("007") and numbers
/// beyond the range are left alone. Returns the number of tokens replaced; an unknown `lang` changes
/// nothing and returns 0.
#[allow(clippy::ptr_arg)] // the same signature as `to_digits`: the app passes the whole transcript
pub fn to_words(lang: &str, words: &mut Vec<String>) -> usize {
    let Some(lang) = Lang::parse(lang) else { return 0 };
    let mut replaced = 0;
    for word in words.iter_mut() {
        let (lead, core, trail) = split_punct(word);
        if let Some(value) = value_of_digits(core) {
            *word = format!("{lead}{}{trail}", spell(lang, value));
            replaced += 1;
        }
    }
    replaced
}

/// Whether a token is a number word of the language, in normalised form: «بیست‌وسه», "Hundred," and
/// «тысячи» are; «و», "and", "a" and words with anything else in them ("twenty-three-year-old") are not.
/// A lone «یک», "one" or «один» is a number word too, although [`to_digits`] leaves it as it is.
pub fn is_number_word(lang: &str, word: &str) -> bool {
    Lang::parse(lang).and_then(|lang| analyse(lang, word)).is_some_and(|t| t.number)
}

#[cfg(test)]
mod tests {
    use super::*;

    const LANGS: [&str; 3] = ["fa", "en", "ru"];

    fn run(lang: &str, text: &str, convert: fn(&str, &mut Vec<String>) -> usize) -> (usize, String) {
        let mut words: Vec<String> = text.split_whitespace().map(str::to_owned).collect();
        let count = convert(lang, &mut words);
        (count, words.join(" "))
    }

    fn digits_of(lang: &str, words: &str) -> (usize, String) {
        run(lang, words, to_digits)
    }

    fn words_of(lang: &str, digits: &str) -> (usize, String) {
        run(lang, digits, to_words)
    }

    /// the digits the language writes a value with (written out here, not taken from the module)
    fn written(lang: &str, value: u64) -> String {
        let ascii = value.to_string();
        if lang != "fa" {
            return ascii;
        }
        const PERSIAN: [char; 10] = ['۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹'];
        ascii.chars().map(|c| PERSIAN[(c as u8 - b'0') as usize]).collect()
    }

    /// a number and how it is spelled in each language (the way `to_words` spells it)
    /// (value, Persian, English, Russian)
    const NUMBERS: &[(u64, &str, &str, &str)] = &[
        (0, "صفر", "zero", "ноль"),
        (2, "دو", "two", "два"),
        (3, "سه", "three", "три"),
        (4, "چهار", "four", "четыре"),
        (5, "پنج", "five", "пять"),
        (6, "شش", "six", "шесть"),
        (7, "هفت", "seven", "семь"),
        (8, "هشت", "eight", "восемь"),
        (9, "نه", "nine", "девять"),
        (10, "ده", "ten", "десять"),
        (11, "یازده", "eleven", "одиннадцать"),
        (15, "پانزده", "fifteen", "пятнадцать"),
        (20, "بیست", "twenty", "двадцать"),
        (21, "بیست و یک", "twenty-one", "двадцать один"),
        (35, "سی و پنج", "thirty-five", "тридцать пять"),
        (99, "نود و نه", "ninety-nine", "девяносто девять"),
        (100, "صد", "one hundred", "сто"),
        (101, "صد و یک", "one hundred one", "сто один"),
        (105, "صد و پنج", "one hundred five", "сто пять"),
        (110, "صد و ده", "one hundred ten", "сто десять"),
        (200, "دویست", "two hundred", "двести"),
        (350, "سیصد و پنجاه", "three hundred fifty", "триста пятьдесят"),
        (999, "نهصد و نود و نه", "nine hundred ninety-nine", "девятьсот девяносто девять"),
        (1000, "هزار", "one thousand", "одна тысяча"),
        (1001, "هزار و یک", "one thousand one", "одна тысяча один"),
        (1100, "هزار و صد", "one thousand one hundred", "одна тысяча сто"),
        (2000, "دو هزار", "two thousand", "две тысячи"),
        (2026, "دو هزار و بیست و شش", "two thousand twenty-six", "две тысячи двадцать шесть"),
        (2345, "دو هزار و سیصد و چهل و پنج", "two thousand three hundred forty-five", "две тысячи триста сорок пять"),
        (10000, "ده هزار", "ten thousand", "десять тысяч"),
        (123456, "صد و بیست و سه هزار و چهارصد و پنجاه و شش", "one hundred twenty-three thousand four hundred fifty-six", "сто двадцать три тысячи четыреста пятьдесят шесть"),
        (1000000, "یک میلیون", "one million", "один миллион"),
        (1000001, "یک میلیون و یک", "one million one", "один миллион один"),
        // the count words of Russian agree with their count
        (21000, "بیست و یک هزار", "twenty-one thousand", "двадцать одна тысяча"),
        (22000, "بیست و دو هزار", "twenty-two thousand", "двадцать две тысячи"),
        (25000, "بیست و پنج هزار", "twenty-five thousand", "двадцать пять тысяч"),
        (111000, "صد و یازده هزار", "one hundred eleven thousand", "сто одиннадцать тысяч"),
        (21000000, "بیست و یک میلیون", "twenty-one million", "двадцать один миллион"),
        (22000000, "بیست و دو میلیون", "twenty-two million", "двадцать два миллиона"),
        (111000000, "صد و یازده میلیون", "one hundred eleven million", "сто одиннадцать миллионов"),
        (999999999, "نهصد و نود و نه میلیون و نهصد و نود و نه هزار و نهصد و نود و نه", "nine hundred ninety-nine million nine hundred ninety-nine thousand nine hundred ninety-nine", "девятьсот девяносто девять миллионов девятьсот девяносто девять тысяч девятьсот девяносто девять"),
    ];

    fn spelled(lang: &str, row: &(u64, &'static str, &'static str, &'static str)) -> &'static str {
        match lang {
            "fa" => row.1,
            "en" => row.2,
            _ => row.3,
        }
    }

    #[test]
    fn spelled_numbers_become_digits() {
        for lang in LANGS {
            for row in NUMBERS {
                let words = spelled(lang, row);
                let (count, text) = digits_of(lang, words);
                assert_eq!((count, text.as_str()), (1, written(lang, row.0).as_str()), "{lang}: {words}");
            }
        }
    }

    #[test]
    fn digits_become_spelled_numbers() {
        for lang in LANGS {
            for row in NUMBERS {
                let (count, text) = words_of(lang, &written(lang, row.0));
                assert_eq!((count, text.as_str()), (1, spelled(lang, row)), "{lang}: {}", row.0);
            }
        }
    }

    #[test]
    fn the_numbers_of_the_brief_round_trip() {
        // 4 -> «چهار» / "four" / «четыре»; then 23, 105 and 2026
        for (lang, four) in [("fa", "چهار"), ("en", "four"), ("ru", "четыре")] {
            assert_eq!(words_of(lang, &written(lang, 4)), (1, four.to_owned()));
            assert_eq!(digits_of(lang, four), (1, written(lang, 4)));
        }
        for (lang, n, text) in [
            ("fa", 23, "بیست و سه"),
            ("en", 23, "twenty-three"),
            ("ru", 23, "двадцать три"),
            ("fa", 105, "صد و پنج"),
            ("en", 105, "one hundred five"),
            ("ru", 105, "сто пять"),
            ("fa", 2026, "دو هزار و بیست و شش"),
            ("en", 2026, "two thousand twenty-six"),
            ("ru", 2026, "две тысячи двадцать шесть"),
        ] {
            assert_eq!(words_of(lang, &written(lang, n)), (1, text.to_owned()), "{lang}: {n}");
            assert_eq!(digits_of(lang, text), (1, written(lang, n)), "{lang}: {text}");
        }
    }

    #[test]
    fn every_number_survives_a_round_trip() {
        let mut samples: Vec<u64> = (0..=20_000).collect();
        // and a scatter of values over the whole range
        let mut x: u64 = 0x9E37_79B9_7F4A_7C15;
        for _ in 0..3000 {
            x = x.wrapping_mul(6_364_136_223_846_793_005).wrapping_add(1_442_695_040_888_963_407);
            samples.push(x % (MAX + 1));
        }
        for lang in LANGS {
            for n in &samples {
                if *n == 1 {
                    continue; // a lone "one" is a word, see a_lone_one_stays_a_word
                }
                let (_, words) = words_of(lang, &n.to_string());
                let (count, back) = digits_of(lang, &words);
                assert_eq!((count, back.as_str()), (1, written(lang, *n).as_str()), "{lang}: {n} -> {words}");
            }
        }
    }

    /// other ways of saying a number (language, words, value)
    const VARIANTS: &[(&str, &str, u64)] = &[
        // the "one" of a longer number is a digit
        ("fa", "یک صد", 100),
        ("fa", "یک‌صد", 100),
        ("fa", "یک هزار", 1000),
        ("fa", "یک‌هزار", 1000),
        ("fa", "یک میلیون", 1_000_000),
        ("en", "one hundred", 100),
        ("en", "one thousand", 1000),
        ("ru", "одна тысяча", 1000),
        ("ru", "одну тысячу", 1000),
        // Persian writes the connective glued to the next word, with or without a ZWNJ
        ("fa", "بیست‌وسه", 23),
        ("fa", "صدوبیست", 120),
        ("fa", "صد‌وبیست", 120),
        ("fa", "یکصدوپنجاه", 150),
        ("fa", "هفتادودو", 72),
        ("fa", "دو‌هزار و بیست‌وشش", 2026),
        ("fa", "یک‌هزار و یکصد و ده", 1110),
        // «یک صد» with a space is said as well as «یکصد»
        ("fa", "یک صد و بیست و سه", 123),
        // Persian spelled with the Arabic Yeh and Ke, and the colloquial «شیش»
        ("fa", "يك صد", 100),
        ("fa", "يكصد", 100),
        ("fa", "شیش", 6),
        ("fa", "شیش‌صد", 600),
        // English
        ("en", "a hundred", 100),
        ("en", "a thousand", 1000),
        ("en", "a million", 1_000_000),
        ("en", "hundred", 100),
        ("en", "thousand", 1000),
        ("en", "one hundred and five", 105),
        ("en", "a hundred and five", 105),
        ("en", "a thousand and one", 1001),
        ("en", "two thousand and twenty-six", 2026),
        ("en", "one hundred and twenty-three thousand", 123_000),
        ("en", "twenty three", 23),
        ("en", "Twenty-Three", 23),
        ("en", "ONE HUNDRED", 100),
        ("en", "twenty-three-thousand", 23_000),
        // Russian: the count word agrees with its count, which is not checked, only understood
        ("ru", "двадцать одна тысяча", 21_000),
        ("ru", "двадцать две тысячи", 22_000),
        ("ru", "пять тысяч", 5000),
        ("ru", "одиннадцать тысяч", 11_000),
        ("ru", "сто одна тысяча", 101_000),
        ("ru", "двести две тысячи", 202_000),
        ("ru", "двадцать три тысячи", 23_000),
        ("ru", "сто одиннадцать тысяч", 111_000),
        ("ru", "двадцать один миллион", 21_000_000),
        ("ru", "два миллиона", 2_000_000),
        ("ru", "пятьдесят миллионов", 50_000_000),
        ("ru", "Одна Тысяча", 1000),
        ("ru", "двадцать одна", 21),
        ("ru", "нуль", 0),
    ];

    #[test]
    fn other_ways_of_saying_a_number_are_understood() {
        for (lang, words, value) in VARIANTS {
            let (count, text) = digits_of(lang, words);
            assert_eq!((count, text.as_str()), (1, written(lang, *value).as_str()), "{lang}: {words}");
        }
    }

    /// whole phrases (language, before, after, number of runs replaced)
    const SENTENCES: &[(&str, &str, &str, usize)] = &[
        ("fa", "من بیست و سه کتاب دارم.", "من ۲۳ کتاب دارم.", 1),
        ("en", "I have twenty-three books.", "I have 23 books.", 1),
        ("ru", "У меня двадцать три книги.", "У меня 23 книги.", 1),
        // the punctuation of the run's last word stays after the digits; «کتاب،» is not touched
        ("fa", "بیست و سه کتاب،", "۲۳ کتاب،", 1),
        ("fa", "کتاب‌ها: بیست و سه.", "کتاب‌ها: ۲۳.", 1),
        ("fa", "«بیست و سه»", "«۲۳»", 1),
        ("en", "(twenty-three) books, please", "(23) books, please", 1),
        ("en", "“Twenty-three,” he said.", "“23,” he said.", 1),
        ("ru", "«двадцать три» книги.", "«23» книги.", 1),
        // a run does not continue over punctuation
        ("fa", "سه، بیست و سه", "۳، ۲۳", 2),
        ("en", "two. three", "2. 3", 2),
        ("en", "twenty, three", "20, 3", 2),
        ("en", "twenty (three", "20 (3", 2),
        // a bare «و»/"and" at the edge of a run belongs to the words around it
        ("fa", "بیست و سه و کتاب", "۲۳ و کتاب", 1),
        ("fa", "و بیست و سه", "و ۲۳", 1),
        ("en", "and twenty", "and 20", 1),
        ("en", "twenty and", "20 and", 1),
        ("fa", "کتاب و بیست و سه", "کتاب و ۲۳", 1),
        // several numbers in a phrase
        ("fa", "دو گربه و سه سگ", "۲ گربه و ۳ سگ", 2),
        ("en", "two cats and three dogs", "2 cats and 3 dogs", 2),
        ("ru", "два кота и три собаки", "2 кота и 3 собаки", 2),
        ("en", "I have two cats, 3 dogs and four birds.", "I have 2 cats, 3 dogs and 4 birds.", 2),
        // words that are not numbers end a run
        ("en", "twenty point five", "20 point 5", 2),
        ("en", "fifty percent", "50 percent", 1),
        ("en", "ninety degrees", "90 degrees", 1),
        ("fa", "بیست درصد", "۲۰ درصد", 1),
        // a ZWNJ-joined number is one token
        ("fa", "رتبه‌ی بیست‌وسه.", "رتبه‌ی ۲۳.", 1),
        ("fa", "بیست‌وسه ساله", "۲۳ ساله", 1),
    ];

    #[test]
    fn phrases_keep_their_punctuation() {
        for (lang, before, after, runs) in SENTENCES {
            let (count, text) = digits_of(lang, before);
            assert_eq!((count, text.as_str()), (*runs, *after), "{lang}: {before}");
        }
    }

    /// a lone "one" is an article or a pronoun, not a numeral (language, phrase)
    const LONE_ONE: &[(&str, &str)] = &[
        ("fa", "یک کتاب دارم"),
        ("fa", "یک"),
        ("fa", "یک،"),
        ("fa", "یک."),
        ("fa", "يك"),
        ("fa", "یک و کتاب"),
        ("en", "one of them"),
        ("en", "one"),
        ("en", "One."),
        ("en", "I have one book"),
        ("ru", "один из них"),
        ("ru", "один"),
        ("ru", "одна"),
        ("ru", "одно"),
        ("ru", "одну"),
        ("ru", "один."),
        ("ru", "У меня одна книга"),
    ];

    #[test]
    fn a_lone_one_stays_a_word() {
        for (lang, phrase) in LONE_ONE {
            assert_eq!(digits_of(lang, phrase), (0, (*phrase).to_owned()), "{lang}: {phrase}");
        }
        // it is still a number word
        for (lang, one) in [("fa", "یک"), ("en", "one"), ("ru", "один"), ("ru", "одна"), ("ru", "одно"), ("ru", "одну")] {
            assert!(is_number_word(lang, one), "{lang}: {one}");
        }
        // but "one" counts inside a longer number
        assert_eq!(digits_of("fa", "یک صد"), (1, "۱۰۰".to_owned()));
        assert_eq!(digits_of("en", "one hundred"), (1, "100".to_owned()));
        assert_eq!(digits_of("ru", "одна тысяча"), (1, "1000".to_owned()));
        // and 1 becomes a word when it is written in digits
        assert_eq!(words_of("fa", "۱"), (1, "یک".to_owned()));
        assert_eq!(words_of("en", "1"), (1, "one".to_owned()));
        assert_eq!(words_of("ru", "1"), (1, "один".to_owned()));
    }

    /// runs that are not one plain number are left as they were (language, words)
    const NOT_NUMBERS: &[(&str, &str)] = &[
        ("fa", "بیست و صد"),
        ("en", "twenty hundred"),
        ("fa", "سه بیست"),
        ("en", "three twenty"),
        ("fa", "سه و بیست"),
        ("fa", "دو و سه"),
        ("en", "twenty and three"),
        ("en", "one and twenty"),
        ("fa", "یک بیست"),
        ("en", "twenty twelve"),
        ("fa", "صد و صد"),
        ("en", "twenty-hundred"),
        ("fa", "یک هزار هزار"),
        ("en", "thousand thousand"),
        ("en", "million billion"),
        ("en", "one thousand million"),
        ("en", "twenty twenty-six"),
        // zero is a number on its own
        ("en", "zero five"),
        ("fa", "بیست صفر"),
        // beyond 999,999,999
        ("fa", "یک میلیارد"),
        ("en", "one billion"),
        ("ru", "один миллиард"),
        ("en", "nine hundred ninety-nine billion"),
        // words that are almost numbers
        ("en", "a five"),
        ("en", "a"),
        ("ru", "тысячи людей"),
        ("ru", "миллионов"),
        ("ru", "два сто"),
        ("en", "someone"),
        ("en", "everyone"),
        ("en", "hundreds"),
        ("en", "thousands"),
        ("fa", "هزاران کتاب"),
        ("fa", "یک و نیم"),
        // a number inside another word
        ("en", "twenty-three-year-old"),
        ("fa", "بیست‌وسه‌ساله"),
        ("fa", "سهو"),
        ("fa", "میلیونر"),
        ("ru", "восьмёрка"),
    ];

    #[test]
    fn runs_that_are_not_numbers_stay_as_they_are() {
        for (lang, words) in NOT_NUMBERS {
            assert_eq!(digits_of(lang, words), (0, (*words).to_owned()), "{lang}: {words}");
        }
    }

    /// digits that are not a count (language, token)
    const NOT_COUNTS: &[(&str, &str)] = &[
        ("en", "10:30"),
        ("en", "3.5"),
        ("en", "2026-01-01"),
        ("en", "3-4"),
        ("en", "10:30."),
        ("fa", "۱۴۰۳/۰۱/۰۱"),
        ("fa", "۱٬۲۳۴"),
        ("en", "1,000"),
        ("en", "3/4"),
        // a leading zero: a code or a phone number
        ("en", "007"),
        ("en", "0123"),
        ("fa", "۰۱۲۳"),
        ("en", "09123456789"),
        // beyond 999,999,999
        ("en", "1234567890"),
        ("en", "1000000000"),
        ("fa", "۱۰۰۰۰۰۰۰۰۰"),
        // digits inside something else
        ("en", "3rd"),
        ("en", "1990s"),
        ("en", "C3PO"),
        ("en", "№5"),
        ("fa", "۲۳کتاب"),
        ("en", "-"),
        ("en", "..."),
        ("en", "abc"),
    ];

    #[test]
    fn digits_with_separators_stay_as_they_are() {
        for (lang, token) in NOT_COUNTS {
            assert_eq!(words_of(lang, token), (0, (*token).to_owned()), "{lang}: {token}");
        }
    }

    /// whole phrases (language, before, after, number of tokens replaced)
    const SPELLED: &[(&str, &str, &str, usize)] = &[
        ("fa", "من ۲۳ کتاب دارم.", "من بیست و سه کتاب دارم.", 1),
        ("en", "I have 23 books.", "I have twenty-three books.", 1),
        ("ru", "У меня 23 книги.", "У меня двадцать три книги.", 1),
        ("en", "(23)", "(twenty-three)", 1),
        ("ru", "23,", "двадцать три,", 1),
        ("en", "In 2026, 4 things", "In two thousand twenty-six, four things", 2),
        ("en", "It cost 105 dollars.", "It cost one hundred five dollars.", 1),
        ("fa", "سال 1403", "سال هزار و چهارصد و سه", 1),
        ("fa", "سال ۲۰۲۶ و ۱ روز", "سال دو هزار و بیست و شش و یک روز", 2),
        // Persian digits are read by every language
        ("fa", "۴۲", "چهل و دو", 1),
        ("en", "۴۲", "forty-two", 1),
        ("ru", "۴۲", "сорок два", 1),
        ("fa", "۰", "صفر", 1),
        ("en", "0", "zero", 1),
        ("ru", "0", "ноль", 1),
        ("fa", "2026", "دو هزار و بیست و شش", 1),
        ("en", "10:30 3.5 2026-01-01 3-4", "10:30 3.5 2026-01-01 3-4", 0),
    ];

    #[test]
    fn digits_in_phrases_keep_their_punctuation() {
        for (lang, before, after, tokens) in SPELLED {
            let (count, text) = words_of(lang, before);
            assert_eq!((count, text.as_str()), (*tokens, *after), "{lang}: {before}");
        }
    }

    #[test]
    fn nothing_in_nothing_out() {
        for lang in LANGS {
            let mut words: Vec<String> = Vec::new();
            assert_eq!(to_digits(lang, &mut words), 0);
            assert!(words.is_empty());
            assert_eq!(to_words(lang, &mut words), 0);
            assert!(words.is_empty());
            // tokens without a word in them are passed through
            assert_eq!(digits_of(lang, "... — ,"), (0, "... — ,".to_owned()));
            assert_eq!(words_of(lang, "... — ,"), (0, "... — ,".to_owned()));
            assert!(!is_number_word(lang, "..."));
            assert!(!is_number_word(lang, ""));
        }
    }

    #[test]
    fn an_unknown_language_changes_nothing() {
        let text = "I have twenty-three books and 4 cats.";
        for lang in ["", " ", "de", "fr", "ar", "farsi", "english", "ruu"] {
            assert_eq!(digits_of(lang, text), (0, text.to_owned()), "{lang:?}");
            assert_eq!(words_of(lang, text), (0, text.to_owned()), "{lang:?}");
            assert!(!is_number_word(lang, "twenty-three"));
            assert!(!is_number_word(lang, "4"));
        }
    }

    /// the language may be named with a region tag or in capitals (lang, words, digits)
    #[test]
    fn region_tags_name_their_language() {
        for (lang, words, expected) in [
            ("fa-IR", "بیست و سه", "۲۳"),
            ("fa_IR", "بیست و سه", "۲۳"),
            ("FA", "بیست و سه", "۲۳"),
            (" en-US ", "twenty-three", "23"),
            ("ru", "двадцать три", "23"),
        ] {
            assert_eq!(digits_of(lang, words), (1, expected.to_owned()), "{lang:?}");
            assert!(is_number_word(lang, words.split_whitespace().next().unwrap_or("")));
        }
    }

    #[test]
    fn number_words_are_recognised() {
        assert!(is_number_word("fa", "بیست‌وسه"));
        assert!(is_number_word("fa", "صد"));
        assert!(is_number_word("fa", "یک"));
        assert!(is_number_word("fa", "هزار،"));
        assert!(is_number_word("fa", "يكصد"));
        assert!(!is_number_word("fa", "و"));
        assert!(!is_number_word("fa", "کتاب"));
        assert!(!is_number_word("fa", "بیست و سه"));
        assert!(!is_number_word("fa", "23"));
        assert!(is_number_word("en", "twenty-three"));
        assert!(is_number_word("en", "Hundred"));
        assert!(is_number_word("en", "one"));
        assert!(!is_number_word("en", "and"));
        assert!(!is_number_word("en", "a"));
        assert!(!is_number_word("en", "twenty-three-year-old"));
        assert!(!is_number_word("en", "books"));
        assert!(is_number_word("ru", "тысячи"));
        assert!(is_number_word("ru", "двести"));
        assert!(is_number_word("ru", "одна"));
        assert!(!is_number_word("ru", "и"));
        assert!(!is_number_word("ru", "книги"));
        // a number word of another language is not one of this language's
        assert!(!is_number_word("en", "بیست"));
        assert!(!is_number_word("fa", "twenty"));
        assert!(!is_number_word("ru", "twenty"));
        assert!(!is_number_word("de", "twenty"));
    }
}
