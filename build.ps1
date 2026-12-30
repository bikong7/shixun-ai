param([string]$OutputDirectory = 'dist\v1.1')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$appDirectory = Join-Path $OutputDirectory 'Shixun'
$archive = Join-Path $OutputDirectory 'Shixun-Windows-x64.zip'
if (Test-Path -LiteralPath (Join-Path $appDirectory 'data')) {throw 'Choose an unused OutputDirectory to protect existing app data'}
function Confirm-ShixunExit { if ($LASTEXITCODE -ne 0) { throw "Build failed $LASTEXITCODE" } }
if (-not $env:SHIXUN_SKIP_INSTALL) {
    uv sync --locked
    Confirm-ShixunExit
    npm.cmd ci --prefix web --no-audit --no-fund
    Confirm-ShixunExit
}
Push-Location web
try {
    .\node_modules\.bin\vue-tsc.cmd --noEmit
    Confirm-ShixunExit
    npm.cmd run build
    Confirm-ShixunExit
} finally {Pop-Location}
.\.venv\Scripts\python.exe tools\notices.py
Confirm-ShixunExit
.\.venv\Scripts\python.exe tools\icon.py
Confirm-ShixunExit
.\.venv\Scripts\python.exe -m PyInstaller --distpath $OutputDirectory --noconfirm --clean --onedir --windowed --noupx --name Shixun --icon Shixun.ico --add-data "web/dist;web/dist" --collect-submodules apscheduler --collect-submodules rapidfuzz --collect-all tzdata --collect-all feedparser --hidden-import uvicorn.logging --hidden-import uvicorn.loops.asyncio --hidden-import uvicorn.protocols.http.h11_impl --hidden-import uvicorn.lifespan.on --exclude-module pytest --exclude-module setuptools launcher.py
Confirm-ShixunExit
Copy-Item -LiteralPath 'Shixun.ico' -Destination $appDirectory
Copy-Item -LiteralPath 'README.md' -Destination (Join-Path $appDirectory '使用说明.txt')
if (Test-Path NOTICE.txt){ Copy-Item -LiteralPath NOTICE.txt -Destination $appDirectory }
Compress-Archive -LiteralPath $appDirectory -DestinationPath $archive -Force
$hash = Get-FileHash -LiteralPath $archive
Set-Content -LiteralPath (Join-Path $OutputDirectory 'SHA256.txt') -Value "$($hash.Hash)  Shixun-Windows-x64.zip" -Encoding ascii
$hash
