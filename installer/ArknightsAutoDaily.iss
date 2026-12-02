; One-click installer for Arknights Auto Daily (Inno Setup).
; Don't compile this by hand: run .\build-installer.ps1, which stages the files and passes
; AppVersion / Stage / OutDir.
;
; What it does on the other PC:
;   1. Copies the app (code + the desktop exe, no personal settings) into the folder you pick.
;   2. Runs setup.ps1, which downloads MAA, Python and game data INTO that folder (~2 GB).
;   3. Start menu (+ optional Desktop) shortcut, and an uninstaller in Add/Remove Programs.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef Stage
  #error Run build-installer.ps1 instead of compiling this file directly.
#endif
#ifndef OutDir
  #define OutDir "..\dist"
#endif

#define AppName "Arknights Auto Daily"
#define AppExe "Arknights Auto Daily.exe"

[Setup]
AppId={{51397D52-C42F-466F-B7CB-AD90A6E8A1EF}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
DefaultDirName={localappdata}\{#AppName}
DisableProgramGroupPage=yes
; installs for the current user only: no admin prompt, and the app can write to its own folder
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename=Arknights-Auto-Daily-Setup-{#AppVersion}
SetupIconFile=..\app\src-tauri\icons\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; MAA + Python + game data are downloaded into the install folder during setup
ExtraDiskSpaceRequired=2147483648
CloseApplications=yes

[Messages]
FinishedLabel=One more step runs in its own window: it downloads MAA, Python and game data (about 700 MB, 5-15 minutes). Leave it open - the app opens by itself when it's done.%n%nIf that window shows an error, check your internet connection and double-click Install.bat in the install folder.
SelectDirBrowseLabel=Setup downloads MAA, Python and game data into this folder (about 2 GB). Pick a drive with enough free space. To continue, click Next.

[Tasks]
Name: desktopicon; Description: "Put a shortcut on the Desktop"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[UninstallRun]
; close the app, the panel server and MAA, and remove the app's scheduled tasks
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\uninstall-cleanup.ps1"""; Flags: runhidden waituntilterminated; RunOnceId: "Cleanup"

[UninstallDelete]
; everything setup.ps1 downloaded or the app created (settings, logs, caches)
Type: filesandordirs; Name: "{app}\tools"
Type: filesandordirs; Name: "{app}\.venv"
Type: filesandordirs; Name: "{app}\data"
Type: filesandordirs; Name: "{app}\logs"
Type: filesandordirs; Name: "{app}\config"
Type: filesandordirs; Name: "{app}\server"
Type: filesandordirs; Name: "{app}\addons"
; files the in-app Update button adds (it unpacks the whole repository over the folder)
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\tests"
Type: filesandordirs; Name: "{app}\installer"
Type: filesandordirs; Name: "{app}\docs"
Type: files; Name: "{app}\UPDATE_REPO"
Type: files; Name: "{app}\CLAUDE.md"
Type: files; Name: "{app}\pytest.ini"
Type: files; Name: "{app}\.gitignore"
Type: files; Name: "{app}\.gitattributes"
Type: files; Name: "{app}\build-installer.ps1"
Type: files; Name: "{app}\*.old"
Type: dirifempty; Name: "{app}"

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep = ssPostInstall then
  begin
    // Start the download step through Explorer, NOT as a child of this installer: Windows'
    // junction protection that Setup runs under is inherited by child processes, and uv's
    // Python install needs a junction (it failed with "untrusted mount point", os error 448).
    if not ShellExec('', ExpandConstant('{win}\explorer.exe'),
                     AddQuotes(ExpandConstant('{app}\Finish-setup.bat')), '', SW_SHOWNORMAL, ewNoWait, Code) then
      SuppressibleMsgBox('Couldn''t start the last setup step. Open this folder and double-click Install.bat: ' +
        ExpandConstant('{app}'), mbError, MB_OK, IDOK);
  end;
end;
