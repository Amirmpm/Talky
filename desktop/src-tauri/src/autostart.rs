//! Talky starts with Windows when the user asks for it in Settings. The start entry (the current user's Run
//! key on Windows, a login item on macOS, an autostart file on Linux) always passes `--autostart`, so the
//! app knows it was started by the system and can stay in the tray until the user opens it.
use auto_launch::{AutoLaunch, AutoLaunchBuilder};

fn manager() -> Result<AutoLaunch, String> {
    let exe = std::env::current_exe().map_err(|e| format!("cannot find the program's own path: {e}"))?;
    let mut builder = AutoLaunchBuilder::new();
    builder.set_app_name("Talky");
    builder.set_app_path(&exe.display().to_string());
    builder.set_args(&["--autostart"]);
    // the signed-in user's own start entries: no administrator rights are needed or asked for
    #[cfg(windows)]
    builder.set_windows_enable_mode(auto_launch::WindowsEnableMode::CurrentUser);
    builder.build().map_err(|e| format!("cannot prepare the start entry: {e}"))
}

/// Registers or removes the start entry and reports whether it is in place afterwards.
pub fn set(enabled: bool) -> Result<bool, String> {
    let m = manager()?;
    let done = if enabled { m.enable() } else { m.disable() };
    match done {
        Ok(()) => {}
        // removing an entry that is not there is the result asked for
        Err(auto_launch::Error::Io(e)) if e.kind() == std::io::ErrorKind::NotFound => {}
        Err(e) => return Err(format!("cannot {} the start entry: {e}", if enabled { "register" } else { "remove" })),
    }
    is_enabled()
}

/// Whether the system starts Talky at sign-in (Windows also answers no when the user switched it off in
/// Task Manager's startup apps).
pub fn is_enabled() -> Result<bool, String> {
    manager()?.is_enabled().map_err(|e| format!("cannot read the start entry: {e}"))
}
