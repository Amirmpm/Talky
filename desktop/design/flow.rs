//! `flow.rs` — Talky Flow: upgraded dark-glass Siri Wave Pill overlay in Rust.
//!
//! 1:1 visual & behavioral port of the upgraded PySide6 `RecordingBar` (Design #10).
//! Uses `eframe` / `egui` for smooth 50fps vector rendering and optional Win32
//! extended styles (`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT`)
//! so the floating pill never steals keyboard focus and lets mouse clicks pass through.
//!
//! Recommended `Cargo.toml` dependencies:
//! ```toml
//! [dependencies]
//! eframe = "0.29"
//! egui = "0.29"
//! [target.'cfg(windows)'.dependencies]
//! windows-sys = { version = "0.59", features = ["Win32_Foundation", "Win32_UI_WindowsAndMessaging"] }
//! ```

use std::f32::consts::PI;
use std::sync::mpsc::{self, Receiver, Sender};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use egui::{
    Align2, Color32, FontId, Pos2, Rect, Rounding, Sense, Shape, Stroke, Vec2,
};

// ---------------------------------------------------------------------------
// Layout & Palette Constants (exact 1:1 match with Design #10 PySide6 code)
// ---------------------------------------------------------------------------
pub const W: f32 = 388.0;
pub const H: f32 = 58.0;
pub const MARGIN: f32 = 26.0;
pub const BOTTOM_GAP: f32 = 26.0;
pub const SLIDE_PX: f32 = 10.0;
pub const FRAME_INTERVAL_MS: u64 = 20; // ~50 fps

pub const GLASS_TOP: Color32 = Color32::from_rgba_premultiplied(22, 20, 35, 238);
pub const GLASS_BOTTOM: Color32 = Color32::from_rgba_premultiplied(11, 10, 21, 246);
pub const TEXT: Color32 = Color32::from_rgb(255, 255, 255);
pub const SUBTEXT: Color32 = Color32::from_rgb(183, 180, 212);

pub const CYAN: Color32 = Color32::from_rgb(44, 203, 239);
pub const VIOLET: Color32 = Color32::from_rgb(139, 115, 255);
pub const ROSE: Color32 = Color32::from_rgb(255, 93, 143);
pub const SOFT_BLUE: Color32 = Color32::from_rgb(93, 168, 255);
pub const RED_A: Color32 = Color32::from_rgb(255, 107, 134);
pub const RED_B: Color32 = Color32::from_rgb(255, 45, 85);
pub const GREEN_A: Color32 = Color32::from_rgb(75, 227, 154);
pub const GREEN_B: Color32 = Color32::from_rgb(22, 179, 104);
pub const AMBER_A: Color32 = Color32::from_rgb(255, 209, 102);
pub const AMBER_B: Color32 = Color32::from_rgb(242, 158, 12);

// ---------------------------------------------------------------------------
// Thread-safe public API types
// ---------------------------------------------------------------------------
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum FlowState {
    Hidden,
    Recording,
    Busy,
    Done,
    Info,
    Warning,
    Error,
}

#[derive(Debug, Clone)]
pub struct FlowCommand {
    pub state: FlowState,
    pub title: String,
    pub subtitle: String,
}

/// Cloneable, thread-safe handle to control the floating `FlowBar` from any thread.
#[derive(Clone)]
pub struct FlowHandle {
    tx: Sender<FlowCommand>,
    level: Arc<Mutex<f32>>,
}

impl FlowHandle {
    pub fn recording(&self, subtitle: impl Into<String>) {
        let _ = self.tx.send(FlowCommand {
            state: FlowState::Recording,
            title: "در حال شنیدن…".to_string(),
            subtitle: subtitle.into(),
        });
    }

    pub fn busy(&self) {
        let _ = self.tx.send(FlowCommand {
            state: FlowState::Busy,
            title: "در حال نوشتن متن…".to_string(),
            subtitle: "چند لحظه صبر کنید".to_string(),
        });
    }

    pub fn done(&self, words: usize) {
        let _ = self.tx.send(FlowCommand {
            state: FlowState::Done,
            title: "متن درج شد".to_string(),
            subtitle: format!("{} کلمه", to_fa(&words.to_string())),
        });
    }

    pub fn message(&self, state: FlowState, title: impl Into<String>, subtitle: impl Into<String>) {
        let _ = self.tx.send(FlowCommand {
            state,
            title: title.into(),
            subtitle: subtitle.into(),
        });
    }

    pub fn hide_bar(&self) {
        let _ = self.tx.send(FlowCommand {
            state: FlowState::Hidden,
            title: String::new(),
            subtitle: String::new(),
        });
    }

    /// Update the live microphone level (0.0 .. 1.0) from your audio capture thread.
    pub fn set_level(&self, value: f32) {
        if let Ok(mut guard) = self.level.lock() {
            *guard = value.max(0.0);
        }
    }
}

/// Create a paired `(FlowHandle, FlowBar)`.
pub fn create_flow() -> (FlowHandle, FlowBar) {
    let (tx, rx) = mpsc::channel();
    let level = Arc::new(Mutex::new(0.0));
    let handle = FlowHandle {
        tx,
        level: Arc::clone(&level),
    };
    let bar = FlowBar::new(rx, level);
    (handle, bar)
}

// ---------------------------------------------------------------------------
// Utility helpers
// ---------------------------------------------------------------------------
pub fn to_fa(input: &str) -> String {
    const DIGITS: [char; 10] = ['۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹'];
    input
        .chars()
        .map(|c| {
            if let Some(d) = c.to_digit(10) {
                DIGITS[d as usize]
            } else {
                c
            }
        })
        .collect()
}

fn with_alpha(c: Color32, alpha_0_255: u8) -> Color32 {
    Color32::from_rgba_unmultiplied(c.r(), c.g(), c.b(), alpha_0_255)
}

fn lerp_color(a: Color32, b: Color32, t: f32) -> Color32 {
    let t = t.clamp(0.0, 1.0);
    let r = (a.r() as f32 + (b.r() as f32 - a.r() as f32) * t) as u8;
    let g = (a.g() as f32 + (b.g() as f32 - a.g() as f32) * t) as u8;
    let bl = (a.b() as f32 + (b.b() as f32 - a.b() as f32) * t) as u8;
    let al = (a.a() as f32 + (b.a() as f32 - a.a() as f32) * t) as u8;
    Color32::from_rgba_unmultiplied(r, g, bl, al)
}

fn ease_out_cubic(t: f32) -> f32 {
    1.0 - (1.0 - t.clamp(0.0, 1.0)).powi(3)
}

fn ease_in_cubic(t: f32) -> f32 {
    t.clamp(0.0, 1.0).powi(3)
}

// ---------------------------------------------------------------------------
// Main Floating Overlay Widget
// ---------------------------------------------------------------------------
pub struct FlowBar {
    rx: Receiver<FlowCommand>,
    level: Arc<Mutex<f32>>,

    state: FlowState,
    title: String,
    subtitle: String,
    started: Instant,
    last_ts: Instant,
    hide_at: Option<Instant>,

    // Animation states
    smooth: f32,
    wave_mix: f32,
    phase: f32,
    spin: f32,
    opacity: f32,
    target_opacity: f32,
    fade_start: Instant,
    fade_from: f32,
    fade_duration: f32,

    styled: bool,
}

impl FlowBar {
    pub fn new(rx: Receiver<FlowCommand>, level: Arc<Mutex<f32>>) -> Self {
        let now = Instant::now();
        Self {
            rx,
            level,
            state: FlowState::Hidden,
            title: String::new(),
            subtitle: String::new(),
            started: now,
            last_ts: now,
            hide_at: None,
            smooth: 0.0,
            wave_mix: 0.0,
            phase: 0.0,
            spin: 0.0,
            opacity: 0.0,
            target_opacity: 0.0,
            fade_start: now,
            fade_from: 0.0,
            fade_duration: 0.17,
            styled: false,
        }
    }

    fn apply_command(&mut self, cmd: FlowCommand) {
        let now = Instant::now();
        if cmd.state == FlowState::Hidden {
            self.start_fade_out(now);
            return;
        }

        let prev = self.state.clone();
        self.state = cmd.state.clone();
        self.title = cmd.title;
        self.subtitle = cmd.subtitle;

        if self.state == FlowState::Recording && prev != FlowState::Recording {
            self.started = now;
            self.smooth = 0.0;
        }

        let linger = match self.state {
            FlowState::Done => Some(Duration::from_millis(1350)),
            FlowState::Info => Some(Duration::from_millis(3500)),
            FlowState::Warning => Some(Duration::from_millis(4000)),
            FlowState::Error => Some(Duration::from_millis(4500)),
            _ => None,
        };
        self.hide_at = linger.map(|d| now + d);

        if self.target_opacity == 0.0 || self.opacity < 0.05 {
            self.fade_start = now;
            self.fade_from = self.opacity;
            self.target_opacity = 1.0;
            self.fade_duration = 0.18;
        }
    }

    fn start_fade_out(&mut self, now: Instant) {
        if self.target_opacity == 0.0 {
            return;
        }
        self.fade_start = now;
        self.fade_from = self.opacity;
        self.target_opacity = 0.0;
        self.fade_duration = 0.23;
    }

    fn accent_colors(&self) -> (Color32, Color32) {
        match self.state {
            FlowState::Recording => (ROSE, RED_B),
            FlowState::Busy => (CYAN, VIOLET),
            FlowState::Done => (GREEN_A, GREEN_B),
            FlowState::Warning => (AMBER_A, AMBER_B),
            FlowState::Error => (RED_A, RED_B),
            FlowState::Info => (CYAN, VIOLET),
            FlowState::Hidden => (VIOLET, CYAN),
        }
    }

    fn step(&mut self) {
        let now = Instant::now();
        let dt = (now - self.last_ts).as_secs_f32().clamp(0.001, 0.06);
        self.last_ts = now;

        while let Ok(cmd) = self.rx.try_recv() {
            self.apply_command(cmd);
        }

        // Update fade / slide easing
        let t = ((now - self.fade_start).as_secs_f32() / self.fade_duration).clamp(0.0, 1.0);
        if self.target_opacity > 0.5 {
            self.opacity = self.fade_from + (self.target_opacity - self.fade_from) * ease_out_cubic(t);
        } else {
            self.opacity = self.fade_from + (self.target_opacity - self.fade_from) * ease_in_cubic(t);
            if t >= 1.0 {
                self.state = FlowState::Hidden;
            }
        }

        let target_mix = match self.state {
            FlowState::Recording => {
                let raw = self.level.lock().map(|v| *v).unwrap_or(0.0).max(0.0);
                let lv = (raw.sqrt() * 2.5).min(1.0);
                let speed = if lv > self.smooth { 18.0 } else { 7.0 };
                self.smooth += (lv - self.smooth) * (dt * speed).min(1.0);
                self.phase += dt * (4.8 + self.smooth * 3.8);
                1.0
            }
            FlowState::Busy => {
                self.smooth += (0.28 - self.smooth) * (dt * 5.0).min(1.0);
                self.phase += dt * 3.2;
                self.spin = (self.spin + dt * 260.0) % 360.0;
                0.92
            }
            _ => {
                self.smooth += (0.0 - self.smooth) * (dt * 8.0).min(1.0);
                self.phase += dt * 2.0;
                0.0
            }
        };

        self.wave_mix += (target_mix - self.wave_mix) * (dt * 10.0).min(1.0);

        if let Some(deadline) = self.hide_at {
            if now >= deadline {
                self.hide_at = None;
                self.start_fade_out(now);
            }
        }
    }

    fn apply_win32_noactivate(&mut self, hwnd_raw: isize) {
        if self.styled {
            return;
        }
        #[cfg(windows)]
        unsafe {
            use windows_sys::Win32::Foundation::HWND;
            use windows_sys::Win32::UI::WindowsAndMessaging::{
                GetWindowLongW, SetWindowLongW, GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW,
                WS_EX_TRANSPARENT,
            };
            let hwnd = hwnd_raw as HWND;
            let style = GetWindowLongW(hwnd, GWL_EXSTYLE);
            SetWindowLongW(
                hwnd,
                GWL_EXSTYLE,
                style | WS_EX_NOACTIVATE as i32 | WS_EX_TOOLWINDOW as i32 | WS_EX_TRANSPARENT as i32,
            );
        }
        let _ = hwnd_raw;
        self.styled = true;
    }

    fn paint_pill(&self, painter: &egui::Painter, rect: Rect) {
        if self.opacity <= 0.01 {
            return;
        }
        let slide_y = (1.0 - self.opacity) * SLIDE_PX;
        let pill = rect.translate(Vec2::new(0.0, slide_y));
        let radius = pill.height() * 0.5;
        let rounding = Rounding::same(radius);
        let (a, b) = self.accent_colors();

        let scale_a = |alpha: u8| -> u8 { (alpha as f32 * self.opacity) as u8 };

        // 1. Soft multi-layer dark shadow
        for i in (1..=12).rev() {
            let fi = i as f32;
            let alpha = scale_a((5.0 + (12.0 - fi) * 1.45) as u8);
            let sr = pill
                .expand2(Vec2::new(fi, fi))
                .translate(Vec2::new(0.0, 5.5));
            painter.rect_filled(sr, Rounding::same(sr.height() * 0.5), with_alpha(Color32::from_rgb(5, 4, 14), alpha));
        }

        // State-tinted ambient bloom under the pill
        let bloom_r = pill.width() * 0.36;
        let bloom_alpha = scale_a((34.0 + if self.state == FlowState::Recording { self.smooth * 28.0 } else { 0.0 }) as u8);
        painter.circle_filled(
            Pos2::new(pill.center().x, pill.bottom() - 4.0),
            bloom_r * 0.42,
            with_alpha(a, bloom_alpha / 3),
        );

        // 2. Glass body (top/bottom vertical gradient approximated with crisp layered rects)
        painter.rect_filled(pill, rounding, with_alpha(GLASS_BOTTOM, scale_a(246)));
        let top_half = Rect::from_min_max(pill.min, Pos2::new(pill.right(), pill.center().y + 4.0));
        painter.rect_filled(
            top_half,
            Rounding {
                nw: radius,
                ne: radius,
                sw: 0.0,
                se: 0.0,
            },
            with_alpha(GLASS_TOP, scale_a(210)),
        );

        // Subtle inner ambient wash from wave side (left)
        let wash_alpha = scale_a((36.0 * self.wave_mix.max(0.25)) as u8);
        painter.circle_filled(Pos2::new(pill.left() + 86.0, pill.center().y), 42.0, with_alpha(a, wash_alpha / 2));
        painter.circle_filled(Pos2::new(pill.left() + 108.0, pill.center().y), 38.0, with_alpha(b, wash_alpha / 3));

        // Top glass specular sheen
        let sheen_rect = Rect::from_min_max(
            Pos2::new(pill.left() + 18.0, pill.top() + 2.0),
            Pos2::new(pill.right() - 18.0, pill.top() + 12.0),
        );
        painter.rect_filled(
            sheen_rect,
            Rounding::same(5.0),
            with_alpha(Color32::WHITE, scale_a(18)),
        );

        // Outer crisp rim with subtle tinted border
        let rim = lerp_color(Color32::from_rgba_unmultiplied(255, 255, 255, 48), a, 0.35);
        painter.rect_stroke(
            pill.shrink(0.5),
            Rounding::same(radius - 0.5),
            Stroke::new(1.15, with_alpha(rim, scale_a(68))),
        );

        // 3. Right status indicator (RTL)
        let ind_center = Pos2::new(pill.right() - 28.0, pill.center().y);
        self.paint_indicator(painter, ind_center, a, b, scale_a);

        // 4. Text area (Right-aligned RTL)
        let wave_w = if self.wave_mix > 0.03 { 158.0 } else { 0.0 };
        let text_right = ind_center.x - 22.0;
        let sub = if self.state == FlowState::Recording {
            let secs = self.started.elapsed().as_secs();
            let clock = format!("{}:{}", to_fa(&(secs / 60).to_string()), to_fa(&format!("{:02}", secs % 60)));
            if self.subtitle.is_empty() {
                clock
            } else {
                format!("{clock}  ·  {}", self.subtitle)
            }
        } else {
            self.subtitle.clone()
        };

        if !sub.is_empty() {
            painter.text(
                Pos2::new(text_right, pill.center().y - 8.5),
                Align2::RIGHT_CENTER,
                &self.title,
                FontId::proportional(13.8),
                with_alpha(TEXT, scale_a(255)),
            );
            painter.text(
                Pos2::new(text_right, pill.center().y + 10.5),
                Align2::RIGHT_CENTER,
                &sub,
                FontId::proportional(11.0),
                with_alpha(SUBTEXT, scale_a(255)),
            );
        } else {
            painter.text(
                Pos2::new(text_right, pill.center().y),
                Align2::RIGHT_CENTER,
                &self.title,
                FontId::proportional(14.2),
                with_alpha(TEXT, scale_a(255)),
            );
        }

        // 5. 4-layer glowing Siri harmonic ribbons on the left side
        if wave_w > 0.0 {
            let wave_rect = Rect::from_min_size(
                Pos2::new(pill.left() + 16.0, pill.top() + 8.0),
                Vec2::new(wave_w, pill.height() - 16.0),
            );
            self.paint_siri_waves(painter, wave_rect, scale_a);
        }
    }

    fn paint_indicator(
        &self,
        painter: &egui::Painter,
        c: Pos2,
        a: Color32,
        b: Color32,
        scale_a: impl Fn(u8) -> u8,
    ) {
        match self.state {
            FlowState::Recording => {
                // Soft breathing halo
                let halo_r = 11.0 + self.smooth * 9.0 + (self.phase * 0.8).sin() * 1.2;
                painter.circle_filled(c, halo_r, with_alpha(ROSE, scale_a(55)));
                painter.circle_filled(c, halo_r * 0.68, with_alpha(RED_B, scale_a(95)));

                // Expanding radar pulse ring
                let pulse = (self.phase * 0.28) % 1.0;
                let ring_r = 7.5 + pulse * (9.0 + self.smooth * 5.0);
                let ring_alpha = scale_a(((1.0 - pulse) * (70.0 + self.smooth * 90.0)) as u8);
                painter.circle_stroke(c, ring_r, Stroke::new(1.3, with_alpha(ROSE, ring_alpha)));

                // Glowing core dot
                painter.circle_filled(c, 6.8 + self.smooth * 1.2, with_alpha(RED_B, scale_a(255)));
                painter.circle_filled(
                    Pos2::new(c.x - 1.4, c.y - 1.5),
                    3.2,
                    with_alpha(Color32::from_rgb(255, 179, 201), scale_a(210)),
                );
            }
            FlowState::Busy => {
                // Spinning arc ring
                let start_ang = self.spin.to_radians();
                let segs = 28;
                let r = 11.5;
                let mut pts = Vec::with_capacity(segs + 1);
                for i in 0..=segs {
                    let ang = start_ang + (i as f32 / segs as f32) * (PI * 1.35);
                    pts.push(Pos2::new(c.x + ang.cos() * r, c.y + ang.sin() * r));
                }
                painter.add(Shape::line(pts, Stroke::new(2.4, with_alpha(CYAN, scale_a(235)))));

                let dot_r = 3.2 + 0.9 * (self.phase * 1.1).sin();
                painter.circle_filled(c, dot_r, with_alpha(CYAN, scale_a(255)));
            }
            FlowState::Done | FlowState::Error | FlowState::Warning | FlowState::Info => {
                painter.circle_filled(c, 16.0, with_alpha(a, scale_a(70)));
                painter.circle_filled(c, 11.5, with_alpha(lerp_color(a, b, 0.5), scale_a(255)));
                let st = Stroke::new(2.2, with_alpha(TEXT, scale_a(255)));
                match self.state {
                    FlowState::Done => {
                        painter.add(Shape::line(
                            vec![
                                Pos2::new(c.x - 4.8, c.y + 0.3),
                                Pos2::new(c.x - 1.3, c.y + 3.8),
                                Pos2::new(c.x + 5.0, c.y - 3.6),
                            ],
                            st,
                        ));
                    }
                    FlowState::Error => {
                        painter.line_segment([Pos2::new(c.x - 3.8, c.y - 3.8), Pos2::new(c.x + 3.8, c.y + 3.8)], st);
                        painter.line_segment([Pos2::new(c.x + 3.8, c.y - 3.8), Pos2::new(c.x - 3.8, c.y + 3.8)], st);
                    }
                    FlowState::Warning => {
                        painter.line_segment([Pos2::new(c.x, c.y - 4.6), Pos2::new(c.x, c.y + 1.0)], st);
                        painter.circle_filled(Pos2::new(c.x, c.y + 4.5), 1.4, with_alpha(TEXT, scale_a(255)));
                    }
                    _ => {
                        painter.circle_filled(Pos2::new(c.x, c.y - 4.5), 1.4, with_alpha(TEXT, scale_a(255)));
                        painter.line_segment([Pos2::new(c.x, c.y - 1.0), Pos2::new(c.x, c.y + 4.6)], st);
                    }
                }
            }
            FlowState::Hidden => {}
        }
    }

    fn paint_siri_waves(
        &self,
        painter: &egui::Painter,
        rect: Rect,
        scale_a: impl Fn(u8) -> u8,
    ) {
        let mid_y = rect.center().y;
        let w = rect.width();
        let max_amp = (rect.height() * 0.46) * (0.28 + self.smooth * 0.72) * self.wave_mix;
        if max_amp < 0.4 {
            return;
        }

        // Subtle center horizon line
        painter.line_segment(
            [Pos2::new(rect.left() + 10.0, mid_y), Pos2::new(rect.right() - 10.0, mid_y)],
            Stroke::new(1.0, with_alpha(Color32::WHITE, scale_a((28.0 * self.wave_mix) as u8))),
        );

        // (color, frequency, phase_offset, speed_mult, amp_scale, core_width)
        let ribbons: [(Color32, f32, f32, f32, f32, f32); 4] = if self.state == FlowState::Recording {
            [
                (CYAN, 2.2, 0.0, 1.00, 0.92, 2.1),
                (VIOLET, 3.0, 1.7, 1.28, 0.80, 2.0),
                (ROSE, 1.8, 3.1, 0.82, 0.96, 2.2),
                (Color32::WHITE, 2.6, 0.8, 1.12, 0.48, 1.2),
            ]
        } else {
            [
                (CYAN, 1.9, 0.0, 0.85, 0.78, 2.0),
                (VIOLET, 2.5, 1.9, 1.05, 0.72, 1.9),
                (SOFT_BLUE, 1.5, 3.4, 0.70, 0.82, 1.8),
                (Color32::WHITE, 2.2, 0.9, 0.95, 0.36, 1.0),
            ]
        };

        let steps = 52;
        for (color, freq, ph_off, spd, amp_scale, core_w) in ribbons {
            let mut pts = Vec::with_capacity(steps + 1);
            for i in 0..=steps {
                let u = i as f32 / steps as f32;
                let env = (u * PI).sin().powf(1.45);
                let angle = u * freq * PI * 2.0 - self.phase * spd + ph_off;
                let y_off = (angle.sin() + 0.25 * (angle * 2.0 + 0.7).sin()) * max_amp * amp_scale * env;
                pts.push(Pos2::new(rect.left() + u * w, mid_y + y_off));
            }

            // Soft outer glow pass
            let glow_alpha = scale_a((72.0 * self.wave_mix) as u8);
            painter.add(Shape::line(pts.clone(), Stroke::new(core_w + 4.4, with_alpha(color, glow_alpha))));

            // Crisp bright core pass
            let core_alpha = scale_a((220.0 * self.wave_mix) as u8);
            painter.add(Shape::line(pts, Stroke::new(core_w, with_alpha(color, core_alpha))));
        }
    }
}

impl eframe::App for FlowBar {
    fn clear_color(&self, _visuals: &egui::Visuals) -> [f32; 4] {
        [0.0, 0.0, 0.0, 0.0] // fully transparent background
    }

    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        self.step();

        // Keep native window click-through & no-activate on Windows when HWND is available
        if !self.styled {
            let _ = _frame;
            self.apply_win32_noactivate(0);
        }

        egui::CentralPanel::default()
            .frame(egui::Frame::none())
            .show(ctx, |ui| {
                let (resp, painter) = ui.allocate_painter(
                    Vec2::new(W + 2.0 * MARGIN, H + 2.0 * MARGIN),
                    Sense::hover(),
                );
                let pill_rect = Rect::from_min_size(
                    Pos2::new(resp.rect.left() + MARGIN, resp.rect.top() + MARGIN),
                    Vec2::new(W, H),
                );
                self.paint_pill(&painter, pill_rect);
            });

        ctx.request_repaint_after(Duration::from_millis(FRAME_INTERVAL_MS));
    }
}

/// Launch helper for standalone testing:
/// ```no_run
/// fn main() -> eframe::Result<()> {
///     let (handle, bar) = flow::create_flow();
///     handle.recording("Esc برای لغو");
///     handle.set_level(0.45);
///     flow::run_flow(bar)
/// }
/// ```
pub fn run_flow(bar: FlowBar) -> eframe::Result<()> {
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([W + 2.0 * MARGIN, H + 2.0 * MARGIN])
            .with_decorations(false)
            .with_transparent(true)
            .with_always_on_top()
            .with_mouse_passthrough(true)
            .with_taskbar(false)
            .with_resizable(false),
        ..Default::default()
    };

    eframe::run_native("Talky Flow", options, Box::new(|_cc| Ok(Box::new(bar))))
}