# Builds everything for a release into release\:
#   DownloadDeck-Setup-<v>.exe            installer (recommended; updates itself)
#   DownloadDeck-<v>-win64.zip            portable copy
#   DownloadDeck-extension-*-<v>.zip      browser-store packages
#   SHA256SUMS.txt                        checksums (the in-app updater requires them)
# Usage (from this folder):  powershell -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
$py = ".venv\Scripts\python.exe"

if (-not (Test-Path $py)) {
    python -m venv .venv
}
& $py -m pip install -q -r requirements.txt pyinstaller
& $py -m pip install -q -U "yt-dlp[default]"          # newest YouTube support in every build

& ".venv\Scripts\pyinstaller.exe" DownloadDeck.spec --noconfirm --distpath build_out\dist --workpath build_out\work
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$dist = "build_out\dist\DownloadDeck"
Copy-Item (& $py -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())") "$dist\ffmpeg.exe" -Force
Copy-Item ".venv\Scripts\deno.exe" "$dist\deno.exe" -Force
Remove-Item "$dist\chrome-extension" -Recurse -Force -ErrorAction SilentlyContinue
Copy-Item "chrome-extension" "$dist\chrome-extension" -Recurse
Copy-Item "THIRD-PARTY-NOTICES.md" "$dist\" -Force
Copy-Item "LICENSE" "$dist\LICENSE.txt" -Force
Copy-Item "docs\INSTALL.txt" "$dist\READ ME FIRST.txt" -Force
# lets the app tell whether a downloaded yt-dlp is newer than the bundled one
& $py -c "from yt_dlp.version import __version__ as v; print(v, end='')" | Set-Content "$dist\ytdlp_version.txt" -NoNewline -Encoding ascii
Remove-Item "$dist\installed.txt" -ErrorAction SilentlyContinue

$version = (Select-String -Path app.py -Pattern '^VERSION = "(.+)"').Matches[0].Groups[1].Value
New-Item -ItemType Directory -Force release | Out-Null

# portable zip
$zip = "release\DownloadDeck-$version-win64.zip"
Remove-Item $zip -ErrorAction SilentlyContinue
Compress-Archive -Path $dist -DestinationPath $zip -CompressionLevel Optimal

# installer
$iscc = @("$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe", "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
          "$env:ProgramFiles\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $iscc) { throw "Inno Setup 6 not found (winget install JRSoftware.InnoSetup)" }
& $iscc /Q "/DMyVersion=$version" installer.iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed" }

# browser-store packages (old ones removed so the checksum list only has current files)
Remove-Item release\DownloadDeck-extension-*.zip -ErrorAction SilentlyContinue
& $py tools\build_extensions.py

# checksums for everything of this version
$files = Get-ChildItem release -File | Where-Object { $_.Name -like "*$version*" -or $_.Name -like "DownloadDeck-extension-*" }
$files | ForEach-Object { "{0}  {1}" -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.Name } |
    Set-Content release\SHA256SUMS.txt -Encoding ascii
Get-ChildItem release -File | ForEach-Object { "{0,10:N1} MB  {1}" -f ($_.Length / 1MB), $_.Name }
