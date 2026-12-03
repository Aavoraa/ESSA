; ESSA Server Setup — built by build_installer.py (ISCC /DStage=... /DOut=...).
; Installs the packaged ESSA (compiled code + its own Python runtime, no source)
; into Program Files\ESSA on the client's server PC.

#ifndef Stage
  #define Stage "build\ESSA"
#endif
#ifndef Out
  #define Out "dist"
#endif
#define AppName "ESSA AI"
#define AppVer GetDateTimeString('yyyy.mm.dd', '', '')

[Setup]
AppId={{6F2B9C1E-4D7A-4E8B-9A35-1C2D3E4F5A6B}
AppName={#AppName} Server
AppVersion={#AppVer}
AppPublisher=ESSA
DefaultDirName={autopf}\ESSA
DefaultGroupName=ESSA
DisableProgramGroupPage=yes
OutputDir={#Out}
OutputBaseFilename=ESSA Server Setup
SetupIconFile={#Stage}\essa.ico
UninstallDisplayIcon={app}\essa.ico
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=admin
MinVersion=10.0
WizardStyle=modern
CloseApplications=no

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Dirs]
Name: "{app}\backend\data\uploads"

[Icons]
Name: "{group}\Read me first"; Filename: "{app}\READ-ME-FIRST.txt"
Name: "{group}\ESSA"; Filename: "{app}\ESSA.exe"; IconFilename: "{app}\essa.ico"; Check: FileExists(ExpandConstant('{app}\ESSA.exe'))
Name: "{group}\1. Connect the database (run as administrator)"; Filename: "{app}\deploy\server\postgres_setup.bat"; Parameters: "adopt --db essa"; WorkingDir: "{app}"; IconFilename: "{app}\essa.ico"
Name: "{group}\2. Set up the ESSA server (run as administrator)"; Filename: "{app}\deploy\server\server_setup.bat"; Parameters: "setup"; WorkingDir: "{app}"; IconFilename: "{app}\essa.ico"
Name: "{group}\Change SKU prefix ESSA- to TQ- (one time, run as administrator)"; Filename: "{app}\deploy\server\change_sku_prefix.bat"; WorkingDir: "{app}"; IconFilename: "{app}\essa.ico"
Name: "{group}\Restart ESSA Server"; Filename: "{app}\deploy\server\restart_essa.bat"; WorkingDir: "{app}"; IconFilename: "{app}\essa.ico"
Name: "{group}\ESSA status"; Filename: "{cmd}"; Parameters: "/k ""{app}\deploy\server\server_setup.bat"" status"; WorkingDir: "{app}"
Name: "{group}\Backups - set up nightly (run as administrator)"; Filename: "{app}\deploy\backup\daily_backup.bat"; WorkingDir: "{app}\deploy\backup"
Name: "{group}\Backups - back up now"; Filename: "{app}\deploy\backup\instant_backup.bat"; WorkingDir: "{app}\deploy\backup"
Name: "{group}\ESSA command prompt (data conversion)"; Filename: "{cmd}"; Parameters: "/k set ""PATH={app}\backend\.venv\Scripts;%PATH%"" && cd /d ""{app}"" && echo ESSA conversion tools: migration\tqa - see READ-ME-FIRST.txt"; WorkingDir: "{app}"
Name: "{group}\Uninstall ESSA Server"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\deploy\server\server_setup.bat"; Parameters: "setup"; WorkingDir: "{app}"; Description: "Set up ESSA as this PC's server now (start with Windows, firewall, desktop icons)"; Flags: postinstall unchecked
Filename: "{app}\READ-ME-FIRST.txt"; Description: "Read the setup steps"; Flags: postinstall shellexec skipifsilent

[UninstallRun]
Filename: "{app}\deploy\server\server_setup.bat"; Parameters: "remove"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; RunOnceId: "EssaRemoveTask"

[Code]
function Ps(const Cmd: String): Integer;
var Code: Integer;
begin
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'),
       '-NoProfile -ExecutionPolicy Bypass -Command "' + Cmd + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Result := Code;
end;

{ An upgrade: stop the running ESSA so its files can be replaced. The data
  (.env, backend\data, uploads) is not part of the installer and is never touched. }
function TestInstall(): Boolean;
begin
  { /TEST=1: a trial install beside a live ESSA — leave the running service alone }
  Result := ExpandConstant('{param:TEST|0}') = '1';
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var App: String;
begin
  Result := '';
  if TestInstall() then Exit;
  App := ExpandConstant('{app}');
  Ps('Stop-ScheduledTask -TaskPath ''\ESSA\'' -TaskName ''Server'' -ErrorAction SilentlyContinue; ' +
     'Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like ''' + App + '\*'' -or ' +
     '($_.CommandLine -like ''*essa_server.bat*'') } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }');
  Result := '';
end;

{ After an upgrade, start ESSA again if it was already set up as the server. }
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and not TestInstall() then
    Ps('if (Get-ScheduledTask -TaskPath ''\ESSA\'' -TaskName ''Server'' -ErrorAction SilentlyContinue) ' +
       '{ Start-ScheduledTask -TaskPath ''\ESSA\'' -TaskName ''Server'' }');
end;
