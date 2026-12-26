# Hanime1Server 一键启动脚本（Windows PowerShell）
#
# 用法（在项目根目录执行）：
#   powershell -ExecutionPolicy Bypass -File scripts\start.ps1
#
# 脚本会：检查/创建 Python 虚拟环境 → 安装后端依赖 → 安装并构建前端 → 启动服务（默认 8000 端口）

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$VenvPython = Join-Path $Backend '.venv\Scripts\python.exe'

Write-Host ''
Write-Host '  Hanime1Server 启动检查' -ForegroundColor Cyan
Write-Host '  ----------------------' -ForegroundColor DarkGray

if (-not (Test-Path $VenvPython)) {
    Write-Host '[1/4] 未找到 Python 虚拟环境，正在创建并安装后端依赖...' -ForegroundColor Yellow
    python -m venv (Join-Path $Backend '.venv')
    & $VenvPython -m pip install --upgrade pip -q
    & $VenvPython -m pip install -r (Join-Path $Backend 'requirements.txt')
} else {
    Write-Host '[1/4] 后端虚拟环境已就绪' -ForegroundColor Green
}

if (-not (Test-Path (Join-Path $Frontend 'node_modules'))) {
    Write-Host '[2/4] 正在安装前端依赖（npm install）...' -ForegroundColor Yellow
    Push-Location $Frontend
    npm install --no-audit --no-fund
    Pop-Location
} else {
    Write-Host '[2/4] 前端依赖已就绪' -ForegroundColor Green
}

if (-not (Test-Path (Join-Path $Frontend 'dist\index.html'))) {
    Write-Host '[3/4] 正在构建前端（npm run build）...' -ForegroundColor Yellow
    Push-Location $Frontend
    npm run build
    Pop-Location
} else {
    Write-Host '[3/4] 前端已构建（修改前端代码后请执行 npm run build 或使用 scripts\dev.ps1）' -ForegroundColor Green
}

Write-Host '[4/4] 启动服务：http://localhost:8000    （按 Ctrl+C 停止）' -ForegroundColor Green
Write-Host ''
Set-Location $Backend
& $VenvPython main.py
