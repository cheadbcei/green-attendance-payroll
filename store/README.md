# 绿化工程考勤工资管理 —— 商店上架素材

这个目录里的东西**不进安装包**，只在提交商店时用。

```
store/
├─ AppxManifest.xml        MSIX 清单（版本 1.10.0.0）
├─ Assets/                 全套图标（44/50/150/310/310×150/启动图 + 200%/400% 缩放）
├─ 截图/                   商店展示截图（1366×768 以上，PNG）
├─ 商店文案.md             标题、简短描述、详细描述、关键词、系统要求
├─ 隐私政策.md / .html     隐私声明（需要挂到一个公开网址）
├─ 上架说明.md             一步一步怎么提交
└─ build_msix.ps1          有 Windows SDK 时一键打 .msix
```

素材是 `tools/make_store_assets.py` 生成的，改配色或文案后重跑一次即可：

```powershell
cd GreenAttendance
& "C:\Program Files\Python311\python.exe" tools\make_store_assets.py
```
