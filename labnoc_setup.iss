[Setup]
#ifdef Acceptance
AppId=LabnocSoilControlAcceptance
Uninstallable=no
#else
AppId=LabnocSoilControl
#endif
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
Source: "{#AppDir}\\field\\*"; DestDir: "{app}\\field"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#AppDir}\soilcontrol.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppDir}\*.html"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#AppDir}\soilcontrol.exe"; DestDir: "{code:HelperDir}"; DestName: "soilcontrol-init.exe"; Check: SplitRuntime; Flags: ignoreversion
Source: "{#AppDir}\sample\*"; DestDir: "{app}\sample"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "{#AppDir}\_internal\*"; DestDir: "{code:RuntimeDir}"; Flags: recursesubdirs createallsubdirs ignoreversion
[Icons]
#ifndef Acceptance
Name: "{userprograms}\soilcontrol"; Filename: "{app}\soilcontrol.exe"
#endif


[Code]
function RuntimeDir(Param: String): String;
begin
  Result := ExpandConstant('{param:RUNTIMEDIR|}');
  if Result = '' then Result := ExpandConstant('{app}\_internal');
end;
var InitFailed: Boolean;

function SplitRuntime(): Boolean;
begin
  Result := ExpandConstant('{param:RUNTIMEDIR|}') <> '';
end;

function HelperDir(Param: String): String;
begin
  Result := ExtractFileDir(RuntimeDir(''));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var ResultCode: Integer; ProgramFile, WorkDir, Arguments: String; Started: Boolean;
begin
  if CurStep <> ssPostInstall then Exit;
  WorkDir := ExpandConstant('{app}');
  ProgramFile := WorkDir + '\soilcontrol.exe';
  if SplitRuntime() then ProgramFile := HelperDir('') + '\soilcontrol-init.exe';
  Arguments := '--init-workspace "' + WorkDir + '"';
  Started := Exec(ProgramFile, Arguments, ExtractFileDir(ProgramFile), SW_HIDE, ewWaitUntilTerminated, ResultCode);
  InitFailed := (not Started) or (ResultCode <> 0);
  Log(Format('Initialization of SQLite/KMZ: started=%d, exit=%d', [Ord(Started), ResultCode]));
  if InitFailed then MsgBox('Проверка рабочей пары не прошла. См. init-error.txt и журнал установки.', mbError, MB_OK);
end;

function GetCustomSetupExitCode(): Integer;
begin
  if InitFailed then Result := 7 else Result := 0;
end;
