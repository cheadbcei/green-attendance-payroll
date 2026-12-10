@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   绿化工程考勤工资管理 - 打包（onedir 稳定版）
echo ============================================
echo.

echo [1/3] 安装依赖 ...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo 依赖安装失败，请检查 Python 与网络。
    pause
    exit /b 1
)

echo [2/3] 清理旧产物 ...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist

echo [3/3] 开始打包 ...
pyinstaller --noconfirm --windowed --clean ^
    --name 绿化考勤工资管理 ^
    --icon=app.ico ^
    --version-file version_info.txt ^
    --add-data "app.ico;." ^
    main.py
if errorlevel 1 (
    echo 打包失败。
    pause
    exit /b 1
)

echo.
echo 打包完成：dist\绿化考勤工资管理\绿化考勤工资管理.exe
echo 分发时请拷贝整个 dist\绿化考勤工资管理 文件夹。
pause
