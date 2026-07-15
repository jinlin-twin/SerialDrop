$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    Write-Host "尚未创建兼容环境，请先运行：.\setup.ps1" -ForegroundColor Yellow
    exit 1
}
& ".\.venv\Scripts\python.exe" ".\main.py"
