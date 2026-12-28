#!/usr/bin/env python3
"""Govee oda ışığı + ekran senkronu (ambilight) — LAN API, bölgesel renk Bluetooth üzerinden.

Kurulum:  pip install mss numpy pystray pillow "bleak<0.23"
Çalıştır: python govee_ambient.py

Cihazda Govee Home > LAN Control açık olmalı.
"""
import base64
import colorsys
import json
import queue
import socket
import sys
import threading
import time
import tkinter as tk
from tkinter import colorchooser, ttk

import mss
import numpy as np

import settings
import ui
from tray import Tray

MCAST_ADDR = ("239.255.255.250", 4001)
LISTEN_PORT = 4002
CTRL_PORT = 4003
SAMPLE_WIDTH = 160          # ekran bu genişliğe kadar seyreltilerek örneklenir
BRIGHT_MIN = 3              # karanlık sahnede lamba bu yüzdenin altına inmez
AUTO_SCAN_MS = 30000        # IP değişimini yakalamak için arka plan taraması
BLACK_OFF = 0.06            # ekran parlaklığı bunun altındaysa "siyah" sayılır
BLACK_ON = 0.10             # tekrar açmak için eşik (histerezis → yanıp sönmesin)
BLACK_HOLD = 0.7            # bu kadar saniye siyah kalınca lamba kapanır
RING = 13                   # H80A1 halkasındaki bölüm sayısı (Bluetooth modu)
TEST_SECS = {"align": 180, "side": 15}   # test ışıkları en fazla bu kadar açık kalır
KEEPALIVE = 1.0             # bölgesel modda değişmese de bu sıklıkla kare gönder
PRESETS = ["#FFFFFF", "#FF0000", "#FF8000", "#FFD000", "#00FF00",
           "#00FFFF", "#0040FF", "#8000FF", "#FF00A0"]


# ---------------------------------------------------------------- LAN
class GoveeLAN:
    def __init__(self, on_msg):
        self.on_msg = on_msg
        self.tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.tx.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        self.rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.rx.bind(("", LISTEN_PORT))
        threading.Thread(target=self._listen, daemon=True).start()

    def _listen(self):
        while True:
            try:
                data, addr = self.rx.recvfrom(4096)
                self.on_msg(json.loads(data.decode("utf-8")), addr)
            except (OSError, ValueError):
                continue

    def _send(self, payload, addr):
        self.tx.sendto(json.dumps({"msg": payload}).encode(), addr)

    def scan(self):
        self._send({"cmd": "scan", "data": {"account_topic": "reserve"}}, MCAST_ADDR)

    def cmd(self, ip, cmd, data=None):
        self._send({"cmd": cmd, "data": data or {}}, (ip, CTRL_PORT))

    # DreamView ("razer") protokolü: bölge bölge renk.  Paket: BB, uzunluk(2), komut, veri, XOR
    @staticmethod
    def _razer_packet(code, data):
        body = bytes([0xBB, (len(data) >> 8) & 0xFF, len(data) & 0xFF, code]) + bytes(data)
        cs = 0
        for x in body:
            cs ^= x
        return base64.b64encode(body + bytes([cs])).decode()

    def razer_enable(self, ip, on=True):
        self._send({"cmd": "razer", "data": {"pt": self._razer_packet(0xB1, [int(on)])}},
                   (ip, CTRL_PORT))

    def razer_colors(self, ip, colors, gradient=False):
        data = [int(gradient), len(colors)]
        for c in colors:
            data += [max(0, min(255, int(v))) for v in c]
        self._send({"cmd": "razer", "data": {"pt": self._razer_packet(0xB0, data)}},
                   (ip, CTRL_PORT))


# ---------------------------------------------------------------- renk analizi
def analyze(frame, sat_boost, focus=0.3):
    """frame: HxWx3 uint8 RGB. Dönüş: (rgb tuple | None, parlaklık 0..1).

    - Siyah bantlar ve çok karanlık pikseller renk hesabına girmez.
    - focus=0: ekranın gerçek ortalama rengi (yarı kırmızı + yarı beyaz → pembe).
      focus=1: doygun pikseller baskın (aynı ekran → neredeyse kırmızı).
    - Renk tam parlaklığa normalize edilir; parlaklık ayrı kanaldan verilir.
    """
    f = frame.reshape(-1, 3).astype(np.float32)
    mx = f.max(axis=1)
    lum = float(np.percentile(mx, 80)) / 255.0

    lit = mx > 24
    if lit.sum() < 0.02 * len(f):
        return None, lum

    f, mx_l = f[lit], mx[lit]
    sat = (mx_l - f.min(axis=1)) / np.maximum(mx_l, 1.0)
    w = ((1.0 - focus) + focus * (sat ** 2 + 0.05)) * mx_l
    rgb = (f * w[:, None]).sum(axis=0) / w.sum()

    h, s, _ = colorsys.rgb_to_hsv(*(rgb / 255.0))
    s = min(1.0, s * sat_boost)
    r, g, b = colorsys.hsv_to_rgb(h, s, 1.0)
    return (r * 255, g * 255, b * 255), lum


def analyze_zones(frame, n, sat_boost, follow, focus=0.3):
    """Ekranı soldan sağa n dikey şeride böler; her şeridin gerçek rengini döner.

    Siyah şerit → (0, 0, 0). follow=True ise koyu şerit lambada da koyu yanar.
    """
    out = []
    for part in np.array_split(frame, n, axis=1):
        rgb, lum = analyze(part, sat_boost, focus)
        if rgb is None:
            out.append((0.0, 0.0, 0.0))
        else:
            k = min(1.0, lum) if follow else 1.0
            out.append(tuple(c * k for c in rgb))
    return np.array(out)


def orient(colors, angle, reverse):
    """Soldan sağa n rengi lambanın bölümlerine dağıtır; dönüş bölüm sırasıyladır.

    angle: lambanın saat yönünde kaç derece dönük takıldığı (ara açılarda komşu renkler karışır).
    reverse: bölümler saat yönünün tersine diziliyse True.
    """
    c = np.asarray(colors, dtype=float)
    n = len(c)
    i = np.arange(n)
    pos = (i[::-1] if reverse else i) + angle * n / 360.0
    lo = np.floor(pos).astype(int)
    f = (pos - lo)[:, None]
    return np.rint(c[lo % n] * (1 - f) + c[(lo + 1) % n] * f).astype(int).tolist()


def hexes(colors):
    return ["#%02X%02X%02X" % tuple(c) for c in colors]


# ---------------------------------------------------------------- GUI
class App(tk.Tk):
    def __init__(self):
        ui.enable_dpi()
        super().__init__()
        self.title("Govee Işık & Ekran Senkronu")
        self.resizable(False, False)
        self.q = queue.Queue()
        self.devices = {}          # cihaz kimliği -> {"ip", "sku"}
        self._dev_ids = []         # combobox sırası
        self.cur_dev = None        # seçili cihaz kimliği
        self.sync_ip = ""
        self._pending = {}         # yanıtı henüz gelmemiş elle komutlar
        self._no_reply = None
        self.running = False
        self.worker = None
        self.cfg = {}
        self.power = None          # None = bilinmiyor, True/False
        self._debounce = {}
        self._test = None          # süren test: None | "align" | "side"
        self._test_stop = threading.Event()
        self.saved = settings.load()
        self.th = ui.Theme(self, self.saved["theme"])
        self.lan = GoveeLAN(lambda m, a: self.q.put(("net", m, a)))

        with mss.mss() as s:
            self.monitors = s.monitors[1:]

        self._build()
        self._apply_cfg()
        self.after(50, self._poll)
        self.after(200, self.do_scan)
        self.after(AUTO_SCAN_MS, self._auto_scan)
        self.tray = Tray(self, "Govee Işık",
                         [(lambda item: "Işığı kapat" if self.power else "Işığı aç", self.toggle_power),
                          (lambda item: "Senkronu durdur" if self.running else "Senkronu başlat",
                           self.toggle)],
                         on_quit=self._on_close, start_hidden="--tray" in sys.argv)

    def _build(self):
        th, px = self.th, self.th.px
        self._make_vars()

        head = ui.frame(self, th, "bg")
        head.grid(row=0, column=0, columnspan=2, sticky="ew", padx=px(20), pady=(px(16), px(10)))
        ui.label(head, th, "Govee Işık", 17, True, role="bg").pack(side="left")
        ui.Segmented(head, th, self.v_theme, [("system", "Sistem"), ("light", "Açık"), ("dark", "Koyu")],
                     self._on_theme, role="bg").pack(side="right")
        ui.label(head, th, "Tema", color="muted", role="bg").pack(side="right", padx=px(10))

        self._build_device().grid(row=1, column=0, columnspan=2, sticky="ew", padx=px(20))
        self._build_lamp().grid(row=2, column=0, sticky="nsew", padx=(px(20), px(6)), pady=px(12))
        self._build_controls().grid(row=2, column=1, sticky="nsew", padx=(px(6), px(20)), pady=px(12))

        self.status = tk.StringVar(value="Hazır")
        ui.label(self, th, color="muted", role="bg", anchor="w", textvariable=self.status).grid(
            row=3, column=0, columnspan=2, sticky="ew", padx=px(22), pady=(0, px(12)))

    def _make_vars(self):
        """Kaydedilen ayarların Tk değişkenleri (adlar settings.SPEC ile aynı)."""
        kinds = {bool: tk.BooleanVar, int: tk.IntVar, str: tk.StringVar}
        self.vars = {k: kinds[type(v)](value=v) for k, v in self.saved.items()}
        self.v_theme, self.v_mode = self.vars["theme"], self.vars["mode"]
        self.v_angle, self.v_reverse = self.vars["angle"], self.vars["reverse"]
        self.v_bright, self.v_ctemp = tk.IntVar(value=100), tk.IntVar(value=4000)
        self.v_tab = tk.StringVar(value="sync")

    def _build_device(self):
        th, px = self.th, self.th.px
        card = ui.Card(self, th, 12)
        row = card.body
        self.dev_combo = ui.combo(row, th, width=34)
        self.dev_combo.pack(side="left")
        self.dev_combo.bind("<<ComboboxSelected>>", self._on_dev_select)
        ui.label(row, th, "IP", color="muted").pack(side="left", padx=(px(14), px(6)))
        self.ip_var = tk.StringVar()
        ttk.Entry(row, textvariable=self.ip_var, width=15, font=(ui.FONT, 10)).pack(side="left")
        ui.Button(row, th, "Tara", self.do_scan).pack(side="left", padx=(px(10), px(6)))
        ui.Button(row, th, "Durum", self.do_status).pack(side="left")
        self.power_btn = ui.Button(row, th, "Aç / Kapat", self.toggle_power, width=130, bold=True)
        self.power_btn.pack(side="right")
        return card

    def _build_lamp(self):
        """Sol panel: bölümlerin görünümü ve lambanın takılış yönü."""
        th, px = self.th, self.th.px
        card = ui.Card(self, th)
        box = card.body
        ui.label(box, th, "Lamba", 12, True, anchor="w").pack(fill="x")
        self.info = tk.StringVar()
        ui.label(box, th, color="muted", anchor="w", textvariable=self.info).pack(fill="x")
        self.lamp = ui.LampView(box, th, self._set_angle)
        self.lamp.pack(pady=(px(4), px(6)))

        row = ui.frame(box, th)
        row.pack(fill="x")
        ui.label(row, th, "Takılış açısı", bold=True).pack(side="left")
        self.angle_txt = tk.StringVar()
        ui.label(row, th, textvariable=self.angle_txt).pack(side="right")

        row = ui.frame(box, th)
        row.pack(fill="x", pady=px(4))
        ui.Button(row, th, "−1°", lambda: self._set_angle(self.v_angle.get() - 1), width=42).pack(side="left")
        ui.Slider(row, th, self.v_angle, -180, 180, self._sync_cfg, width=150).pack(
            side="left", fill="x", expand=True, padx=px(6))
        ui.Button(row, th, "+1°", lambda: self._set_angle(self.v_angle.get() + 1), width=42).pack(side="left")
        ui.Button(row, th, "Sıfırla", lambda: self._set_angle(0)).pack(side="left", padx=(px(6), 0))

        self._switch_row(box, "Bölüm sırası ters (ayna)", self.v_reverse)

        row = ui.frame(box, th)
        row.pack(fill="x", pady=(px(8), px(6)))
        self.align_btn = ui.Button(row, th, "Hizala", lambda: self.lamp_test("align"), width=165)
        self.align_btn.pack(side="left")
        self.side_btn = ui.Button(row, th, "Sol / sağ testi", lambda: self.lamp_test("side"), width=165)
        self.side_btn.pack(side="right")
        ui.label(box, th, "Hizala: lambada 1 kırmızı, 2 yeşil, 3 mavi yanar. Resimdeki halkayı "
                          "sürükleyip lambada gördüğün yere getir. Renk sırası ters yöne gidiyorsa "
                          "aynayı aç.", 9, color="muted", justify="left", anchor="w",
                 wraplength=px(345)).pack(fill="x")
        return card

    def _switch_row(self, parent, text, var):
        row = ui.frame(parent, self.th)
        row.pack(fill="x", pady=self.th.px(4))
        ui.label(row, self.th, text).pack(side="left")
        ui.Switch(row, self.th, var, self._sync_cfg).pack(side="right")
        return row

    def _slider_row(self, parent, text, var, lo, hi, command, unit="", step=1):
        th = self.th
        row = ui.frame(parent, th)
        row.pack(fill="x", pady=th.px(3))
        ui.label(row, th, text, width=20, anchor="w").pack(side="left")
        shown = tk.StringVar()
        ui.label(row, th, color="muted", textvariable=shown, width=7, anchor="e").pack(side="right")
        ui.Slider(row, th, var, lo, hi, command, step).pack(side="right", fill="x", expand=True)

        def show(*_):
            shown.set(f"{var.get()}{unit}")
        var.trace_add("write", show)
        show()
        return row

    def _build_controls(self):
        th, px = self.th, self.th.px
        card = ui.Card(self, th)
        ui.Segmented(card.body, th, self.v_tab, [("sync", "Ekran senkronu"), ("room", "Oda ışığı")],
                     self._show_tab).pack(fill="x", pady=(0, px(12)))
        self.tabs = {"sync": self._build_sync(card.body), "room": self._build_room(card.body)}
        self._show_tab()
        self.update_idletasks()    # sekme değişince pencere boyu oynamasın
        card.body.configure(width=card.body.winfo_reqwidth(), height=card.body.winfo_reqheight())
        card.body.pack_propagate(False)
        return card

    def _show_tab(self):
        for tab in self.tabs.values():
            tab.pack_forget()
        self.tabs[self.v_tab.get()].pack(fill="both", expand=True)

    def _build_sync(self, parent):
        th, px, v = self.th, self.th.px, self.vars
        tab = ui.frame(parent, th)
        ui.label(tab, th, "Ekran", bold=True, anchor="w").pack(fill="x")
        labels = [f"Ekran {i + 1}  ({m['width']}x{m['height']})" for i, m in enumerate(self.monitors)]
        self.mon_combo = ui.combo(tab, th, values=labels)
        if v["monitor"].get() >= len(labels):       # kayıtlı ekran artık takılı değil
            v["monitor"].set(0)
        self.mon_combo.current(v["monitor"].get())
        self.mon_combo.bind("<<ComboboxSelected>>", self._on_monitor)
        self.mon_combo.pack(fill="x", pady=(px(4), px(10)))

        ui.label(tab, th, "Renk modu", bold=True, anchor="w").pack(fill="x")
        ui.Segmented(tab, th, self.v_mode, [("ble", "Bluetooth"), ("razer", "Wi-Fi"), ("single", "Tek renk")],
                     self._sync_cfg).pack(fill="x", pady=(px(4), px(2)))
        self.mode_txt = tk.StringVar()
        ui.label(tab, th, size=9, color="muted", anchor="w", textvariable=self.mode_txt).pack(
            fill="x", pady=(0, px(6)))

        cfg = self._sync_cfg
        self._slider_row(tab, "Bölge sayısı (Wi-Fi)", v["nzones"], 2, 30, cfg)
        self._slider_row(tab, "Güncelleme", v["fps"], 2, 25, cfg, " fps")
        self._slider_row(tab, "Yumuşatma", v["smooth"], 0, 95, cfg, "%")
        self._slider_row(tab, "Doygunluk", v["sat"], 100, 250, cfg, "%")
        self._slider_row(tab, "Baskın renk vurgusu", v["focus"], 0, 100, cfg, "%")
        self._slider_row(tab, "Maks. parlaklık", v["bmax"], 10, 100, cfg, "%")
        self._switch_row(tab, "Parlaklık ekranı takip etsin", v["follow"])
        self._switch_row(tab, "Ekran siyahken lambayı kapat", v["blackoff"])
        self.btn = ui.Button(tab, th, "Senkronu başlat", self.toggle, "primary")
        self.btn.pack(fill="x", side="bottom", pady=(px(10), 0))
        return tab

    def _build_room(self, parent):
        th, px = self.th, self.th.px
        tab = ui.frame(parent, th)
        self._slider_row(tab, "Parlaklık", self.v_bright, 1, 100,
                         lambda: self._debounced("bright", self._send_bright), "%")
        self._slider_row(tab, "Beyaz sıcaklığı", self.v_ctemp, 2000, 9000,
                         lambda: self._debounced("ct", self._send_ct), " K", 100)
        ui.label(tab, th, "Renk", bold=True, anchor="w").pack(fill="x", pady=(px(12), px(6)))
        row = ui.frame(tab, th)
        row.pack(fill="x")
        for c in PRESETS:
            ui.Swatch(row, th, c, self.set_color).pack(side="left", padx=(0, px(8)))
        row = ui.frame(tab, th)
        row.pack(fill="x", pady=px(14))
        ui.Button(row, th, "Renk seç…", self.pick_color).pack(side="left")
        ui.label(row, th, "Şu anki renk", color="muted").pack(side="left", padx=(px(16), px(8)))
        self.room_swatch = ui.Swatch(row, th, "#FFFFFF")
        self.room_swatch.pack(side="left")
        return tab

    # ---------- config (thread-safe kopya) ----------
    def _sync_cfg(self):
        """Kullanıcı bir ayarı değiştirdi: uygula ve biraz sonra kaydet."""
        self._apply_cfg()
        self._debounced("save", self._save, 400)

    def _apply_cfg(self):
        v = {k: var.get() for k, var in self.vars.items()}
        old_layout = self._layout() if self.cfg else None
        self.cfg = {
            "fps": v["fps"], "smooth": v["smooth"] / 100.0, "sat": v["sat"] / 100.0,
            "focus": v["focus"] / 100.0, "bmax": v["bmax"], "follow": v["follow"],
            "blackoff": v["blackoff"], "mode": v["mode"], "n": v["nzones"],
            "angle": v["angle"], "reverse": v["reverse"],
        }
        self.mode_txt.set({"ble": "H80A1: halka ve göbek ayrı renkte",
                           "razer": "DreamView destekleyen lambalar için",
                           "single": "Bütün lamba ekranın baskın renginde"}[v["mode"]])
        self.angle_txt.set(f"{v['angle']}°")
        self.lamp.set_orientation(v["angle"], v["reverse"])
        if self._layout() != old_layout and self._test is None:
            self._show_idle()
        elif self._test:
            self._show_test()

    def _layout(self):
        """(halkadaki bölüm sayısı, göbek var mı)"""
        return (self.cfg["n"], False) if self.cfg["mode"] == "razer" else (RING, True)

    def _show_idle(self):
        n, center = self._layout()
        self.lamp.set_layout(n, center)
        self.info.set(f"{n + 1} bölüm: {n} halka + 1 göbek" if center else f"{n} bölge")

    def _save(self):
        try:
            settings.save({k: var.get() for k, var in self.vars.items()})
        except OSError as e:
            self.status.set(f"Ayarlar kaydedilemedi: {e}")

    def _on_theme(self):
        self.th.set(self.v_theme.get())
        self._debounced("save", self._save, 400)

    def _on_monitor(self, _evt):
        self.vars["monitor"].set(self.mon_combo.current())
        self._debounced("save", self._save, 400)

    def _set_angle(self, deg):
        self.v_angle.set((int(deg) + 180) % 360 - 180)     # −180…179
        self._sync_cfg()

    # ---------- actions ----------
    def do_scan(self, quiet=False):
        """quiet=False: "Tara" düğmesi — eski listeyi atar, sadece yanıt verenler kalır."""
        if not quiet:
            self.devices.clear()
            self._refresh_combo()
            self.status.set("Taranıyor…")
        try:
            self.lan.scan()
        except OSError as e:
            self.status.set(f"Tarama hatası: {e}")

    def _auto_scan(self):
        # lamba yeniden başlayınca IP değişebilir → arka planda yeni IP'yi yakala
        self.do_scan(quiet=True)
        self.after(AUTO_SCAN_MS, self._auto_scan)

    def do_status(self):
        ip = self.ip_var.get().strip()
        if ip:
            try:
                self.lan.cmd(ip, "devStatus")
            except OSError as e:
                self.status.set(f"Gönderim hatası: {e}")
                return
            if self._no_reply is None:
                self._no_reply = self.after(2000, self._on_no_reply)

    def _on_no_reply(self):
        self._no_reply = None
        self.status.set("Lamba yanıt vermiyor, yeniden aranıyor…")
        self.do_scan(quiet=True)

    def _label(self, dev_id):
        d = self.devices[dev_id]
        return f"{d['sku']}  {d['ip']}  [{dev_id[-5:]}]"

    def _refresh_combo(self):
        self._dev_ids = list(self.devices)
        self.dev_combo["values"] = [self._label(i) for i in self._dev_ids]
        if self.cur_dev in self.devices:
            self.dev_combo.current(self._dev_ids.index(self.cur_dev))
        else:
            self.dev_combo.set("")

    def _set_ip(self, ip):
        self.ip_var.set(ip)
        self.sync_ip = ip          # çalışan senkron döngüsü yeni IP'ye geçsin

    def _on_dev_select(self, _evt):
        self.cur_dev = self._dev_ids[self.dev_combo.current()]
        self._set_ip(self.devices[self.cur_dev]["ip"])
        self.do_status()

    def _debounced(self, key, fn, ms=150):
        if key in self._debounce:
            self.after_cancel(self._debounce[key])
        self._debounce[key] = self.after(ms, fn)

    # ---------- oda ışığı (elle kontrol) ----------
    def send(self, cmd, data):
        """Elle komut. Senkron çalışıyorsa önce durdurur, yoksa ayarı hemen ezer."""
        ip = self.ip_var.get().strip()
        if not ip:
            self.status.set("Önce cihaz seç veya IP gir")
            return False
        if self.running:
            self.stop_sync("Senkron durduruldu (elle kontrol)")
            self.worker.join(timeout=1.0)  # son kare elle ayarı ezmesin
        try:
            self.lan.cmd(ip, cmd, data)
        except OSError as e:
            self.status.set(f"Gönderim hatası: {e}")
            return False
        self.status.set(f"→ {ip}: {cmd} {data}")
        self._pending[cmd] = data      # yanıt gelmezse IP değişince yeniden gönderilir
        self._debounced("refresh", self.do_status, 400)
        return True

    def toggle_power(self):
        on = not self.power
        if self.send("turn", {"value": int(on)}):
            self.power = on
            self._show_power()

    def _show_power(self):
        text = {True: "Işık açık", False: "Işık kapalı"}.get(self.power, "Aç / Kapat")
        self.power_btn.set(text, "ok" if self.power else "plain")
        if hasattr(self, "tray"):
            self.tray.refresh()

    def _send_bright(self):
        self.send("brightness", {"value": self.v_bright.get()})

    def _send_ct(self):
        self.send("colorwc", {"color": {"r": 255, "g": 255, "b": 255},
                              "colorTemInKelvin": self.v_ctemp.get()})

    def set_color(self, hexc):
        self.room_swatch.set(hexc)
        r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
        self.send("colorwc", {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0})

    def pick_color(self):
        _, hexc = colorchooser.askcolor(color=self.room_swatch.color, parent=self)
        if hexc:
            self.set_color(hexc.upper())

    # ---------- ekran senkronu ----------
    def stop_sync(self, msg="Durduruldu"):
        self.running = False
        self.btn.set("Senkronu başlat", "primary")
        self.status.set(msg)
        self._show_idle()
        self.tray.refresh()

    def toggle(self):
        if self.running:
            self.stop_sync()
            self._debounced("refresh", self.do_status, 400)
            return
        ip = self.ip_var.get().strip()
        if not ip:
            self.status.set("Önce cihaz seç veya IP gir")
            self.tray.show()
            return
        if self._test:
            self._test_stop.set()
            self.status.set("Test kapatılıyor, birazdan tekrar dene")
            return
        self.running = True
        self.btn.set("Senkronu durdur", "plain")
        self.status.set(f"Senkron çalışıyor → {ip}")
        mon = self.monitors[self.mon_combo.current()]
        self.sync_ip = ip
        self.worker = threading.Thread(target=self._loop, args=(ip, mon), daemon=True)
        self.worker.start()
        self.power = True          # döngü ilk iş ışığı açar
        self._show_power()

    # ---------- capture loop (worker thread) ----------
    def _loop(self, ip, mon):
        ble, ble_on = None, False  # Bluetooth bağlantısı; ble_on: son kare Bluetooth'tan mı gitti
        zones_on = False           # lambada bölgesel (DreamView) mod açık mı
        try:
            self.lan.cmd(ip, "turn", {"value": 1})
            lamp_on = True
            step = max(1, mon["width"] // SAMPLE_WIDTH)
            sm_rgb, sm_z, sm_lum = None, None, 0.0
            sent_rgb, sent_z, sent_b, sent_t = None, None, None, 0.0
            black_since = None
            with mss.mss() as sct:
                while self.running:
                    t0 = time.perf_counter()
                    cfg = self.cfg
                    if self.sync_ip and self.sync_ip != ip:   # lamba IP'si değişti
                        ip = self.sync_ip
                        self.lan.cmd(ip, "turn", {"value": 1})
                        lamp_on, zones_on = True, False
                        sent_rgb, sent_z, sent_b = None, None, None

                    frame = np.asarray(sct.grab(mon))[::step, ::step, 2::-1]  # BGRA → RGB
                    rgb, lum = analyze(frame, cfg["sat"], cfg["focus"])
                    a = 1.0 - cfg["smooth"]
                    sm_lum += a * (lum - sm_lum)

                    # ---- Bluetooth yalnızca bu mod seçiliyken bağlı kalır (telefon da bağlanabilsin)
                    if cfg["mode"] == "ble" and ble is None:
                        ble = self._open_ble()
                    elif cfg["mode"] != "ble" and ble is not None:
                        ble.stop(timeout=0.2)     # bağlantı arka planda kapanır, senkron beklemesin
                        ble = None

                    # ---- siyah ekran → lamba kapanır, görüntü gelince açılır
                    if cfg["blackoff"] and lum < BLACK_OFF:
                        black_since = black_since or t0
                        if lamp_on and t0 - black_since >= BLACK_HOLD:
                            self.lan.cmd(ip, "turn", {"value": 0})
                            lamp_on, zones_on = False, False
                            self.q.put(("power", False, None))
                    else:
                        black_since = None
                    if not lamp_on:
                        if cfg["blackoff"] and lum < BLACK_ON:
                            self.q.put(("preview", self._all_black(cfg), 0))
                            self._sleep_rest(t0, cfg)
                            continue
                        self.lan.cmd(ip, "turn", {"value": 1})
                        lamp_on = True
                        sm_rgb, sm_z = None, None              # yeni sahneye doğrudan geç
                        sent_rgb, sent_z, sent_b = None, None, None
                        self.q.put(("power", True, None))
                        if ble:
                            ble.refresh()

                    use_ble = ble is not None and ble.connected
                    if ble_on and not use_ble:
                        sent_rgb = None                        # tek renge dönüş: rengi yeniden gönder
                    if use_ble and not ble_on:
                        sm_z = None
                    ble_on = use_ble
                    if use_ble:
                        # ---- Bluetooth: halka ekran şeritleri, göbek (son satır) genel renk
                        b = cfg["bmax"]
                        if zones_on:
                            self.lan.razer_enable(ip, False)
                            zones_on = False
                        z = np.vstack([analyze_zones(frame, k, cfg["sat"], cfg["follow"], cfg["focus"])
                                       for k in (RING, 1)])
                        sm_z = z if sm_z is None or sm_z.shape != z.shape else sm_z + a * (z - sm_z)
                        out = np.rint(sm_z).astype(int).tolist()
                        ring = orient(out[:-1], cfg["angle"], cfg["reverse"])
                        ble.segments(ring, center=out[-1])
                        self.q.put(("preview", (hexes(ring), hexes(out[-1:])[0]), b))
                    elif cfg["mode"] == "razer":
                        # ---- bölgesel: her şerit kendi renginde, karanlık şerit karanlık
                        b = cfg["bmax"]
                        if not zones_on:
                            self.lan.razer_enable(ip)
                            zones_on, sent_z = True, None
                        z = analyze_zones(frame, cfg["n"], cfg["sat"], cfg["follow"], cfg["focus"])
                        sm_z = z if sm_z is None or sm_z.shape != z.shape else sm_z + a * (z - sm_z)
                        out = np.array(orient(sm_z, cfg["angle"], cfg["reverse"]))
                        if (sent_z is None or sent_z.shape != out.shape
                                or np.abs(out - sent_z).max() > 4 or t0 - sent_t > KEEPALIVE):
                            self.lan.razer_colors(ip, out.tolist())
                            sent_z, sent_t = out, t0
                        self.q.put(("preview", (hexes(out), None), b))
                    else:
                        # ---- tek renk: tüm lamba baskın renkte, parlaklık ayrı kanaldan
                        if zones_on:
                            self.lan.razer_enable(ip, False)
                            zones_on, sent_rgb = False, None
                        if cfg["follow"]:
                            b = int(round(BRIGHT_MIN + (cfg["bmax"] - BRIGHT_MIN) * sm_lum))
                        else:
                            b = cfg["bmax"]
                        if rgb is not None:
                            tgt = np.array(rgb)
                            sm_rgb = tgt if sm_rgb is None else sm_rgb + a * (tgt - sm_rgb)
                        if sm_rgb is not None:
                            out = tuple(int(round(c)) for c in sm_rgb)
                            if sent_rgb is None or max(abs(x - y) for x, y in zip(out, sent_rgb)) > 4:
                                self.lan.cmd(ip, "colorwc", {"color": dict(zip("rgb", out)),
                                                             "colorTemInKelvin": 0})
                                sent_rgb = out
                            self.q.put(("preview", (hexes([out]) * RING, hexes([out])[0]), b))

                    if sent_b is None or abs(b - sent_b) >= 2:
                        self.lan.cmd(ip, "brightness", {"value": b})
                        sent_b = b
                    self._sleep_rest(t0, cfg)
        except Exception as e:  # ekran yakalama / ağ hatası
            self.q.put(("error", str(e), None))
        finally:
            if ble is not None:
                ble.stop(timeout=0.2)
            if zones_on:           # lamba normal (uygulama) moduna dönsün
                try:
                    self.lan.razer_enable(ip, False)
                except OSError:
                    pass

    def _open_ble(self):
        from govee_ble import GoveeBLE      # bleak yalnızca bu modda gerekir
        ble = GoveeBLE(on_status=lambda m: self.q.put(("status", m, None)))
        ble.start()
        return ble

    @staticmethod
    def _all_black(cfg):
        if cfg["mode"] == "razer":
            return ["#000000"] * cfg["n"], None
        return ["#000000"] * RING, "#000000"

    @staticmethod
    def _sleep_rest(t0, cfg):
        dt = 1.0 / cfg["fps"] - (time.perf_counter() - t0)
        if dt > 0:
            time.sleep(dt)

    # ---------- lamba testleri ----------
    def _test_colors(self, kind, cfg):
        """(bölüm renkleri, göbek rengi). "side" yön ayarına uyar, "align" bölümlerin kendisini gösterir."""
        n = cfg["n"] if cfg["mode"] != "ble" else RING
        if kind == "align":
            return [(255, 0, 0), (0, 255, 0), (0, 0, 255)] + [(0, 0, 0)] * (RING - 3), (0, 0, 0)
        half = [(255, 0, 0)] * (n // 2) + [(0, 0, 255)] * (n - n // 2)
        return orient(half, cfg["angle"], cfg["reverse"]), (255, 255, 255)

    def _show_test(self):
        ring, center = self._test_colors(self._test, self.cfg)
        self.lamp.set_colors(hexes(ring), hexes([center])[0] if self.cfg["mode"] == "ble" else None)

    def lamp_test(self, kind):
        """Test ışıklarını açar; aynı düğmeye yeniden basınca kapatır."""
        if self._test:
            self._test_stop.set()
            self.status.set("Test kapatılıyor…")
            return
        ip = self.ip_var.get().strip()
        if not ip:
            self.status.set("Önce cihaz seç veya IP gir")
            return
        if kind == "align" and self.cfg["mode"] != "ble":
            self.status.set("Hizalama yalnızca Bluetooth renk modunda çalışır")
            return
        if self.running:
            self.stop_sync("Senkron durduruldu (test)")
            self.worker.join(timeout=1.0)
        try:
            self.lan.cmd(ip, "turn", {"value": 1})
        except OSError as e:
            self.status.set(f"Gönderim hatası: {e}")
            return
        self.power = True
        self._show_power()
        self._test = kind
        self._test_stop.clear()
        (self.align_btn if kind == "align" else self.side_btn).set("Testi bitir", "primary")
        self._show_test()
        run = self._ble_test if self.cfg["mode"] == "ble" else self._lan_test
        threading.Thread(target=run, args=(kind, ip), daemon=True).start()

    def _run_test(self, kind, send, resend=None):
        """Süre dolana ya da durdurulana dek renkleri gönderir; yön ayarı değişirse hemen yansıtır."""
        end = time.monotonic() + TEST_SECS[kind]
        sent, sent_t = None, 0.0
        while time.monotonic() < end and not self._test_stop.is_set():
            cols = self._test_colors(kind, self.cfg)
            if cols != sent or (resend and time.monotonic() - sent_t > resend):
                send(*cols)
                sent, sent_t = cols, time.monotonic()
            self._test_stop.wait(0.1)

    def _ble_test(self, kind, ip):
        ble = None
        try:
            ble = self._open_ble()
            end = time.monotonic() + 20
            while not ble.connected and time.monotonic() < end and not self._test_stop.is_set():
                ble.wait_connected(0.5)
            if ble.connected and not self._test_stop.is_set():
                self.q.put(("status", "Hizalama: 1 kırmızı, 2 yeşil, 3 mavi" if kind == "align" else
                            "Test: solda kırmızı, sağda mavi, göbek beyaz olmalı", None))
                self._run_test(kind, lambda ring, center: ble.segments(ring, center=center))
        except Exception as e:
            self.q.put(("status", f"Bluetooth hatası: {e}", None))
        finally:
            if ble is not None:
                ble.stop()
            self.q.put(("test_end", None, None))

    def _lan_test(self, kind, ip):
        try:
            self.lan.razer_enable(ip)
            self.q.put(("status", "Test: solda kırmızı, sağda mavi olmalı", None))
            self._run_test(kind, lambda ring, _c: self.lan.razer_colors(ip, ring), KEEPALIVE)
            self.lan.razer_enable(ip, False)
        except OSError as e:
            self.q.put(("status", f"Gönderim hatası: {e}", None))
        finally:
            self.q.put(("test_end", None, None))

    # ---------- main-thread queue ----------
    def _poll(self):
        shown = None               # birikmiş önizlemelerden yalnızca sonuncusu çizilir
        try:
            while True:
                kind, a, b = self.q.get_nowait()
                if kind == "preview":
                    shown = a, b
                elif kind == "power":
                    self.power = a
                    self._show_power()
                elif kind == "status":
                    self.status.set(a)
                elif kind == "test_end":
                    self._test = None
                    if self._test_stop.is_set():
                        self.status.set("Test kapatıldı")
                    self.align_btn.set("Hizala", "plain")
                    self.side_btn.set("Sol / sağ testi", "plain")
                    self._show_idle()
                elif kind == "error":
                    self.running = False
                    self.btn.set("Senkronu başlat", "primary")
                    self.status.set(f"Hata: {a}")
                    self.tray.refresh()
                elif kind == "net":
                    self._handle_net(a.get("msg", {}), b)
        except queue.Empty:
            pass
        if shown and self.running:
            (ring, center), b = shown
            self.lamp.set_colors(ring, center)
            self.info.set(f"{len(ring) + (center is not None)} bölüm, parlaklık {b}%")
        self.after(30, self._poll)

    def _handle_net(self, m, addr):
        d = m.get("data", {})
        if m.get("cmd") == "devStatus":
            self._apply_status(d, addr)
            return
        if m.get("cmd") != "scan":
            return
        ip = d.get("ip", addr[0])
        dev_id = d.get("device") or ip   # MAC benzeri sabit kimlik; IP değişse de aynı kalır
        old = self.devices.get(dev_id, {}).get("ip")
        self.devices[dev_id] = {"ip": ip, "sku": d.get("sku", "?")}
        if self.cur_dev is None and not self.ip_var.get().strip():
            self.cur_dev = dev_id
        self._refresh_combo()

        if dev_id == self.cur_dev and self.ip_var.get().strip() != ip:
            prev = self.ip_var.get().strip() or old
            self._set_ip(ip)
            self.status.set(f"Lamba IP'si değişti: {prev} → {ip}" if prev else
                            f"{len(self.devices)} cihaz bulundu")
            for cmd, data in self._pending.items():   # kaybolan komutları yenisine gönder
                self.lan.cmd(ip, cmd, data)
            self.do_status()
        elif old != ip:
            self.status.set(f"{len(self.devices)} cihaz bulundu")

    def _apply_status(self, d, addr):
        if self._no_reply is not None:
            self.after_cancel(self._no_reply)
            self._no_reply = None
        self._pending.clear()
        on = d.get("onOff")
        if on in (0, 1):
            self.power = bool(on)
            self._show_power()
        if self.running:
            return  # senkron sırasında slider'ları oynatma
        if "brightness" in d:
            self.v_bright.set(d["brightness"])
        kelvin = d.get("colorTemInKelvin", 0)
        if kelvin:
            self.v_ctemp.set(kelvin)
        c = d.get("color")
        if c and not kelvin:
            self.room_swatch.set("#%02X%02X%02X" % (c["r"], c["g"], c["b"]))
        self.status.set(f"Durum alındı: {addr[0]}")

    def _on_close(self):
        self.running = False
        self._test_stop.set()
        self._save()
        self.after(150, self.destroy)


if __name__ == "__main__":
    App().mainloop()
