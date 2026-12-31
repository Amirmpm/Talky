"""Fonts and digit helpers for the Flow Bar (the `theme` module that flow.py imports).

Only what the bar needs: a font at a given point size and weight, and Persian digits for the clock.
The family falls back to the system font when Vazirmatn is not installed (Qt substitutes silently).
`font()` takes CSS-like weights (400 normal, 600 semi-bold, 800 bold) and maps them to the nearest weight
Qt defines, which keeps it working on every PySide6 6 release (newer ones only accept the enum).
"""
from PySide6.QtGui import QFont, QFontDatabase

FAMILY = "Vazirmatn"
_FALLBACK = "Segoe UI"
_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
_WEIGHTS = sorted(int(w) for w in QFont.Weight)


def _nearest(weight):
    return QFont.Weight(min(_WEIGHTS, key=lambda w: abs(w - weight)))


def font(size, weight=400):
    """A font of `size` points and a CSS-like `weight` (400 normal, 600 semi-bold, 800 bold)."""
    families = set(QFontDatabase.families())
    f = QFont(FAMILY if FAMILY in families else _FALLBACK)
    f.setPointSizeF(float(size))
    try:
        f.setWeight(_nearest(int(weight)))
    except TypeError:  # older bindings accept the plain number only
        f.setWeight(int(weight))
    return f


def fa(value):
    """The number or string with Persian digits."""
    return str(value).translate(_DIGITS)
