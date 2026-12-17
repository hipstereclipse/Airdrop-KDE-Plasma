$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
Push-Location $project
try {
    python -m pip install -r windows/requirements.txt
    if ($LASTEXITCODE) { throw 'Installing Windows build dependencies failed.' }

    python -m unittest discover -s integration -p test_windows_airdrop.py -v
    if ($LASTEXITCODE) { throw 'The Windows transfer tests failed.' }

    $icon = 'build\windows\app.ico'
    New-Item -ItemType Directory -Force (Split-Path -Parent $icon) | Out-Null
    python -c "import struct,pathlib; png=pathlib.Path('integration/assets/airdrop-desktop.png').read_bytes(); pathlib.Path(r'build/windows/app.ico').write_bytes(struct.pack('<HHHBBBBHHII',0,1,1,128,128,0,0,1,32,len(png),22)+png)"
    if ($LASTEXITCODE) { throw 'Creating the Windows icon failed.' }

    $packageArgs = @('--noconfirm', '--clean', '--onedir', '--windowed', '--name', 'AirDrop',
        '--workpath', 'build\windows\pyinstaller', '--specpath', 'build\windows',
        '--icon', (Join-Path $project $icon), '--add-data', "$project\integration\assets;assets",
        'integration\airdrop-desktop.py')
    python -m PyInstaller @packageArgs
    if ($LASTEXITCODE) { throw 'Packaging the Windows exe failed.' }

    Copy-Item windows\README.md dist\AirDrop\Windows-setup.md
    Copy-Item LICENSE dist\AirDrop\LICENSE
    Copy-Item windows\README.md dist\AirDrop\_internal\windows-setup.md

    @'
from importlib.metadata import distribution
from pathlib import Path

for package in ("PySide6-Essentials", "shiboken6"):
    metadata = distribution(package)
    for path in metadata.files or ():
        if path.name.startswith(("LICENSE", "COPYING", "NOTICE")) and ".dist-info" in str(path):
            target = Path("dist/AirDrop/licenses") / package / path.name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(Path(metadata.locate_file(path)).read_bytes())
'@ | python -
    if ($LASTEXITCODE) { throw 'Copying third-party notices failed.' }

    $compiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
    if (-not (Test-Path $compiler)) {
        $compiler = (Get-Command ISCC.exe -ErrorAction Stop).Source
    }
    & $compiler windows\installer.iss
    if ($LASTEXITCODE) { throw 'Building the AirDrop installer failed.' }

    $application = 'dist\AirDrop\AirDrop.exe'
    if ($env:GITHUB_ACTIONS -eq 'true') {
        $testInstall = Join-Path $env:RUNNER_TEMP 'AirDrop installer smoke test'
        $installArgs = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', ('/DIR="{0}"' -f $testInstall))
        $setup = Start-Process dist\AirDrop-Setup-x64.exe -ArgumentList $installArgs -Wait -PassThru
        if ($setup.ExitCode -ne 0) { throw "Installer smoke test failed ($($setup.ExitCode))." }
        $application = Join-Path $testInstall 'AirDrop.exe'
    }

    $env:QT_QPA_PLATFORM = 'offscreen'
    $smoke = Start-Process $application -ArgumentList '--smoke-test' -PassThru
    if (-not $smoke.WaitForExit(20000)) {
        $smoke.Kill()
        throw 'The packaged AirDrop window did not start.'
    }
    if ($smoke.ExitCode -ne 0) { throw "Packaged AirDrop startup failed ($($smoke.ExitCode))." }
    Remove-Item Env:QT_QPA_PLATFORM

    (Get-FileHash dist\AirDrop-Setup-x64.exe -Algorithm SHA256).Hash.ToLower() |
        Set-Content -Encoding ascii dist\AirDrop-Setup-x64.sha256
}
finally {
    Pop-Location
}
