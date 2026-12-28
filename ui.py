"""Açık/koyu temalı, modern görünümlü Tk bileşenleri (yalnızca tkinter + Pillow).

Şekiller Pillow ile büyük çizilip küçültülür → kenarlar yumuşak olur.
Her bileşen tema değişince kendini yeniden boyar (Theme.on_change).
"""
import ctypes
import math
import sys
import tkinter as tk
import tkinter.font
from tkinter import ttk

from PIL import Image, ImageDraw, ImageFilter, ImageTk

from i18n import t

LIGHT = {"bg": "#F3F4F7", "card": "#FFFFFF", "border": "#DFE2E8", "text": "#1B1E25",
         "muted": "#626976", "field": "#EBEDF2", "hover": "#DFE2EA", "accent": "#4F5BD5",
         "accent_hover": "#424DBD", "on_accent": "#FFFFFF", "ok": "#1F8A4C", "ok_hover": "#1A7541",
         "knob": "#FFFFFF", "track": "#C3C8D2", "seg": "#D5D9E1", "seg_text": "#4A505C"}
DARK = {"bg": "#14161B", "card": "#1E2128", "border": "#2E323C", "text": "#ECEEF3",
        "muted": "#9BA2B0", "field": "#2A2E37", "hover": "#363B46", "accent": "#6571EA",
        "accent_hover": "#7682F2", "on_accent": "#FFFFFF", "ok": "#24884F", "ok_hover": "#2B9C5C",
        "knob": "#FFFFFF", "track": "#454B58", "seg": "#3A3F4B", "seg_text": "#C3C8D3"}
FONT = "Segoe UI"
SS = 3                      # kenar yumuşatma katsayısı


def enable_dpi():
    """Tk'den önce çağrılır. mss de aynı değeri (2) kullanır; farklısı yakalama alanını bozar."""
    if sys.platform == "win32":
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except (AttributeError, OSError):
            pass


def system_is_dark():
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            return winreg.QueryValueEx(k, "AppsUseLightTheme")[0] == 0
    except (ImportError, OSError):
        return False


class Theme:
    """Etkin renkler ve ölçek. pref: "system" | "light" | "dark"."""

    def __init__(self, root, pref="system"):
        self.root = root
        self.scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        self.pref = pref
        self.dark = self._want_dark()
        self._subs = []
        self.style = ttk.Style(root)
        self.style.theme_use("clam")
        self._apply_root()
        root.after(2000, self._watch)

    def _want_dark(self):
        return system_is_dark() if self.pref == "system" else self.pref == "dark"

    def __getitem__(self, key):
        return (DARK if self.dark else LIGHT)[key]

    def px(self, v):
        return int(round(v * self.scale))

    def on_change(self, fn):
        self._subs.append(fn)
        fn()

    def forget(self):
        """Arayüz yeniden kurulmadan önce: silinen bileşenler artık boyanmasın."""
        self._subs.clear()

    def set(self, pref):
        self.pref = pref
        dark = self._want_dark()
        if dark != self.dark:
            self.dark = dark
            self._apply_root()
            for fn in self._subs:
                fn()

    def _watch(self):               # Windows teması çalışırken değişirse uy
        if self.pref == "system":
            self.set("system")
        self.root.after(2000, self._watch)

    def _apply_root(self):
        self.root.configure(bg=self["bg"])
        st = self.style
        common = {"background": self["field"], "foreground": self["text"],
                  "fieldbackground": self["field"], "bordercolor": self["border"],
                  "lightcolor": self["field"], "darkcolor": self["field"],
                  "arrowcolor": self["muted"], "insertcolor": self["text"],
                  "selectbackground": self["field"], "selectforeground": self["text"],
                  "padding": self.px(6)}
        for name in ("TCombobox", "TEntry"):
            st.configure(name, **common)
            st.map(name, bordercolor=[("focus", self["accent"])],
                   fieldbackground=[("readonly", self["field"])],
                   background=[("active", self["hover"])],
                   foreground=[("readonly", self["text"])])
        st.configure("TEntry", selectbackground=self["accent"], selectforeground=self["on_accent"])
        st.configure("TCombobox", arrowsize=self.px(14))
        self._titlebar()

    def _titlebar(self):
        if sys.platform != "win32":
            return
        try:
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            val = ctypes.c_int(int(self.dark))
            for attr in (20, 19):   # 19: eski Windows 10 sürümleri
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), 4) == 0:
                    break
        except (AttributeError, OSError):
            pass


def round_rect(w, h, r, fill, bg, outline=None, width=1):
    img = Image.new("RGB", (w * SS, h * SS), bg)
    ImageDraw.Draw(img).rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], r * SS, fill=fill,
                                          outline=outline, width=width * SS)
    return ImageTk.PhotoImage(img.reduce(SS))


def frame(parent, th, role="card"):
    f = tk.Frame(parent)
    th.on_change(lambda: f.configure(bg=th[role]))
    return f


def label(parent, th, text="", size=10, bold=False, color="text", role="card", **kw):
    lb = tk.Label(parent, text=text, font=(FONT, size, "bold" if bold else "normal"), bd=0, **kw)
    th.on_change(lambda: lb.configure(bg=th[role], fg=th[color]))
    return lb


def combo(parent, th, **kw):
    cb = ttk.Combobox(parent, state="readonly", font=(FONT, 10), **kw)

    def paint():                    # açılan liste ttk stilini kullanmaz
        pop = cb.tk.call("ttk::combobox::PopdownWindow", cb)
        cb.tk.call(f"{pop}.f.l", "configure", "-background", th["card"], "-foreground", th["text"],
                   "-selectbackground", th["accent"], "-selectforeground", th["on_accent"],
                   "-font", (FONT, 10), "-borderwidth", 0)
    th.on_change(paint)
    return cb


class Card(tk.Canvas):
    """Yuvarlak köşeli panel; içerik .body çerçevesine konur."""

    def __init__(self, parent, th, pad=16):
        super().__init__(parent, highlightthickness=0, bd=0)
        self.th = th
        self.body = frame(self, th)
        self.body.pack(fill="both", expand=True, padx=th.px(pad), pady=th.px(pad))
        self.bind("<Configure>", lambda _e: self._paint())
        th.on_change(self._paint)

    def _paint(self):
        th = self.th
        self.configure(bg=th["bg"])
        w, h = self.winfo_width(), self.winfo_height()
        if w > 2 and h > 2:
            self._img = round_rect(w, h, th.px(12), th["card"], th["bg"], th["border"], th.px(1))
            self.delete("all")
            self.create_image(0, 0, image=self._img, anchor="nw")


class Control(tk.Canvas):
    """Çizilen etkileşimli bileşenlerin tabanı: odak, üzerine gelme, tema."""

    def __init__(self, parent, th, w, h, role="card"):
        super().__init__(parent, width=w, height=h, highlightthickness=0, bd=0,
                         takefocus=1, cursor="hand2")
        self.th, self.role = th, role
        self.hover = self.focused = False
        for ev, name, val in (("<Enter>", "hover", True), ("<Leave>", "hover", False),
                              ("<FocusIn>", "focused", True), ("<FocusOut>", "focused", False)):
            self.bind(ev, lambda _e, n=name, v=val: self._flag(n, v))
        self.bind("<Configure>", lambda _e: self.paint())

    def _flag(self, name, val):
        setattr(self, name, val)
        self.paint()

    def size(self):
        w, h = self.winfo_width(), self.winfo_height()
        return (w, h) if w > 1 else (int(self["width"]), int(self["height"]))

    def paint(self):
        self.configure(bg=self.th[self.role])
        self.delete("all")
        self.draw(*self.size())


class Button(Control):
    KINDS = {"primary": ("accent", "accent_hover", "on_accent"), "ok": ("ok", "ok_hover", "on_accent"),
             "plain": ("field", "hover", "text")}

    def __init__(self, parent, th, text, command, kind="plain", width=None, role="card", bold=False,
                 fit=()):
        """width: en az genişlik; fit: düğmede sonradan gösterilecek öbür metinler (onlara da yer açılır)."""
        self.text, self.command, self.kind = text, command, kind
        self.font = tk.font.Font(root=parent, family=FONT, size=10,
                                 weight="bold" if bold or kind != "plain" else "normal")
        need = max(self.font.measure(s) for s in (text, *fit))
        w = max(th.px(width), need + th.px(16)) if width else need + th.px(28)
        super().__init__(parent, th, w, th.px(34), role)
        self.bind("<ButtonRelease-1>", self._release)
        self.bind("<Button-1>", lambda _e: self.focus_set())
        self.bind("<space>", lambda _e: self.command())
        self.bind("<Return>", lambda _e: self.command())
        th.on_change(self.paint)

    def _release(self, e):
        if 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.command()

    def set(self, text=None, kind=None):
        if (text or self.text, kind or self.kind) != (self.text, self.kind):
            self.text, self.kind = text or self.text, kind or self.kind
            self.paint()

    def draw(self, w, h):
        th = self.th
        base, hov, fg = self.KINDS[self.kind]
        ring = th["text"] if self.focused else None
        self._img = round_rect(w, h, th.px(8), th[hov if self.hover else base], th[self.role],
                               ring, th.px(1))
        self.create_image(0, 0, image=self._img, anchor="nw")
        self.create_text(w // 2, h // 2, text=self.text, fill=th[fg], font=self.font)


class Switch(Control):
    def __init__(self, parent, th, var, command=None):
        super().__init__(parent, th, th.px(42), th.px(24))
        self.var, self.command = var, command
        self.bind("<Button-1>", self._toggle)
        self.bind("<space>", self._toggle)
        var.trace_add("write", lambda *_: self.paint())
        th.on_change(self.paint)

    def _toggle(self, _e):
        self.focus_set()
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def draw(self, w, h):
        th, on = self.th, self.var.get()
        img = Image.new("RGB", (w * SS, h * SS), th[self.role])
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], h * SS // 2,
                            fill=th["accent" if on else "track"],
                            outline=th["text"] if self.focused else None, width=th.px(1) * SS)
        m = th.px(3) * SS
        k = h * SS - 2 * m
        x = w * SS - m - k if on else m
        d.ellipse([x, m, x + k, m + k], fill=th["knob"])
        self._img = ImageTk.PhotoImage(img.reduce(SS))
        self.create_image(0, 0, image=self._img, anchor="nw")


class Slider(Control):
    """var'a bağlı kaydırıcı. command yalnızca kullanıcı oynatınca çağrılır, var.set() sessizdir."""

    def __init__(self, parent, th, var, lo, hi, command=None, step=1, width=190):
        super().__init__(parent, th, th.px(width), th.px(26))
        self.var, self.lo, self.hi, self.step, self.command = var, lo, hi, step, command
        self.bind("<Button-1>", lambda e: (self.focus_set(), self._drag(e)))
        self.bind("<B1-Motion>", self._drag)
        for key, sign in (("<Left>", -1), ("<Down>", -1), ("<Right>", 1), ("<Up>", 1)):
            self.bind(key, lambda _e, s=sign: self._user(self.var.get() + s * self.step))
        var.trace_add("write", lambda *_: self.paint())
        th.on_change(self.paint)

    def _span(self, w):
        r = self.th.px(9)
        return r, w - r

    def _drag(self, e):
        a, b = self._span(self.winfo_width())
        self._user(self.lo + (e.x - a) / max(1, b - a) * (self.hi - self.lo))

    def _user(self, v):
        v = int(round((v - self.lo) / self.step) * self.step + self.lo)
        v = max(self.lo, min(self.hi, v))
        if v != self.var.get():
            self.var.set(v)
            if self.command:
                self.command()

    def draw(self, w, h):
        th = self.th
        a, b = self._span(w)
        t = (max(self.lo, min(self.hi, self.var.get())) - self.lo) / (self.hi - self.lo)
        zero = max(0.0, min(1.0, -self.lo / (self.hi - self.lo)))   # iki yönlü ise dolgu 0'dan
        x, z, y, r, k = a + t * (b - a), a + zero * (b - a), h / 2, th.px(2), th.px(8)
        img = Image.new("RGB", (w * SS, h * SS), th[self.role])
        d = ImageDraw.Draw(img)

        def bar(x0, x1, c):
            d.rounded_rectangle([x0 * SS, (y - r) * SS, x1 * SS, (y + r) * SS], r * SS, fill=c)
        bar(a, b, th["track"])
        if abs(x - z) >= 1:
            bar(min(x, z), max(x, z), th["accent"])
        d.ellipse([(x - k) * SS, (y - k) * SS, (x + k) * SS, (y + k) * SS],
                  fill=th["accent_hover" if self.hover else "accent"])
        k2 = k - th.px(3 if not self.focused else 5)
        d.ellipse([(x - k2) * SS, (y - k2) * SS, (x + k2) * SS, (y + k2) * SS], fill=th["knob"])
        self._img = ImageTk.PhotoImage(img.reduce(SS))
        self.create_image(0, 0, image=self._img, anchor="nw")


class Segmented(Control):
    """Yan yana seçenekler. options: [(değer, etiket), ...]"""

    def __init__(self, parent, th, var, options, command=None, role="card", cell=None):
        self.font = tk.font.Font(root=parent, family=FONT, size=10)
        cw = th.px(cell) if cell else max(self.font.measure(t) for _, t in options) + th.px(26)
        super().__init__(parent, th, cw * len(options) + th.px(6), th.px(36), role)
        self.var, self.options, self.command = var, options, command
        self.bind("<Button-1>", self._click)
        self.bind("<Left>", lambda _e: self._pick(self._index() - 1))
        self.bind("<Right>", lambda _e: self._pick(self._index() + 1))
        var.trace_add("write", lambda *_: self.paint())
        th.on_change(self.paint)

    def _index(self):
        return next((i for i, (v, _) in enumerate(self.options) if v == self.var.get()), 0)

    def _click(self, e):
        self.focus_set()
        self._pick(int(e.x * len(self.options) / max(1, self.winfo_width())))

    def _pick(self, i):
        i = max(0, min(len(self.options) - 1, i))
        if self.options[i][0] != self.var.get():
            self.var.set(self.options[i][0])
            if self.command:
                self.command()

    def draw(self, w, h):
        th, n, m = self.th, len(self.options), self.th.px(3)
        cw = (w - 2 * m) / n
        sel = self._index()
        img = Image.new("RGB", (w * SS, h * SS), th[self.role])
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, w * SS - 1, h * SS - 1], th.px(9) * SS, fill=th["field"],
                            outline=th["text"] if self.focused else None, width=th.px(1) * SS)
        x0 = m + sel * cw
        d.rounded_rectangle([x0 * SS, m * SS, (x0 + cw) * SS, (h - m) * SS], th.px(7) * SS,
                            fill=th["accent"])
        self._img = ImageTk.PhotoImage(img.reduce(SS))
        self.create_image(0, 0, image=self._img, anchor="nw")
        for i, (_, text) in enumerate(self.options):
            self.create_text(m + (i + 0.5) * cw, h / 2, text=text, font=self.font,
                             fill=th["on_accent" if i == sel else "muted"])


class Swatch(Control):
    """Yuvarlak renk düğmesi; command=None ise yalnızca gösterge."""

    def __init__(self, parent, th, color, command=None, size=30):
        super().__init__(parent, th, th.px(size), th.px(size))
        self.color = color
        if command:
            self.bind("<Button-1>", lambda _e: command(self.color))
            self.bind("<space>", lambda _e: command(self.color))
        else:
            self.configure(cursor="", takefocus=0)
        th.on_change(self.paint)

    def set(self, color):
        self.color = color
        self.paint()

    def draw(self, w, h):
        th = self.th
        img = Image.new("RGB", (w * SS, h * SS), th[self.role])
        ImageDraw.Draw(img).ellipse([SS, SS, (w - 1) * SS, (h - 1) * SS], fill=self.color,
                                    outline=th["text" if self.focused else "track"], width=th.px(1) * SS)
        self._img = ImageTk.PhotoImage(img.reduce(SS))
        self.create_image(0, 0, image=self._img, anchor="nw")


class LampView(tk.Canvas):
    """Lambanın önden görünüşü: numaralı halka bölümleri ve göbek.

    Ekranın solu solda, sağı sağdadır (1. bölüm açı 0'da alt ortadan başlar, saat yönünde dizilir).
    Halka fareyle ya da tekerlekle döndürülür; on_rotate(yeni_açı) çağrılır.
    """

    def __init__(self, parent, th, on_rotate, size=300):
        self.dim = th.px(size)
        super().__init__(parent, width=self.dim, height=self.dim, highlightthickness=0, bd=0,
                         cursor="fleur")
        self.th, self.on_rotate = th, on_rotate
        self.n, self.has_center = 13, True
        self.colors, self.center = None, None      # None → boşta
        self.angle, self.reverse = 0, False
        self._grab = None
        self.bind("<Button-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<MouseWheel>", lambda e: self.on_rotate(self.angle + (1 if e.delta > 0 else -1)))
        th.on_change(self.paint)

    # ---------- durum ----------
    def set_layout(self, n, has_center):
        self.n, self.has_center = n, has_center
        self.colors = self.center = None
        self.paint()

    def set_colors(self, colors, center=None):
        self.colors, self.center = colors, center
        self.n, self.has_center = len(colors), center is not None
        self.paint()

    def set_orientation(self, angle, reverse):
        self.angle, self.reverse = angle, reverse
        self.paint()

    # ---------- döndürme ----------
    def _pointer(self, e):
        c = self.dim / 2
        return math.degrees(math.atan2(e.y - c, e.x - c))

    def _press(self, e):
        self._grab = self._pointer(e) - self.angle

    def _move(self, e):
        if self._grab is not None:
            self.on_rotate(int(round(self._pointer(e) - self._grab)))

    # ---------- çizim ----------
    def segment_start(self, i):
        """Bölümün başladığı açı (derece; 0 = sağ, saat yönünde artar, 90 = alt)."""
        w = 360.0 / self.n
        return 90 + self.angle + (-(i + 1) * w if self.reverse else i * w)

    def paint(self):
        th, s = self.th, self.dim * 2
        self.configure(bg=th["card"])
        c, w = s / 2, 360.0 / self.n
        r_out, r_in, r_hub = s * 0.40, s * 0.27, s * 0.19
        cols = self.colors or [th["seg"]] * self.n
        hub = (self.center or th["seg"]) if self.has_center else th["field"]

        def box(r):
            return [c - r, c - r, c + r, c + r]

        def shapes(d, k=1.0):
            for i, col in enumerate(cols):
                a = self.segment_start(i)
                d.pieslice([v * k for v in box(r_out)], a, a + w, fill=col)

        img = Image.new("RGB", (s, s), th["card"])
        if self.colors:             # ışıma: küçük çizilip bulanıklaştırılır (ucuz)
            q = 8
            small = Image.new("RGB", (s // q, s // q), th["card"])
            shapes(ImageDraw.Draw(small), 1 / q)
            small = small.filter(ImageFilter.GaussianBlur(s / q * 0.05))
            img = Image.blend(img, small.resize((s, s), Image.BILINEAR), 0.55)
        d = ImageDraw.Draw(img)
        shapes(d)
        gap = max(2, int(s * 0.007))
        for i in range(self.n):
            a = math.radians(self.segment_start(i))
            d.line([c, c, c + r_out * 1.01 * math.cos(a), c + r_out * 1.01 * math.sin(a)],
                   fill=th["card"], width=gap)
        d.ellipse(box(r_in), fill=th["card"])
        d.ellipse(box(r_hub), fill=hub, outline=th["border"], width=2)
        self._img = ImageTk.PhotoImage(img.reduce(2))
        self.delete("all")
        self.create_image(0, 0, image=self._img, anchor="nw")

        mid, rt = self.dim / 2, (r_out + r_in) / 4
        size = 9 if self.n <= 16 else 7
        for i, col in enumerate(cols):
            a = math.radians(self.segment_start(i) + w / 2)
            self.create_text(mid + rt * math.cos(a), mid + rt * math.sin(a), text=str(i + 1),
                             font=(FONT, size, "bold"), fill=self._ink(col))
        if self.has_center:
            self.create_text(mid, mid, text=f"{self.n + 1}\n{t('center')}", justify="center",
                             font=(FONT, 9, "bold"), fill=self._ink(hub))
        e = self.th.px(14)
        for x, y, side, ang in ((e, mid, "left", 90), (self.dim - e, mid, "right", 270), (mid, e, "top", 0)):
            self.create_text(x, y, text=t(side), angle=ang, font=(FONT, 8, "bold"), fill=th["muted"])

    @staticmethod
    def _ink(col):
        r, g, b = (int(col[i:i + 2], 16) for i in (1, 3, 5))
        return "#14161B" if 0.299 * r + 0.587 * g + 0.114 * b > 130 else "#F2F3F6"
