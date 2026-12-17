[Setup]
AppId=hipstereclipse.AirDrop.Windows
AppName=AirDrop
AppVersion=0.1.0
AppPublisher=hipstereclipse
DefaultDirName={localappdata}\Programs\AirDrop
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
SetupIconFile=..\build\windows\app.ico
UninstallDisplayIcon={app}\AirDrop.exe
OutputDir=..\dist
OutputBaseFilename=AirDrop-Setup-x64
Compression=lzma2
SolidCompression=yes

[Files]
Source: "..\dist\AirDrop\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\AirDrop"; Filename: "{app}\AirDrop.exe"
