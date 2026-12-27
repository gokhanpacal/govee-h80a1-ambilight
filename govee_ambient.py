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


def ring_order(colors, reverse, start):
    """Soldan sağa renkleri halkaya dizer: isteğe göre ters çevir, start bölüm kaydır."""
    colors = list(colors)[::-1] if reverse else list(colors)
    k = start % len(colors)
    return colors[-k:] + colors[:-k] if k else colors


# ---------------------------------------------------------------- GUI
class App(tk.Tk):
    def __init__(self):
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
        self._updating = True      # cihaz durumu yazılırken slider'lar komut göndermesin
        self.after(500, self._clear_updating)  # açılıştaki slider.set() komut göndermesin
        self.lan = GoveeLAN(lambda m, a: self.q.put(("net", m, a)))

        with mss.mss() as s:
            self.monitors = s.monitors[1:]

        self._build()
        self._sync_cfg()
        self.after(50, self._poll)
        self.after(200, self.do_scan)
        self.after(AUTO_SCAN_MS, self._auto_scan)
        self.tray = Tray(self, "Govee Işık",
                         [(lambda item: "Işığı kapat" if self.power else "Işığı aç", self.toggle_power),
                          (lambda item: "Senkronu durdur" if self.running else "Senkronu başlat",
                           self.toggle)],
                         on_quit=self._on_close, start_hidden="--tray" in sys.argv)

    def _build(self):
        pad = {"padx": 8, "pady": 4}

        dev = ttk.LabelFrame(self, text="Cihaz")
        dev.grid(row=0, column=0, sticky="ew", **pad)
        self.dev_combo = ttk.Combobox(dev, state="readonly", width=32)
        self.dev_combo.grid(row=0, column=0, columnspan=2, **pad)
        self.dev_combo.bind("<<ComboboxSelected>>", self._on_dev_select)
        ttk.Button(dev, text="Tara", command=self.do_scan).grid(row=0, column=2, **pad)
        ttk.Label(dev, text="IP:").grid(row=1, column=0, sticky="e", **pad)
        self.ip_var = tk.StringVar()
        ttk.Entry(dev, textvariable=self.ip_var, width=18).grid(row=1, column=1, sticky="w", **pad)
        ttk.Button(dev, text="Durum", command=self.do_status).grid(row=1, column=2, **pad)

        # ---- açma/kapama anahtarı (her iki modda da görünür)
        pw = ttk.LabelFrame(self, text="Işık")
        pw.grid(row=1, column=0, sticky="ew", **pad)
        self.power_btn = tk.Button(pw, width=16, font=("Segoe UI", 12, "bold"), bd=2,
                                   cursor="hand2", command=self.toggle_power)
        self.power_btn.grid(row=0, column=0, padx=8, pady=6)
        self._show_power()

        tabs = ttk.Notebook(self)
        tabs.grid(row=2, column=0, sticky="ew", **pad)

        # ---- sekme 1: oda ışığı
        room = ttk.Frame(tabs)
        tabs.add(room, text="Oda ışığı")

        br = ttk.LabelFrame(room, text="Parlaklık (%)")
        br.grid(row=0, column=0, sticky="ew", **pad)
        self.bright = tk.Scale(br, from_=1, to=100, orient="horizontal", length=300,
                               command=lambda v: self._debounced("bright", self._send_bright))
        self.bright.set(100)
        self.bright.grid(row=0, column=0, **pad)

        col = ttk.LabelFrame(room, text="Renk")
        col.grid(row=1, column=0, sticky="ew", **pad)
        sw = tk.Frame(col)
        sw.grid(row=0, column=0, columnspan=2, **pad)
        for i, c in enumerate(PRESETS):
            tk.Button(sw, bg=c, activebackground=c, width=2, relief="raised",
                      command=lambda c=c: self.set_color(c)).grid(row=0, column=i, padx=2)
        ttk.Button(col, text="Renk seç…", command=self.pick_color).grid(row=1, column=0, sticky="w", **pad)
        self.room_swatch = tk.Label(col, text="      ", bg="#FFFFFF", relief="sunken")
        self.room_swatch.grid(row=1, column=1, sticky="w", **pad)

        ct = ttk.LabelFrame(room, text="Beyaz sıcaklığı (K)   sıcak ←  → soğuk")
        ct.grid(row=2, column=0, sticky="ew", **pad)
        self.ctemp = tk.Scale(ct, from_=2000, to=9000, resolution=100, orient="horizontal",
                              length=300, command=lambda v: self._debounced("ct", self._send_ct))
        self.ctemp.set(4000)
        self.ctemp.grid(row=0, column=0, **pad)

        # ---- sekme 2: ekran senkronu
        sync = ttk.Frame(tabs)
        tabs.add(sync, text="Ekran senkronu")

        src = ttk.LabelFrame(sync, text="Ekran")
        src.grid(row=0, column=0, sticky="ew", **pad)
        labels = [f"Ekran {i + 1}  ({m['width']}x{m['height']})" for i, m in enumerate(self.monitors)]
        self.mon_combo = ttk.Combobox(src, state="readonly", values=labels, width=32)
        self.mon_combo.current(0)
        self.mon_combo.grid(row=0, column=0, **pad)

        st = ttk.LabelFrame(sync, text="Ayarlar")
        st.grid(row=1, column=0, sticky="ew", **pad)
        self.v_fps = tk.IntVar(value=10)
        self.v_smooth = tk.IntVar(value=60)
        self.v_sat = tk.IntVar(value=110)
        self.v_focus = tk.IntVar(value=30)
        self.v_bmax = tk.IntVar(value=100)
        self.v_follow = tk.BooleanVar(value=True)
        rows = [("Güncelleme (fps)", self.v_fps, 2, 25),
                ("Yumuşatma (%)", self.v_smooth, 0, 95),
                ("Doygunluk (%)", self.v_sat, 100, 250),
                ("Baskın renk vurgusu (%)", self.v_focus, 0, 100),
                ("Maks. parlaklık (%)", self.v_bmax, 10, 100)]
        for i, (txt, var, lo, hi) in enumerate(rows):
            ttk.Label(st, text=txt).grid(row=i, column=0, sticky="w", **pad)
            tk.Scale(st, from_=lo, to=hi, orient="horizontal", length=200, variable=var,
                     command=lambda _v: self._sync_cfg()).grid(row=i, column=1, **pad)
        ttk.Checkbutton(st, text="Parlaklık ekranı takip etsin", variable=self.v_follow,
                        command=self._sync_cfg).grid(row=len(rows), column=0, columnspan=2,
                                                     sticky="w", **pad)
        self.v_blackoff = tk.BooleanVar(value=True)
        ttk.Checkbutton(st, text="Ekran siyahken lambayı kapat", variable=self.v_blackoff,
                        command=self._sync_cfg).grid(row=len(rows) + 1, column=0, columnspan=2,
                                                     sticky="w", **pad)

        zn = ttk.LabelFrame(sync, text="Renk modu")
        zn.grid(row=0, column=1, rowspan=2, sticky="nsew", **pad)
        self.v_mode = tk.StringVar(value="ble")     # H80A1 bölgesel komutları LAN'dan almıyor
        self.v_start = tk.IntVar(value=0)
        self._testing = False
        self.v_nzones = tk.IntVar(value=10)
        self.v_reverse = tk.BooleanVar(value=False)
        ttk.Radiobutton(zn, text="Bölgesel, Bluetooth — halka ve göbek ayrı renkte (H80A1)",
                        variable=self.v_mode, value="ble", command=self._sync_cfg).grid(
            row=0, column=0, columnspan=2, sticky="w", **pad)
        ttk.Radiobutton(zn, text="Bölgesel, Wi-Fi — DreamView destekleyen lambalar",
                        variable=self.v_mode, value="razer", command=self._sync_cfg).grid(
            row=1, column=0, columnspan=2, sticky="w", **pad)
        ttk.Radiobutton(zn, text="Tek renk — tüm lamba ekranın baskın renginde",
                        variable=self.v_mode, value="single", command=self._sync_cfg).grid(
            row=2, column=0, columnspan=2, sticky="w", **pad)
        ttk.Label(zn, text="Bölge sayısı (Wi-Fi)").grid(row=3, column=0, sticky="w", **pad)
        tk.Scale(zn, from_=2, to=30, orient="horizontal", length=200, variable=self.v_nzones,
                 command=lambda _v: self._sync_cfg()).grid(row=3, column=1, **pad)
        ttk.Label(zn, text="Halkayı döndür (Bluetooth)").grid(row=4, column=0, sticky="w", **pad)
        tk.Scale(zn, from_=0, to=RING - 1, orient="horizontal", length=200, variable=self.v_start,
                 command=lambda _v: self._sync_cfg()).grid(row=4, column=1, **pad)
        ttk.Checkbutton(zn, text="Yönü ters çevir (sol ↔ sağ)", variable=self.v_reverse,
                        command=self._sync_cfg).grid(row=5, column=0, sticky="w", **pad)
        ttk.Button(zn, text="Bölge testi", command=self.zone_test).grid(row=5, column=1,
                                                                         sticky="e", **pad)

        run = tk.Frame(sync)
        run.grid(row=2, column=0, columnspan=2, sticky="ew", **pad)
        self.btn = ttk.Button(run, text="▶  Başlat", command=self.toggle, width=14)
        self.btn.grid(row=0, column=0, padx=8)
        self.preview = tk.Canvas(run, width=150, height=32, bg="#000000",
                                 highlightthickness=1, highlightbackground="#888888")
        self.preview.grid(row=0, column=1, padx=8)
        self.info = tk.StringVar(value="—")
        ttk.Label(run, textvariable=self.info, width=12).grid(row=0, column=2, padx=4)

        self.status = tk.StringVar(value="Hazır")
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w").grid(
            row=3, column=0, sticky="ew", padx=8, pady=(4, 8))

    # ---------- config (thread-safe kopya) ----------
    def _sync_cfg(self):
        self.cfg = {
            "fps": max(1, self.v_fps.get()),
            "smooth": self.v_smooth.get() / 100.0,
            "sat": self.v_sat.get() / 100.0,
            "focus": self.v_focus.get() / 100.0,
            "bmax": self.v_bmax.get(),
            "follow": self.v_follow.get(),
            "blackoff": self.v_blackoff.get(),
            "mode": self.v_mode.get(),
            "start": self.v_start.get(),
            "n": max(2, self.v_nzones.get()),
            "reverse": self.v_reverse.get(),
        }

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
        if self._updating:
            return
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
        if self.power:
            self.power_btn.config(text="●  AÇIK", bg="#2E9E4F", fg="white",
                                  activebackground="#278843", activeforeground="white")
        else:
            text = "○  KAPALI" if self.power is False else "○  Aç / Kapat"
            self.power_btn.config(text=text, bg="#5A5A5A", fg="white",
                                  activebackground="#4A4A4A", activeforeground="white")
        if hasattr(self, "tray"):
            self.tray.refresh()

    def _send_bright(self):
        self.send("brightness", {"value": int(self.bright.get())})

    def _send_ct(self):
        self.send("colorwc", {"color": {"r": 255, "g": 255, "b": 255},
                              "colorTemInKelvin": int(self.ctemp.get())})

    def set_color(self, hexc):
        self.room_swatch.config(bg=hexc)
        r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
        self.send("colorwc", {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0})

    def pick_color(self):
        _, hexc = colorchooser.askcolor(color=self.room_swatch.cget("bg"), parent=self)
        if hexc:
            self.set_color(hexc.upper())

    # ---------- ekran senkronu ----------
    def stop_sync(self, msg="Durduruldu"):
        self.running = False
        self.btn.config(text="▶  Başlat")
        self.status.set(msg)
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
        if self._testing:
            self.status.set("Bölge testi sürüyor, bitince tekrar dene")
            return
        self.running = True
        self.btn.config(text="■  Durdur")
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
                            self.q.put(("preview", ["#000000"], 0))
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
                        ble.segments(ring_order(out[:-1], cfg["reverse"], cfg["start"]), center=out[-1])
                        self.q.put(("preview", ["#%02X%02X%02X" % tuple(c) for c in out[:-1]], b))
                    elif cfg["mode"] == "razer":
                        # ---- bölgesel: her şerit kendi renginde, karanlık şerit karanlık
                        b = cfg["bmax"]
                        if not zones_on:
                            self.lan.razer_enable(ip)
                            zones_on, sent_z = True, None
                        z = analyze_zones(frame, cfg["n"], cfg["sat"], cfg["follow"], cfg["focus"])
                        if cfg["reverse"]:
                            z = z[::-1]
                        sm_z = z if sm_z is None or sm_z.shape != z.shape else sm_z + a * (z - sm_z)
                        out = np.rint(sm_z).astype(int)
                        if (sent_z is None or sent_z.shape != out.shape
                                or np.abs(out - sent_z).max() > 4 or t0 - sent_t > KEEPALIVE):
                            self.lan.razer_colors(ip, out.tolist())
                            sent_z, sent_t = out, t0
                        self.q.put(("preview", ["#%02X%02X%02X" % tuple(c) for c in out], b))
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
                            self.q.put(("preview", ["#%02X%02X%02X" % out], b))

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

    def _ble_test(self, ring):
        """Arka planda: Bluetooth'a bağlan, renkleri 6 sn göster, bağlantıyı bırak."""
        ble = None
        try:
            ble = self._open_ble()
            if ble.wait_connected(20):
                ble.segments(ring, center=(255, 255, 255))
                self.q.put(("status", "Test: halkanın yarısı kırmızı, yarısı mavi; göbek beyaz (6 sn)", None))
                time.sleep(6)
        except Exception as e:
            self.q.put(("status", f"Bluetooth hatası: {e}", None))
        finally:
            if ble is not None:
                ble.stop()
            self.q.put(("test_end", None, None))

    @staticmethod
    def _sleep_rest(t0, cfg):
        dt = 1.0 / cfg["fps"] - (time.perf_counter() - t0)
        if dt > 0:
            time.sleep(dt)

    def zone_test(self):
        """Lambanın bölgesel modu destekleyip desteklemediğini gözle kontrol."""
        ip = self.ip_var.get().strip()
        if not ip:
            self.status.set("Önce cihaz seç veya IP gir")
            return
        if self.running:
            self.stop_sync("Senkron durduruldu (bölge testi)")
            self.worker.join(timeout=1.0)
        if self._testing:
            return
        if self.cfg["mode"] == "ble":
            ring = [(255, 0, 0)] * (RING // 2) + [(0, 0, 255)] * (RING - RING // 2)
            self._draw_preview(["#%02X%02X%02X" % c for c in ring])
            self.lan.cmd(ip, "turn", {"value": 1})
            self.power = True
            self._show_power()
            self._testing = True
            threading.Thread(target=self._ble_test, daemon=True,
                             args=(ring_order(ring, self.cfg["reverse"], self.cfg["start"]),)).start()
            return
        n = self.cfg["n"]
        cols = [(255, 0, 0)] * (n // 2) + [(255, 255, 255)] * (n - n // 2)
        if self.cfg["reverse"]:
            cols.reverse()
        self.lan.cmd(ip, "turn", {"value": 1})
        self.lan.razer_enable(ip)
        for ms in (100, 600):      # ilk paket kaybolursa diye iki kez
            self.after(ms, lambda: self.lan.razer_colors(ip, cols))
        self.after(6000, lambda: self.lan.razer_enable(ip, False))
        self._draw_preview(["#%02X%02X%02X" % c for c in cols])
        self.power = True
        self._show_power()
        self.status.set("Test: lambanın yarısı kırmızı, yarısı beyaz olmalı (6 sn)")

    def _draw_preview(self, colors):
        self.preview.delete("all")
        w = 150 / len(colors)
        for i, c in enumerate(colors):
            self.preview.create_rectangle(i * w, 0, (i + 1) * w + 1, 34, fill=c, width=0)

    # ---------- main-thread queue ----------
    def _poll(self):
        try:
            while True:
                kind, a, b = self.q.get_nowait()
                if kind == "preview":
                    self._draw_preview(a)
                    self.info.set(f"{a[0]}  {b}%" if len(a) == 1 else f"{len(a)} bölge  {b}%")
                elif kind == "power":
                    self.power = a
                    self._show_power()
                elif kind == "status":
                    self.status.set(a)
                elif kind == "test_end":
                    self._testing = False
                elif kind == "error":
                    self.running = False
                    self.btn.config(text="▶  Başlat")
                    self.status.set(f"Hata: {a}")
                    self.tray.refresh()
                elif kind == "net":
                    self._handle_net(a.get("msg", {}), b)
        except queue.Empty:
            pass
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
        self._updating = True
        try:
            if "brightness" in d:
                self.bright.set(d["brightness"])
            kelvin = d.get("colorTemInKelvin", 0)
            if kelvin:
                self.ctemp.set(kelvin)
            c = d.get("color")
            if c and not kelvin:
                self.room_swatch.config(bg="#%02X%02X%02X" % (c["r"], c["g"], c["b"]))
        finally:
            self.after(10, self._clear_updating)
        self.status.set(f"Durum alındı: {addr[0]}")

    def _clear_updating(self):
        self._updating = False

    def _on_close(self):
        self.running = False
        self.after(150, self.destroy)


if __name__ == "__main__":
    App().mainloop()
