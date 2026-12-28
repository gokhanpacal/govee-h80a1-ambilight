"""Sistem tepsisi (system tray) desteği — pystray + Pillow.

Pencere simge durumuna küçültülünce veya X ile kapatılınca tepsiye gizlenir.
Tepsi simgesine tıklayınca geri gelir; "Çıkış" programı tamamen kapatır.
"""
import os
import queue
import sys
import threading

import pystray
from PIL import Image, ImageDraw

from i18n import t

ICON_FILE = "govee.ico"


def resource(name):
    """PyInstaller paketinde de çalışan dosya yolu."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def make_image(size=64):
    """Renkli ampul benzeri simge (govee.ico yoksa yedek)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    colors = ["#FF3B30", "#FF9500", "#FFCC00", "#34C759", "#00C7BE", "#007AFF", "#AF52DE"]
    m = size // 16
    for i, c in enumerate(colors):
        d.pieslice([m, m, size - m, size - m], i * 360 / len(colors) - 90,
                   (i + 1) * 360 / len(colors) - 90, fill=c)
    r = size // 4
    d.ellipse([size / 2 - r, size / 2 - r, size / 2 + r, size / 2 + r], fill="#FFFFFF")
    return img


def load_image():
    try:
        return Image.open(resource(ICON_FILE))
    except OSError:
        return make_image()


class Tray:
    """Tk penceresini tepsiye bağlar.

    items: [(etiket | callable(item)->str, fn), ...]  — fn ana (Tk) thread'de çalışır.
    on_quit: Çıkış seçilince ana thread'de çağrılır; pencereyi kapatmak ona ait.
    """

    def __init__(self, root, title, items=(), on_quit=None, start_hidden=False):
        self.root = root
        self.title = title
        self.on_quit = on_quit or root.destroy
        self.q = queue.Queue()
        self._notified = False

        try:
            root.iconbitmap(default=resource(ICON_FILE))
        except Exception:
            pass

        menu = [pystray.MenuItem(lambda _i: t("tray_show"), self._cb(self.show), default=True),
                pystray.Menu.SEPARATOR]
        menu += [pystray.MenuItem(text, self._cb(fn)) for text, fn in items]
        menu += [pystray.Menu.SEPARATOR, pystray.MenuItem(lambda _i: t("tray_quit"), self._cb(self.quit))]
        self.icon = pystray.Icon("govee", load_image(), title, pystray.Menu(*menu))
        threading.Thread(target=self.icon.run, daemon=True).start()

        root.protocol("WM_DELETE_WINDOW", self.hide)
        root.bind("<Unmap>", self._on_unmap, add="+")
        root.after(100, self._poll)
        if start_hidden:
            root.withdraw()

    # pystray callback'leri kendi thread'inde çalışır → kuyruk üzerinden Tk'ye aktar
    def _cb(self, fn):
        return lambda icon, item: self.q.put(fn)

    def _poll(self):
        try:
            while True:
                self.q.get_nowait()()
        except queue.Empty:
            pass
        if self.icon is not None:
            self.root.after(100, self._poll)

    def _on_unmap(self, evt):
        if evt.widget is self.root and self.root.state() == "iconic":
            self.root.after_idle(self.hide)

    def hide(self):
        self.root.withdraw()
        if not self._notified:
            self._notified = True
            try:
                self.icon.notify(t("tray_note"), self.title)
            except Exception:
                pass

    def show(self):
        self.root.deiconify()
        self.root.state("normal")
        self.root.lift()
        self.root.focus_force()

    def refresh(self):
        """Dinamik menü metinlerini yenile."""
        try:
            self.icon.update_menu()
        except Exception:
            pass

    def quit(self):
        icon, self.icon = self.icon, None
        icon.stop()
        self.on_quit()
