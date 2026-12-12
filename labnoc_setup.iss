[Setup]
AppId=LabnocSoilControl
AppName=ПочваКонтроль
AppVersion={#BuildVersion}
DefaultDirName={localappdata}\Programs\soilcontrol
UsePreviousAppDir=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#ReleaseDir}
OutputBaseFilename=soilcontrol-setup-x64
Compression=lzma2/fast
SolidCompression=yes
UninstallDisplayIcon={app}\soilcontrol.exe
[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
[Files]
Source: "{#AppDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
[Icons]
Name: "{userprograms}\soilcontrol"; Filename: "{app}\soilcontrol.exe"
