$ErrorActionPreference = "Stop"

$Root = $PSScriptRoot
$Src = Join-Path $Root "src"
$Work = Join-Path $Root "build_tmp"
$Py = if (Test-Path (Join-Path $Root ".venv\Scripts\python.exe")) {
    Join-Path $Root ".venv\Scripts\python.exe"
} else {
    "python"
}

& $Py -m PyInstaller `
    --noconfirm --clean --onefile --noconsole `
    --name steamAutoCracker `
    --icon (Join-Path $Src "appIcon.ico") `
    --version-file (Join-Path $Src "versionInfo.txt") `
    --add-data "$(Join-Path $Src 'appIcon.ico');." `
    --collect-data tkinterdnd2 `
    --paths $Src `
    --distpath (Join-Path $Work "dist") `
    --workpath (Join-Path $Work "build") `
    --specpath $Work `
    (Join-Path $Src "steamAutoCracker.py")

if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

Copy-Item -Force (Join-Path $Work "dist\steamAutoCracker.exe") (Join-Path $Root "steamAutoCracker.exe")
Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Work
Write-Host "Build completed: $(Join-Path $Root 'steamAutoCracker.exe')"
