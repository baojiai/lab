param([switch]$SkipSpeechDownload)
$ErrorActionPreference='Stop'
Set-Location -LiteralPath $PSScriptRoot
$pythonPath=Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) { throw '请先运行 setup.ps1 安装 Python 3.12 虚拟环境。' }
& $pythonPath -m pip download --only-binary=:all: -r requirements-lock.txt -d wheelhouse
if ($LASTEXITCODE -ne 0) { throw '离线依赖下载失败。' }
if (-not $SkipSpeechDownload) {
    & $pythonPath scripts/download_speech_model.py
    if ($LASTEXITCODE -ne 0) { throw '语音模型下载失败。' }
}
& $pythonPath scripts/check_deployment.py --verify-wheels --manifest
if ($LASTEXITCODE -ne 0) { throw '部署自检失败，请按提示补齐本地模型和依赖。' }
Write-Host '离线材料和校验清单已准备完成。模型、wheelhouse和业务数据不会提交Git。Python 3.12 x64安装包需另行携带。'
