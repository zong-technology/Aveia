[Setup]
AppId={{59A5BA7B-F670-43B9-85A0-76D59D68C3DF}
AppName=Aveia
AppVersion={#EcoVersion}
AppPublisher=Aveia Project
AppPublisherURL=https://github.com/zong-technology/Aveia
AppSupportURL=https://github.com/zong-technology/Aveia/issues
VersionInfoProductName=Aveia
VersionInfoVersion={#WindowsVersion}
VersionInfoTextVersion={#EcoVersion}
VersionInfoProductVersion={#WindowsVersion}
VersionInfoProductTextVersion={#EcoVersion}
DefaultDirName={localappdata}\Programs\Aveia
UsePreviousAppDir=yes
DisableDirPage=no
DisableProgramGroupPage=yes
DefaultGroupName=Aveia
AllowNoIcons=yes
UninstallDisplayIcon={app}\Aveia.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
CloseApplications=yes
RestartApplications=no
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputDir={#ReleaseDir}
OutputBaseFilename=Aveia-Setup

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "zhcn"; MessagesFile: "{#ChineseMessages}"

[InstallDelete]
; Never remove an unrelated shortcut or executable on a fresh install.
Type: files; Name: "{autoprograms}\ECO.lnk"; Check: LegacyShortcut
Type: files; Name: "{app}\ECO.exe"; Check: LegacyLauncher

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Aveia"; Filename: "{app}\Aveia.exe"; WorkingDir: "{app}"; Check: not WizardNoIcons

[Run]
Filename: "{app}\Aveia.exe"; Description: "{cm:LaunchProgram,Aveia}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent unchecked

[Code]
function LegacyLauncher: Boolean;
var
  Icon, Launcher: String;
begin
  Launcher := ExpandConstant('{app}\ECO.exe');
  Result := RegQueryStringValue(HKCU,
    'Software\Microsoft\Windows\CurrentVersion\Uninstall\{59A5BA7B-F670-43B9-85A0-76D59D68C3DF}_is1',
    'DisplayIcon', Icon) and
    ((CompareText(Icon, Launcher) = 0) or (CompareText(Icon, '"' + Launcher + '"') = 0));
end;

function LegacyShortcut: Boolean;
var
  Shell, Shortcut: Variant;
  Link: String;
begin
  Result := False;
  Link := ExpandConstant('{autoprograms}\ECO.lnk');
  if not LegacyLauncher or not FileExists(Link) then exit;
  try
    Shell := CreateOleObject('WScript.Shell');
    Shortcut := Shell.CreateShortcut(Link);
    Result := CompareText(Shortcut.TargetPath, ExpandConstant('{app}\ECO.exe')) = 0;
  except
    Log('Cannot verify old shortcut, leaving it in place.');
  end;
end;
