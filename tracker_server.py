"""
HandEdge — serveur web local.

Lancement : ./venv/bin/python tracker_server.py   (ouvre http://localhost:8765 dans le navigateur)
Options   : --port 8765  --folder <dossier d'historiques>  --no-browser
            (sans --folder : toutes les salles trouvées sur la machine, voir rooms.find_sources)

Bibliothèque standard uniquement. La base hands.sqlite est partagée avec l'app Qt (extras/pushfold_gui.py) et mise à jour
en arrière-plan au démarrage puis toutes les 2 minutes (ou via POST /api/refresh).
"""
import argparse
import json
import sqlite3
from urllib.parse import parse_qs, urlparse
import os
import threading
import time
import traceback
import webbrowser
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import diag
import extensions
import hand_db
import paths
import updates
import version
import tracker_data as T
import rooms

WEB = paths.resource("web")
SETTINGS = paths.data("tracker_settings.json")     # dossiers ajoutés à la main (voir /api/sources)
REFRESH_EVERY = 120
PICK_FOLDER = None      # app de bureau : fonction() -> dossier choisi dans le sélecteur du système ("" si annulé)
COPY_TEXT = None        # app de bureau : fonction(texte) -> met le texte dans le presse-papiers du système


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_settings(data):
    tmp = SETTINGS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SETTINGS)


def all_sources():
    """Sources trouvées automatiquement (logiciels Winamax, PokerStars…) + dossiers ajoutés : [(salle, dossier)]."""
    out = list(rooms.find_sources())
    for folder in load_settings().get("extra_folders", []):
        room = rooms.for_folder(folder, strict=True) if os.path.isdir(folder) else None
        if room and folder not in [f for _, f in out]:
            out.append((room.NAME, folder))
    return out


class State:
    """Données en mémoire (recalculées seulement quand la base change)."""

    def __init__(self, sources):
        self.sources = list(sources)   # [(salle, dossier)]
        self.folder = self.sources[0][1] if self.sources else ""
        self.lock = threading.Lock()
        self.payload = None            # JSON déjà encodé (bytes)
        self.paths = []                # id de tournoi -> chemin du fichier
        self.hands_payload = None      # index de toutes les mains (JSON encodé), même version que payload
        self.hands_ready = threading.Event()
        self.ev = {"ready": False, "done": 0, "todo": 0, "pts": [], "hands": {}}   # all-in EV (calcul de fond)
        self.version = 0
        self.refreshing = False
        self.last_refresh = None
        self.last_error = ""
        self.wake = threading.Event()
        self.force = False             # reconstruire même sans fichier modifié (sources changées)
        self.ext = None                # modules optionnels chargés (extras/), voir start()
        self.auto = False              # sources re-détectées à chaque tour (voir start)
        self.progress = {"phase": ""}  # étape en cours, pour la page : import / index / ev (+ done, todo, label)

    def set_sources(self, sources):
        """Change les sources (ajout / retrait d'un dossier) : import et reconstruction au prochain tour."""
        with self.lock:
            self.sources = list(sources)
            self.folder = self.sources[0][1] if self.sources else ""
            self.force = True
        self.wake.set()

    def rebuild(self, con, after_refresh=False):
        t0 = time.time()
        ts = T.tournament_list(con, self.sources)
        hids = []
        series = T.hand_series(con, self.sources, ts, hids)
        n_files, n_hands, refreshed = hand_db.counts(con, self.sources)
        with self.lock:
            self.version += 1
            self.paths = [t["path"] for t in ts]
            data = {"version": self.version, "folder": self.folder, "tournaments": ts, "series": series,
                    "sources": [{"room": r, "label": rooms.get(r).LABEL, "folder": f} for r, f in self.sources],
                    "files": n_files, "hands": n_hands, "refreshed": refreshed, "build_ms": 0}
            data["build_ms"] = round(1000 * (time.time() - t0))
            self.payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
            self.hands_ready.clear()
        self.progress = {"phase": "index"}
        ix = T.hand_index(con, self.sources, ts)                # ~3 s la 1re fois, puis cache disque
        ix["version"] = data["version"]
        with self.lock:
            if self.version == data["version"]:
                self.hands_payload = json.dumps(ix, ensure_ascii=False, separators=(",", ":")).encode()
                self.hands_ready.set()

        # Les mains sont à jour : la suite (EV all-in) est un calcul de fond, la page n'est plus « en mise à jour ».
        # « Calcul de l'EV » n'est annoncé que s'il y a de nouveaux tapis à calculer (prog appelé par allin_ev)
        self.progress = {"phase": ""}
        if after_refresh:
            self.refreshing = False
            self.last_refresh = time.time()

        def prog(k, n):
            self.ev.update(done=k, todo=n)
            self.progress = {"phase": "ev", "done": k, "todo": n}
        self.ev.update(ready=False, done=0, todo=0)
        try:
            ev = T.allin_ev(con, self.sources, ts, prog)        # ~80 s la 1re fois, puis cache disque
        finally:
            self.progress = {"phase": ""}
        pos = {h: i for i, h in enumerate(hids)}
        pts = sorted([pos[h], v[0]] for h, v in ev.items() if h in pos)
        with self.lock:
            if self.version == data["version"]:
                self.ev = {"ready": True, "version": data["version"], "done": 0, "todo": 0, "pts": pts, "hands": ev}

    def status(self):
        with self.lock:
            return {"version": self.version, "refreshing": self.refreshing, "last_refresh": self.last_refresh,
                    "error": self.last_error, "progress": dict(self.progress)}

    def worker(self):
        """Thread de fond : met la base à jour, recalcule si quelque chose a changé."""
        con = hand_db.connect()
        self.rebuild(con)                             # affichage immédiat avec la base existante
        while True:
            self.refreshing = True
            try:
                if self.auto:                         # nouveau compte / logiciel installé depuis le lancement
                    found = all_sources()
                    if found != self.sources:
                        with self.lock:
                            self.sources = found
                            self.folder = found[0][1] if found else ""
                        self.force = True
                changed, self.force = self.force, False
                for room, folder in list(self.sources):
                    label = rooms.get(room).LABEL

                    def prog(k, n, label=label):
                        self.progress = {"phase": "import", "label": label, "done": k, "todo": n}
                    res = hand_db.refresh(con, folder, room=room, progress=prog)
                    changed = changed or bool(res["changed_paths"])
                self.progress = {"phase": "index"} if changed else {"phase": ""}
                if changed:
                    self.rebuild(con, after_refresh=True)
                self.last_error = ""
            except Exception as e:                    # on continue de servir les anciennes données
                self.last_error = f"{type(e).__name__}: {e}"
            self.refreshing = False
            self.last_refresh = time.time()
            self.wake.wait(REFRESH_EVERY)
            self.wake.clear()


def make_handler(state, ext=None):
    ext = ext or extensions.Extensions()

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=WEB, **kw)

        def translate_path(self, path):               # /extras/… : fichiers web des modules optionnels
            if ext.web_dir and urlparse(path).path.startswith("/extras/"):
                rel = super().translate_path(path)[len(WEB):].lstrip(os.sep)
                return os.path.join(ext.web_dir, rel[len("extras"):].lstrip(os.sep))
            return super().translate_path(path)

        def send_ext(self, fn, *args):
            """Réponse d'une route d'un module optionnel ; une erreur dedans renvoie 500 sans couper le serveur."""
            try:
                result = fn(state, *args)
            except Exception as e:
                traceback.print_exc()
                return self.send_json({"error": f"{type(e).__name__}: {e}"}, 500)
            body, code = result if isinstance(result, tuple) else (result, 200)
            return self.send_json(body, code)

        def log_message(self, *a):                    # pas de bruit dans le terminal
            pass

        def send_json(self, body, code=200):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def end_headers(self):
            if not self.path.startswith("/api/"):
                self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def do_GET(self):
            if self.path == "/api/pick-folder":           # bouton « Choisir un dossier… » (attend le choix)
                if PICK_FOLDER is None:
                    return self.send_json({"error": "sélecteur de dossier indisponible"}, 404)
                path = PICK_FOLDER()
                return self.send_json({"path": path or "", "busy": path is None})
            if self.path == "/api/update":                # mise à jour disponible ? (vérifiée en fond, voir updates.py)
                return self.send_json(updates.status())
            if self.path == "/api/diagnostic":            # bouton « Copier le diagnostic »
                return self.send_json({"text": diag.report(state, {"edition": ext.edition, "update": updates.status()})})
            if self.path == "/api/edition":
                return self.send_json(ext.info())
            if self.path == "/edition.js":               # lu par la page avant app.js (pas de clignotement)
                info = dict(ext.info(), pick_folder=PICK_FOLDER is not None, copy=COPY_TEXT is not None, version=version.VERSION)
                body = ("window.TrackerEdition = " + json.dumps(info) + ";\n").encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                return self.wfile.write(body)
            if urlparse(self.path).path in ext.get_routes:
                url = urlparse(self.path)
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                return self.send_ext(ext.get_routes[url.path], q)
            if self.path == "/api/data":
                for _ in range(300):                  # au tout premier lancement, attendre la première construction
                    if state.payload is not None:
                        break
                    time.sleep(0.1)
                return self.send_json(state.payload or b"{}")
            if self.path == "/api/status":
                return self.send_json(state.status())
            if self.path == "/api/hands":
                state.hands_ready.wait(60)
                return self.send_json(state.hands_payload or b"{}")
            if self.path == "/api/ev":
                return self.send_json(state.ev)
            if self.path == "/api/notes":
                return self.send_json(T.all_notes())
            if self.path == "/api/sources":
                extra = set(load_settings().get("extra_folders", []))
                con = sqlite3.connect(hand_db.DB_PATH, timeout=30)
                try:
                    out = []
                    for room, folder in state.sources:
                        n_files, n_hands, _ = hand_db.counts(con, folder)
                        out.append({"room": room, "label": rooms.get(room).LABEL, "folder": folder,
                                    "added": folder in extra, "files": n_files, "hands": n_hands})
                finally:
                    con.close()
                searched = [{"room": r, "path": p} for r, p in rooms.search_locations()]
                return self.send_json({"sources": out, "refreshing": state.refreshing, "searched": searched})
            url = urlparse(self.path)
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            if url.path in ("/api/tournament", "/api/hand", "/api/replay", "/api/replay-eq"):
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                try:
                    path = state.paths[int(q["id"])]
                except (KeyError, ValueError, IndexError):
                    return self.send_json({"error": "tournoi inconnu"}, 404)
                con = sqlite3.connect(hand_db.DB_PATH, timeout=30)
                try:
                    if url.path == "/api/tournament":
                        return self.send_json(T.tournament_detail(con, path))
                    if url.path == "/api/replay":       # eq=0 : sans les équités (demandées ensuite par /api/replay-eq)
                        r = T.replay(con, path, int(q.get("n", 0)), equities=q.get("eq") != "0")
                        return self.send_json(r if r else {"error": "main inconnue"}, 200 if r else 404)
                    if url.path == "/api/replay-eq":
                        r = T.replay_equities(con, path, int(q.get("n", 0)))
                        return self.send_json({"eq": r} if r is not None else {"error": "main inconnue"}, 200 if r is not None else 404)
                    return self.send_json({"text": T.hand_text(con, path, int(q.get("n", 0)))})
                finally:
                    con.close()
            return super().do_GET()

        def do_POST(self):
            url = urlparse(self.path)
            if url.path in ext.post_routes:
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    body = json.loads(self.rfile.read(n) or b"{}")
                except ValueError as e:
                    return self.send_json({"error": str(e)}, 400)
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                return self.send_ext(ext.post_routes[url.path], q, body)
            if self.path == "/api/copy":                  # presse-papiers du système (app de bureau)
                if COPY_TEXT is None:
                    return self.send_json({"error": "presse-papiers indisponible"}, 404)
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                COPY_TEXT(str(body.get("text", "")))
                return self.send_json({"ok": True})
            if self.path == "/api/update/check":          # « Vérifier maintenant »
                updates.check_now()
                return self.send_json(updates.status())
            if self.path == "/api/refresh":
                state.wake.set()
                return self.send_json({"ok": True})
            if self.path == "/api/sources":
                n = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(n) or b"{}")
                settings = load_settings()
                extra = settings.setdefault("extra_folders", [])
                if body.get("add"):
                    raw = str(body["add"]).strip().strip('"').strip()     # « Copier en tant que chemin » (Windows) : guillemets
                    folder = os.path.abspath(os.path.expanduser(raw))
                    if not os.path.isdir(folder):
                        return self.send_json({"error": "Ce dossier n'existe pas."}, 400)
                    found = rooms.find_in(folder)             # le dossier lui-même, ou ses sous-dossiers d'historiques
                    if not found:
                        return self.send_json({"error": "Aucun historique de main reconnu dans ce dossier ni ses "
                                                        "sous-dossiers (Winamax ou PokerStars, fichiers .txt)."}, 400)
                    known = [f for _, f in state.sources]
                    new = [(r, f) for r, f in found if f not in known]
                    if not new:
                        return self.send_json({"error": "Ce dossier est déjà suivi."}, 400)
                    extra.extend(f for _, f in new)
                    save_settings(settings)
                    state.set_sources(all_sources())
                    labels = sorted({r.LABEL for r, _ in new})
                    return self.send_json({"ok": True, "room": " et ".join(labels), "folders": len(new)})
                if body.get("remove"):
                    folder = str(body["remove"])
                    if folder not in extra:
                        return self.send_json({"error": "Seuls les dossiers ajoutés à la main peuvent être retirés."}, 400)
                    extra.remove(folder)
                    save_settings(settings)
                    con = hand_db.connect()
                    try:
                        hand_db.forget_folder(con, folder)
                    finally:
                        con.close()
                    state.set_sources(all_sources())
                    return self.send_json({"ok": True})
                return self.send_json({"error": "requête inconnue"}, 400)
            if self.path == "/api/note":
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    body = json.loads(self.rfile.read(n) or b"{}")
                    return self.send_json(T.save_note(str(body["hid"]), body.get("tags"), body.get("note")))
                except (ValueError, KeyError) as e:
                    return self.send_json({"error": str(e)}, 400)
            self.send_error(404)

    return Handler


def start(folder="", port=8765):
    """Démarre la mise à jour de fond et crée le serveur (pas encore lancé). Renvoie (server, url, dossiers).
    folder : un dossier précis (salle détectée) ; sinon toutes les salles trouvées. Si le port est pris, un port
    libre est choisi."""
    diag.install()                     # journal des erreurs (tracker.log) pour le diagnostic
    updates.start_background(load_settings().get("check_updates", True))
    sources = [(rooms.for_folder(folder).NAME, folder)] if folder else all_sources()
    state = State(sources)             # aucune source (premier lancement) : la page propose d'en ajouter une
    state.auto = not folder            # re-détecter les salles à chaque mise à jour (logiciel installé plus tard)
    ext = extensions.load()
    state.ext = ext
    threading.Thread(target=state.worker, daemon=True).start()
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state, ext))
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(state, ext))
        diag.event(f"Port {port} déjà pris (HandEdge est peut-être déjà ouvert) : port {server.server_address[1]} utilisé")
    return server, f"http://localhost:{server.server_address[1]}", ", ".join(f for _, f in sources)


def main():
    ap = argparse.ArgumentParser(description="HandEdge (serveur local)")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--folder", default="")
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    server, url, folder = start(args.folder, args.port)
    print(f"HandEdge : {url}   (dossier : {folder or 'aucun pour l’instant, à ajouter dans la page'})   Ctrl+C pour arrêter")
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
