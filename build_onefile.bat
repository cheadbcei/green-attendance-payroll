@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo ============================================
echo   绿化工程考勤工资管理 - 打包（onefile 单文件版）
echo ============================================
echo.

echo [1/3] 检查依赖 ...
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo 依赖安装失败，请检查 Python 与网络。
    pause
    exit /b 1
)

echo [2/3] 开始打包 ...
rem 注意：单文件版不能直接输出到 dist\，那里已有同名的 onedir 文件夹会冲突。
rem 所以先打到 dist_single\，成功后再把 exe 挪进 dist\。
if exist dist_single rmdir /s /q dist_single
pyinstaller --noconfirm --windowed --onefile --clean ^
    --distpath dist_single ^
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

echo [3/3] 整理产物 ...
if not exist dist mkdir dist
move /y "dist_single\绿化考勤工资管理.exe" "dist\绿化考勤工资管理.exe" >nul
rmdir /s /q dist_single

echo.
echo 打包完成：dist\绿化考勤工资管理.exe
echo 单文件版首次启动需要解压，等几秒属正常现象。
pause
