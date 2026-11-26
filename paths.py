"""
Emplacements des fichiers : ressources livrées avec l'appli d'un côté, données de l'utilisateur de l'autre.

- resource(nom) : fichiers fournis avec le logiciel (tables d'équité .pkl, dossier web/). À côté du code en
  développement ; dans le paquet quand l'appli est construite avec PyInstaller (sys._MEIPASS).
- data(nom)     : fichiers propres à l'utilisateur (base de mains, notes, réglages, caches). Dans un dossier
  système qu'une mise à jour de l'appli n'écrase jamais :
      macOS   ~/Library/Application Support/HandEdge
      Windows %APPDATA%\\HandEdge
      Linux   ~/.local/share/HandEdge
  La variable d'environnement TRACKER_DATA_DIR permet d'en choisir un autre (tests).

Migration : au premier accès à une donnée absente du dossier utilisateur, l'ancienne copie posée à côté du code
(versions précédentes) y est copiée. L'original n'est pas supprimé (sauvegarde) ; il n'est plus utilisé.
"""
import os
import shutil
import sqlite3
import sys
import threading

APP_NAME = "HandEdge"
CODE_DIR = os.path.dirname(os.path.abspath(__file__))
RESOURCE_DIR = getattr(sys, "_MEIPASS", CODE_DIR)


def _default_data_dir():
    if sys.platform == "darwin":
        return os.path.expanduser(f"~/Library/Application Support/{APP_NAME}")
    if sys.platform == "win32":
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    return os.path.join(os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share"), APP_NAME)


DATA_DIR = os.environ.get("TRACKER_DATA_DIR") or _default_data_dir()

_lock = threading.Lock()


def resource(name):
    """Chemin d'un fichier livré avec l'appli (lecture seule)."""
    return os.path.join(RESOURCE_DIR, name)


def data(name):
    """Chemin d'un fichier de l'utilisateur ; reprend l'ancienne copie à côté du code si besoin."""
    path = os.path.join(DATA_DIR, name)
    with _lock:
        if not os.path.exists(path):
            os.makedirs(DATA_DIR, exist_ok=True)
            _migrate(name, path)
    return path


def _migrate(name, dest):
    old = os.path.join(CODE_DIR, name)
    if os.path.abspath(old) == os.path.abspath(dest) or not os.path.isfile(old):
        return
    tmp = dest + ".migration"
    if name.endswith(".sqlite"):              # copie cohérente même si la base est ouverte ailleurs (WAL)
        src = sqlite3.connect(f"file:{old}?mode=ro", uri=True, timeout=30)
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
    else:
        shutil.copy2(old, tmp)
    os.replace(tmp, dest)
    print(f"HandEdge : {name} copié vers {DATA_DIR} (l'ancien fichier peut être supprimé)", file=sys.stderr)
