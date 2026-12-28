<div align="center">

**🇬🇧 English** &nbsp;|&nbsp; [🇹🇷 Türkçe](README.tr.md)

<img src="docs/hero.svg" alt="A monitor whose colors are mirrored live on a 13-segment ring lamp" width="100%">

# Govee H80A1 Ambilight

**Your screen's colors, live on your Govee lamp. Segment by segment.**

[![Release](https://img.shields.io/github/v/release/gokhanpacal/govee-h80a1-ambilight?style=for-the-badge&color=6670EB)](https://github.com/gokhanpacal/govee-h80a1-ambilight/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/gokhanpacal/govee-h80a1-ambilight/total?style=for-the-badge&color=22894D)](https://github.com/gokhanpacal/govee-h80a1-ambilight/releases)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge)
![Languages](https://img.shields.io/badge/Languages-11-E0457B?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-F2B705?style=for-the-badge)](LICENSE)

### [⬇️ Download GoveeSetup.exe](https://github.com/gokhanpacal/govee-h80a1-ambilight/releases/latest/download/GoveeSetup.exe)

[Features](#-features) · [Quick start](#-quick-start) · [How it works](#-how-it-works) · [Languages](#-languages) · [Troubleshooting](#-troubleshooting)

</div>

---

## ✨ Features

| | |
|---|---|
| 🌈 **Per-segment color** | 13 ring segments follow the screen from left to right, and the center glows in the overall color |
| 🔐 **Encrypted Bluetooth** | Speaks Govee's v1 encrypted BLE protocol directly, with no cloud and no account |
| 📡 **Wi-Fi modes too** | DreamView zones (2 to 30) or one dominant color over the LAN API |
| 🧭 **Any mounting angle** | Drag the ring on screen until it matches your lamp; there is a mirror option as well |
| 🎬 **Made for movies** | Black bars are ignored, and the lamp turns off while the screen is black |
| 🎚️ **Tunable** | Frame rate, smoothing, saturation, color emphasis and maximum brightness |
| 💡 **Room light** | Brightness, white temperature and color presets when you are not syncing |
| 🌗 **Light and dark themes** | Follows Windows, or pick one yourself |
| 🌍 **11 languages** | English by default; switch any time, even while syncing |
| 📥 **Lives in the tray** | Close the window and it keeps running; it can also start with Windows |

<div align="center">
<img src="docs/app-dark.png" alt="App window in the dark theme" width="49%">
<img src="docs/app-light.png" alt="App window in the light theme" width="49%">
</div>

## 🚀 Quick start

1. In the **Govee Home** phone app, open your lamp's settings and turn on **LAN Control**.
2. **Close Govee Home.** The lamp accepts only one Bluetooth connection at a time.
3. Install and open [GoveeSetup.exe](https://github.com/gokhanpacal/govee-h80a1-ambilight/releases/latest/download/GoveeSetup.exe). Your lamp should show up by itself.
4. Press **Align**. Segments 1, 2 and 3 light up red, green and blue; drag the ring in the app until it matches the lamp.
5. Press **Start sync** and play something colorful. 🍿

> [!IMPORTANT]
> The installer is not code-signed, so Windows SmartScreen may warn you. If you would rather not run it, use the source below.

### Run from source

```powershell
git clone https://github.com/gokhanpacal/govee-h80a1-ambilight.git
cd govee-h80a1-ambilight
pip install mss numpy pystray pillow "bleak<0.23"
python govee_ambient.py
```

To build the installer, add `pyinstaller` and [Inno Setup 6](https://jrsoftware.org/isinfo.php), then run `.\build.ps1`.

## 🎨 Color modes

| Mode | Connection | Result | For |
|---|---|---|---|
| **Bluetooth** | BLE + LAN | 13 ring segments + center | H80A1 |
| **Wi-Fi** | LAN | 2 to 30 zones | Lamps with DreamView support |
| **Single color** | LAN | One dominant color | Lamps with LAN Control |

Developed and tested on the **H80A1**. Other models may work in the Wi-Fi modes but have not been tested.

## 🧠 How it works

```mermaid
flowchart LR
    A[Screen capture] --> B[Split into 13 strips]
    B --> C[Find each strip's color]
    C --> D[Smooth and rotate to the mounting angle]
    D --> E[Encrypt: AES-128 + RC4]
    E -->|Bluetooth| F((Lamp))
    A --> G[Power and brightness]
    G -->|LAN| F
```

<details>
<summary><b>Protocol notes for the H80A1</b></summary>
<br>

- Frames are 20 bytes: 19 bytes of data and an XOR checksum. The first 16 bytes are encrypted with AES-128-ECB, the last 4 with RC4.
- Every connection starts with a handshake. The lamp silently ignores unencrypted commands.
- Segments are painted with `33 05 15 01 RR GG BB … maskLo maskHi`. Bits 0 to 12 are the ring and bit 13 is the center.
- The lamp acknowledges the whole-lamp color command `33 05 0D` but does not apply it, so the app paints all segments instead.

</details>

<details>
<summary><b>Command line</b></summary>
<br>

`govee_ble.py` also works on its own:

```powershell
python govee_ble.py scan               # find lamps nearby
python govee_ble.py color 255 0 0      # whole lamp in one color
python govee_ble.py brightness 60      # brightness in percent
python govee_ble.py rainbow            # paint a rainbow on the ring
```

</details>

<details>
<summary><b>Project layout</b></summary>
<br>

| File | Purpose |
|---|---|
| `govee_ambient.py` | Main app: screen analysis, LAN control and the window |
| `govee_ble.py` | Bluetooth client and command line |
| `govee_crypto.py` | Frame encryption in pure Python |
| `ui.py` | Themes and custom Tk widgets |
| `i18n.py` | Translations |
| `settings.py` | Saved settings (`%APPDATA%\GoveeAmbient\settings.json`) |
| `tray.py` | System tray icon |
| `ble_testi.py` | Interactive test for the lamp's Bluetooth segments |
| `build.ps1`, `installer.iss` | Installer build |

</details>

## 🌍 Languages

English · Türkçe · Deutsch · Español · Français · Italiano · Português · Русский · 简体中文 · 日本語 · 한국어

The app starts in English. Pick another language from the list at the top of the window; your choice is saved.

Spotted a clumsy translation, or missing your language? Everything lives in [`i18n.py`](i18n.py), and corrections are welcome.

## 🔧 Troubleshooting

| Problem | Try this |
|---|---|
| Lamp is not found | Check that LAN Control is on and that the PC and lamp share a network, then press **Scan** |
| Bluetooth does not connect | Close Govee Home on your phone completely |
| Colors are on the wrong side | Press **Align** and rotate the ring; if the order runs backwards, turn on the mirror switch |
| Colors flicker | Raise **Smoothing** |
| Colors lag behind | Lower **Smoothing** or raise **Update rate** |

## 🙏 Credits

The Bluetooth encryption is based on protocol work from **govee-ble-local** by Brady Woods and [**govee-homeassistant**](https://github.com/lasswellt/govee-homeassistant).

## 📄 License

[MIT](LICENSE) © 2026 Gökhan PAÇAL

<sub>An unofficial hobby project, not affiliated with or endorsed by Govee.</sub>
