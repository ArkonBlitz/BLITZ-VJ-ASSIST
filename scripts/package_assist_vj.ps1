# Build only from a clean Windows environment with the release requirements.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$work = Join-Path $root 'build\assist-vj'
$name = 'BLITZ-VJ-ASSIST'
$dist = Join-Path $root 'dist'
$release = Join-Path $dist $name
Push-Location $root
try {
    $options = @(
        '--onefile','--console','--noupx','--noconfirm','--log-level','WARN',
        '--name',$name,'--specpath',"$work\spec",'--distpath',"$work\out",'--workpath',"$work\work",
        '--paths',$root,'--add-data',"$root/config.example.yaml:.",'--add-data',"$root/.env.example:.",
        '--add-data',"$root/bridge/layouts/7.2.18.json:bridge/layouts",
        '--add-data',"$root/bridge/layouts/7.3.0.json:bridge/layouts",
        '--add-data',"$root/bridge/web/diagnostic.html:bridge/web",
        '--add-data',"$root/bridge/web/diagnostic.js:bridge/web",
        '--add-data',"$root/LICENSE:licenses",'--add-data',"$root/THIRD_PARTY_NOTICES.md:licenses",
        '--collect-submodules','websockets','--collect-submodules','uvicorn',
        '--collect-submodules','pyrekordbox','--collect-data','pyrekordbox',
        '--collect-submodules','sqlcipher3','--collect-binaries','sqlcipher3','--collect-submodules','winrt',
        '--collect-all','av','--collect-data','soundcard','--collect-data','shazamio',
        '--copy-metadata','shazamio','--hidden-import','_cffi_backend',
        '--exclude-module','matplotlib','--exclude-module','pandas','--exclude-module','scipy')
    foreach ($asset in @('assist.html','assist.css','assist.js','assist_lang.js','assist_output.html','assist_output.js',
                        'fx_admin.js','live_fx.js','visuals.js','youtube_preview.js','niconico.js')) {
        $options += @('--add-data',"$root/server/web/static/$($asset):server/web/static")
    }
    & $python -m PyInstaller @options vj_main.py
    if ($LASTEXITCODE -ne 0) { throw 'VJ build failed' }
    $manifest = Join-Path $work "work\$name\Analysis-00.toc"
    $forbidden = @('rkbx','grufkork','3gg\.se','[\\/]tools[\\/]','scripts[\\/]observe_',
        '[\\/](config\.yaml|mapping\.json|blacklist\.json|\.env|assist-midi\.json)\x27',
        '[\\/](data|logs|videos)[\\/][^\x27]*\.(db|sqlite3|log|mp4|webm)\x27')
    if (Select-String -LiteralPath $manifest -Pattern $forbidden -Quiet) {
        throw 'VJ build contains forbidden input'
    }
    $exe = Join-Path $work "out\$name.exe"
    $check = Start-Process -FilePath $exe -ArgumentList '--self-test' -WindowStyle Hidden -PassThru -Wait -RedirectStandardOutput "$work\check.log" -RedirectStandardError "$work\check-errors.log"
    if ($check.ExitCode -ne 0) {
        Get-Content "$work\check-errors.log" -Tail 20
        throw "VJ application test failed ($($check.ExitCode))"
    }
    Get-Content "$work\check.log"
    New-Item -ItemType Directory -Path $release -Force | Out-Null
    $files = @($exe,'docs\VJ_Windows.txt','docs\VJ_ASSIST.md','LICENSE','THIRD_PARTY_NOTICES.md',
               'Start-VDJ.bat','scripts\Start-Bridge.bat','scripts\Setup-MIDI.bat')
    Copy-Item -LiteralPath $files -Destination $release -Force
    $zip = Join-Path $dist 'BLITZ-VJ-ASSIST-Windows.zip'
    Compress-Archive -LiteralPath $files -DestinationPath $zip -Force
    & $python scripts/add_dj_notices.py $zip
    if ($LASTEXITCODE -ne 0) { throw 'Could not include dependency notices' }
    Get-FileHash "$release\$name.exe", $zip
} finally {
    Pop-Location
}
