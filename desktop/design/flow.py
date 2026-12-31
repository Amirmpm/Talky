"""The recording bar: an upgraded dark-glass Siri wave pill at the bottom of the screen.

It must never take the keyboard focus (the text goes to whatever window the
user is typing in), so it is a frameless tool window that is shown without
activation, cannot be focused and lets mouse clicks pass through.
"""
import ctypes
import math
import time

from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QConicalGradient,
    QCursor,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
    QTextOption,
)
from PySide6.QtWidgets import QWidget

from . import theme
from .theme import fa

W, H = 388, 58          # sleek, low-profile pill
MARGIN = 26             # extra room for soft ambient glow & pulse rings
BOTTOM_GAP = 26         # distance above the taskbar
SLIDE_PX = 10           # subtle vertical slide distance on show/hide

GLASS_TOP = QColor(24, 22, 38, 238)
GLASS_BOTTOM = QColor(12, 11, 22, 246)
TEXT = QColor("#FFFFFF")
SUBTEXT = QColor("#B7B4D4")

CYAN = QColor("#2CCBEF")
VIOLET = QColor("#8B73FF")
ROSE = QColor("#FF5D8F")
RED_A, RED_B = QColor("#FF6B86"), QColor("#FF2D55")
GREEN_A, GREEN_B = QColor("#4BE39A"), QColor("#16B368")
AMBER_A, AMBER_B = QColor("#FFD166"), QColor("#F29E0C")

GWL_EXSTYLE = -20
WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT = 0x08000000, 0x80, 0x20


class RecordingBar(QWidget):
    # thread-safe entry points: emit from any thread
    request = Signal(str, str, str)  # state, title, subtitle

    def __init__(self, level_source=None):
        super().__init__(
            None,
            Qt.Tool
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus
            | Qt.WindowTransparentForInput
            | Qt.NoDropShadowWindowHint,
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_NoSystemBackground)
        self.setLayoutDirection(Qt.RightToLeft)
        self.setFixedSize(W + 2 * MARGIN, H + 2 * MARGIN)
        self.level_source = level_source or (lambda: 0.0)

        self.state = "hidden"
        self.title = ""
        self.subtitle = ""
        self.started = 0.0

        self._smooth = 0.0          # smoothed voice loudness (0..1)
        self._wave_mix = 0.0        # smooth wave visibility transition (0..1)
        self._phase = 0.0           # continuous wave phase
        self._spin = 0.0            # busy indicator angle
        self._last_ts = time.monotonic()
        self._hide_at = None
        self._styled = False
        self._anchor_pos = QPoint(0, 0)

        self._timer = QTimer(self)
        self._timer.setInterval(20)  # ~50 fps for silky Siri ribbons
        self._timer.timeout.connect(self._frame)

        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.finished.connect(self._fade_done)

        self._slide = QPropertyAnimation(self, b"pos", self)
        self.request.connect(self._apply)

    # ----- public API (call from any thread) -----
    def recording(self, subtitle=""):
        self.request.emit("recording", "در حال شنیدن…", subtitle)

    def busy(self):
        self.request.emit("busy", "در حال نوشتن متن…", "چند لحظه صبر کنید")

    def done(self, words: int):
        self.request.emit("done", "متن درج شد", f"{fa(words)} کلمه")

    def message(self, kind, title, subtitle=""):
        """kind: info | warning | error"""
        self.request.emit(kind, title, subtitle)

    def hide_bar(self):
        self.request.emit("hidden", "", "")

    # ----- internals (UI thread) -----
    def _apply(self, state, title, subtitle):
        if state == "hidden":
            self._start_fade_out()
            return
        prev = self.state
        self.state, self.title, self.subtitle = state, title, subtitle
        if state == "recording" and prev != "recording":
            self.started = time.monotonic()
            self._smooth = 0.0
        linger = {"done": 1.35, "info": 3.5, "warning": 4.0, "error": 4.5}.get(state)
        self._hide_at = time.monotonic() + linger if linger else None

        if not self.isVisible() or self._fade.endValue() == 0.0:
            self._place()
            self._fade.stop()
            self._slide.stop()
            self.setWindowOpacity(0.0)
            self.move(self._anchor_pos.x(), self._anchor_pos.y() + SLIDE_PX)
            self.show()
            self._make_noactivate()

            self._fade.setDuration(170)
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.setEasingCurve(QEasingCurve.OutCubic)
            self._fade.start()

            self._slide.setDuration(210)
            self._slide.setStartValue(self.pos())
            self._slide.setEndValue(self._anchor_pos)
            self._slide.setEasingCurve(QEasingCurve.OutCubic)
            self._slide.start()

        self._last_ts = time.monotonic()
        self._timer.start()
        self.update()

    def _start_fade_out(self):
        if not self.isVisible() or self._fade.endValue() == 0.0:
            return
        self._fade.stop()
        self._slide.stop()

        self._fade.setDuration(230)
        self._fade.setStartValue(self.windowOpacity())
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve.InCubic)
        self._fade.start()

        self._slide.setDuration(230)
        self._slide.setStartValue(self.pos())
        self._slide.setEndValue(QPoint(self._anchor_pos.x(), self._anchor_pos.y() + SLIDE_PX))
        self._slide.setEasingCurve(QEasingCurve.InCubic)
        self._slide.start()

    def _fade_done(self):
        if self._fade.endValue() == 0.0:
            self.hide()
            self._timer.stop()
            self.state = "hidden"

    def _make_noactivate(self):
        if self._styled:
            return
        try:
            hwnd = int(self.winId())
            u = ctypes.windll.user32
            u.GetWindowLongW.restype = ctypes.c_long
            style = u.GetWindowLongW(hwnd, GWL_EXSTYLE)
            u.SetWindowLongW(
                hwnd,
                GWL_EXSTYLE,
                style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TRANSPARENT,
            )
        except Exception:
            pass
        self._styled = True

    def _place(self):
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        x = area.center().x() - self.width() // 2
        y = area.bottom() - self.height() - BOTTOM_GAP + MARGIN
        self._anchor_pos = QPoint(x, y)
        self.move(self._anchor_pos)

    def _frame(self):
        now = time.monotonic()
        dt = min(0.06, max(0.001, now - self._last_ts))
        self._last_ts = now

        if self.state == "recording":
            try:
                raw = max(float(self.level_source()), 0.0)
            except Exception:
                raw = 0.0
            lv = min(1.0, (raw ** 0.5) * 2.5)
            # fast attack, smooth silky decay
            if lv > self._smooth:
                self._smooth += (lv - self._smooth) * min(1.0, dt * 18.0)
            else:
                self._smooth += (lv - self._smooth) * min(1.0, dt * 7.0)
            self._phase += dt * (4.8 + self._smooth * 3.8)
            target_mix = 1.0
        elif self.state == "busy":
            self._smooth += (0.28 - self._smooth) * min(1.0, dt * 5.0)
            self._phase += dt * 3.2
            self._spin = (self._spin + dt * 260.0) % 360.0
            target_mix = 0.92
        else:
            self._smooth += (0.0 - self._smooth) * min(1.0, dt * 8.0)
            self._phase += dt * 2.0
            target_mix = 0.0

        self._wave_mix += (target_mix - self._wave_mix) * min(1.0, dt * 10.0)

        if self._hide_at and now >= self._hide_at:
            self._hide_at = None
            self._start_fade_out()
        self.update()

    # ----- color helpers -----
    def _accent_colors(self):
        return {
            "recording": (ROSE, RED_B),
            "busy": (CYAN, VIOLET),
            "done": (GREEN_A, GREEN_B),
            "warning": (AMBER_A, AMBER_B),
            "error": (RED_A, RED_B),
            "info": (CYAN, VIOLET),
        }.get(self.state, (VIOLET, CYAN))

    # ----- painting -----
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setLayoutDirection(Qt.RightToLeft)

        pill = QRectF(MARGIN, MARGIN, W, H)
        radius = H / 2

        self._paint_shadow(p, pill, radius)
        self._paint_glass_body(p, pill, radius)

        # Right status indicator
        ind_cx = pill.right() - 28
        ind_cy = pill.center().y()
        self._paint_indicator(p, QPointF(ind_cx, ind_cy))

        # Siri multi-ribbon wave on the left side when active/fading
        wave_w = 158.0 if self._wave_mix > 0.03 else 0.0
        text_right = ind_cx - 22
        text_left = pill.left() + 18 + (wave_w + 8 if wave_w else 0)
        text_rect = QRectF(text_left, pill.top() + 8, max(20.0, text_right - text_left), H - 16)
        self._paint_text(p, text_rect)

        if wave_w:
            wave_rect = QRectF(pill.left() + 16, pill.top() + 8, wave_w, H - 16)
            self._paint_siri_waves(p, wave_rect)

    def _paint_shadow(self, p, pill, radius):
        a, _ = self._accent_colors()
        p.setPen(Qt.NoPen)
        # Soft dark drop shadow
        for i in range(12, 0, -1):
            alpha = int(5 + (12 - i) * 1.45)
            p.setBrush(QColor(5, 4, 14, alpha))
            r = pill.adjusted(-i, -i + 5, i, i + 6)
            p.drawRoundedRect(r, r.height() / 2, r.height() / 2)

        # Subtle state-tinted ambient bloom under the pill
        bloom_center = QPointF(pill.center().x(), pill.bottom() - 4)
        rg = QRadialGradient(bloom_center, pill.width() * 0.42)
        bloom_alpha = int(34 + (self._smooth * 28 if self.state == "recording" else 0))
        rg.setColorAt(0.0, QColor(a.red(), a.green(), a.blue(), bloom_alpha))
        rg.setColorAt(1.0, QColor(a.red(), a.green(), a.blue(), 0))
        p.setBrush(rg)
        p.drawEllipse(bloom_center, pill.width() * 0.42, 24)

    def _paint_glass_body(self, p, pill, radius):
        a, b = self._accent_colors()

        # Clip inner contents to rounded pill
        clip = QPainterPath()
        clip.addRoundedRect(pill, radius, radius)

        p.save()
        p.setClipPath(clip)

        # Base dark glass gradient
        bg = QLinearGradient(pill.topLeft(), pill.bottomLeft())
        bg.setColorAt(0.0, GLASS_TOP)
        bg.setColorAt(1.0, GLASS_BOTTOM)
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRect(pill)

        # Subtle inner ambient wash from the wave side (left)
        wash = QRadialGradient(QPointF(pill.left() + 86, pill.center().y()), 135)
        wash_alpha = int(36 * max(self._wave_mix, 0.25))
        wash.setColorAt(0.0, QColor(a.red(), a.green(), a.blue(), wash_alpha))
        wash.setColorAt(0.55, QColor(b.red(), b.green(), b.blue(), wash_alpha // 2))
        wash.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.setBrush(wash)
        p.drawRect(pill)

        # Top glass specular sheen
        sheen = QLinearGradient(pill.topLeft(), QPointF(pill.left(), pill.top() + H * 0.48))
        sheen.setColorAt(0.0, QColor(255, 255, 255, 24))
        sheen.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setBrush(sheen)
        p.drawRect(QRectF(pill.left(), pill.top(), pill.width(), H * 0.48))
        p.restore()

        # Crisp outer rim + subtle tinted shimmer
        rim = QLinearGradient(pill.topLeft(), pill.bottomRight())
        rim.setColorAt(0.0, QColor(255, 255, 255, 48))
        rim.setColorAt(0.45, QColor(a.red(), a.green(), a.blue(), 68))
        rim.setColorAt(1.0, QColor(255, 255, 255, 28))
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(rim, 1.15))
        p.drawRoundedRect(pill.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5, radius - 0.5)

    def _paint_indicator(self, p, center: QPointF):
        a, b = self._accent_colors()
        p.save()

        if self.state == "recording":
            # Soft breathing halo + radar ring synced to voice
            halo_r = 11.0 + self._smooth * 9.0 + math.sin(self._phase * 0.8) * 1.2
            rg = QRadialGradient(center, halo_r)
            rg.setColorAt(0.0, QColor(ROSE.red(), ROSE.green(), ROSE.blue(), 135))
            rg.setColorAt(0.55, QColor(RED_B.red(), RED_B.green(), RED_B.blue(), 55))
            rg.setColorAt(1.0, QColor(ROSE.red(), ROSE.green(), ROSE.blue(), 0))
            p.setPen(Qt.NoPen)
            p.setBrush(rg)
            p.drawEllipse(center, halo_r, halo_r)

            # Expanding subtle outer pulse ring
            pulse = (self._phase * 0.28) % 1.0
            ring_r = 7.5 + pulse * (9.0 + self._smooth * 5.0)
            ring_alpha = int((1.0 - pulse) * (70 + self._smooth * 90))
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(ROSE.red(), ROSE.green(), ROSE.blue(), ring_alpha), 1.3))
            p.drawEllipse(center, ring_r, ring_r)

            # Glowing core dot
            dg = QRadialGradient(QPointF(center.x() - 1.5, center.y() - 1.8), 7.5)
            dg.setColorAt(0.0, QColor("#FFB3C9"))
            dg.setColorAt(0.45, ROSE)
            dg.setColorAt(1.0, RED_B)
            p.setPen(Qt.NoPen)
            p.setBrush(dg)
            p.drawEllipse(center, 6.8 + self._smooth * 1.2, 6.8 + self._smooth * 1.2)

        elif self.state == "busy":
            # Sleek spinning conical ring
            ring = QRectF(center.x() - 11.5, center.y() - 11.5, 23, 23)
            cg = QConicalGradient(center, -self._spin)
            cg.setColorAt(0.0, CYAN)
            cg.setColorAt(0.45, QColor(VIOLET.red(), VIOLET.green(), VIOLET.blue(), 190))
            cg.setColorAt(0.75, QColor(VIOLET.red(), VIOLET.green(), VIOLET.blue(), 0))
            cg.setColorAt(1.0, CYAN)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(cg, 2.4, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(ring, 0, 360 * 16)

            # Pulsing tiny center dot
            dot_r = 3.2 + 0.9 * math.sin(self._phase * 1.1)
            p.setPen(Qt.NoPen)
            p.setBrush(CYAN)
            p.drawEllipse(center, dot_r, dot_r)

        else:
            # Miniature glowing badge with vector icon
            rg = QRadialGradient(center, 16)
            rg.setColorAt(0.0, QColor(a.red(), a.green(), a.blue(), 95))
            rg.setColorAt(1.0, QColor(a.red(), a.green(), a.blue(), 0))
            p.setPen(Qt.NoPen)
            p.setBrush(rg)
            p.drawEllipse(center, 16, 16)

            bg = QLinearGradient(
                QPointF(center.x() - 11, center.y() - 11),
                QPointF(center.x() + 11, center.y() + 11),
            )
            bg.setColorAt(0.0, a)
            bg.setColorAt(1.0, b)
            p.setBrush(bg)
            p.drawEllipse(center, 11.5, 11.5)

            cx, cy = center.x(), center.y()
            p.setBrush(Qt.NoBrush)
            if self.state == "done":
                path = QPainterPath(QPointF(cx - 4.8, cy + 0.3))
                path.lineTo(QPointF(cx - 1.3, cy + 3.8))
                path.lineTo(QPointF(cx + 5.0, cy - 3.6))
                p.setPen(QPen(TEXT, 2.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
                p.drawPath(path)
            elif self.state == "error":
                p.setPen(QPen(TEXT, 2.2, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(cx - 3.8, cy - 3.8), QPointF(cx + 3.8, cy + 3.8))
                p.drawLine(QPointF(cx + 3.8, cy - 3.8), QPointF(cx - 3.8, cy + 3.8))
            elif self.state == "warning":
                p.setPen(QPen(TEXT, 2.2, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(cx, cy - 4.6), QPointF(cx, cy + 1.0))
                p.drawPoint(QPointF(cx, cy + 4.5))
            else:  # info
                p.setPen(QPen(TEXT, 2.2, Qt.SolidLine, Qt.RoundCap))
                p.drawPoint(QPointF(cx, cy - 4.5))
                p.drawLine(QPointF(cx, cy - 1.0), QPointF(cx, cy + 4.6))

        p.restore()

    def _paint_text(self, p, rect: QRectF):
        sub = self.subtitle
        if self.state == "recording":
            secs = int(time.monotonic() - self.started)
            clock = f"{fa(secs // 60)}:{fa(f'{secs % 60:02d}')}"
            sub = f"{clock}  ·  {sub}" if sub else clock

        # Force RTL so lines starting with "Esc" or digits stay properly aligned
        opt = QTextOption(Qt.AlignRight | Qt.AlignVCenter)
        opt.setTextDirection(Qt.RightToLeft)
        opt.setWrapMode(QTextOption.NoWrap)

        if sub:
            p.setPen(TEXT)
            p.setFont(theme.font(10.6, 600))
            title_rect = QRectF(rect.left(), rect.top(), rect.width(), rect.height() * 0.54)
            p.drawText(title_rect, self._elide(p, self.title, rect.width()), opt)

            p.setPen(SUBTEXT)
            p.setFont(theme.font(8.4, 400))
            sub_rect = QRectF(
                rect.left(), rect.top() + rect.height() * 0.54, rect.width(), rect.height() * 0.46
            )
            p.drawText(sub_rect, self._elide(p, sub, rect.width()), opt)
        else:
            p.setPen(TEXT)
            p.setFont(theme.font(11.0, 600))
            p.drawText(rect, self._elide(p, self.title, rect.width()), opt)

    @staticmethod
    def _elide(p, text, width):
        return p.fontMetrics().elidedText(text, Qt.ElideRight, int(width))

    def _paint_siri_waves(self, p, rect: QRectF):
        """Draw 4 layered glowing Siri-style harmonic ribbons tapered smoothly at both ends."""
        mid_y = rect.center().y()
        w = rect.width()
        max_amp = (rect.height() * 0.46) * (0.28 + self._smooth * 0.72) * self._wave_mix
        if max_amp < 0.4:
            return

        # (color, frequency, phase_offset, speed_mult, amp_scale, core_width)
        if self.state == "recording":
            ribbons = (
                (CYAN,   2.2, 0.0, 1.00, 0.92, 2.1),
                (VIOLET, 3.0, 1.7, 1.28, 0.80, 2.0),
                (ROSE,   1.8, 3.1, 0.82, 0.96, 2.2),
                (QColor(255, 255, 255), 2.6, 0.8, 1.12, 0.48, 1.2),
            )
        else:  # serene aurora ribbon for busy
            ribbons = (
                (CYAN,   1.9, 0.0, 0.85, 0.78, 2.0),
                (VIOLET, 2.5, 1.9, 1.05, 0.72, 1.9),
                (QColor("#5DA8FF"), 1.5, 3.4, 0.70, 0.82, 1.8),
                (QColor(255, 255, 255), 2.2, 0.9, 0.95, 0.36, 1.0),
            )

        steps = 52
        p.save()
        p.setBrush(Qt.NoBrush)

        # Subtle center horizon line fading at edges
        hg = QLinearGradient(rect.left(), mid_y, rect.right(), mid_y)
        hg.setColorAt(0.0, QColor(255, 255, 255, 0))
        hg.setColorAt(0.5, QColor(255, 255, 255, int(28 * self._wave_mix)))
        hg.setColorAt(1.0, QColor(255, 255, 255, 0))
        p.setPen(QPen(hg, 1.0))
        p.drawLine(QPointF(rect.left(), mid_y), QPointF(rect.right(), mid_y))

        for color, freq, ph_off, spd, amp_scale, core_w in ribbons:
            path = QPainterPath()
            for i in range(steps + 1):
                u = i / steps
                # Smooth bell envelope so ribbons taper seamlessly to 0 on left & right
                env = math.pow(math.sin(u * math.pi), 1.45)
                angle = u * freq * math.pi * 2.0 - self._phase * spd + ph_off
                # Add a gentle 2nd harmonic for organic liquid motion
                y_off = (math.sin(angle) + 0.25 * math.sin(angle * 2.0 + 0.7)) * max_amp * amp_scale * env
                pt = QPointF(rect.left() + u * w, mid_y + y_off)
                if i == 0:
                    path.moveTo(pt)
                else:
                    path.lineTo(pt)

            # Soft outer glow pass
            glow_c = QColor(color.red(), color.green(), color.blue(), int(72 * self._wave_mix))
            p.setPen(QPen(glow_c, core_w + 4.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)

            # Crisp bright core pass
            core_c = QColor(color.red(), color.green(), color.blue(), int(220 * self._wave_mix))
            p.setPen(QPen(core_c, core_w, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.drawPath(path)

        p.restore()