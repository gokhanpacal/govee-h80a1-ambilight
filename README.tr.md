<div align="center">

[🇬🇧 English](README.md) &nbsp;|&nbsp; **🇹🇷 Türkçe**

<img src="docs/hero.svg" alt="Renkleri 13 bölümlü halka lambaya canlı yansıyan bir monitör" width="100%">

# Govee H80A1 Ambilight

**Ekranındaki renkler Govee lambanda, canlı. Bölüm bölüm.**

[![Sürüm](https://img.shields.io/github/v/release/gokhanpacal/govee-h80a1-ambilight?style=for-the-badge&label=s%C3%BCr%C3%BCm&color=6670EB)](https://github.com/gokhanpacal/govee-h80a1-ambilight/releases/latest)
[![İndirme](https://img.shields.io/github/downloads/gokhanpacal/govee-h80a1-ambilight/total?style=for-the-badge&label=indirme&color=22894D)](https://github.com/gokhanpacal/govee-h80a1-ambilight/releases)
![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge)
![Diller](https://img.shields.io/badge/Diller-11-E0457B?style=for-the-badge)
![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)
[![Lisans: MIT](https://img.shields.io/badge/Lisans-MIT-F2B705?style=for-the-badge)](LICENSE)

### [⬇️ GoveeSetup.exe dosyasını indir](https://github.com/gokhanpacal/govee-h80a1-ambilight/releases/latest/download/GoveeSetup.exe)

[Özellikler](#-özellikler) · [Hızlı başlangıç](#-hızlı-başlangıç) · [Nasıl çalışır](#-nasıl-çalışır) · [Diller](#-diller) · [Sorun giderme](#-sorun-giderme)

</div>

---

## ✨ Özellikler

| | |
|---|---|
| 🌈 **Bölüm bölüm renk** | Halkadaki 13 bölüm ekranı soldan sağa izler, göbek ise ekranın genel renginde yanar |
| 🔐 **Şifreli Bluetooth** | Govee'nin v1 şifreli BLE protokolünü doğrudan kullanır; bulut da hesap da gerekmez |
| 📡 **Wi-Fi modları da var** | LAN API üzerinden DreamView bölgeleri (2-30) veya tek baskın renk |
| 🧭 **Her takılış açısı** | Ekrandaki halkayı lambanla eşleşene kadar sürükle; ayna seçeneği de var |
| 🎬 **Film için uygun** | Siyah bantları yok sayar, ekran siyahken lambayı kapatır |
| 🎚️ **Ayarlanabilir** | Güncelleme hızı, yumuşatma, doygunluk, baskın renk vurgusu ve en yüksek parlaklık |
| 💡 **Oda ışığı** | Senkron kapalıyken parlaklık, beyaz sıcaklığı ve hazır renkler |
| 🌗 **Açık ve koyu tema** | Windows'a uyar, istersen kendin seçersin |
| 🌍 **11 dil** | Varsayılan dil İngilizce; senkron çalışırken bile değiştirebilirsin |
| 📥 **Sistem tepsisinde çalışır** | Pencereyi kapatsan da çalışmaya devam eder; Windows ile birlikte başlayabilir |

<div align="center">
<img src="docs/app-dark.png" alt="Koyu temada uygulama penceresi" width="49%">
<img src="docs/app-light.png" alt="Açık temada uygulama penceresi" width="49%">
</div>

## 🚀 Hızlı başlangıç

1. Telefondaki **Govee Home** uygulamasında lambanın ayarlarını aç ve **LAN Control** seçeneğini etkinleştir.
2. **Govee Home'u kapat.** Lamba aynı anda yalnızca bir Bluetooth bağlantısı kabul eder.
3. [GoveeSetup.exe](https://github.com/gokhanpacal/govee-h80a1-ambilight/releases/latest/download/GoveeSetup.exe) dosyasını kur ve uygulamayı aç. Lamban kendiliğinden listede görünmeli.
4. Uygulama İngilizce açılır; pencerenin üstündeki listeden **Türkçe**'yi seç.
5. **Hizala** düğmesine bas. 1, 2 ve 3. bölümler kırmızı, yeşil ve mavi yanar; uygulamadaki halkayı lambayla eşleşene kadar sürükle.
6. **Senkronu başlat** düğmesine bas ve renkli bir şeyler aç. 🍿

> [!IMPORTANT]
> Kurulum dosyası kod imzalı değil, bu yüzden Windows SmartScreen uyarı verebilir. Çalıştırmak istemezsen aşağıdaki gibi kaynak koddan başlatabilirsin.

### Kaynak koddan çalıştırma

```powershell
git clone https://github.com/gokhanpacal/govee-h80a1-ambilight.git
cd govee-h80a1-ambilight
pip install mss numpy pystray pillow "bleak<0.23"
python govee_ambient.py
```

Kurulum dosyasını kendin üretmek için `pyinstaller` ve [Inno Setup 6](https://jrsoftware.org/isinfo.php) kur, ardından `.\build.ps1` komutunu çalıştır.

## 🎨 Renk modları

| Mod | Bağlantı | Sonuç | Uygun lambalar |
|---|---|---|---|
| **Bluetooth** | BLE + LAN | 13 halka bölümü + göbek | H80A1 |
| **Wi-Fi** | LAN | 2-30 bölge | DreamView destekleyen lambalar |
| **Tek renk** | LAN | Tek baskın renk | LAN Control destekleyen lambalar |

**H80A1** üzerinde geliştirildi ve test edildi. Diğer modeller Wi-Fi modlarında çalışabilir, ancak denenmedi.

## 🧠 Nasıl çalışır

```mermaid
flowchart LR
    A[Ekran yakalama] --> B[13 şeride bölme]
    B --> C[Her şeridin rengini bulma]
    C --> D[Yumuşatma ve takılış açısına göre döndürme]
    D --> E[Şifreleme: AES-128 + RC4]
    E -->|Bluetooth| F((Lamba))
    A --> G[Güç ve parlaklık]
    G -->|LAN| F
```

<details>
<summary><b>H80A1 protokol notları</b></summary>
<br>

- Paketler 20 bayttır: 19 bayt veri ve bir XOR sağlama baytı. İlk 16 bayt AES-128-ECB, son 4 bayt RC4 ile şifrelenir.
- Her bağlantı bir el sıkışmayla başlar. Lamba şifresiz komutları sessizce yok sayar.
- Bölümler `33 05 15 01 RR GG BB … maskLo maskHi` ile boyanır. 0-12 arası bitler halka, 13. bit göbektir.
- Lamba, bütün lambayı boyayan `33 05 0D` komutunu onaylar ama uygulamaz; bu yüzden uygulama bütün bölümleri tek tek belirterek boyar.

</details>

<details>
<summary><b>Komut satırı</b></summary>
<br>

`govee_ble.py` tek başına da çalışır:

```powershell
python govee_ble.py scan               # yakındaki lambaları bul
python govee_ble.py color 255 0 0      # bütün lambayı tek renge boya
python govee_ble.py brightness 60      # parlaklık (yüzde)
python govee_ble.py rainbow            # halkaya gökkuşağı çiz
```

</details>

<details>
<summary><b>Proje yapısı</b></summary>
<br>

| Dosya | Görevi |
|---|---|
| `govee_ambient.py` | Ana uygulama: ekran analizi, LAN kontrolü ve pencere |
| `govee_ble.py` | Bluetooth istemcisi ve komut satırı |
| `govee_crypto.py` | Saf Python ile paket şifreleme |
| `ui.py` | Temalar ve özel Tk bileşenleri |
| `i18n.py` | Çeviriler |
| `settings.py` | Kayıtlı ayarlar (`%APPDATA%\GoveeAmbient\settings.json`) |
| `tray.py` | Sistem tepsisi simgesi |
| `ble_testi.py` | Lambanın Bluetooth bölümleri için etkileşimli test |
| `build.ps1`, `installer.iss` | Kurulum dosyasının üretimi |

</details>

## 🌍 Diller

English · Türkçe · Deutsch · Español · Français · Italiano · Português · Русский · 简体中文 · 日本語 · 한국어

Uygulama İngilizce açılır. Pencerenin üstündeki listeden başka bir dil seçebilirsin; seçimin kaydedilir.

Kulağa tuhaf gelen bir çeviri mi gördün, yoksa kendi dilin mi eksik? Bütün metinler [`i18n.py`](i18n.py) dosyasında; düzeltmelere açığız.

## 🔧 Sorun giderme

| Sorun | Çözüm |
|---|---|
| Lamba bulunamıyor | LAN Control'ün açık olduğunu ve bilgisayarla lambanın aynı ağda bulunduğunu kontrol et, sonra **Tara** düğmesine bas |
| Bluetooth bağlanmıyor | Telefondaki Govee Home'u tamamen kapat |
| Renkler yanlış tarafta | **Hizala** düğmesine bas ve halkayı döndür; sıra ters yöne gidiyorsa ayna seçeneğini aç |
| Renkler titriyor | **Yumuşatma** değerini artır |
| Renkler geriden geliyor | **Yumuşatma** değerini azalt veya **Güncelleme** değerini artır |

## 🙏 Teşekkürler

Bluetooth şifrelemesi, Brady Woods'un **govee-ble-local** projesindeki ve [**govee-homeassistant**](https://github.com/lasswellt/govee-homeassistant) projesindeki protokol çalışmalarına dayanır.

## 📄 Lisans

[MIT](LICENSE) © 2026 Gökhan PAÇAL

<sub>Resmî olmayan bir hobi projesidir; Govee ile bağlantılı değildir ve Govee tarafından onaylanmamıştır.</sub>
