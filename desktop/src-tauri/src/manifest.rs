//! The model manifest, generated from the web app's `js/models.js` (`node desktop/sync.js`): the same packs,
//! the same official sources and the same pinned sha256 values as the web app, so both apps download and
//! validate exactly the same files.
use serde::Deserialize;
use std::collections::BTreeMap;
use std::sync::OnceLock;

#[derive(Deserialize, Clone, Debug)]
pub struct Pack {
    pub file: String,
    pub fa: String,
    pub en: String,
    pub langs: Vec<String>,
    pub mb: f64,
}

#[derive(Deserialize, Debug)]
pub struct Sources {
    pub hf: String,
    pub gh: String,
}

#[derive(Deserialize, Debug)]
pub struct Manifest {
    pub models: Vec<Pack>,
    /// auxiliary files (name → approximate MB) downloaded with the first model
    pub aux: BTreeMap<String, f64>,
    /// sha256 of the decompressed files that were verified against the official source
    pub known_sha256: BTreeMap<String, String>,
    /// tinylid language → index into `models`
    pub model_of: BTreeMap<String, usize>,
    pub src: Sources,
    /// tinylid language → pack language alias
    pub codes: BTreeMap<String, String>,
    /// language code (base) → English name
    pub names: BTreeMap<String, String>,
}

pub fn manifest() -> &'static Manifest {
    static M: OnceLock<Manifest> = OnceLock::new();
    M.get_or_init(|| serde_json::from_str(include_str!("../../models.json")).expect("desktop/models.json is valid JSON"))
}

fn same_base(a: &str, b: &str) -> bool {
    a.split('-').next().unwrap_or(a).eq_ignore_ascii_case(b.split('-').next().unwrap_or(b))
}

impl Manifest {
    pub fn pack_of_file(&self, file: &str) -> Option<usize> {
        self.models.iter().position(|p| p.file == file)
    }

    /// The pack recognising a tinylid language (`model_of`), if any.
    pub fn pack_of_lang(&self, lang: &str) -> Option<usize> {
        self.model_of.get(lang).copied()
    }

    /// The language code a session on `pack` must be given for tinylid language `lang` (the web app's `code()`):
    /// the alias if one exists, the language itself when the pack lists it, else the pack's first variant of it.
    pub fn code(&self, pack: usize, lang: &str) -> String {
        let p = &self.models[pack];
        let l = self.codes.get(lang).cloned().unwrap_or_else(|| lang.to_string());
        if p.langs.contains(&l) {
            return l;
        }
        p.langs.iter().find(|t| same_base(t, &l)).cloned().unwrap_or(l)
    }

    pub fn lang_name(&self, code: &str) -> String {
        let base = code.split('-').next().unwrap_or(code);
        self.names.get(base).cloned().unwrap_or_else(|| code.to_string())
    }

    pub fn aux_files(&self) -> impl Iterator<Item = &str> {
        self.aux.keys().map(|s| s.as_str())
    }

    /// The aux files plus the pack file, in download order.
    pub fn files_for(&self, pack: usize) -> Vec<String> {
        let mut v: Vec<String> = self.aux.keys().cloned().collect();
        v.push(self.models[pack].file.clone());
        v
    }
}
