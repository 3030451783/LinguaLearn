; LinguaLearn Windows 安装包脚本（Inno Setup 6）
; 编译前请先执行 PyInstaller 打包，确保 ..\release\LinguaLearn\LinguaLearn.exe 存在。
; 编译命令：iscc build\installer.iss
; 输出：release\installer\LinguaLearn-Setup-<版本>.exe

#define MyAppName "LinguaLearn"
#ifndef MyAppVersion
#define MyAppVersion "2.2.0"
#endif
#define MyAppPublisher "LinguaLearn"
#define MyAppExeName "LinguaLearn.exe"

[Setup]
AppId={{6F3A9C52-1B7D-4E48-9A61-2C5D8E0F4B37}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
OutputDir=..\release\installer
OutputBaseFilename=LinguaLearn-Setup-{#MyAppVersion}
SetupIconFile=..\static\icons\app.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: unchecked

[Files]
Source: "..\release\LinguaLearn\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "立即启动 {#MyAppName}"; Flags: nowait postinstall skipifsilent
