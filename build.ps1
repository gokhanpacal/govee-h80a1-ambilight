# Govee programlarını derler ve kurulum dosyası üretir.
# Gerekenler: pip install mss numpy pystray pillow "bleak<0.23" pyinstaller
#             Inno Setup 6 (winget install JRSoftware.InnoSetup)
# Çıktı:      installer\GoveeSetup.exe
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# 1) Simge
python -c "from tray import make_image; make_image(256).save('govee.ico', sizes=[(16,16),(24,24),(32,32),(48,48),(64,64),(128,128),(256,256)])"

# 2) Exe (konsolsuz, klasör modu → hızlı açılış)
python -m PyInstaller --noconfirm --clean --windowed --onedir `
    --name GoveeAmbient --icon govee.ico --add-data "govee.ico;." `
    --hidden-import pystray._win32 govee_ambient.py
if ($LASTEXITCODE) { throw "PyInstaller başarısız" }

# 3) Kurulum dosyası
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
          "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup bulunamadı (winget install JRSoftware.InnoSetup)" }
& $iscc /Q installer.iss
if ($LASTEXITCODE) { throw "Inno Setup başarısız" }
Write-Host "Hazır: installer\GoveeSetup.exe"
