$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    throw "尚未创建虚拟环境，请先运行 .\setup.ps1"
}
& ".\.venv\Scripts\python.exe" -m pytest -q
$workDir = Join-Path $env:TEMP "SerialDrop_build"
& ".\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed `
    --workpath "$workDir" `
    --icon "app/ui/app_icon.ico" `
    --add-data "app/ui/arrow_down.png;app/ui" `
    --add-data "app/ui/check_white.png;app/ui" `
    --add-data "app/ui/app_icon.png;app/ui" `
    --add-data "app/ui/app_icon.ico;app/ui" `
    --name SerialDrop main.py

$version = (& ".\.venv\Scripts\python.exe" -c "from app import __version__; print(__version__)").Trim()
$zipPath = Join-Path "dist" "SerialDrop-v$version-win64.zip"
if (Test-Path -LiteralPath $zipPath) {
    Remove-Item -LiteralPath $zipPath -Force
}
Compress-Archive -Path "dist\SerialDrop" -DestinationPath $zipPath -CompressionLevel Optimal

Write-Host "构建完成：dist\SerialDrop\SerialDrop.exe" -ForegroundColor Green
Write-Host "Release 发布包：$zipPath" -ForegroundColor Green
