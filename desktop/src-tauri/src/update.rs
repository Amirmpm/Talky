//! Updates of the app itself.
//!
//! The manifest of the latest release (`latest.json`, written by the release workflow) is fetched from
//! GitHub: by a check the user starts, and once a day a little after the start while "check for updates"
//! is on (the only network activity of the app besides the model downloads the user starts).
//!
//! - Windows: the new installer is downloaded and its signature verified (tauri-plugin-updater; the public
//!   key is in tauri.conf.json, the private one is a secret of the release workflow), then installed when
//!   the user chooses to restart: a passive NSIS install that starts the new version in place of this one.
//! - Linux: packages belong to the package manager, so the check only reports the new version and the
//!   window offers to open the release page.

use crate::{state::AppState, Msg};
use serde_json::{json, Value};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use tauri::{AppHandle, Emitter, Manager};
#[cfg(windows)]
use tauri_plugin_updater::UpdaterExt;

pub const RELEASES_URL: &str = "https://github.com/Amirmpm/Talky/releases/latest";
const MANIFEST_URL: &str = "https://github.com/Amirmpm/Talky/releases/latest/download/latest.json";
/// the automatic check runs at most this often
const CHECK_EVERY_SEC: u64 = 20 * 3600;
/// ... and this long after the start, when the app is up and the models are loaded
const AUTO_DELAY_SEC: u64 = 15;

/// The release found by the last check and whether a check or a download is running.
#[derive(Default)]
pub struct UpdateState {
    pub found: Mutex<Option<Found>>,
    pub busy: AtomicBool,
}

pub struct Found {
    pub version: String,
    pub url: String,
    #[cfg(windows)]
    pub update: Option<tauri_plugin_updater::Update>,
    #[cfg(windows)]
    pub bytes: Option<Vec<u8>>,
}

/// Starts the automatic check: once a day, a little after the start, while it is on.
pub fn start(app: &AppHandle) {
    let app = app.clone();
    let _ = std::thread::Builder::new().name("talky-update".into()).spawn(move || {
        std::thread::sleep(std::time::Duration::from_secs(AUTO_DELAY_SEC));
        let st = app.state::<AppState>();
        let s = st.settings.get();
        let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
        if !s.updates_auto || now.saturating_sub(s.update_checked_at) < CHECK_EVERY_SEC {
            return;
        }
        eprintln!("talky: automatic update check");
        tauri::async_runtime::spawn(async move {
            if let Err(e) = check(&app, true).await {
                eprintln!("talky: update check: {e}");
            }
        });
    });
}

/// Looks for a newer release. With `automatic`, a found release is downloaded at once (Windows).
/// The result reaches the window as `update` messages (state: checking | none | found | downloading |
/// ready | error) and as the command's return value.
pub async fn check(app: &AppHandle, automatic: bool) -> Result<Value, String> {
    let st = app.state::<AppState>();
    if st.update.busy.swap(true, Ordering::SeqCst) {
        return Err("an update check is already running".into());
    }
    let r = check_inner(app, automatic).await;
    app.state::<AppState>().update.busy.store(false, Ordering::SeqCst);
    r
}

async fn check_inner(app: &AppHandle, automatic: bool) -> Result<Value, String> {
    let st = app.state::<AppState>();
    let now = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_secs()).unwrap_or(0);
    let _ = st.settings.update(json!({ "updateCheckedAt": now }));
    let _ = app.emit("talky", Msg::update("checking", "", None, None));
    match find(app).await {
        Ok(Some(found)) => {
            let version = found.version.clone();
            let url = found.url.clone();
            *st.update.found.lock().unwrap_or_else(|e| e.into_inner()) = Some(found);
            eprintln!("talky: update found: {version}");
            let _ = app.emit("talky", Msg::update("found", &version, None, None));
            #[cfg(windows)]
            if automatic {
                download(app).await?;
            }
            Ok(json!({ "found": true, "version": version, "url": url }))
        }
        Ok(None) => {
            eprintln!("talky: no update");
            let _ = app.emit("talky", Msg::update("none", "", None, None));
            Ok(json!({ "found": false }))
        }
        Err(e) => {
            eprintln!("talky: update check failed: {e}");
            // the automatic check stays quiet (the next one comes tomorrow); a check by hand reports it
            if !automatic {
                let _ = app.emit("talky", Msg::update("error", &e, None, None));
            }
            Err(e)
        }
    }
}

#[cfg(windows)]
async fn find(app: &AppHandle) -> Result<Option<Found>, String> {
    let updater = app.updater_builder().build().map_err(|e| e.to_string())?;
    match updater.check().await.map_err(|e| e.to_string())? {
        Some(update) => Ok(Some(Found {
            version: update.version.to_string(),
            url: format!("https://github.com/Amirmpm/Talky/releases/tag/v{}", update.version),
            update: Some(update),
            bytes: None,
        })),
        None => Ok(None),
    }
}

/// The manifest's version against the running one (the plugin's own check needs a package for this
/// platform, which the Linux packages do not provide).
#[cfg(not(windows))]
async fn find(app: &AppHandle) -> Result<Option<Found>, String> {
    find_blocking(app)
}

#[cfg(not(windows))]
fn find_blocking(app: &AppHandle) -> Result<Option<Found>, String> {
    let text = ureq::get(MANIFEST_URL).set("Accept", "application/json").timeout(std::time::Duration::from_secs(20))
        .call().map_err(|e| format!("cannot read the release manifest: {e}"))?
        .into_string().map_err(|e| format!("cannot read the release manifest: {e}"))?;
    let manifest: Value = serde_json::from_str(&text).map_err(|e| format!("the release manifest is not JSON: {e}"))?;
    let version = manifest["version"].as_str().ok_or("the release manifest has no version")?;
    let current = &app.package_info().version;
    let remote: semver::Version = version.parse().map_err(|_| format!("the release manifest's version is not a version: {version}"))?;
    if remote <= *current {
        return Ok(None);
    }
    Ok(Some(Found {
        version: version.to_string(),
        url: format!("https://github.com/Amirmpm/Talky/releases/tag/v{version}"),
    }))
}

/// Windows: downloads the found installer and verifies its signature; the bytes stay in memory until
/// the user chooses to install (then the app restarts into the new version).
#[cfg(windows)]
pub async fn download(app: &AppHandle) -> Result<(), String> {
    let st = app.state::<AppState>();
    // the update leaves the state for the download (so a second download cannot start); the block ends the lock
    let update = {
        let mut guard = st.update.found.lock().unwrap_or_else(|e| e.into_inner());
        let found = guard.as_mut().ok_or("no update was found")?;
        found.update.take().ok_or("the update is being downloaded")?
    };
    let _ = app.emit("talky", Msg::update("downloading", &update.version.to_string(), Some(0), None));
    let app2 = app.clone();
    let version = update.version.to_string();
    let progress_version = version.clone();  // the closure owns its copy
    let mut got = 0u64;
    let mut last = std::time::Instant::now() - std::time::Duration::from_secs(1);
    let bytes = update
        .download(
            move |chunk, total| {
                got += chunk as u64;
                // at most four messages a second: the window shows a progress bar, not a counter
                if last.elapsed() >= std::time::Duration::from_millis(250) {
                    last = std::time::Instant::now();
                    let _ = app2.emit("talky", Msg::update("downloading", &progress_version, Some(got), total));
                }
            },
            || {},
        )
        .await
        .map_err(|e| format!("the update could not be downloaded: {e}"))?;
    {
        let mut guard = st.update.found.lock().unwrap_or_else(|e| e.into_inner());
        let found = guard.as_mut().ok_or("no update was found")?;
        found.update = Some(update);
        found.bytes = Some(bytes);
    }
    eprintln!("talky: update {version} downloaded and verified");
    let _ = app.emit("talky", Msg::update("ready", &version, None, None));
    Ok(())
}

#[tauri::command]
pub async fn update_check(app: AppHandle) -> Result<Value, String> {
    check(&app, false).await
}

#[tauri::command]
pub async fn update_download(app: AppHandle) -> Result<(), String> {
    #[cfg(windows)]
    { download(&app).await }
    #[cfg(not(windows))]
    { let _ = app; Err("updates are installed from the release page on this system".into()) }
}

/// Windows: installs the downloaded, verified installer. On success the app exits and the installer
/// starts the new version.
#[tauri::command]
pub fn update_install(app: AppHandle) -> Result<(), String> {
    #[cfg(windows)]
    {
        let st = app.state::<AppState>();
        let guard = st.update.found.lock().unwrap_or_else(|e| e.into_inner());
        let found = guard.as_ref().ok_or("no update was found")?;
        let bytes = found.bytes.as_ref().ok_or("the update has not been downloaded yet")?;
        let update = found.update.as_ref().ok_or("the update has not been downloaded yet")?;
        update.install(bytes).map_err(|e| format!("the update could not be installed: {e}"))
    }
    #[cfg(not(windows))]
    {
        let _ = app;
        Err("updates are installed from the release page on this system".into())
    }
}

/// Opens the page of the found release (or of the latest one) in the browser.
#[tauri::command]
pub fn update_open(app: AppHandle) -> Result<(), String> {
    let url = app.state::<AppState>().update.found.lock().unwrap_or_else(|e| e.into_inner()).as_ref().map(|f| f.url.clone()).unwrap_or_else(|| RELEASES_URL.to_string());
    open_url(&url)
}

fn open_url(url: &str) -> Result<(), String> {
    #[cfg(target_os = "linux")]
    let mut cmd = std::process::Command::new("xdg-open");
    #[cfg(target_os = "macos")]
    let mut cmd = std::process::Command::new("open");
    #[cfg(target_os = "windows")]
    let mut cmd = {
        let mut c = std::process::Command::new("cmd");
        c.arg("/c").arg("start");
        c
    };
    cmd.arg(url).spawn().map(|_| ()).map_err(|e| e.to_string())
}

/// The tray menu's "check for updates": the window shows the result.
pub fn check_from_tray(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        if let Err(e) = check(&app, false).await {
            eprintln!("talky: update check: {e}");
        }
    });
}
