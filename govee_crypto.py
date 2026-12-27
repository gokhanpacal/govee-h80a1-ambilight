"""Govee v1 Bluetooth şifrelemesi (AES-128-ECB + RC4) — ek paket gerektirmez.

Her 20 baytlık çerçevenin ilk 16 baytı AES, son 4 baytı RC4 ile şifrelenir.
Protokol bilgisi: govee-ble-local (Brady Woods, MIT) ve
https://github.com/lasswellt/govee-homeassistant (api/ble_crypto_v1.py)
"""
PSK = b"MakingLifeSmarte"      # Govee'nin bütün cihazlarda ortak, sabit protokol anahtarı


def _xt(a):
    return ((a << 1) ^ 0x1B) & 0xFF if a & 0x80 else a << 1


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


def _make_sbox():
    exp, x = [], 1
    for _ in range(255):
        exp.append(x)
        x ^= _xt(x)                               # 3 ile çarp (üreteç)
    s = [0x63] * 256
    for i, v in enumerate(exp):
        inv = exp[-i % 255]
        r = inv
        for k in range(1, 5):
            r ^= ((inv << k) | (inv >> (8 - k))) & 0xFF
        s[v] = r ^ 0x63
    return s


_S = _make_sbox()
_IS = [_S.index(i) for i in range(256)]
_M = {k: [_mul(x, k) for x in range(256)] for k in (2, 3, 9, 11, 13, 14)}


def _mix(b, k0, k1, k2, k3):
    return [k0[b[c + i]] ^ k1[b[c + (i + 1) % 4]] ^ k2[b[c + (i + 2) % 4]] ^ k3[b[c + (i + 3) % 4]]
            for c in (0, 4, 8, 12) for i in range(4)]


_ONE = list(range(256))


class FrameCipher:
    def __init__(self, key):
        if len(key) != 16:
            raise ValueError("Anahtar 16 bayt olmalı")
        w, rc = [list(key[i:i + 4]) for i in range(0, 16, 4)], 1
        for i in range(4, 44):
            t = w[i - 1]
            if i % 4 == 0:
                t = [_S[b] for b in t[1:] + t[:1]]
                t[0] ^= rc
                rc = _xt(rc)
            w.append([a ^ b for a, b in zip(w[i - 4], t)])
        self._rk = [sum(w[i:i + 4], []) for i in range(0, 44, 4)]
        # RC4 her çerçevede baştan başlar → 4 baytlık anahtar akışı hep aynı
        s, j = list(range(256)), 0
        for i in range(256):
            j = (j + s[i] + key[i % 16]) & 0xFF
            s[i], s[j] = s[j], s[i]
        j, self._tail = 0, []
        for i in range(1, 5):
            j = (j + s[i]) & 0xFF
            s[i], s[j] = s[j], s[i]
            self._tail.append(s[(s[i] + s[j]) & 0xFF])

    def _rc4(self, data):
        return bytes(a ^ b for a, b in zip(data, self._tail))

    def wrap(self, frame):
        b = [x ^ k for x, k in zip(frame, self._rk[0])]
        for r in range(1, 11):
            b = [_S[b[(i + 4 * (i % 4)) % 16]] for i in range(16)]
            if r < 10:
                b = _mix(b, _M[2], _M[3], _ONE, _ONE)
            b = [x ^ k for x, k in zip(b, self._rk[r])]
        return bytes(b) + self._rc4(frame[16:])

    def unwrap(self, packet):
        b = list(packet[:16])
        for r in range(10, 0, -1):
            b = [x ^ k for x, k in zip(b, self._rk[r])]
            if r < 10:
                b = _mix(b, _M[14], _M[11], _M[13], _M[9])
            b = [_IS[b[(i - 4 * (i % 4)) % 16]] for i in range(16)]
        return bytes(x ^ k for x, k in zip(b, self._rk[0])) + self._rc4(packet[16:])
