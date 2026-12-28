; Govee kurulum betiği — build.ps1 tarafından derlenir.
#define AppName "Govee"
#define AppVersion "1.6.0"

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

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstü kısayolu oluştur"; GroupDescription: "Ek simgeler:"
Name: "autostart"; Description: "Ekran Senkronu Windows ile başlasın (tepside)"; GroupDescription: "Başlangıç:"; Flags: unchecked

[Files]
Source: "dist\GoveeAmbient\*"; DestDir: "{app}\GoveeAmbient"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; 1.0.0'da kurulan ayrı LAN Control uygulamasını temizle
Type: filesandordirs; Name: "{app}\GoveeControl"
Type: files; Name: "{group}\Govee LAN Control.lnk"
Type: files; Name: "{autodesktop}\Govee LAN Control.lnk"

[Icons]
Name: "{group}\Govee Ekran Senkronu"; Filename: "{app}\GoveeAmbient\GoveeAmbient.exe"
Name: "{group}\Kaldır"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Govee Ekran Senkronu"; Filename: "{app}\GoveeAmbient\GoveeAmbient.exe"; Tasks: desktopicon
Name: "{userstartup}\Govee Ekran Senkronu"; Filename: "{app}\GoveeAmbient\GoveeAmbient.exe"; Parameters: "--tray"; Tasks: autostart

[Run]
; Cihaz yanıtları UDP 4002'ye gelir → güvenlik duvarı izni
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Govee Control"""; Flags: runhidden
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Govee Ambient"""; Flags: runhidden
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall add rule name=""Govee Ambient"" dir=in action=allow protocol=UDP program=""{app}\GoveeAmbient\GoveeAmbient.exe"""; Flags: runhidden
Filename: "{app}\GoveeAmbient\GoveeAmbient.exe"; Description: "Govee Ekran Senkronu'nu başlat"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\netsh.exe"; Parameters: "advfirewall firewall delete rule name=""Govee Ambient"""; Flags: runhidden; RunOnceId: "fwAmbient"



