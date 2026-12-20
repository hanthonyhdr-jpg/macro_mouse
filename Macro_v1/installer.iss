; Instalador do Macro Mouse (Inno Setup 6)
; Compile com: "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" installer.iss
; Saida: EXE\MacroMouse_Setup_1.0.0.exe

#define MyAppName "Macro Mouse"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "Macro Mouse"
#define MyAppExeName "MacroMouse.exe"
#define MyAppId "{{8C5E1A34-6D7B-4F2A-9C1E-3B5D7F9A2C64}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Macro Mouse
DefaultGroupName=Macro Mouse
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=EXE
OutputBaseFilename=MacroMouse_Setup_{#MyAppVersion}
SetupIconFile=assets\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
VersionInfoVersion=1.0.0.0
VersionInfoCompany={#MyAppPublisher}
VersionInfoDescription=Instalador do Macro Mouse
VersionInfoProductName={#MyAppName}
VersionInfoCopyright=Macro Mouse

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "build\dist\{#MyAppExeName}"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\Macro Mouse"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Comment: "Gravador e reprodutor de macros"
Name: "{autoprograms}\Presets do Macro Mouse"; Filename: "{userappdata}\MacroMouse\presets"; IconFilename: "{app}\{#MyAppExeName}"; Comment: "Abrir a pasta de presets do Macro Mouse"
Name: "{autoprograms}\Desinstalar Macro Mouse"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Macro Mouse"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon; Comment: "Gravador e reprodutor de macros"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,Macro Mouse}"; Flags: nowait postinstall skipifsilent
