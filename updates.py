"""
Vérification des mises à jour : la seule connexion internet du Tracker.

Une requête vers l'API publique de GitHub (liste des versions du dépôt de téléchargement), au démarrage puis une
fois par jour. Rien n'est envoyé à part la requête elle-même (pas de données de jeu ni d'identifiant).
Désactivable : "check_updates": false dans tracker_settings.json.
"""
import json
import re
import sys
import threading
import time
import urllib.request

import version

URL = f"https://api.github.com/repos/{version.RELEASES_REPO}/releases?per_page=10"
EVERY = 24 * 3600

_state = {"checked": None, "error": "", "latest": None}
_lock = threading.Lock()


def parse_version(tag):
    """'v0.2.0' -> (0, 2, 0) ; None si le format n'est pas reconnu."""
    m = re.match(r"^v?(\d+)\.(\d+)(?:\.(\d+))?", str(tag or "").strip())
    return tuple(int(x or 0) for x in m.groups()) if m else None


def _asset_for_this_system(assets):
    """Fichier à télécharger pour ce système (.dmg sur Mac, …windows….zip / .exe sous Windows)."""
    names = [(a.get("name", ""), a.get("browser_download_url", "")) for a in assets]
    if sys.platform == "win32":
        pick = [u for n, u in names if "windows" in n.lower() or n.lower().endswith(".exe")]
    elif sys.platform == "darwin":
        pick = [u for n, u in names if n.lower().endswith(".dmg")]
    else:
        pick = []
    return pick[0] if pick else ""


def check_now(timeout=6):
    """Interroge GitHub et met à jour l'état ; ne lève jamais d'exception (pas d'internet = rien à signaler)."""
    try:
        req = urllib.request.Request(URL, headers={"Accept": "application/vnd.github+json",
                                                   "User-Agent": f"HandEdge/{version.VERSION}"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            releases = json.loads(r.read())
        best = None
        for rel in releases:
            if rel.get("draft"):
                continue
            v = parse_version(rel.get("tag_name"))
            if v and (best is None or v > best[0]):
                best = (v, rel)
        latest = None
        if best:
            v, rel = best
            latest = {"version": ".".join(map(str, v)), "tag": rel.get("tag_name"), "page": rel.get("html_url", ""),
                      "download": _asset_for_this_system(rel.get("assets", [])), "notes": (rel.get("body") or "")[:2000],
                      "date": (rel.get("published_at") or "")[:10]}
        with _lock:
            _state.update(checked=time.time(), error="", latest=latest)
    except Exception as e:                                   # hors ligne, GitHub indisponible, limite de requêtes…
        with _lock:
            _state.update(checked=time.time(), error=f"{type(e).__name__}: {e}")


def status():
    """Pour la page : version installée, dernière version connue et si elle est plus récente."""
    with _lock:
        latest = dict(_state["latest"]) if _state["latest"] else None
        out = {"current": version.VERSION, "checked": _state["checked"], "error": _state["error"], "latest": latest}
    cur = parse_version(version.VERSION)
    out["newer"] = bool(latest and cur and parse_version(latest["version"]) > cur)
    return out


def start_background(enabled=True):
    """Vérifie au démarrage (après quelques secondes) puis une fois par jour, dans un thread de fond."""
    if not enabled:
        return

    def loop():
        time.sleep(3)
        while True:
            check_now()
            time.sleep(EVERY)
    threading.Thread(target=loop, daemon=True).start()
