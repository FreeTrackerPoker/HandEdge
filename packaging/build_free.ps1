# Construit la version GRATUITE de HandEdge pour Windows : dist\HandEdge\HandEdge.exe puis dist\HandEdge-<version>-windows.zip
#
#   powershell -ExecutionPolicy Bypass -File packaging\build_free.ps1        (version lue dans version.py)
#   ... build_free.ps1 -Console   version de dépannage : une fenêtre console affiche les messages en direct
#
# Au premier lancement, crée l'environnement Python (dossier venv) et installe les bibliothèques (requirements.txt).
# Le dossier extras\ (modules optionnels) n'est pas inclus (vérifié à la fin). L'appli n'est pas signée : au premier lancement, Windows
# affiche « Windows a protégé votre ordinateur » -> « Informations complémentaires » -> « Exécuter quand même ».
param([string]$Version = "", [switch]$Console)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$Work = "build\free"
$Py = ".\venv\Scripts\python.exe"

function Step($msg) { Write-Host "== $msg" -ForegroundColor Cyan }
function Check($what) { if ($LASTEXITCODE -ne 0) { throw "Échec : $what (code $LASTEXITCODE)" } }

if (-not (Test-Path $Py)) {
    Step "environnement Python (venv)"
    if (Get-Command py -ErrorAction SilentlyContinue) { py -3.12 -m venv venv } else { python -m venv venv }
    Check "création du venv (Python 3.12 installé ? case « Add python.exe to PATH » cochée ?)"
}
Step "bibliothèques (requirements.txt)"
& $Py -m pip install --quiet --upgrade pip
& $Py -m pip install --quiet -r requirements.txt
Check "installation des bibliothèques"

$FileVersion = (& $Py -c "import version; print(version.VERSION)").Trim()
if ($Version -and $Version -ne $FileVersion) { throw "Version demandée $Version, mais version.py dit $FileVersion (change version.py)" }
$Version = $FileVersion
Write-Host "Version $Version" -ForegroundColor Cyan

Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Work, "dist\HandEdge", "dist\HandEdge-$Version-windows.zip"
New-Item -ItemType Directory -Force $Work, "dist" | Out-Null

Step "icône"
& $Py tracker_app.py --write-icon "$Work\HandEdge.ico"
Check "icône"

Step "application (PyInstaller)"
$env:TRACKER_VERSION = $Version
$env:TRACKER_CONSOLE = $(if ($Console) { "1" } else { "0" })
$env:TRACKER_ICON = (Resolve-Path "$Work\HandEdge.ico").Path
& $Py -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath "$Work\pyi" packaging\tracker.spec
Check "PyInstaller"

Step "vérification : aucun module optionnel (extras\) dans l'appli"
# -cmatch : sensible à la casse, sinon le dossier Qt « PySide6\qml\Qt3D\Extras » est pris pour extras\
$bad = Get-ChildItem -Recurse "dist\HandEdge" | Where-Object { $_.FullName -cmatch '\\extras(\\|$)|pf_review|tracker_pf|pushfold_|range_equity' }
if ($bad) { $bad | ForEach-Object { $_.FullName }; throw "Un module optionnel (extras\) ou ses tables sont dans l'appli" }

Step "vérification : fuseaux horaires (tzdata) embarqués"
if (-not (Test-Path "dist\HandEdge\_internal\tzdata\zoneinfo\America\New_York")) { throw "tzdata absent de l'appli : les heures PokerStars seraient fausses" }

Step "archive .zip"
# archive écrite fichier par fichier avec des chemins « / » (Compress-Archive et CreateFromDirectory de PowerShell 5
# écrivent des « \ », que seuls certains outils comprennent)
Add-Type -AssemblyName System.IO.Compression, System.IO.Compression.FileSystem
$src = (Resolve-Path "dist\HandEdge").Path
$zipPath = Join-Path (Resolve-Path "dist").Path "HandEdge-$Version-windows.zip"
$zip = [System.IO.Compression.ZipFile]::Open($zipPath, [System.IO.Compression.ZipArchiveMode]::Create)
try {
    Get-ChildItem -Recurse -File $src | ForEach-Object {
        $rel = "HandEdge/" + $_.FullName.Substring($src.Length + 1).Replace("\", "/")
        [System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $_.FullName, $rel, [System.IO.Compression.CompressionLevel]::Optimal) | Out-Null
    }
} finally { $zip.Dispose() }

$size = [math]::Round((Get-ChildItem -Recurse "dist\HandEdge" | Measure-Object Length -Sum).Sum / 1MB)
$zip = [math]::Round((Get-Item "dist\HandEdge-$Version-windows.zip").Length / 1MB)
Write-Host "Prêt : dist\HandEdge\HandEdge.exe ($size Mo) et dist\HandEdge-$Version-windows.zip ($zip Mo)" -ForegroundColor Green
