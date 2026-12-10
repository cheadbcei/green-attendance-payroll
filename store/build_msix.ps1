# -*- coding: utf-8 -*-
"""
一键打 MSIX（开发/发版用）
==========================
前置条件（缺一不可）：
  1. 装了 Windows 10/11 SDK（makeappx.exe 在
     C:\\Program Files (x86)\\Windows Kits\\10\\bin\\<版本>\\x64\\）
  2. 已经用 PyInstaller 打出目录版：dist\\绿化考勤工资管理\\绿化考勤工资管理.exe
  3. AppxManifest.xml 里的 Name / Publisher 已经换成 Partner Center 给的值

用法：
  powershell -ExecutionPolicy Bypass -File store\\build_msix.ps1
  powershell -ExecutionPolicy Bypass -File store\\build_msix.ps1 -Version 1.10.0.0

产物：store\\绿化考勤工资管理_<版本>_x64.msix
"""

param(
    [string]$Version = ""   # 留空则从 AppxManifest.xml 里读
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$store = Join-Path $root "store"
$stage = Join-Path $store "_stage"
$distDir = Join-Path $root "dist\绿化考勤工资管理"
$manifest = Join-Path $store "AppxManifest.xml"

Write-Host "== 1/4 检查前置条件 ==" -ForegroundColor Cyan
if (-not (Test-Path (Join-Path $distDir "绿化考勤工资管理.exe"))) {
    throw "找不到目录版 exe：$distDir\绿化考勤工资管理.exe`n请先打目录版（不要用单文件版，MSIX 要目录结构）。"
}
if (-not (Test-Path $manifest)) { throw "找不到清单：$manifest" }

$makeappx = Get-ChildItem "C:\Program Files (x86)\Windows Kits\10\bin" -Recurse -Filter makeappx.exe -ErrorAction SilentlyContinue |
            Where-Object { $_.FullName -like "*\x64\makeappx.exe" } | Select-Object -First 1
if (-not $makeappx) {
    throw "没装 Windows SDK（找不到 makeappx.exe）。`n可以走 store\上架说明.md 的路线 A：直接把 exe 交给商店代打包。"
}

# 版本号：清单里的 Version 必须四段
$text = Get-Content $manifest -Raw -Encoding UTF8
if ($Version) {
    if ($Version -notmatch '^\d+\.\d+\.\d+\.\d+$') { throw "版本号必须四段，例如 1.10.0.0" }
    $text = $text -replace 'Version="\d+\.\d+\.\d+\.\d+"', "Version=`"$Version`""
    Set-Content $manifest -Value $text -Encoding UTF8 -NoNewline
}
if ($text -match 'Name="LvHua\.Attendance"') {
    Write-Host "提示：Identity Name 还是占位值 LvHua.Attendance（提交商店前要换成 Partner Center 的包名称）" -ForegroundColor Yellow
}
if ($text -match 'CN=00000000-0000-0000-0000-000000000000') {
    Write-Host "提示：Publisher 还是全 0 占位值（提交商店前要换成 Partner Center 的发布者）" -ForegroundColor Yellow
}
$ver = ([regex]::Match($text, 'Version="([\d\.]+)"')).Groups[1].Value

Write-Host "== 2/4 准备暂存目录 ==" -ForegroundColor Cyan
if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }
New-Item -ItemType Directory $stage | Out-Null
Copy-Item (Join-Path $distDir "*") $stage -Recurse
Copy-Item $manifest $stage
Copy-Item (Join-Path $store "Assets") (Join-Path $stage "Assets") -Recurse

# 商店包不想要的多余文件
Get-ChildItem $stage -Recurse -Include "*.pdb","error.log","selftest.txt","app.lock" -Force -ErrorAction SilentlyContinue |
    Remove-Item -Force -ErrorAction SilentlyContinue

Write-Host "== 3/4 makeappx pack ==" -ForegroundColor Cyan
$out = Join-Path $store ("绿化考勤工资管理_{0}_x64.msix" -f $ver)
if (Test-Path $out) { Remove-Item $out -Force }
& $makeappx.FullName pack /d $stage /p $out /o
if ($LASTEXITCODE -ne 0) { throw "makeappx 打包失败，退出码 $LASTEXITCODE" }

Write-Host "== 4/4 完成 ==" -ForegroundColor Green
Write-Host ("产物：{0}  ({1:N1} MB)" -f $out, ((Get-Item $out).Length / 1MB))
Write-Host ""
Write-Host "下一步：" -ForegroundColor Cyan
Write-Host "  · 提交商店：这个 msix 不需要自己签名，直接在 Partner Center 上传"
Write-Host "  · 本地试装：需要先用测试证书签名（见 store\上架说明.md 路线 B）"
Write-Host ("  · 暂存目录留在 {0}，确认没问题可删" -f $stage)
