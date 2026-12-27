#!/usr/bin/env python3
"""Govee LAN controller GUI (tkinter; tepsi için pystray + Pillow).

Requires "LAN Control" enabled for the device in the Govee Home app.
Ports: 4001 multicast scan, 4002 replies (local listen), 4003 device control.
"""
import json
import queue
import socket
import sys
import threading
import tkinter as tk
from tkinter import colorchooser, ttk

from tray import Tray

MCAST_ADDR = ("239.255.255.250", 4001)
LISTEN_PORT = 4002
CTRL_PORT = 4003

PRESETS = ["#FFFFFF", "#FF0000", "#FF8000", "#FFD000", "#00FF00",
           "#00FFFF", "#0040FF", "#8000FF", "#FF00A0"]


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
                continue  # Windows ICMP resets / malformed packets

    def _send(self, payload, addr):
        self.tx.sendto(json.dumps({"msg": payload}).encode(), addr)

    def scan(self):
        self._send({"cmd": "scan", "data": {"account_topic": "reserve"}}, MCAST_ADDR)

    def cmd(self, ip, cmd, data=None):
        self._send({"cmd": cmd, "data": data or {}}, (ip, CTRL_PORT))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Govee LAN Control")
        self.resizable(False, False)
        self.q = queue.Queue()
        self.devices = {}          # label -> ip
        self._debounce = {}
        self._updating = False
        self.lan = GoveeLAN(lambda m, a: self.q.put((m, a)))
        self._build()
        self.after(50, self._poll)
        self.after(200, self.do_scan)
        self.tray = Tray(self, "Govee LAN Control",
                         [("Aç", lambda: self.send("turn", {"value": 1})),
                          ("Kapat", lambda: self.send("turn", {"value": 0}))],
                         start_hidden="--tray" in sys.argv)

    # ---------- UI ----------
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

        pw = ttk.LabelFrame(self, text="Güç")
        pw.grid(row=1, column=0, sticky="ew", **pad)
        ttk.Button(pw, text="Aç", command=lambda: self.send("turn", {"value": 1})).grid(row=0, column=0, **pad)
        ttk.Button(pw, text="Kapat", command=lambda: self.send("turn", {"value": 0})).grid(row=0, column=1, **pad)
        self.power_lbl = ttk.Label(pw, text="—", width=10)
        self.power_lbl.grid(row=0, column=2, **pad)

        br = ttk.LabelFrame(self, text="Parlaklık")
        br.grid(row=2, column=0, sticky="ew", **pad)
        self.bright = tk.Scale(br, from_=1, to=100, orient="horizontal", length=320,
                               command=lambda v: self._debounced("bright", self._send_bright))
        self.bright.set(100)
        self.bright.grid(row=0, column=0, **pad)

        col = ttk.LabelFrame(self, text="Renk")
        col.grid(row=3, column=0, sticky="ew", **pad)
        sw = tk.Frame(col)
        sw.grid(row=0, column=0, columnspan=2, **pad)
        for i, c in enumerate(PRESETS):
            tk.Button(sw, bg=c, activebackground=c, width=2, relief="raised",
                      command=lambda c=c: self.set_color(c)).grid(row=0, column=i, padx=2)
        ttk.Button(col, text="Renk seç…", command=self.pick_color).grid(row=1, column=0, sticky="w", **pad)
        self.swatch = tk.Label(col, text="      ", bg="#FFFFFF", relief="sunken")
        self.swatch.grid(row=1, column=1, sticky="w", **pad)

        ct = ttk.LabelFrame(self, text="Beyaz sıcaklığı (K)")
        ct.grid(row=4, column=0, sticky="ew", **pad)
        self.ctemp = tk.Scale(ct, from_=2000, to=9000, resolution=100, orient="horizontal",
                              length=320, command=lambda v: self._debounced("ct", self._send_ct))
        self.ctemp.set(4000)
        self.ctemp.grid(row=0, column=0, **pad)

        self.status = tk.StringVar(value="Hazır")
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w").grid(
            row=5, column=0, sticky="ew", padx=8, pady=(4, 8))

    # ---------- actions ----------
    def ip(self):
        return self.ip_var.get().strip()

    def send(self, cmd, data):
        ip = self.ip()
        if not ip:
            self.status.set("Önce cihaz seç veya IP gir")
            return
        try:
            self.lan.cmd(ip, cmd, data)
            self.status.set(f"→ {ip}: {cmd} {data}")
        except OSError as e:
            self.status.set(f"Gönderim hatası: {e}")
            return
        if cmd != "devStatus":
            self._debounced("refresh", self.do_status, 400)

    def do_scan(self):
        self.status.set("Taranıyor…")
        try:
            self.lan.scan()
        except OSError as e:
            self.status.set(f"Tarama hatası: {e}")

    def do_status(self):
        self.send("devStatus", {})

    def _debounced(self, key, fn, ms=150):
        if self._updating:
            return
        if key in self._debounce:
            self.after_cancel(self._debounce[key])
        self._debounce[key] = self.after(ms, fn)

    def _send_bright(self):
        self.send("brightness", {"value": int(self.bright.get())})

    def _send_ct(self):
        self.send("colorwc", {"color": {"r": 255, "g": 255, "b": 255},
                              "colorTemInKelvin": int(self.ctemp.get())})

    def set_color(self, hexc):
        self.swatch.config(bg=hexc)
        r, g, b = (int(hexc[i:i + 2], 16) for i in (1, 3, 5))
        self.send("colorwc", {"color": {"r": r, "g": g, "b": b}, "colorTemInKelvin": 0})

    def pick_color(self):
        _, hexc = colorchooser.askcolor(color=self.swatch.cget("bg"), parent=self)
        if hexc:
            self.set_color(hexc.upper())

    def _on_dev_select(self, _evt):
        self.ip_var.set(self.devices.get(self.dev_combo.get(), ""))
        self.do_status()

    # ---------- incoming ----------
    def _poll(self):
        try:
            while True:
                msg, addr = self.q.get_nowait()
                self._handle(msg.get("msg", {}), addr)
        except queue.Empty:
            pass
        self.after(50, self._poll)

    def _handle(self, m, addr):
        cmd, d = m.get("cmd"), m.get("data", {})
        if cmd == "scan":
            ip = d.get("ip", addr[0])
            label = f"{d.get('sku', '?')}  {ip}  [{d.get('device', '')[-5:]}]"
            if label not in self.devices:
                self.devices[label] = ip
                self.dev_combo["values"] = list(self.devices)
            if not self.ip():
                self.dev_combo.set(label)
                self.ip_var.set(ip)
                self.do_status()
            self.status.set(f"{len(self.devices)} cihaz bulundu")
        elif cmd == "devStatus":
            self._updating = True
            try:
                on = d.get("onOff")
                self.power_lbl.config(text="AÇIK" if on == 1 else "KAPALI" if on == 0 else "—")
                if "brightness" in d:
                    self.bright.set(d["brightness"])
                kelvin = d.get("colorTemInKelvin", 0)
                if kelvin:
                    self.ctemp.set(kelvin)
                c = d.get("color")
                if c and not kelvin:
                    self.swatch.config(bg="#%02X%02X%02X" % (c["r"], c["g"], c["b"]))
            finally:
                self.after(10, self._clear_updating)
            self.status.set(f"Durum alındı: {addr[0]}")

    def _clear_updating(self):
        self._updating = False


if __name__ == "__main__":
    App().mainloop()
