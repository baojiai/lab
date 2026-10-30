param([string]$PythonCommand='python',[switch]$Offline)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    & $PythonCommand -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw '创建虚拟环境失败。请安装官方 Python 3.12（含pip和venv）后重试。' }
}
$requirementsFile=if(Test-Path -LiteralPath 'requirements-lock.txt'){'requirements-lock.txt'}else{'requirements.txt'}
if ($Offline) { & '.venv/Scripts/python.exe' -m pip install --no-index --find-links wheelhouse -r $requirementsFile }
else { & '.venv/Scripts/python.exe' -m pip install -r $requirementsFile }
if ($LASTEXITCODE -ne 0) { throw '依赖安装失败，请检查Python版本或离线wheelhouse目录。' }
& '.venv/Scripts/python.exe' -c 'from backend.store import init; init()'
Write-Host '安装完成。运行 start.ps1 启动。'
