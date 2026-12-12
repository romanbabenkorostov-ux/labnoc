[Setup]
AppId=LabnocSoilControl
AppName=ПочваКонтроль
AppVersion={#BuildVersion}
DefaultDirName={localappdata}\Programs\ПочваКонтроль
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#ReleaseDir}
OutputBaseFilename=ПочваКонтроль-установка-x64
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\ПочваКонтроль.exe
[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
[Icons]
Name: "{userprograms}\ПочваКонтроль"; Filename: "{app}\ПочваКонтроль.exe"
