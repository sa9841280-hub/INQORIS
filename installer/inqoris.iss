#define MyAppName "INQORIS"
#ifndef MyAppVersion
  #define MyAppVersion "0.1.0rc9"
#endif
#ifndef AppDir
  #define AppDir "dist\INQORIS"
#endif
#define MyAppExeName "INQORIS.exe"
#define MyAppPublisher "INQORIS"
#define MyAppURL "https://github.com/sa9841280-hub/INQORIS"
#define MyAppId "{{B7E2C3A1-4D5F-4A8B-9C1E-2F3A4B5C6D7E}"

[Setup]
AppId={#MyAppId}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=..\dist
OutputBaseFilename=INQORIS-Setup-{#MyAppVersion}-x64
Compression=lzma
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\packaging\inqoris.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
DisableProgramGroupPage=yes
CloseApplications=yes
RestartApplications=no
; Keep user data on uninstall: do not delete {localappdata}\INQORIS.

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "{#SourcePath}\..\dist\INQORIS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userstartmenu}\Programs\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Comment: "INQORIS local desktop app"
Name: "{userdesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch INQORIS"; Flags: nowait postinstall skipifsilent

[Code]
function IsWebView2Installed(): Boolean;
var
  version: string;
begin
  Result := False;
  if RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', version) then
    Result := (version <> '') and (version <> '0.0.0.0');
  if not Result then
    if RegQueryStringValue(HKCU, 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}', 'pv', version) then
      Result := (version <> '') and (version <> '0.0.0.0');
end;

function InitializeSetup(): Boolean;
begin
  if not IsWebView2Installed() then
  begin
    MsgBox('Microsoft Edge WebView2 Runtime is required by INQORIS and is missing.' + #13#10 + #13#10 +
           'Install it from: https://developer.microsoft.com/microsoft-edge/webview2/' + #13#10 + #13#10 +
           'Choose "Evergreen Bootstrapper" or "Evergreen Standalone Installer", then run this setup again.',
           mbCriticalError, MB_OK);
    Result := False;
  end
  else
    Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // User data in {localappdata}\INQORIS is intentionally left in place.
end;
