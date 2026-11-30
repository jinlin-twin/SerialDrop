$ErrorActionPreference = "Stop"

function Test-StablePython($exePath) {
    if (-not $exePath -or -not (Test-Path -LiteralPath $exePath)) { return $false }
    $info = & $exePath -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.releaselevel}')" 2>$null
    if ($LASTEXITCODE -ne 0) { return $false }
    if ($info -match '^3\.(11|12|13)\.final$') { return $true }
    return $false
}

function Find-CompatiblePython {
    $candidates = @(
        (Get-Command python -ErrorAction SilentlyContinue | ForEach-Object { $_.Source }),
        "$env:LOCALAPPDATA\Programs\Python\Python313\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
        "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
        "C:\Program Files\Python313\python.exe",
        "C:\Program Files\Python312\python.exe",
        "C:\Program Files\Python311\python.exe"
    )
    foreach ($candidate in $candidates) {
        if (Test-StablePython $candidate) { return $candidate }
    }
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        foreach ($minor in @("3.13", "3.12", "3.11")) {
            $exe = (& $launcher.Source "-$minor" -c "import sys; print(sys.executable)" 2>$null)
            if ($LASTEXITCODE -eq 0 -and (Test-StablePython $exe.Trim())) {
                return $exe.Trim()
            }
        }
    }
    return $null
}

$python = Find-CompatiblePython
if (-not $python) {
    Write-Host "未找到稳定的 Windows CPython 3.11/3.12/3.13 环境（已跳过 alpha/beta 预发布版）。" -ForegroundColor Red
    exit 1
}

Write-Host "Using Python: $python"
if (-not (Test-Path -LiteralPath ".venv\Scripts\python.exe")) {
    & $python -m venv .venv
}
& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt
& ".\.venv\Scripts\python.exe" -m pytest -q

Write-Host "环境配置与测试完成。运行程序：.\run.ps1" -ForegroundColor Green
