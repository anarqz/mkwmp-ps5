# Makes the single-file builder for players: builder\dist\MKWMP-PS5-Builder.exe.
#
#   powershell -ExecutionPolicy Bypass -File builder\build_exe.ps1
#
# The .exe carries the source of the commit it is made from (git archive of HEAD and of the mkwmp submodule's HEAD,
# with VERSION), so a player needs nothing else: it unpacks that source once and builds from it
# (mkwmp_ps5_builder.py source_root). Only committed files go in: commit first. Needs Python 3 (py -3); PyInstaller and
# Pillow (the icon) are installed for the current user if missing.
# 'Continue': Windows PowerShell 5 turns a native program's stderr into a terminating error under 'Stop'; each step
# checks its exit code instead
$ErrorActionPreference = 'Continue'
function Assert-Ok([string]$what) { if ($LASTEXITCODE -ne 0) { throw "$what failed ($LASTEXITCODE)" } }
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$repo = Split-Path -Parent $here
$work = Join-Path $here 'build-exe'
$dist = Join-Path $here 'dist'
Set-Location $repo

$version = (git describe --tags --always --exclude 'v0.*').Trim()
if (git status --porcelain --untracked-files=no) { Write-Warning "uncommitted changes are not in the .exe (it takes HEAD)" }
Write-Host "MKWMP-PS5 Builder $version"

if (Test-Path $work) { Remove-Item -Recurse -Force $work }
New-Item -ItemType Directory -Force (Join-Path $work 'src\mkwmp') | Out-Null
# the sources: this repository and the MKWMP submodule at their committed state
git archive --format=tar -o (Join-Path $work 'repo.tar') HEAD; Assert-Ok 'git archive'
git -C mkwmp archive --format=tar -o (Join-Path $work 'mkwmp.tar') HEAD; Assert-Ok 'git archive (mkwmp)'
tar -xf (Join-Path $work 'repo.tar') -C (Join-Path $work 'src'); Assert-Ok 'tar'
tar -xf (Join-Path $work 'mkwmp.tar') -C (Join-Path $work 'src\mkwmp'); Assert-Ok 'tar (mkwmp)'
Set-Content -NoNewline -Encoding ascii (Join-Path $work 'src\VERSION') $version
Set-Content -NoNewline -Encoding ascii (Join-Path $work 'VERSION') $version
tar -czf (Join-Path $work 'source.tar.gz') -C (Join-Path $work 'src') .; Assert-Ok 'tar -czf'
Write-Host ("source: {0:N1} MB" -f ((Get-Item (Join-Path $work 'source.tar.gz')).Length / 1MB))

py -3 -c "import PyInstaller, PIL" 2>$null
if ($LASTEXITCODE -ne 0) { py -3 -m pip install --user --quiet pyinstaller pillow; Assert-Ok 'pip install' }
# the icon: MKWMP's logo on a square, several sizes in one .ico
$ico = Join-Path $work 'mkwmp.ico'
py -3 -c @"
from PIL import Image
logo = Image.open(r'$repo\docs\images\mkwmp-logo.png').convert('RGBA')
side = max(logo.size)
square = Image.new('RGBA', (side, side), (0, 0, 0, 0))
square.paste(logo, ((side - logo.width) // 2, (side - logo.height) // 2))
square.save(r'$ico', sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
"@
Assert-Ok 'icon'

py -3 -m PyInstaller --noconfirm --clean --onefile --windowed --name 'MKWMP-PS5-Builder' --icon $ico `
    --add-data "$work\source.tar.gz;." --add-data "$work\VERSION;." `
    --distpath $dist --workpath (Join-Path $work 'pyinstaller') --specpath $work `
    (Join-Path $here 'mkwmp_ps5_builder.py')
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }
$exe = Join-Path $dist 'MKWMP-PS5-Builder.exe'
Write-Host ("built {0} ({1:N1} MB)" -f $exe, ((Get-Item $exe).Length / 1MB))
(Get-FileHash -Algorithm SHA256 $exe).Hash
