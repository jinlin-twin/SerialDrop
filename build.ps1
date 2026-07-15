$ErrorActionPreference = "Stop"
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    throw "未找到兼容的 Windows 虚拟环境，请先运行 .\setup.ps1"
}
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
& ".\.venv\Scripts\python.exe" -m pytest -q
& ".\.venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name HC08FileTransfer --collect-all bleak main.py
Write-Host "构建完成：dist\HC08FileTransfer\HC08FileTransfer.exe"
