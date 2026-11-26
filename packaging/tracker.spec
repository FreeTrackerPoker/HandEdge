# Recette PyInstaller de l'application HandEdge (lancée par packaging/build_free.sh sur Mac ou
# packaging\build_free.ps1 sous Windows, pas directement).
# Version gratuite : le paquet premium/ (push/fold, tables d'équité) est exclu, il n'est pas du tout dans l'appli.
#   Mac     : dist/HandEdge.app
#   Windows : dist/HandEdge/HandEdge.exe (+ dossier _internal à garder à côté)
import os
import sys

from PyInstaller.utils.hooks import collect_data_files

try:                                  # fuseaux horaires : indispensables sous Windows (heures ET des mains PokerStars)
    import tzdata  # noqa: F401
except ImportError:
    raise SystemExit("ERREUR : le paquet tzdata manque (pip install -r requirements.txt), construction arrêtée")

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
VERSION = os.environ.get("TRACKER_VERSION", "0.1.0")
ICON = os.environ.get("TRACKER_ICON")                       # .icns (Mac) ou .ico (Windows)
WINDOWS = sys.platform == "win32"

a = Analysis(
    [os.path.join(ROOT, "tracker_app.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "web"), "web")]               # servi par tracker_server (paths.resource("web"))
          + collect_data_files("tzdata"),                    # base des fuseaux horaires (zoneinfo)
    hiddenimports=["rooms.winamax", "rooms.pokerstars", "tzdata"],
    excludes=["premium", "tkinter", "matplotlib", "PyQt6", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)
CONSOLE = os.environ.get("TRACKER_CONSOLE") == "1"          # version de dépannage : fenêtre console avec les messages
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="HandEdge", console=CONSOLE, debug=False,
          upx=False, argv_emulation=False, target_arch=None, codesign_identity=None, entitlements_file=None,
          icon=ICON if WINDOWS else None)
coll = COLLECT(exe, a.binaries, a.datas, name="HandEdge", upx=False)

if not WINDOWS:
    app = BUNDLE(
        coll,
        name="HandEdge.app",
        icon=ICON,
        bundle_identifier="app.handedge",
        version=VERSION,
        info_plist={
            "CFBundleName": "HandEdge",
            "CFBundleDisplayName": "HandEdge",
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHighResolutionCapable": True,
            "LSApplicationCategoryType": "public.app-category.utilities",
        },
    )
