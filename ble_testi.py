#!/usr/bin/env python3
"""Lambanın arka RGB halkası Bluetooth'tan bölüm bölüm renklenebiliyor mu? — etkileşimli test.

Kurulum:   pip install "bleak<0.23"
Çalıştır:  python ble_testi.py
Önce: telefondaki Govee Home uygulamasını kapat (lamba aynı anda tek Bluetooth bağlantısı kabul eder).

Her adımdan sonra lambaya bakıp e/h ile cevap ver; sonunda özet yazdırılır.
"""
import asyncio
import colorsys
import json
import sys

from bleak import BleakClient, BleakScanner

WRITE = "00010203-0405-0607-0809-0a0b0c0d2b11"
NOTIFY = "00010203-0405-0607-0809-0a0b0c0d2b10"
replies = []


def frame(*data):
    """Govee BLE çerçevesi: 19 bayta sıfırla doldur + XOR sağlama = 20 bayt."""
    b = bytes(data).ljust(19, b"\x00")
    cs = 0
    for x in b:
        cs ^= x
    return b + bytes([cs])


def seg15(rgb, mask):        # 33 05 15 01 RGB 00×5 maske(2 bayt, little-endian)
    return frame(0x33, 0x05, 0x15, 0x01, *rgb, 0, 0, 0, 0, 0, mask & 0xFF, (mask >> 8) & 0xFF)


def seg0b(rgb, mask):        # eski RGBIC biçimi: 33 05 0B RGB maske
    return frame(0x33, 0x05, 0x0B, *rgb, mask & 0xFF, (mask >> 8) & 0xFF)


def whole0d(rgb):            # tüm lamba tek renk (yeni modeller)
    return frame(0x33, 0x05, 0x0D, *rgb)


def hue(i, n):
    r, g, b = colorsys.hsv_to_rgb(i / n, 1, 1)
    return int(r * 255), int(g * 255), int(b * 255)


async def ask(q):
    while True:
        a = (await asyncio.to_thread(input, f"   → {q} (e/h): ")).strip().lower()
        if a in ("e", "h"):
            return a == "e"


async def find_lamp():
    print("Lamba Bluetooth'ta aranıyor…")
    dev = await BleakScanner.find_device_by_filter(
        lambda d, adv: (adv.local_name or d.name or "").upper().startswith(("GVH80A1", "IHOMENT_H80A1", "GOVEE_H80A1")),
        timeout=15)
    return dev


async def main():
    dev = await find_lamp()
    if not dev:
        print("Lamba bulunamadı. Telefondaki Govee uygulamasını kapatıp tekrar dene.")
        return
    print(f"Bulundu: {dev.name}  {dev.address} — bağlanılıyor…")
    async with BleakClient(dev, timeout=20) as c:
        await c.start_notify(NOTIFY, lambda _h, d: replies.append(d.hex(" ")))

        async def send(*frames):
            for f in frames:
                await c.write_gatt_char(WRITE, f, response=False)
                await asyncio.sleep(0.06)

        async def keepalive():
            while True:
                await send(frame(0xAA, 0x01))
                await asyncio.sleep(2)
        ka = asyncio.create_task(keepalive())

        R, W, G, B = (255, 0, 0), (255, 255, 255), (0, 255, 0), (0, 0, 255)
        base = [frame(0x33, 0x01, 0x01), frame(0x33, 0x04, 100), whole0d(W)]
        tests = [
            ("A", "Lamba (ya da halkası) MAVİ oldu mu?", [whole0d(B)]),
            ("B", "Halka KIRMIZI oldu mu?", [seg15(R, 0xFFFF)]),
            ("C", "Halkada birden fazla renk (gökkuşağı) var mı?",
             [seg15(hue(i, 15), 1 << i) for i in range(15)]),
            ("D", "Halkanın yarısı KIRMIZI, yarısı BEYAZ mı?", [seg15(R, 0x00FF), seg15(W, 0xFF00)]),
            ("E", "Halka KIRMIZI oldu mu? (eski komut biçimi)", [seg0b(R, 0xFFFF)]),
            ("F", "Halkada birden fazla renk var mı? (eski biçim)",
             [seg0b(hue(i, 15), 1 << i) for i in range(15)]),
        ]
        results = {}
        try:
            await send(*base)
            await asyncio.sleep(1)
            for key, q, frames in tests:
                print(f"\n▶ Test {key}")
                n0 = len(replies)
                await send(*frames)
                await asyncio.sleep(1)
                results[key] = await ask(q)
                results[key + "_yanit"] = replies[n0:n0 + 3]
                if key in ("C", "F") and results[key]:
                    results[key + "_parca"] = (await asyncio.to_thread(
                        input, "   → Kaç farklı renk parçası sayıyorsun?: ")).strip()
                await send(*base)
                await asyncio.sleep(0.8)
        finally:
            ka.cancel()

    print("\n================ ÖZET (bunu bana gönder) ================")
    print(json.dumps(results, ensure_ascii=False))
    print("Lamba beyaza ayarlandı.")


if __name__ == "__main__":
    if sys.version_info < (3, 9):      # asyncio.to_thread 3.9+
        async def _to_thread(fn, *a):
            return await asyncio.get_running_loop().run_in_executor(None, fn, *a)
        asyncio.to_thread = _to_thread
    asyncio.run(main())
