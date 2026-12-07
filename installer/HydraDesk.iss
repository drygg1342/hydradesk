; =============================================================================
; Inno Setup 6 Installer Script — HydraDesk Control (Пульт HydraDesk)
; Bilingual Wizard (Russian default + English)
; Build prerequisite: run .\installer\build-release.ps1 first to stage
; ..\release\HydraDesk-portable\*
; =============================================================================

#define MyAppName "HydraDesk Control"
#define MyAppNameRu "Пульт HydraDesk"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "HydraDesk Project"
#define MyAppURL "https://github.com/drygg1342/hydradesk"
#define MyAppExeName "ui\native\bin\HydraDesk.exe"
#define MyTrayExeName "ui\native\bin\HydraTray.exe"
#define PortableSource "..\release\HydraDesk-portable"

[Setup]
AppId={{8F6D4A1C-9B2E-4C7A-B13D-7E5291A04F26}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}
DefaultDirName={autopf}\HydraDesk
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
OutputDir=..\release
OutputBaseFilename=HydraDesk-Setup-{#MyAppVersion}-x64
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
ChangesEnvironment=yes
UninstallDisplayName={#MyAppName} {#MyAppVersion}
UninstallDisplayIcon={app}\{#MyAppExeName}
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
; Russian (default)
russian.CompCore=Ядро HydraDesk Control и веб-интерфейс (обязательно)
russian.CompGui=Настольное приложение (HydraDesk.exe)
russian.CompTray=Значок области уведомлений (HydraTray.exe)
russian.CompCli=Консольная утилита (hydractl) и интеграция с PATH
russian.CompService=Служба Windows HydraDeskSvc (требуются права Администратора)
russian.CompDrivers=Пакет драйверов ядра (hydra_input_filter, hydra_vdisplay, hydra_net_wfp — опционально)
russian.TaskDesktop=Создать значок на Рабочем столе
russian.TaskStartMenu=Создать ярлыки в меню «Пуск»
russian.TaskAutostartTray=Запускать HydraTray в системном трее при входе в Windows
russian.TaskAutostartHook=Зарегистрировать автозапуск скриптов runonlogin* (hydractl -autostart)
russian.TaskAddPath=Добавить каталог cli в переменную среды PATH
russian.TaskRestorePoint=Создать точку восстановления системы (только с правами Администратора)
russian.LaunchApp=Запустить Пульт HydraDesk (HydraDesk.exe)
russian.LaunchTray=Запустить значок в трее (HydraTray.exe)
russian.AdminRequiredDrivers=Установка драйверов ядра требует прав Администратора и тестовой подписи (TestSigning). При отсутствии собранных .sys/.dll файлов будет использован режим User-Mode Runtime.

; English
english.CompCore=HydraDesk Control Core Engine & Web UI (required)
english.CompGui=Desktop GUI Application (HydraDesk.exe)
english.CompTray=System Tray Applet (HydraTray.exe)
english.CompCli=Command-Line Interface (hydractl) & PATH Integration
english.CompService=Windows Service HydraDeskSvc (Administrator install only)
english.CompDrivers=Optional Kernel Driver Suite (hydra_input_filter, hydra_vdisplay, hydra_net_wfp)
english.TaskDesktop=Create a Desktop shortcut
english.TaskStartMenu=Create Start Menu shortcuts
english.TaskAutostartTray=Launch HydraTray in the System Tray on Windows logon
english.TaskAutostartHook=Register HydraDesk-compatible runonlogin* logon hook (hydractl -autostart)
english.TaskAddPath=Add the cli directory to PATH
english.TaskRestorePoint=Create a Windows System Restore Point (Administrator only)
english.LaunchApp=Launch HydraDesk Control (HydraDesk.exe)
english.LaunchTray=Launch System Tray Applet (HydraTray.exe)
english.AdminRequiredDrivers=Kernel driver installation requires Administrator elevation and TestSigning. If compiled .sys/.dll binaries are not present, HydraDesk Control runs immediately in User-Mode Runtime.

[Types]
Name: "full"; Description: "Full installation / Полная установка"
Name: "compact"; Description: "Portable User-Mode / Компактная (User-Mode)"
Name: "custom"; Description: "Custom / Выборочная"; Flags: iscustom

[Components]
Name: "core"; Description: "{cm:CompCore}"; Types: full compact custom; Flags: fixed
Name: "gui"; Description: "{cm:CompGui}"; Types: full compact custom
Name: "tray"; Description: "{cm:CompTray}"; Types: full compact custom
Name: "cli"; Description: "{cm:CompCli}"; Types: full compact custom
Name: "service"; Description: "{cm:CompService}"; Types: full; Check: IsAdminInstallMode
Name: "drivers"; Description: "{cm:CompDrivers}"; Types: custom; Check: IsAdminInstallMode

[Tasks]
Name: "desktopicon"; Description: "{cm:TaskDesktop}"; GroupDescription: "{cm:AdditionalIcons}"; Components: gui
Name: "startmenu"; Description: "{cm:TaskStartMenu}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "autostart_tray"; Description: "{cm:TaskAutostartTray}"; GroupDescription: "Autostart / Автозапуск:"; Components: tray
Name: "autostart_hook"; Description: "{cm:TaskAutostartHook}"; GroupDescription: "Autostart / Автозапуск:"; Components: cli
Name: "addpath"; Description: "{cm:TaskAddPath}"; GroupDescription: "System / Система:"; Components: cli
Name: "restorepoint"; Description: "{cm:TaskRestorePoint}"; GroupDescription: "System / Система:"; Flags: unchecked; Check: IsAdminInstallMode

[Files]
; Core engine, service wrapper, docs, launcher, and static UI bundle
Source: "{#PortableSource}\engine\*"; DestDir: "{app}\engine"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core
Source: "{#PortableSource}\service\*"; DestDir: "{app}\service"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core
Source: "{#PortableSource}\ui\dist\*"; DestDir: "{app}\ui\dist"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core
Source: "{#PortableSource}\installer\*"; DestDir: "{app}\installer"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: core
Source: "{#PortableSource}\start-hydradesk.cmd"; DestDir: "{app}"; Flags: ignoreversion; Components: core
Source: "{#PortableSource}\README.md"; DestDir: "{app}"; Flags: ignoreversion; Components: core
Source: "{#PortableSource}\pyproject.toml"; DestDir: "{app}"; Flags: ignoreversion; Components: core
Source: "{#PortableSource}\docs\*"; DestDir: "{app}\docs"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist; Components: core

; Native Desktop GUI & Tray binaries
Source: "{#PortableSource}\ui\native\bin\HydraDesk.exe"; DestDir: "{app}\ui\native\bin"; Flags: ignoreversion; Components: gui
Source: "{#PortableSource}\ui\native\bin\HydraTray.exe"; DestDir: "{app}\ui\native\bin"; Flags: ignoreversion; Components: tray

; CLI tool & Windows shims
Source: "{#PortableSource}\cli\*"; DestDir: "{app}\cli"; Flags: ignoreversion recursesubdirs createallsubdirs; Components: cli

; Kernel driver suite sources, INFs, and helper scripts
Source: "{#PortableSource}\drivers\*"; DestDir: "{app}\drivers"; Flags: ignoreversion recursesubdirs createallsubdirs skipifsourcedoesntexist; Components: core or drivers

[Icons]
Name: "{group}\HydraDesk Control"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: startmenu; Components: gui
Name: "{group}\HydraDesk Control (Launcher)"; Filename: "{app}\start-hydradesk.cmd"; WorkingDir: "{app}"; Tasks: startmenu; Components: core
Name: "{group}\HydraDesk Tray"; Filename: "{app}\{#MyTrayExeName}"; WorkingDir: "{app}"; Tasks: startmenu; Components: tray
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"; Tasks: startmenu
Name: "{autodesktop}\HydraDesk Control"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon; Components: gui
Name: "{autostartup}\HydraTray"; Filename: "{app}\{#MyTrayExeName}"; WorkingDir: "{app}"; Tasks: autostart_tray; Components: tray

[Registry]
; Register HydraDesk-compatible -autostart logon script hook
Root: HKA; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "HydraDeskAutostart"; ValueData: """{app}\cli\hydractl.cmd"" -autostart"; Flags: uninsdeletevalue; Tasks: autostart_hook; Components: cli

[Run]
; Optional Windows System Restore point before system changes
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""Checkpoint-Computer -Description 'Before HydraDesk Control {#MyAppVersion}' -RestorePointType APPLICATION_INSTALL"""; Flags: runhidden waituntilterminated; Tasks: restorepoint; Check: IsAdminInstallMode

; Register HydraDeskSvc Windows Service when selected in Admin install
Filename: "python.exe"; Parameters: """{app}\service\hydra_service.py"" --startup auto install"; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; Components: service; Check: IsAdminInstallMode

; Optional kernel driver installation script (only when built binaries exist)
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\drivers\scripts\install-drivers.ps1"""; WorkingDir: "{app}"; Flags: runhidden waituntilterminated; Components: drivers; Check: HasBuiltKernelDrivers

; Post-install auto-launch Tray & Desktop GUI
Filename: "{app}\{#MyTrayExeName}"; WorkingDir: "{app}"; Description: "{cm:LaunchTray}"; Flags: nowait postinstall skipifsilent; Components: tray
Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Description: "{cm:LaunchApp}"; Flags: nowait postinstall skipifsilent; Components: gui

[UninstallRun]
; Gracefully stop tray, GUI, daemon, and Windows Service before file removal
Filename: "taskkill.exe"; Parameters: "/IM HydraTray.exe /F"; Flags: runhidden; RunOnceId: "KillHydraTray"
Filename: "taskkill.exe"; Parameters: "/IM HydraDesk.exe /F"; Flags: runhidden; RunOnceId: "KillHydraDesk"
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\installer\HydraSetup.ps1"" -Mode Uninstall -KeepConfig -Silent"; Flags: runhidden waituntilterminated; RunOnceId: "CleanupHydraService"

[Code]
const
  EnvKeyUser = 'Environment';
  EnvKeyMachine = 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment';

function HasBuiltKernelDrivers: Boolean;
begin
  Result := IsAdminInstallMode and FileExists(ExpandConstant('{app}\drivers\x64\Release\hydra_input_filter.sys'));
end;

function EnvRootKey: Integer;
begin
  if IsAdminInstallMode then
    Result := HKEY_LOCAL_MACHINE
  else
    Result := HKEY_CURRENT_USER;
end;

function EnvSubKey: string;
begin
  if IsAdminInstallMode then
    Result := EnvKeyMachine
  else
    Result := EnvKeyUser;
end;

procedure AddDirToPath(DirToAdd: string);
var
  Paths: string;
  UpperPaths: string;
  UpperDir: string;
begin
  if not RegQueryStringValue(EnvRootKey, EnvSubKey, 'Path', Paths) then
    Paths := '';

  UpperPaths := ';' + Uppercase(Paths) + ';';
  UpperDir := ';' + Uppercase(DirToAdd) + ';';
  if Pos(UpperDir, UpperPaths) > 0 then
    Exit;

  if (Length(Paths) > 0) and (Paths[Length(Paths)] <> ';') then
    Paths := Paths + ';';
  Paths := Paths + DirToAdd;
  RegWriteExpandStringValue(EnvRootKey, EnvSubKey, 'Path', Paths);
end;

procedure RemoveDirFromPath(DirToRemove: string);
var
  Paths: string;
  P: Integer;
  NewPaths: string;
  Token: string;
begin
  if not RegQueryStringValue(EnvRootKey, EnvSubKey, 'Path', Paths) then
    Exit;

  NewPaths := '';
  while Length(Paths) > 0 do
  begin
    P := Pos(';', Paths);
    if P > 0 then
    begin
      Token := Copy(Paths, 1, P - 1);
      Delete(Paths, 1, P);
    end
    else
    begin
      Token := Paths;
      Paths := '';
    end;

    if (Length(Token) > 0) and (CompareText(Token, DirToRemove) <> 0) then
    begin
      if Length(NewPaths) > 0 then
        NewPaths := NewPaths + ';';
      NewPaths := NewPaths + Token;
    end;
  end;

  RegWriteExpandStringValue(EnvRootKey, EnvSubKey, 'Path', NewPaths);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
  begin
    if WizardIsTaskSelected('addpath') then
      AddDirToPath(ExpandConstant('{app}\cli'));
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
  begin
    RemoveDirFromPath(ExpandConstant('{app}\cli'));
  end;
end;
