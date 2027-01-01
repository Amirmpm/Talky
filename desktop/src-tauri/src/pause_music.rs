//! Pausing the music while a recording runs (Windows). Through Windows' media controls — the same
//! information the volume flyout and the keyboard's media keys use — every player that is playing is
//! paused when the recording starts and plays again when the recording ends. Nothing is touched when
//! nothing is playing, and a player that was already paused stays paused. The media controls are asked
//! on a thread of their own, so the recording starts without waiting for them; the answer comes back
//! as a `Paused` guard, and dropping it (however the recording ends) lets the music play again.
#![forbid(unsafe_code)]

/// The music paused for a recording: while this exists the players stay paused.
pub struct Paused {
    /// the worker's answer (the way to let the music play again); dropping it answers the worker
    #[cfg(windows)]
    #[allow(dead_code)] // held, not read: its end is the signal
    answer: std::sync::mpsc::Receiver<Option<std::sync::mpsc::Sender<()>>>,
}

/// Pauses every player that is playing; `None` when nothing was playing (or the setting is off, or the
/// system has no media controls). Drop the result to let the players play again.
#[cfg(not(windows))]
pub fn pause_playing() -> Option<Paused> {
    None
}

#[cfg(windows)]
mod win {
    use super::Paused;
    use std::sync::mpsc::{self, Sender};
    use windows::Media::Control::{
        GlobalSystemMediaTransportControlsSession as Session, GlobalSystemMediaTransportControlsSessionManager as Manager,
        GlobalSystemMediaTransportControlsSessionPlaybackStatus as Status,
    };

    /// The players that are playing right now.
    async fn playing() -> windows::core::Result<Vec<Session>> {
        let manager = Manager::RequestAsync()?.await?;
        let mut out = Vec::new();
        for session in manager.GetSessions()? {
            if session.GetPlaybackInfo()?.PlaybackStatus()? == Status::Playing {
                out.push(session);
            }
        }
        Ok(out)
    }

    /// The players that accepted the pause (one that cannot pause is left out and will not be started).
    async fn pause(sessions: Vec<Session>) -> windows::core::Result<Vec<Session>> {
        let mut paused = Vec::new();
        for session in sessions {
            if session.TryPauseAsync()?.await? {
                paused.push(session);
            }
        }
        Ok(paused)
    }

    async fn resume(paused: &[Session]) {
        for session in paused {
            let started = match session.TryPlayAsync() {
                Ok(operation) => operation.await,
                Err(e) => Err(e),
            };
            if let Err(e) = started {
                eprintln!("talky: media controls: the music could not be started again: {e}");
            }
        }
    }

    pub fn pause_playing() -> Option<Paused> {
        // The worker answers through a channel whose receiving end is the guard: dropping the guard
        // (however the recording ends) tells the worker to let the music play again, and an answer that
        // arrives after the guard is gone is refused and acted on at once.
        let (answer, rx) = mpsc::channel::<Option<Sender<()>>>();
        std::thread::Builder::new()
            .name("talky-pause-music".into())
            .spawn(move || {
                let sessions = match tauri::async_runtime::block_on(playing()) {
                    Ok(s) => s,
                    Err(e) => {
                        eprintln!("talky: media controls: {e}");
                        return;
                    }
                };
                let paused = tauri::async_runtime::block_on(pause(sessions)).unwrap_or_default();
                if paused.is_empty() {
                    return;
                }
                let (resume_tx, resume_rx) = mpsc::channel::<()>();
                if answer.send(Some(resume_tx)).is_err() {
                    tauri::async_runtime::block_on(resume(&paused)); // nobody holds the guard: the players go on at once
                    return;
                }
                let _ = resume_rx.recv(); // answers when the guard (the only sender) is gone
                tauri::async_runtime::block_on(resume(&paused));
            })
            .ok()?;
        Some(Paused { answer: rx })
    }
}

#[cfg(windows)]
pub fn pause_playing() -> Option<Paused> {
    win::pause_playing()
}

#[cfg(all(test, not(windows)))]
mod tests {
    #[test]
    fn without_media_controls_nothing_is_paused_and_the_guard_is_harmless() {
        let guard = super::pause_playing();
        assert!(guard.is_none());
        drop(guard);
    }
}
