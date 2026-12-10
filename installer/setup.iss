; ============================================================

;  绿化工程考勤工资管理 v1.10.0 —— Inno Setup 安装包脚本

;  编译： "C:\Users\Administrator\AppData\Local\Programs\Inno Setup 6\ISCC.exe" installer\setup.iss

;  特点：按用户安装（不弹 UAC、不需要管理员）、装到 %LOCALAPPDATA%\Programs、

;        卸载时询问是否连数据一起删。

; ============================================================



#define MyAppName "绿化工程考勤工资管理"

#define MyAppVersion "1.10.0"

#define MyAppExeName "绿化考勤工资管理.exe"

#define MyAppPublisher "绿化工程考勤工资管理"



[Setup]

; AppId 一旦定下就不要改，否则新版本会被当成另一个软件、无法覆盖升级

AppId={{7C4E2B90-3F5A-4C61-9B7E-2D8A51C0E9F3}

AppName={#MyAppName}

AppVersion={#MyAppVersion}

AppVerName={#MyAppName} {#MyAppVersion}

AppPublisher={#MyAppPublisher}

VersionInfoVersion=1.10.0.0

VersionInfoDescription={#MyAppName} 安装程序

VersionInfoProductName={#MyAppName}



; 按用户安装：装到当前用户的 Programs 下，全程不需要管理员权限

DefaultDirName={localappdata}\Programs\{#MyAppName}

DefaultGroupName={#MyAppName}

PrivilegesRequired=lowest



; 界面

WizardStyle=modern

SetupIconFile=..\app.ico

UninstallDisplayIcon={app}\{#MyAppExeName}

UninstallDisplayName={#MyAppName}

LicenseFile=许可协议.txt

ShowLanguageDialog=no

DisableWelcomePage=no

DisableDirPage=no

DisableProgramGroupPage=no



; 产物

OutputDir=输出

OutputBaseFilename=绿化考勤工资管理_v{#MyAppVersion}_安装包

Compression=lzma2/ultra64

SolidCompression=yes

LZMAUseSeparateProcess=yes



; 只支持 64 位 Windows 10/11

ArchitecturesAllowed=x64compatible

ArchitecturesInstallIn64BitMode=x64compatible

MinVersion=10.0



CloseApplications=yes

RestartApplications=no



[Languages]

Name: "cn"; MessagesFile: "ChineseSimplified.isl"



[Tasks]

Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加任务："; Flags: checkedonce



[Files]

; 目录版 exe（dist\绿化考勤工资管理）整包拷进去，包含 _internal

Source: "..\dist\绿化考勤工资管理\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

; 顺手放一份使用说明和隐私政策，用户装完能在开始菜单里翻到

Source: "..\store\隐私政策.html"; DestDir: "{app}\文档"; Flags: ignoreversion

Source: "..\README.md"; DestDir: "{app}\文档"; DestName: "README.md"; Flags: ignoreversion



[Icons]

Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"

Name: "{group}\使用说明（README）"; Filename: "{app}\文档\README.md"

Name: "{group}\隐私政策"; Filename: "{app}\文档\隐私政策.html"

Name: "{group}\卸载 {#MyAppName}"; Filename: "{uninstallexe}"

Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon



[Run]

Filename: "{app}\{#MyAppExeName}"; Description: "立即打开 {#MyAppName}"; Flags: nowait postinstall skipifsilent



[UninstallDelete]

; 只清程序目录里的运行残留，用户数据在 %LOCALAPPDATA%\绿化工程考勤工资管理，卸载时单独询问

Type: filesandordirs; Name: "{app}\_internal\__pycache__"



[Code]

// 卸载到最后一步：问一句要不要连数据一起删（默认保留，重装能接着用）

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);

var

  DataDir: String;

begin

  if CurUninstallStep = usPostUninstall then

  begin

    DataDir := ExpandConstant('{localappdata}\绿化工程考勤工资管理');

    if DirExists(DataDir) then

    begin

      if MsgBox('是否同时删除考勤数据？' + #13#10 + #13#10 +

                '包含：员工资料、考勤记录、工资、借款、备份、证件照。' + #13#10 +

                '数据目录：' + DataDir + #13#10 + #13#10 +

                '选「是」彻底删掉；选「否」保留，以后重装可以直接接着用。',

                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then

        DelTree(DataDir, True, True, True);

    end;

  end;

end;

