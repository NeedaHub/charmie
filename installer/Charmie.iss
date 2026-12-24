; Instalador de Charmie (Inno Setup 6.3 o posterior).
; Se compila después de PyInstaller:  ISCC.exe /DAppVersion=1.0.0 installer\Charmie.iss
#ifndef AppVersion
  #error Falta la version: ISCC.exe /DAppVersion=X.Y.Z installer\Charmie.iss
#endif

[Setup]
; No cambiar AppId: es lo que hace que una versión nueva actualice la instalada.
AppId={{6B0E6D3A-5C0B-4B7E-9C39-2F6E8A1D47C5}
AppName=Charmie
AppVersion={#AppVersion}
AppVerName=Charmie {#AppVersion}
AppPublisher=NeedaHub
AppPublisherURL=https://github.com/NeedaHub/charmie
AppSupportURL=https://github.com/NeedaHub/charmie/issues
AppUpdatesURL=https://github.com/NeedaHub/charmie/releases/latest
VersionInfoVersion={#AppVersion}
; Por usuario, sin pedir administrador. Los datos van aparte, en %LOCALAPPDATA%\Charmie,
; y ni la actualización ni la desinstalación los tocan.
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Charmie
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no
SetupIconFile=..\assets\Charmie_Assets\app_icon\charmie_app_icon.ico
UninstallDisplayIcon={app}\Charmie.exe
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputDir=..\dist
OutputBaseFilename=Charmie_Setup_{#AppVersion}

[Languages]
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Restos de la versión anterior que la nueva ya no traiga.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; La app busca scrcpy en _internal\tools; la copia suelta de tools\ es solo para el portable.
Source: "..\dist\Charmie\*"; DestDir: "{app}"; Excludes: "\tools\*"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Charmie"; Filename: "{app}\Charmie.exe"
Name: "{autodesktop}\Charmie"; Filename: "{app}\Charmie.exe"; Tasks: desktopicon

[UninstallRun]
Filename: "{app}\_internal\tools\scrcpy\adb.exe"; Parameters: "kill-server"; Flags: runhidden skipifdoesntexist; RunOnceId: "PararAdb"

[Run]
Filename: "{app}\Charmie.exe"; Description: "{cm:LaunchProgram,Charmie}"; Flags: nowait postinstall skipifsilent

[Code]
// adb se queda de fondo aunque se cierre Charmie y bloquearía sus propios ficheros al actualizar.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Adb: String;
  ExitCode: Integer;
begin
  Result := '';
  Adb := ExpandConstant('{app}\_internal\tools\scrcpy\adb.exe');
  if FileExists(Adb) then
    Exec(Adb, 'kill-server', '', SW_HIDE, ewWaitUntilTerminated, ExitCode);
end;
