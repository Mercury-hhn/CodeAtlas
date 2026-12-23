# CodeAtlas V1.0 一键启动脚本 (Windows PowerShell)
param(
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $Root "backend"
$FrontendDir = Join-Path $Root "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Error "未找到后端虚拟环境: $VenvPython。请先在 backend 目录创建 .venv 并安装依赖。"
}

Write-Host "[CodeAtlas] 启动后端 FastAPI 服务 (http://127.0.0.1:$BackendPort)..." -ForegroundColor Cyan
$BackendProc = Start-Process -FilePath $VenvPython `
    -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "$BackendPort" `
    -WorkingDirectory $BackendDir `
    -PassThru

Write-Host "[CodeAtlas] 启动前端 Vite 工作台 (http://127.0.0.1:$FrontendPort)..." -ForegroundColor Cyan
$FrontendProc = Start-Process -FilePath "npm.cmd" `
    -ArgumentList "run", "dev", "--", "--host", "127.0.0.1", "--port", "$FrontendPort" `
    -WorkingDirectory $FrontendDir `
    -PassThru

Write-Host ""
Write-Host "CodeAtlas V1.0 已启动：" -ForegroundColor Green
Write-Host "  前端工作台: http://127.0.0.1:$FrontendPort"
Write-Host "  后端 API  : http://127.0.0.1:$BackendPort/docs"
Write-Host "按 Ctrl+C 结束或关闭对应窗口以停止服务。"

try {
    Wait-Process -Id $BackendProc.Id, $FrontendProc.Id
} finally {
    if (-not $BackendProc.HasExited) { Stop-Process -Id $BackendProc.Id -Force -ErrorAction SilentlyContinue }
    if (-not $FrontendProc.HasExited) { Stop-Process -Id $FrontendProc.Id -Force -ErrorAction SilentlyContinue }
}
