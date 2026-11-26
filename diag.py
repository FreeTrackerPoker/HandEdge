"""
Diagnostic pour les testeurs : journal des erreurs et rapport à copier (bouton « Copier le diagnostic »).

- install() : tout ce qui part sur la sortie d'erreur (tracebacks, avertissements) est aussi gardé en mémoire
  (200 dernières lignes) et écrit dans <dossier de données>/tracker.log. Dans l'appli construite sous Windows,
  la sortie d'erreur n'existe pas : le journal est alors le seul endroit où les erreurs apparaissent.
- report(state) : texte lisible (version, système, sources, nombre de mains, dernières erreurs). Les chemins du
  dossier personnel sont raccourcis en « ~ » ; aucune main ni résultat n'y figure.
"""
import collections
import os
import platform
import sys
import threading
import time

import paths
import version

LOG_MAX = 1_000_000
_lines = collections.deque(maxlen=200)
_lock = threading.Lock()
_installed = False


class _Tee:
    def __init__(self, original, logfile):
        self.original, self.logfile, self._buf = original, logfile, ""

    def write(self, s):
        if self.original is not None:
            try:
                self.original.write(s)
            except Exception:
                pass
        with _lock:
            self._buf += s
            while "\n" in self._buf:
                line, self._buf = self._buf.split("\n", 1)
                if line.strip() and "Skia Graphite" not in line:          # bruit interne de Chromium, sans intérêt
                    _lines.append(time.strftime("%H:%M:%S ") + line)
            if self.logfile:
                try:
                    self.logfile.write(s)
                    self.logfile.flush()
                except Exception:
                    pass
        return len(s)

    def flush(self):
        if self.original is not None:
            try:
                self.original.flush()
            except Exception:
                pass


def log_path():
    return os.path.join(paths.DATA_DIR, "tracker.log")


def install():
    """À appeler au tout début du programme."""
    global _installed
    if _installed:
        return
    _installed = True
    os.makedirs(paths.DATA_DIR, exist_ok=True)
    p = log_path()
    try:
        if os.path.exists(p) and os.path.getsize(p) > LOG_MAX:     # journal trop gros : on repart de zéro
            os.replace(p, p + ".old")
        f = open(p, "a", encoding="utf-8")
        f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} · HandEdge {version.VERSION} =====\n")
        f.flush()
    except OSError:
        f = None
    no_console = sys.stderr is None                          # appli Windows sans console : aucune sortie d'erreur
    sys.stderr = _Tee(sys.stderr, f)
    if f is not None and no_console:
        # messages natifs (moteur web Chromium, Qt…) écrits directement sur la sortie d'erreur du système :
        # sans console, ils seraient perdus -> on la branche sur le journal (ex. « GPU process isn't usable »)
        try:
            os.dup2(f.fileno(), 2)
            os.dup2(f.fileno(), 1)
        except OSError:
            pass
    if f is not None:
        # plantage « dur » (erreur native, blocage) : la pile de chaque thread est écrite dans le journal
        import faulthandler
        try:
            faulthandler.enable(file=f, all_threads=True)
        except Exception:
            pass

    def hook(kind):
        def h(*args):
            import traceback
            exc = args[0] if kind == "thread" else None
            if kind == "thread":
                etype, value, tb, name = exc.exc_type, exc.exc_value, exc.exc_traceback, exc.thread.name if exc.thread else "?"
            else:
                (etype, value, tb), name = args, "principal"
            event(f"ERREUR non rattrapée (thread {name}) : {etype.__name__}: {value}")
            traceback.print_exception(etype, value, tb, file=sys.stderr)
        return h
    sys.excepthook = hook("main")
    threading.excepthook = hook("thread")
    import atexit
    atexit.register(lambda: event("Arrêt du programme (normal)"))


def event(msg):
    """Événement de la vie de l'appli (démarrage, fermeture, plantage du moteur web…) dans le journal."""
    print(f"▶ {time.strftime('%H:%M:%S')} {msg}", file=sys.stderr, flush=True)


def short(p):
    return _short(p)


def _short(p):
    home = os.path.expanduser("~")
    return "~" + p[len(home):] if p and p.startswith(home) else p


def report(state=None, extra=None):
    """Texte du diagnostic."""
    import sqlite3
    out = [f"HandEdge {version.VERSION}" + (f" ({extra['edition']})" if extra and extra.get("edition") else ""),
           f"Système : {platform.platform()} · {platform.machine()}",
           f"Python {platform.python_version()}" + (" · appli construite" if getattr(sys, "frozen", False) else " · depuis le code"),
           f"Données : {_short(paths.DATA_DIR)}"]
    try:
        from PySide6 import __version__ as qt
        out.append(f"Qt (PySide6) {qt}")
    except Exception:
        pass
    if state is not None:
        out.append("")
        out.append(f"Sources ({len(state.sources)}) :")
        try:
            import hand_db
            import rooms
            con = sqlite3.connect(hand_db.DB_PATH, timeout=10)
            try:
                for room, folder in state.sources:
                    n_files, n_hands, _ = hand_db.counts(con, folder)
                    out.append(f"  - {rooms.get(room).LABEL} : {_short(folder)} · {n_files} fichiers · {n_hands} mains")
            finally:
                con.close()
        except Exception as e:
            out.append(f"  (lecture impossible : {type(e).__name__}: {e})")
        if not state.sources:
            out.append("  aucune (aucun dossier trouvé ni ajouté)")
        st = state.status()
        out.append(f"Dernière mise à jour : {time.strftime('%d/%m %H:%M', time.localtime(st['last_refresh'])) if st['last_refresh'] else 'jamais'}"
                   + (f" · erreur : {st['error']}" if st["error"] else ""))
    if extra and extra.get("update"):
        u = extra["update"]
        out.append(f"Mises à jour : dernière version {u['latest']['version'] if u.get('latest') else 'inconnue'}"
                   + (f" ({u['error']})" if u.get("error") else ""))
    with _lock:
        lines = list(_lines)[-60:]
    out.append("")
    out.append(f"Dernières erreurs ({len(lines)}) :" if lines else "Dernières erreurs : aucune")
    out += ["  " + _short_paths(l) for l in lines]
    return "\n".join(out)


def _short_paths(line):
    home = os.path.expanduser("~")
    return line.replace(home, "~")
