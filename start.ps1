param([string]$BindAddress='127.0.0.1',[int]$Port=8765)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath=Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw '请先运行 setup.ps1 安装依赖。' }
if (-not (Test-Path -LiteralPath 'frontend/dist/index.html')) { throw '缺少前端发布文件，请在开发机的 frontend 目录执行 npm ci、npm run build，或重新拉取完整仓库。' }
Write-Host "衡准校验系统：http://${BindAddress}:$Port"
Write-Host '首次账号密码见 data/首次登录.txt；关闭本窗口停止服务。'
& $pythonPath -m uvicorn backend.main:app --host $BindAddress --port $Port --workers 1
