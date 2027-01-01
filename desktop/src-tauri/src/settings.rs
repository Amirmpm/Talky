//! User settings, stored as JSON in the app config directory (nothing else is written there).
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::sync::Mutex;

#[derive(Serialize, Deserialize, Clone, Debug, PartialEq)]
#[serde(default, rename_all = "camelCase")]
pub struct Settings {
    /// "auto" (tinylid decides) or a language code of a pack ("fa", "en", "ru", ...)
    pub lang: String,
    /// interface language: "fa" | "en" | "ru"
    pub ui: String,
    /// higher-accuracy final pass (beam 4) after recording stops
    pub final_pass: bool,
    /// global hold-to-record shortcut, e.g. "Ctrl+Alt+Space" ("" disables it)
    pub hold_key: String,
    /// global start/stop toggle shortcut, e.g. "Ctrl+Alt+R" ("" disables it)
    pub toggle_key: String,
    /// how text is inserted into other apps: "paste" (clipboard, restored afterwards) or "type"
    pub insert_mode: String,
    /// the input device recordings use ("" = the system default): a microphone, Stereo Mix, ...
    pub mic: String,
    /// closing the window keeps Talky in the tray
    pub close_to_tray: bool,
    /// insert the transcript into the previously focused app right after recording stops
    pub auto_insert: bool,
    /// keep the recording (WAV) next to the transcript
    pub keep_audio: bool,
    /// engine threads, 0 = automatic
    pub threads: usize,
    /// theme: "system" | "light" | "dark"
    pub theme: String,
    /// last language tinylid was sure of (the starting pack of the next auto-detected recording)
    pub last_lang: String,
    /// the floating recording bar (the Python/Qt Flow Bar) is shown while recording
    pub flow_bar: bool,
    /// the first-run welcome (language, models) was finished
    pub onboarded: bool,
    /// settings layout version; 0 = written before this field existed (migrated on load)
    #[serde(default = "legacy_schema")]
    pub schema: u32,
    /// look for a newer version on GitHub once a day (a check by hand works with this off)
    #[serde(default = "updates_on")]
    pub updates_auto: bool,
    /// when the update check last ran (unix seconds)
    #[serde(default)]
    pub update_checked_at: u64,
    /// while `keep_audio` is on: keep only recordings at least this long (seconds; 0 = every recording)
    #[serde(default = "min_len")]
    pub keep_audio_min_sec: u64,
    /// the unit the minimum length is shown in: "min" | "sec"
    #[serde(default = "min_unit")]
    pub keep_audio_unit: String,
    /// delete recordings older than this many days (0 = never)
    #[serde(default)]
    pub auto_delete_days: u64,
    /// where the saved texts are kept ("" = the default folder inside the app's data directory)
    #[serde(default)]
    pub texts_dir: String,
    /// voice commands while recording ("new line", "comma", "period", "clear", "next")
    #[serde(default = "voice_cmds_on")]
    pub voice_cmds: bool,
    /// custom command phrases: action -> phrases separated by "|" (a missing action keeps its built-in phrases)
    #[serde(default)]
    pub voice_cmd_phrases: std::collections::BTreeMap<String, String>,
    /// where the recordings are kept ("" = the default folder inside the app's data directory)
    #[serde(default)]
    pub recordings_dir: String,
    /// interface font: "" (Vazirmatn) | "estedad" | "shabnam" | "system"
    #[serde(default)]
    pub font: String,
    /// a short sound when a recording starts and when it ends
    #[serde(default = "sound_on")]
    pub sound: bool,
    /// Windows starts Talky when the user signs in (the start entry follows this switch)
    #[serde(default)]
    pub autostart: bool,
    /// started by Windows at sign-in: only the tray icon appears; the window stays closed until asked for
    #[serde(default = "hidden_on")]
    pub autostart_hidden: bool,
    /// the sidebar rail is folded down to its icons
    #[serde(default)]
    pub rail_collapsed: bool,
}

fn sound_on() -> bool {
    true
}

fn hidden_on() -> bool {
    true
}

fn updates_on() -> bool {
    true
}

/// A file without `schema` predates it (the container default would otherwise fill in the current version).
fn legacy_schema() -> u32 {
    0
}

fn min_len() -> u64 { 60 }
fn min_unit() -> String { "min".into() }
fn voice_cmds_on() -> bool { true }

impl Default for Settings {
    fn default() -> Self {
        Settings {
            lang: "auto".into(),
            ui: "fa".into(),
            final_pass: true, // measured on the benchmark set: a small, consistent gain for a fraction of a second
            hold_key: "Ctrl+Alt+Space".into(),
            toggle_key: "Ctrl+Alt+R".into(),
            // Windows: direct typing needs no clipboard round trip; X11: the paste key is the reliable route
            insert_mode: if cfg!(windows) { "type".into() } else { "paste".into() },
            mic: String::new(),
            close_to_tray: true,
            auto_insert: true, // a session started from a shortcut ends in the app the user is working in
            keep_audio: true,
            threads: 0,
            theme: "system".into(),
            last_lang: String::new(),
            flow_bar: true,
            onboarded: false,
            schema: 1,
            updates_auto: true,
            update_checked_at: 0,
            keep_audio_min_sec: 60,
            keep_audio_unit: "min".into(),
            auto_delete_days: 0,
            texts_dir: String::new(),
            voice_cmds: true,
            voice_cmd_phrases: Default::default(),
            recordings_dir: String::new(),
            font: String::new(),
            sound: true,
            autostart: false,
            autostart_hidden: true,
            rail_collapsed: false,
        }
    }
}

impl Settings {
    /// The language a recording starts with when nothing was detected yet: the last detected language, or
    /// (before the first detection) the interface language — a Persian interface usually means Persian speech.
    pub fn start_lang(&self, m: &crate::manifest::Manifest) -> String {
        if m.pack_of_lang(&self.last_lang).is_some() {
            return self.last_lang.clone();
        }
        if m.pack_of_lang(&self.ui).is_some() {
            return self.ui.clone();
        }
        "en".to_string()
    }

    pub fn is_auto(&self) -> bool {
        self.lang == "auto" || self.lang.is_empty()
    }

    /// Whether a recording of `secs` seconds is kept as a WAV file.
    pub fn keeps_audio(&self, secs: f64) -> bool {
        self.keep_audio && (self.keep_audio_min_sec == 0 || secs >= self.keep_audio_min_sec as f64)
    }
}

pub struct SettingsStore {
    path: PathBuf,
    pub settings: Mutex<Settings>,
}

impl SettingsStore {
    pub fn load(dir: &Path) -> SettingsStore {
        let path = dir.join("settings.json");
        let mut settings = std::fs::read_to_string(&path)
            .ok()
            .and_then(|s| serde_json::from_str::<Settings>(&s).ok())
            .unwrap_or_default();
        if settings.schema == 0 {
            // a file written before auto-insert existed: its "off" was the old default, not a choice
            settings.auto_insert = true;
            if cfg!(windows) && settings.insert_mode == "paste" {
                settings.insert_mode = "type".into();
            }
            settings.schema = 1;
            if let Ok(text) = serde_json::to_string_pretty(&settings) {
                let _ = std::fs::write(&path, text);
            }
        }
        SettingsStore { path, settings: Mutex::new(settings) }
    }

    pub fn get(&self) -> Settings {
        self.settings.lock().unwrap_or_else(|e| e.into_inner()).clone()
    }

    /// Applies `patch` (a JSON object with any subset of the fields) and persists the result.
    pub fn update(&self, patch: serde_json::Value) -> Result<Settings, String> {
        let mut guard = self.settings.lock().unwrap_or_else(|e| e.into_inner());
        let mut value = serde_json::to_value(&*guard).map_err(|e| e.to_string())?;
        let obj = patch.as_object().ok_or("settings patch must be an object")?;
        for (k, v) in obj {
            value[k] = v.clone();
        }
        let next: Settings = serde_json::from_value(value).map_err(|e| format!("invalid setting: {e}"))?;
        let tmp = self.path.with_extension("json.tmp");
        let text = serde_json::to_string_pretty(&next).map_err(|e| e.to_string())?;
        std::fs::write(&tmp, text).map_err(|e| format!("cannot write settings: {e}"))?;
        std::fs::rename(&tmp, &self.path).map_err(|e| format!("cannot write settings: {e}"))?;
        *guard = next.clone();
        Ok(next)
    }
}
