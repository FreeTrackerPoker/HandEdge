#!/bin/bash
# Construit la version GRATUITE de HandEdge pour Mac : dist/HandEdge.app puis dist/HandEdge-<version>.dmg
#
#   ./packaging/build_free.sh            (version lue dans version.py, seul endroit à changer avant une sortie)
#
# Le dossier extras/ (modules optionnels) n'est pas inclus (vérifié à la fin). L'appli n'est pas signée par un compte Apple
# Developer : au premier lancement, macOS demande une autorisation (Réglages > Confidentialité et sécurité >
# « Ouvrir quand même »).
set -e
cd "$(dirname "$0")/.."
PY=./venv/bin/python
VERSION="$("$PY" -c 'import version; print(version.VERSION)')"
if [ -n "$1" ] && [ "$1" != "$VERSION" ]; then
  echo "ERREUR : version demandée $1, mais version.py dit $VERSION (change version.py)"; exit 1
fi
WORK=build/free

rm -rf "$WORK" dist/HandEdge.app "dist/HandEdge-$VERSION.dmg"
mkdir -p "$WORK/HandEdge.iconset" dist

echo "== icône"
"$PY" tracker_app.py --write-icon "$WORK/icon.png"
for s in 16 32 128 256 512; do
  sips -z $s $s "$WORK/icon.png" --out "$WORK/HandEdge.iconset/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) "$WORK/icon.png" --out "$WORK/HandEdge.iconset/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$WORK/HandEdge.iconset" -o "$WORK/HandEdge.icns"

echo "== application (PyInstaller)"
TRACKER_VERSION="$VERSION" TRACKER_ICON="$PWD/$WORK/HandEdge.icns" \
  "$PY" -m PyInstaller --noconfirm --clean --log-level WARN --distpath dist --workpath "$WORK/pyi" packaging/tracker.spec
rm -rf dist/HandEdge                                   # dossier intermédiaire : seul HandEdge.app compte

echo "== vérification : aucun module optionnel (extras/) dans l'appli"
if find dist/HandEdge.app | grep -E "/extras(/|$)|pf_review|tracker_pf|pushfold_|range_equity" ; then
  echo "ERREUR : un module optionnel (extras/) ou ses tables sont dans l'appli"; exit 1
fi

echo "== vérification : fuseaux horaires (tzdata) embarqués"
[ -e dist/HandEdge.app/Contents/Resources/tzdata/zoneinfo/America/New_York ] || [ -e dist/HandEdge.app/Contents/Frameworks/tzdata/zoneinfo/America/New_York ] \
  || { echo "ERREUR : tzdata absent de l'appli"; exit 1; }

echo "== vérification : moteur d'affichage Qt (QtWebEngineProcess) embarqué"
# sans lui l'appli plante au lancement (arrivé avec la 0.2.2, construite avec un venv qui était un lien symbolique)
[ -x dist/HandEdge.app/Contents/Frameworks/PySide6/Qt/lib/QtWebEngineCore.framework/Helpers/QtWebEngineProcess.app/Contents/MacOS/QtWebEngineProcess ] \
  || { echo "ERREUR : QtWebEngineProcess absent de l'appli (le venv ne doit pas être un lien symbolique)"; exit 1; }

echo "== image disque (.dmg)"
mkdir -p "$WORK/dmg"
cp -R dist/HandEdge.app "$WORK/dmg/"
ln -s /Applications "$WORK/dmg/Applications"          # glisser HandEdge sur Applications pour l'installer
hdiutil create -quiet -volname "HandEdge $VERSION" -srcfolder "$WORK/dmg" -ov -format UDZO "dist/HandEdge-$VERSION.dmg"

du -sh dist/HandEdge.app "dist/HandEdge-$VERSION.dmg"
echo "Prêt : dist/HandEdge-$VERSION.dmg"
