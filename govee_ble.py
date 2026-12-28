#!/usr/bin/env python3
"""Govee lambasını Bluetooth (BLE) üzerinden kontrol — H80A1 için hazırlandı.

Kurulum:  pip install "bleak<0.23" mss numpy
Önce:     telefondaki Govee Home uygulamasını kapat (lamba aynı anda tek BLE bağlantısı kabul eder).

Komut satırından:
  python govee_ble.py scan                 yakındaki Govee lambalarını listeler
  python govee_ble.py on                   lambayı açar
  python govee_ble.py off
  python govee_ble.py color 255 0 0        tüm lamba tek renk
  python govee_ble.py brightness 60        yüzde
  python govee_ble.py rainbow              halkayı gökkuşağına boyar (bölüm testi)
  python govee_ble.py screen               ekran senkronu, tek renk   (Ctrl+C ile durur)
  python govee_ble.py screen --zones 10    ekran senkronu, bölgesel
(Eski Türkçe komut ve seçenek adları da çalışır: tara, ac, kapat, renk…)

Seçenekler:
  --address AA:BB:CC:DD:EE:FF   taramayı atla, doğrudan bu adrese bağlan
  --format 15 | 0b            bölüm komutu biçimi (ble_testi.py sonucuna göre; varsayılan 15)
  --segments 14               lambadaki bölüm sayısı (H80A1: 14)

Programdan kullanım (govee_ambient.py'ye bağlamak için):
  ble = GoveeBLE(on_status=print)
  ble.start()                      # arka planda bağlanır, kopunca kendisi yeniden bağlanır
  ble.turn(True); ble.brightness(80)
  ble.color((255, 0, 0))           # ya da: ble.segments([(255,0,0), (0,0,255), ...])
  ble.stop()
Bütün metotlar beklemeden döner; sadece en son istenen durum gönderilir (BLE yavaş, kuyruk birikmez).
"""
import argparse
import asyncio
import colorsys
import json
import os
import sys
import threading
import time

from bleak import BleakClient, BleakScanner

from govee_crypto import PSK, FrameCipher
from i18n import t

WRITE_UUID = "00010203-0405-0607-0809-0a0b0c0d2b11"
NOTIFY_UUID = "00010203-0405-0607-0809-0a0b0c0d2b10"
NAME_PREFIXES = ("GVH", "GOVEE", "IHOMENT", "GBK", "MINGER")
DEFAULT_HINT = "H80A1"
KEEPALIVE = 2.0          # bu kadar saniye komut gitmezse "aa 01" gönderilir (lamba bağlantıyı düşürmesin)
GAP = 0.01               # ardışık BLE yazmaları arası bekleme
CENTER_SEG = 13          # H80A1: 14. bölüm (sıra no 13) ortadaki göbek, 1–13 halka
SEG_DIFF = 4             # bölüm rengi bundan az değiştiyse yeniden gönderilmez
CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "govee_ble.json")


# ---------------------------------------------------------------- paketler
def frame(*data):
    """Govee BLE çerçevesi: 19 bayta sıfırla doldur + XOR sağlama = 20 bayt."""
    b = bytes(data).ljust(19, b"\x00")
    cs = 0
    for x in b:
        cs ^= x
    return b + bytes([cs])


def _c(v):
    return max(0, min(255, int(round(v))))


def pkt_power(on):
    return frame(0x33, 0x01, 0x01 if on else 0x00)


def pkt_brightness(pct):
    return frame(0x33, 0x04, max(1, min(100, int(pct))))


def pkt_color(rgb, fmt="15"):
    # H80A1 "33 05 0D" komutunu onaylıyor ama uygulamıyor → bütün bölümler tek pakette boyanır
    return pkt_segment(rgb, 0xFFFF, fmt)


def pkt_segment(rgb, mask, fmt="15"):
    r, g, b = map(_c, rgb)
    lo, hi = mask & 0xFF, (mask >> 8) & 0xFF
    if fmt == "0b":                                   # eski RGBIC biçimi
        return frame(0x33, 0x05, 0x0B, r, g, b, lo, hi)
    return frame(0x33, 0x05, 0x15, 0x01, r, g, b, 0, 0, 0, 0, 0, lo, hi)


def pkt_keepalive():
    return frame(0xAA, 0x01)


def is_govee(name, hint=DEFAULT_HINT):
    n = (name or "").upper()
    return n.startswith(NAME_PREFIXES) and (not hint or hint.upper() in n)


def _load_cache():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            return json.load(f).get("address")
    except (OSError, ValueError):
        return None


def _save_cache(address):
    try:
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump({"address": address}, f)
    except OSError:
        pass


# ---------------------------------------------------------------- istemci
class GoveeBLE:
    def __init__(self, address=None, hint=DEFAULT_HINT, seg_format="15", seg_count=14,
                 on_status=None):
        self.fixed_address = address              # kullanıcı verdiyse hiç tarama yapılmaz
        self.address = address or _load_cache()
        self.hint = hint
        self.seg_format = seg_format
        self.seg_count = seg_count
        self.on_status = on_status or (lambda _m: None)
        self.connected = False
        self._connected_evt = threading.Event()
        self._lock = threading.Lock()
        self._want = {}                           # gönderilmeyi bekleyen: tür → değer (son gelen kazanır)
        self._state = {}                          # en son istenen tam durum (yeniden bağlanınca tekrar gönderilir)
        self._sent_seg = [None] * seg_count
        self._cipher = None                       # bağlantıya özel şifre (None = şifresiz eski model)
        self._replies = None
        self._loop = None
        self._wake = None
        self._thread = None
        self._running = False

    # ---------- dışarıya açık (her thread'den çağrılabilir) ----------
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="GoveeBLE", daemon=True)
        self._thread.start()

    def stop(self, timeout=3.0):
        self._running = False
        self._kick()
        if self._thread:
            self._thread.join(timeout)

    def wait_connected(self, timeout=None):
        return self._connected_evt.wait(timeout)

    def pending(self):
        with self._lock:
            return bool(self._want)

    def turn(self, on):
        self._put("power", bool(on))

    def brightness(self, pct):
        self._put("bright", int(pct))

    def color(self, rgb):
        self._put("color", tuple(_c(v) for v in rgb), drop="seg")

    def segments(self, colors, center=None):
        """colors: halkaya sırayla yayılacak n renk; center: ortadaki göbeğin rengi
        (verilmezse halkanın ortalaması)."""
        colors = [tuple(_c(v) for v in c) for c in colors]
        if not colors:
            return
        n = len(colors)
        if center is None:
            center = [sum(c[k] for c in colors) / n for k in range(3)]
        has_center = self.seg_count > CENTER_SEG
        ring = self.seg_count - has_center
        per_seg = [colors[i * n // ring] for i in range(ring)]
        if has_center:
            per_seg.insert(CENTER_SEG, tuple(_c(v) for v in center))
        self._put("seg", per_seg, drop="color")

    def refresh(self):
        """Lamba dışarıdan değiştirildi (kapanıp açıldı vb.): bütün bölümleri yeniden gönder."""
        self._put("refresh", True)

    # ---------- iç işler ----------
    def _put(self, kind, value, drop=None):
        with self._lock:
            self._want[kind] = value
            if drop:
                self._want.pop(drop, None)
        self._kick()

    def _kick(self):
        loop, wake = self._loop, self._wake
        if loop and wake:
            try:
                loop.call_soon_threadsafe(wake.set)
            except RuntimeError:                  # döngü kapanmış
                pass

    def _status(self, msg):
        try:
            self.on_status(msg)
        except Exception:
            pass

    def _run(self):
        asyncio.run(self._main())

    async def _find(self):
        self._status(t("ble_search"))
        dev = await BleakScanner.find_device_by_filter(
            lambda d, adv: is_govee(adv.local_name or d.name, self.hint), timeout=12)
        return dev

    async def _main(self):
        self._loop = asyncio.get_running_loop()
        self._wake = asyncio.Event()
        backoff = 1.0
        while self._running:
            target = self.address
            try:
                if not target:
                    target = await self._find()
                    if target is None:
                        self._status(t("ble_not_found"))
                        raise _Retry()
                self._status(t("ble_connecting"))
                async with BleakClient(target, timeout=20,
                                       disconnected_callback=lambda _c: self._kick()) as client:
                    addr = getattr(target, "address", target)
                    self.address = addr
                    if not self.fixed_address:
                        _save_cache(addr)
                    await self._handshake(client)
                    self.connected = True
                    self._connected_evt.set()
                    backoff = 1.0
                    self._status(t("ble_connected", addr=addr))
                    await self._serve(client)
            except _Retry:
                pass
            except Exception as e:                # bağlantı koptu / bulunamadı / zaman aşımı
                self._status(t("ble_error", e=str(e) or type(e).__name__))
                if not self.fixed_address and self.address:
                    self.address = None           # önbellekteki adres tutmadı → sonra tara
            finally:
                if self.connected:
                    self._status(t("ble_lost"))
                self.connected = False
                self._connected_evt.clear()
            if self._running:
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 15.0)

    async def _handshake(self, client):
        """Şifreli oturum açar. Yeni modeller şifresiz komutu hata vermeden yok sayar."""
        self._cipher = None
        self._replies = replies = asyncio.Queue()
        await client.start_notify(NOTIFY_UUID, lambda _h, d: replies.put_nowait(bytes(d)))
        psk = FrameCipher(PSK)

        async def ask(cipher, request, timeout):
            out = cipher.wrap(request) if cipher else request
            await client.write_gatt_char(WRITE_UUID, out, response=False)
            end = time.monotonic() + timeout
            while True:
                left = end - time.monotonic()
                if left <= 0:
                    return None
                try:
                    data = await asyncio.wait_for(replies.get(), left)
                except asyncio.TimeoutError:
                    return None
                if len(data) != 20:
                    continue
                f = cipher.unwrap(data) if cipher else data
                if f == frame(*f[:19]) and f[:2] == request[:2]:
                    return f

        r = await ask(psk, frame(0xE7, 0x01, *os.urandom(17)), 3)
        if r:
            key = r[2:18]
            if not await ask(psk, frame(0xE7, 0x02, *os.urandom(17)), 3):
                raise RuntimeError(t("ble_session"))
            self._cipher = FrameCipher(key)
        elif not await ask(None, pkt_keepalive(), 2):
            raise RuntimeError(t("ble_no_answer"))

    async def _serve(self, client):
        with self._lock:                          # yeniden bağlandık: son durumu tekrar yolla
            self._want = {**self._state, **self._want}
        self._sent_seg = [None] * self.seg_count
        last_tx = 0.0
        while self._running and client.is_connected:
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=KEEPALIVE)
            except asyncio.TimeoutError:
                pass
            self._wake.clear()
            while not self._replies.empty():      # onaylar kullanılmıyor, birikmesin
                self._replies.get_nowait()
            with self._lock:
                want, self._want = self._want, {}
            frames = self._build(want)
            if not frames and time.monotonic() - last_tx >= KEEPALIVE:
                frames = [pkt_keepalive()]
            for f in frames:
                out = self._cipher.wrap(f) if self._cipher else f
                await client.write_gatt_char(WRITE_UUID, out, response=False)
                await asyncio.sleep(GAP)
            if frames:
                last_tx = time.monotonic()

    def _build(self, want):
        out = []
        if want.pop("refresh", None):
            self._sent_seg = [None] * self.seg_count
            want = {**self._state, **want}
        self._state.update(want)
        if "power" in want:
            out.append(pkt_power(want["power"]))
        if "bright" in want:
            out.append(pkt_brightness(want["bright"]))
        if "color" in want:
            rgb = want["color"]
            self._state.pop("seg", None)
            out.append(pkt_color(rgb, self.seg_format))
            self._sent_seg = [rgb] * self.seg_count
        if "seg" in want:
            self._state.pop("color", None)
            groups = {}                           # renk → bölüm maskesi (aynı renkler tek pakette)
            for i, rgb in enumerate(want["seg"]):
                old = self._sent_seg[i]
                if old is not None and max(abs(a - b) for a, b in zip(rgb, old)) <= SEG_DIFF:
                    continue
                groups[rgb] = groups.get(rgb, 0) | (1 << i)
                self._sent_seg[i] = rgb
            out += [pkt_segment(rgb, mask, self.seg_format) for rgb, mask in groups.items()]
        return out


class _Retry(Exception):
    pass


# ---------------------------------------------------------------- komut satırı
def _rainbow(n):
    return [tuple(int(v * 255) for v in colorsys.hsv_to_rgb(i / n, 1, 1)) for i in range(n)]


async def _scan(show_all):
    print("Scanning (12 s)…")
    found = await BleakScanner.discover(timeout=12, return_adv=True)
    hits = 0
    for addr, (d, adv) in sorted(found.items(), key=lambda kv: -kv[1][1].rssi):
        name = adv.local_name or d.name
        if show_all or is_govee(name, hint=""):
            hits += 1
            print(f"  {addr}  {name or '-':24}  signal {adv.rssi} dBm")
    if not hits:
        print("No Govee lamp found. Close the Govee Home app on your phone and try again.")


def _screen_sync(ble, zones, fps):
    import mss
    import numpy as np
    from govee_ambient import SAMPLE_WIDTH, analyze, analyze_zones

    print("Screen sync started. Press Ctrl+C to stop.")
    sm = None
    with mss.mss() as sct:
        mon = sct.monitors[1]
        step = max(1, mon["width"] // SAMPLE_WIDTH)
        while True:
            t0 = time.perf_counter()
            img = np.asarray(sct.grab(mon))[::step, ::step, 2::-1]
            if zones:
                # son satır göbek: ekranın genel rengi; diğerleri soldan sağa şeritler
                z = np.vstack([analyze_zones(img, zones, 1.3, True),
                               analyze_zones(img, 1, 1.3, True)])
                sm = z if sm is None else sm + 0.5 * (z - sm)
                out = np.rint(sm).astype(int).tolist()
                ble.segments(out[:-1], center=out[-1])
            else:
                rgb, _lum = analyze(img, 1.3)
                if rgb is not None:
                    t = np.array(rgb)
                    sm = t if sm is None else sm + 0.5 * (t - sm)
                    ble.color(sm.tolist())
            dt = 1.0 / fps - (time.perf_counter() - t0)
            if dt > 0:
                time.sleep(dt)


# eski Türkçe komut adları
ALIASES = {"tara": "scan", "ac": "on", "kapat": "off", "renk": "color", "parlaklik": "brightness",
           "bolge": "rainbow", "ekran": "screen"}


def main():
    p = argparse.ArgumentParser(description="Control a Govee lamp over Bluetooth")
    p.add_argument("command", type=lambda c: ALIASES.get(c, c),
                   choices=["scan", "on", "off", "color", "brightness", "rainbow", "screen"])
    p.add_argument("values", nargs="*", type=int)
    p.add_argument("--address", "--adres")
    p.add_argument("--format", "--bicim", choices=["15", "0b"], default="15")
    p.add_argument("--segments", "--segment", type=int, default=14)
    p.add_argument("--zones", "--bolge", type=int, default=0, help="screen: number of zones (0 = single color)")
    p.add_argument("--fps", type=float, default=10)
    p.add_argument("--all", "--hepsi", action="store_true", help="scan: also show devices not made by Govee")
    a = p.parse_args()

    if a.command == "scan":
        asyncio.run(_scan(a.all))
        return
    if a.command == "color" and len(a.values) != 3:
        p.error("color needs 3 numbers: color 255 0 0")
    if a.command == "brightness" and len(a.values) != 1:
        p.error("brightness needs 1 number: brightness 60")

    ble = GoveeBLE(address=a.address, seg_format=a.format, seg_count=a.segments,
                   on_status=lambda m: print("·", m))
    ble.start()
    if not ble.wait_connected(60):
        print("Could not connect.")
        ble.stop()
        sys.exit(1)

    try:
        if a.command == "screen":
            ble.turn(True)
            _screen_sync(ble, a.zones, a.fps)
        else:
            if a.command == "on":
                ble.turn(True)
            elif a.command == "off":
                ble.turn(False)
            elif a.command == "color":
                ble.turn(True)
                ble.color(a.values)
            elif a.command == "brightness":
                ble.brightness(a.values[0])
            elif a.command == "rainbow":
                ble.turn(True)
                ble.segments(_rainbow(a.segments))
            deadline = time.time() + 5            # paketler gidene kadar bekle
            while ble.pending() and time.time() < deadline:
                time.sleep(0.05)
            time.sleep(0.8)
            print("Sent.")
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        ble.stop()


if __name__ == "__main__":
    main()
