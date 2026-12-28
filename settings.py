"""Kullanıcı ayarları: %APPDATA%\\GoveeAmbient\\settings.json"""
import json
import os

from i18n import DEFAULT, LANGS

# ad: (varsayılan, izin verilenler) — (en az, en çok) sayı aralığı, küme ise seçenekler
SPEC = {
    "language": (DEFAULT, set(LANGS)),
    "theme": ("system", {"system", "light", "dark"}),
    "monitor": (0, (0, 63)),
    "mode": ("ble", {"ble", "razer", "single"}),
    "angle": (0, (-180, 180)),
    "reverse": (False, None),
    "nzones": (10, (2, 30)),
    "fps": (10, (2, 25)),
    "smooth": (60, (0, 95)),
    "sat": (110, (100, 250)),
    "focus": (30, (0, 100)),
    "bmax": (100, (10, 100)),
    "follow": (True, None),
    "blackoff": (True, None),
}


def path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, "GoveeAmbient", "settings.json")


def _valid(value, default, allowed):
    if type(value) is not type(default):
        return False
    if isinstance(allowed, set):
        return value in allowed
    return allowed is None or allowed[0] <= value <= allowed[1]


def load():
    """Kayıtlı ayarlar; eksik ya da bozuk olanların yerine varsayılan."""
    try:
        with open(path(), encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}
    return {k: raw[k] if k in raw and _valid(raw[k], d, a) else d for k, (d, a) in SPEC.items()}


def save(values):
    p = path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(values, f, indent=2)
    os.replace(tmp, p)              # yarım yazılmış dosya kalmasın
