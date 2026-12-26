# Hanime1Server 开发模式启动脚本（Windows PowerShell）
#
# 同时启动：
#   - 后端热重载服务：http://127.0.0.1:8000  （/api/docs 可查看接口文档）
#   - 前端 Vite 开发服务器：http://localhost:5173 （已代理 /api 到后端）
#
# 用法（在项目根目录执行）：
#   powershell -ExecutionPolicy Bypass -File scripts\dev.ps1

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
$VenvPython = Join-Path $Backend '.venv\Scripts\python.exe'

if (-not (Test-Path $VenvPython)) {
    Write-Host '未找到虚拟环境，请先执行一次 scripts\start.ps1 完成依赖安装。' -ForegroundColor Red
    exit 1
}
if (-not (Test-Path (Join-Path $Frontend 'node_modules'))) {
    Push-Location $Frontend
    npm install --no-audit --no-fund
    Pop-Location
}

Write-Host '启动后端热重载服务（新窗口）...' -ForegroundColor Yellow
Start-Process powershell -ArgumentList @(
    '-NoExit', '-Command',
    "Set-Location '$Backend'; & '$VenvPython' -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload"
)

Start-Sleep -Seconds 2
Write-Host '启动前端开发服务器：http://localhost:5173 （Ctrl+C 停止前端；后端请关闭新开的窗口）' -ForegroundColor Green
Set-Location $Frontend
npm run dev
