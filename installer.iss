; Govee kurulum betiği — build.ps1 tarafından derlenir.
#define AppName "Govee"
#define AppVersion "1.7.0"
#define ShortcutName "Govee Ambilight"

[Setup]
AppId={{6C1E4B7A-3F2D-4C55-9B1E-60E5A1D2C7F4}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Gokhan Pacal
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
OutputDir=installer
OutputBaseFilename=GoveeSetup
SetupIconFile=govee.ico
UninstallDisplayIcon={app}\GoveeAmbient\GoveeAmbient.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
ShowLanguageDialog=yes
; Varsayılan dil listedeki ilk dil (İngilizce); Windows diline bakılmaz
LanguageDetectionMethod=none

[Languages]
; Basitleştirilmiş Çince Inno Setup ile gelmiyor (uygulamanın içinde var)
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "french"; MessagesFile: "compiler:Languages\French.isl"
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"
Name: "portuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "japanese"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart"; Description: "{cm:AutoStartProgram,{#ShortcutName}}"; GroupDescription: "{cm:AutoStartProgramGroupDescription}"; Flags: unchecked

[Files]
Source: "dist\GoveeAmbient\*"; DestDir: "{app}\GoveeAmbient"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; 1.0.0'da kurulan ayrı LAN Control uygulamasını temizle
Type: filesandordirs; Name: "{app}\GoveeControl"
Type: files; Name: "{group}\Govee LAN Control.lnk"
Type: files; Name: "{autodesktop}\Govee LAN Control.lnk"
; 1.6.0 ve öncesinin Türkçe kısayolları
Type: files; Name: "{group}\Govee Ekran Senkronu.lnk"
Type: files; Name: "{group}\Kaldır.lnk"
Type: files; Name: "{autodesktop}\Govee Ekran Senkronu.lnk"
Type: files; Name: "{userstartup}\Govee Ekran Senkronu.lnk"

[Icons]
Name: "{group}\{#ShortcutName}"; Filename: "{app}\GoveeAmbient\GoveeAmbient.exe"
Name: "{group}\Uninstall {#ShortcutName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#ShortcutName}"; Filename: "{app}\GoveeAmbient\GoveeAmbient.exe"; Tasks: desktopicon
Name: "{userstartup}\{#ShortcutName}"; Filename: "{app}\GoveeAmbient\GoveeAmbient.exe"; Parameters: "--tray"; Tasks: autostart

[Run]
; Cihaz yanıtları UDP 4002'ye gelir → güvenlik duvarı izni
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Govee Control"""; Flags: runhidden
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Govee Ambient"""; Flags: runhidden
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""Govee Ambient"" dir=in action=allow protocol=UDP program=""{app}\GoveeAmbient\GoveeAmbient.exe"""; Flags: runhidden
Filename: "{app}\GoveeAmbient\GoveeAmbient.exe"; Description: "{cm:LaunchProgram,{#ShortcutName}}"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Govee Ambient"""; Flags: runhidden; RunOnceId: "fwAmbient"



