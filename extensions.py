"""
Point d'extension : le cœur charge le paquet extras/ (modules optionnels) s'il est présent.

L'application standard est construite sans le dossier extras/ ; elle fonctionne entièrement sans lui.

extras/__init__.py doit définir register(ext) et y déclarer ce qu'il apporte :
    ext.feature("exemple")                          # nom de fonctionnalité, visible par l'interface (/api/edition)
    ext.get("/api/exemple", fonction)               # fonction(state, query) -> dict | bytes | (dict, code HTTP)
    ext.post("/api/exemple/calc", fonction)         # fonction(state, query, body) -> idem ; body = JSON reçu
    ext.script("exemple.js")                        # fichier de extras/web/, chargé par la page au démarrage
Les fichiers de extras/web/ sont servis sous /extras/… (ex. /extras/exemple.js).
"""
import importlib
import os
import sys
import traceback


class Extensions:
    def __init__(self):
        self.edition = "standard"
        self.features = []
        self.scripts = []
        self.get_routes = {}
        self.post_routes = {}
        self.web_dir = None

    # --- appelés par extras.register(ext) ---
    def feature(self, name):
        if name not in self.features:
            self.features.append(name)

    def get(self, path, fn):
        self.get_routes[path] = fn

    def post(self, path, fn):
        self.post_routes[path] = fn

    def script(self, name):
        self.scripts.append("/extras/" + name.lstrip("/"))

    # --- utilisés par le cœur ---
    def has(self, name):
        return name in self.features

    def info(self):
        return {"edition": self.edition, "features": self.features, "scripts": self.scripts}


def load(package="extras"):
    """Charge le paquet extras s'il existe. Une erreur dedans ne doit jamais empêcher le tracker de démarrer."""
    ext = Extensions()
    try:
        mod = importlib.import_module(package)
    except ModuleNotFoundError as e:
        if e.name != package:                        # extras/ présent mais une de SES dépendances manque
            traceback.print_exc()
        return ext
    try:
        mod.register(ext)
        ext.edition = getattr(mod, "EDITION", "étendue")
        web = os.path.join(os.path.dirname(os.path.abspath(mod.__file__)), "web")
        ext.web_dir = web if os.path.isdir(web) else None
    except Exception:
        print("HandEdge : modules extras ignorés (erreur au chargement)", file=sys.stderr)
        traceback.print_exc()
        return Extensions()
    return ext
