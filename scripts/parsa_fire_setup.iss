[Setup]
AppId={{8F4A9C21-5E7B-4D1A-9C3E-7A1B2C3D4E5F}}
AppName=PARSA Fire AI
AppVersion=1.0.0
AppPublisher=PARSA AI Systems
DefaultDirName={{autopf}}\PARSA Fire AI
DefaultGroupName=PARSA Fire AI
AllowNoIcons=yes
OutputDir=..\release
OutputBaseFilename=PARSA_Fire_AI_Setup_v1.0
SetupIconFile=..\assets\parsa_fire.ico
UninstallDisplayIcon={{app}}\PARSA_AI.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{{cm:CreateDesktopIcon}}"; GroupDescription: "{{cm:AdditionalIcons}}"

[Files]
Source: "..\release\PARSA_AI_Windows\*"; DestDir: "{{app}}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{{group}}\PARSA Fire AI"; Filename: "{{app}}\PARSA_AI.exe"; IconFilename: "{{app}}\parsa_fire.ico"
Name: "{{group}}\Uninstall PARSA Fire AI"; Filename: "{{uninstallexe}}"
Name: "{{autodesktop}}\PARSA Fire AI"; Filename: "{{app}}\PARSA_AI.exe"; IconFilename: "{{app}}\parsa_fire.ico"; Tasks: desktopicon

[Run]
Filename: "{{app}}\PARSA_AI.exe"; Description: "{{cm:LaunchProgram,PARSA Fire AI}}"; Flags: nowait postinstall skipifsilent
