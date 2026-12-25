; Inno Setup script for Javad & Amir for Windows (Windows 10/11 x64)
; Requires PyInstaller output at ..\dist\JavadAndAmir\

#define MyAppName "Javad & Amir"
#define MyAppVersion "2.0.0"
#define MyAppPublisher "Javad & Amir"
#define MyAppExeName "JavadAndAmir.exe"

[Setup]
AppId={{7E8A42C1-4D9B-4A8E-9C1F-2A6D5E3B8F10}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\Javad & Amir
DefaultGroupName={#MyAppName}
OutputDir=..\dist
OutputBaseFilename=JavadAndAmir-Setup-v{#MyAppVersion}-x64
SetupIconFile=..\assets\javad-and-amir.ico
Compression=lzma
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\JavadAndAmir\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\javad-and-amir.ico"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\assets\javad-and-amir.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
