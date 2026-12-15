# Standalone sender only. Keep source and full portable packaging independent.
param([switch]$SideBySide, [switch]$StageOnly)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$work = Join-Path $root 'build\assist-dj-onefile'
$release = Join-Path $root 'dist\BLITZ-VJ-ASSIST-DJ-Sender'
if ($SideBySide) { $release += '-Streaming' }
if ($StageOnly) { $release = Join-Path $work 'staged\BLITZ-VJ-ASSIST-DJ-Sender' }
Push-Location $root
try {
    $options = @(
        '--onefile','--windowed','--noupx','--noconfirm','--log-level','WARN',
        '--name','BLITZ-VJ-ASSIST-DJ-Sender','--specpath',"$work\spec",'--distpath',"$work\out",'--workpath',"$work\work",
        '--paths',$root,'--add-data',"$root/bridge/layouts/7.2.18.json:bridge/layouts",
        '--add-data',"$root/bridge/layouts/7.3.0.json:bridge/layouts",
        '--add-data',"$root/LICENSE:licenses",'--add-data',"$root/THIRD_PARTY_NOTICES.md:licenses",
        '--collect-submodules','websockets','--collect-submodules','pyrekordbox','--collect-data','pyrekordbox',
        '--collect-submodules','sqlcipher3','--collect-binaries','sqlcipher3','--collect-submodules','winrt',
        '--exclude-module','shazamio','--exclude-module','soundcard','--exclude-module','av',
        '--exclude-module','matplotlib','--exclude-module','pandas','--exclude-module','scipy',
        'server/assist/portable_dj.py')
    & $python -m PyInstaller @options
    if ($LASTEXITCODE -ne 0) { throw 'DJ build failed' }
    $manifest = Join-Path $work 'work\BLITZ-VJ-ASSIST-DJ-Sender\Analysis-00.toc'
    $forbidden = @('rkbx', 'grufkork', '3gg\.se', '[\\/]tools[\\/]', 'scripts[\\/]observe_',
        '[\\/](config\.yaml|mapping\.json|blacklist\.json|\.env|assist-midi\.json)\x27',
        '[\\/](data|logs|videos)[\\/][^\x27]*\.(db|log|mp4|webm)\x27')
    if (Select-String -LiteralPath $manifest -Pattern $forbidden -Quiet) {
        throw 'DJ build contains forbidden input'
    }
    $exe = Join-Path $work 'out\BLITZ-VJ-ASSIST-DJ-Sender.exe'
    $check = Start-Process -FilePath $exe -ArgumentList '--self-test' -WindowStyle Hidden -PassThru -Wait
    if ($check.ExitCode -ne 0) { throw "DJ embedded Bridge test failed ($($check.ExitCode))" }
    New-Item -ItemType Directory -Path $release -Force | Out-Null
    Copy-Item -LiteralPath $exe -Destination $release -Force
    $files = @("$release\BLITZ-VJ-ASSIST-DJ-Sender.exe","docs\DJ_Sender.txt","LICENSE","THIRD_PARTY_NOTICES.md")
    Compress-Archive -LiteralPath $files -DestinationPath "$release-Windows.zip" -Force
    & $python scripts/add_dj_notices.py "$release-Windows.zip"
    if ($LASTEXITCODE -ne 0) { throw 'Could not include dependency notices' }
    Get-FileHash "$release\BLITZ-VJ-ASSIST-DJ-Sender.exe", "$release-Windows.zip"
} finally {
    Pop-Location
}
