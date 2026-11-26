"""
Point d'extension du tracker : le cœur (gratuit) charge le paquet premium/ s'il est présent.

Le build gratuit est construit SANS le dossier premium/ : le code payant n'y est donc pas du tout (rien à
débloquer en modifiant l'appli). Le build payant l'inclut.

premium/__init__.py doit définir register(ext) et y déclarer ce qu'il apporte :
    ext.feature("icm")                              # nom de fonctionnalité, visible par l'interface (/api/edition)
    ext.get("/api/icm", fonction)                   # fonction(state, query) -> dict | bytes | (dict, code HTTP)
    ext.post("/api/icm/calc", fonction)             # fonction(state, query, body) -> idem ; body = JSON reçu
    ext.script("premium.js")                        # fichier de premium/web/, chargé par la page au démarrage
Les fichiers de premium/web/ sont servis sous /premium/… (ex. /premium/premium.js).
"""
import importlib
import os
import sys
import traceback


class Extensions:
    def __init__(self):
        self.edition = "free"
        self.features = []
        self.scripts = []
        self.get_routes = {}
        self.post_routes = {}
        self.web_dir = None

    # --- appelés par premium.register(ext) ---
    def feature(self, name):
        if name not in self.features:
            self.features.append(name)

    def get(self, path, fn):
        self.get_routes[path] = fn

    def post(self, path, fn):
        self.post_routes[path] = fn

    def script(self, name):
        self.scripts.append("/premium/" + name.lstrip("/"))

    # --- utilisés par le cœur ---
    def has(self, name):
        return name in self.features

    def info(self):
        return {"edition": self.edition, "features": self.features, "scripts": self.scripts}


def load(package="premium"):
    """Charge le paquet premium s'il existe. Une erreur dedans ne doit jamais empêcher le tracker de démarrer."""
    ext = Extensions()
    try:
        mod = importlib.import_module(package)
    except ModuleNotFoundError as e:
        if e.name != package:                        # premium/ présent mais une de SES dépendances manque
            traceback.print_exc()
        return ext
    try:
        mod.register(ext)
        ext.edition = getattr(mod, "EDITION", "pro")
        web = os.path.join(os.path.dirname(os.path.abspath(mod.__file__)), "web")
        ext.web_dir = web if os.path.isdir(web) else None
    except Exception:
        print("HandEdge : module premium ignoré (erreur au chargement)", file=sys.stderr)
        traceback.print_exc()
        return Extensions()
    return ext
