param([string]$Python = "python", [string]$MakeNSIS = "makensis.exe")
$ErrorActionPreference = "Stop"
Push-Location $PSScriptRoot
try {
    $version = (Get-Content ../../frontend/package.json -Raw | ConvertFrom-Json).version
    New-Item -ItemType Directory -Force build, ../../release | Out-Null
    if (!(Test-Path ../../frontend/dist/index.html)) { throw "Build frontend first" }
    & $Python -c "from PIL import Image; Image.open('../../frontend/public/icons/icon-512.png').save('build/app.ico',sizes=[(n,n) for n in (16,32,48,64,128,256)])"
    if ($LASTEXITCODE) { throw "Icon generation failed" }
    & $Python -m PyInstaller --clean --noconfirm --windowed --name Hanime1Server --icon "$PSScriptRoot/build/app.ico" `
      --paths ../../backend --collect-data opencc --collect-submodules uvicorn --hidden-import lxml.etree `
      --add-data "$PSScriptRoot/../../frontend/dist;app/ui" --specpath build --distpath build/dist --workpath build/work desktop.py
    if ($LASTEXITCODE) { throw "PyInstaller failed" }
    & $MakeNSIS "/DVERSION=$version" installer.nsi
    if ($LASTEXITCODE) { throw "NSIS failed" }
} finally { Pop-Location }
