; DownloadDeck installer (Inno Setup 6). Built by build.ps1:
;   ISCC.exe /DMyVersion=1.1.0 installer.iss
; Per-user install (no admin rights), into a fixed folder so the browser extension never moves.

#ifndef MyVersion
  #define MyVersion "0.0.0"
#endif

[Setup]
AppId={{7B0C2E6A-4F1D-4B8E-9C55-0D2B5E7A1D11}
AppName=DownloadDeck
AppVersion={#MyVersion}
AppVerName=DownloadDeck {#MyVersion}
AppPublisher=robingbin
AppPublisherURL=https://github.com/robingbin/DownloadDeck
AppSupportURL=https://github.com/robingbin/DownloadDeck/issues
AppUpdatesURL=https://github.com/robingbin/DownloadDeck/releases
DefaultDirName={localappdata}\Programs\DownloadDeck
DisableDirPage=auto
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=release
OutputBaseFilename=DownloadDeck-Setup-{#MyVersion}
SetupIconFile=DownloadDeck.ico
UninstallDisplayIcon={app}\DownloadDeck.exe
UninstallDisplayName=DownloadDeck
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=no
LicenseFile=LICENSE

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "Start DownloadDeck with &Windows (waits in the tray for browser downloads)"; GroupDescription: "Shortcuts:"

[Files]
Source: "build_out\dist\DownloadDeck\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[INI]
; marks this copy as installed, so it can update itself in place
Filename: "{app}\installed.txt"; Section: "DownloadDeck"; Key: "version"; String: "{#MyVersion}"

[Icons]
Name: "{userprograms}\DownloadDeck"; Filename: "{app}\DownloadDeck.exe"
Name: "{userdesktop}\DownloadDeck"; Filename: "{app}\DownloadDeck.exe"; Tasks: desktopicon
Name: "{userstartup}\DownloadDeck"; Filename: "{app}\DownloadDeck.exe"; Parameters: "--tray"; Tasks: startup

[Run]
Filename: "{app}\DownloadDeck.exe"; Description: "Start DownloadDeck now"; Flags: nowait postinstall

[UninstallRun]
Filename: "{app}\DownloadDeck.exe"; Parameters: "--unregister"; Flags: runhidden waituntilterminated; RunOnceId: "Unregister"

[UninstallDelete]
Type: files; Name: "{app}\installed.txt"

[Code]
procedure StopRunningApp();
var
  Code: Integer;
begin
  { the app hides to the tray on close, so end it outright; downloads resume after the update }
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM DownloadDeck.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM native_host.exe', '', SW_HIDE, ewWaitUntilTerminated, Code);
  Sleep(400);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  StopRunningApp();
  Result := '';
end;

function InitializeUninstall(): Boolean;
begin
  StopRunningApp();
  Result := True;
end;
