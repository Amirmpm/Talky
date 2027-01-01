//! Usage statistics, on this device only: the seconds of speech and the words of every day in one JSON
//! file inside the app's data directory. Nothing is sent anywhere.
use serde::Serialize;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};
use std::sync::Mutex;

#[derive(Clone, Default, PartialEq, Debug, Serialize, serde::Deserialize)]
pub struct Day {
    pub sec: f64,
    pub words: u64,
}

#[derive(Default, Serialize, serde::Deserialize)]
struct Usage {
    #[serde(default)]
    days: BTreeMap<String, Day>,
}

pub struct Stats {
    path: PathBuf,
    usage: Mutex<Usage>,
}

/// Today's date in the civil calendar (UTC): good enough to group a day's work.
pub fn today(unix_secs: u64) -> String {
    let days = unix_secs / 86_400;
    // civil-from-days (Howard Hinnant)
    let z = days as i64 + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let y = if m <= 2 { y + 1 } else { y };
    format!("{y:04}-{m:02}-{d:02}")
}

impl Stats {
    pub fn load(dir: &Path) -> Stats {
        let path = dir.join("usage.json");
        let usage = std::fs::read(&path).ok().and_then(|b| serde_json::from_slice::<Usage>(&b).ok()).unwrap_or_default();
        Stats { path, usage: Mutex::new(usage) }
    }

    /// Adds a finished recording to today's numbers.
    pub fn record(&self, day: &str, sec: f64, words: u64) {
        let mut usage = self.usage.lock().unwrap_or_else(|e| e.into_inner());
        let entry = usage.days.entry(day.to_string()).or_default();
        entry.sec += sec;
        entry.words += words;
        let text = serde_json::to_string(&*usage).unwrap_or_default();
        let tmp = self.path.with_extension("json.tmp");
        if std::fs::write(&tmp, text).is_ok() {
            let _ = std::fs::rename(&tmp, &self.path);
        }
    }

    /// The last `n` days ending today, oldest first (days without work included, as zeros).
    pub fn last_days(&self, n: usize, today_unix: u64) -> Vec<(String, Day)> {
        let usage = self.usage.lock().unwrap_or_else(|e| e.into_inner());
        (0..n)
            .rev()
            .map(|back| {
                let day = today(today_unix.saturating_sub(back as u64 * 86_400));
                (day.clone(), usage.days.get(&day).cloned().unwrap_or_default())
            })
            .collect()
    }

    /// The totals: days used, seconds, words.
    pub fn totals(&self) -> (usize, f64, u64) {
        let usage = self.usage.lock().unwrap_or_else(|e| e.into_inner());
        usage.days.values().fold((usage.days.len(), 0.0, 0), |a, d| (a.0, a.1 + d.sec, a.2 + d.words))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn days_are_named_and_counted() {
        assert_eq!(today(0), "1970-01-01");
        assert_eq!(today(1_767_225_600), "2026-01-01");
        let dir = std::env::temp_dir().join(format!("talky-stats-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        let s = Stats::load(&dir);
        s.record("2026-01-01", 12.5, 30);
        s.record("2026-01-01", 7.5, 10);
        let again = Stats::load(&dir);
        assert_eq!(again.last_days(3, 1_767_312_000)[2], ("2026-01-02".into(), Day { sec: 0.0, words: 0 }));
        assert_eq!(again.last_days(3, 1_767_225_600)[2].1.words, 40);
        assert_eq!(again.totals().1, 20.0);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
