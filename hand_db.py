"""
Base SQLite des mains, toutes salles (hands.sqlite, dans le dossier de données, voir paths.py).

Chaque fichier d'historique est lu une seule fois : on garde le texte brut de chaque main et les infos
utiles précalculées (cartes, position, résultat, situation push/fold). refresh() ne relit que les fichiers
nouveaux ou modifiés (taille / date de modification), et retire ceux qui ont disparu du dossier.

Une connexion SQLite ne doit servir que dans le thread qui l'a ouverte : chaque thread appelle connect().

Sources : les fonctions de lecture acceptent un dossier, une liste de dossiers ou une liste de (salle, dossier).
"""
import json
import os
import sqlite3
import time

import paths
import pf_spots as R
import rooms
from hand_history import parse_hand, positions, pushfold_spot, replay_steps
from stats import hand_stats

DB_PATH = paths.data("hands.sqlite")
SCHEMA_VERSION = "3"       # 3 : salle (room) + positions UTG/MP corrigées dans les stats
RECORD_VERSION = "2"       # situations push/fold (colonne record) : 2 = primes des joueurs (KO) et grosse blinde

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files (
    path TEXT PRIMARY KEY, folder TEXT, file TEXT, date TEXT, name TEXT, tid TEXT, kind TEXT,
    summary TEXT, mtime REAL, size INTEGER, smtime REAL, n_hands INTEGER, last_hand TEXT, room TEXT);
CREATE INDEX IF NOT EXISTS files_folder ON files(folder);
CREATE TABLE IF NOT EXISTS hands (
    path TEXT, number INTEGER, hand_id TEXT, date TEXT, level TEXT, sb REAL, bb REAL, ante REAL,
    cards TEXT, pos TEXT, net REAL, pf_node TEXT, record TEXT, stats TEXT, raw TEXT,
    PRIMARY KEY (path, number));
"""


def connect(path=None):
    con = sqlite3.connect(path or DB_PATH, timeout=30)
    con.execute("PRAGMA journal_mode=WAL")           # lectures possibles pendant une mise à jour
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    row = con.execute("SELECT value FROM meta WHERE key='schema'").fetchone()
    if row is None or row[0] != SCHEMA_VERSION:      # format changé : on recrée les tables (remplies au refresh)
        con.executescript("DROP TABLE IF EXISTS hands; DROP TABLE IF EXISTS files; DELETE FROM meta;")
        con.executescript(SCHEMA)
        con.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (SCHEMA_VERSION,))
        con.commit()
    con.executescript(SCHEMA)
    cols = [r[1] for r in con.execute("PRAGMA table_info(files)")]
    if "room" not in cols:                           # base d'avant le multi-salles : tout était Winamax
        con.execute("ALTER TABLE files ADD COLUMN room TEXT")
        con.execute("UPDATE files SET room='winamax'")
        con.commit()
    row = con.execute("SELECT value FROM meta WHERE key='records'").fetchone()
    if row is None or row[0] != RECORD_VERSION:
        update_records(con)
    return con


def update_records(con):
    """Recalcule les situations push/fold déjà en base (format de record changé), à partir du texte des mains :
    pas besoin de relire les fichiers. Une seule fois par version (RECORD_VERSION)."""
    files = {p: (name, kind, room) for p, name, kind, room in con.execute("SELECT path, name, kind, room FROM files")}
    rows = con.execute("SELECT path, number, raw FROM hands WHERE record IS NOT NULL").fetchall()
    out = []
    for path, number, raw in rows:
        name, kind, room = files.get(path, ("", "", None))
        try:
            parsed = rooms.parse_text(raw, rooms.get(room) if room else None)
            hand = parsed[0][0]
            hand.number = number
            rec = R.record_for(hand, path, name, kind)
        except Exception:            # main illisible : on garde l'ancien record
            continue
        out.append((json.dumps(rec) if rec else None, path, number))
    with con:
        con.executemany("UPDATE hands SET record=? WHERE path=? AND number=?", out)
        con.execute("INSERT OR REPLACE INTO meta VALUES ('records', ?)", (RECORD_VERSION,))


def forget_folder(con, folder):
    """Retire de la base les mains d'un dossier qui n'est plus suivi."""
    with con:
        con.execute("DELETE FROM hands WHERE path IN (SELECT path FROM files WHERE folder=?)", (folder,))
        con.execute("DELETE FROM files WHERE folder=?", (folder,))
        con.execute("DELETE FROM meta WHERE key=?", ("refreshed:" + folder,))


def folders_of(src):
    """Dossier, liste de dossiers ou liste de (salle, dossier) -> liste de dossiers."""
    if isinstance(src, str):
        return [src]
    return [x[1] if isinstance(x, (tuple, list)) else x for x in src]


def folder_filter(src, col="folder"):
    """(condition SQL, arguments) pour « col est l'un des dossiers de src »."""
    fs = folders_of(src)
    return f"{col} IN ({','.join('?' * len(fs)) or 'NULL'})", fs


def _signature(t):
    smtime = os.path.getmtime(t["summary_path"]) if t["summary_path"] else 0.0
    size = t["size"] if "size" in t else os.path.getsize(t["path"])    # PokerStars : fichier virtuel (un tournoi)
    return (t["mtime"], size, smtime)


def refresh(con, folder, progress=None, should_stop=None, room=None):
    """Met la base à jour pour un dossier (room : nom de la salle, détectée si absent). Renvoie dict(new_files,
    updated_files, removed_files, new_hands, changed_paths)."""
    stats = {"new_files": 0, "updated_files": 0, "removed_files": 0, "new_hands": 0, "changed_paths": []}
    if not folder or not os.path.isdir(folder):
        return stats
    known = {p: (m, s, sm, n) for p, m, s, sm, n in
             con.execute("SELECT path, mtime, size, smtime, n_hands FROM files WHERE folder=?", (folder,))}
    rm = rooms.get(room) if room else rooms.for_folder(folder)
    current = rm.list_files(folder)
    todo = []
    for t in current:
        sig = _signature(t)
        old = known.get(t["path"])
        if old is None or tuple(old[:3]) != sig:
            todo.append((t, sig, old))
    for k, (t, sig, old) in enumerate(todo):
        if should_stop and should_stop():
            break
        summary = rm.parse_summary(t["summary_path"]) if t["summary_path"] else {}
        kind = rm.tournament_kind(t, summary)
        try:
            parsed = rooms.parse_text(rm.read_text(t), rm)
        except OSError:
            continue
        rows = []
        for hand, raw in parsed:
            spot = pushfold_spot(hand)
            rec = R.record_for(hand, t["path"], t["name"], kind, spot)
            pos = positions(hand)
            steps = replay_steps(hand)
            net = (steps[-1]["players"][hand.hero]["stack"] - hand.seat_of(hand.hero)["stack"]) if hand.hero else 0
            st = hand_stats(hand, steps)
            rows.append((t["path"], hand.number, hand.hand_id, hand.date, hand.level, hand.sb, hand.bb, hand.ante,
                         " ".join(hand.hero_cards), next((p for p, n in pos.items() if n == hand.hero), ""),
                         net, spot["node"] if spot else None,
                         json.dumps(rec) if rec else None, json.dumps(st) if st else None, raw))
        with con:                                     # une transaction par fichier
            con.execute("DELETE FROM hands WHERE path=?", (t["path"],))
            con.executemany("INSERT INTO hands VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            con.execute("INSERT OR REPLACE INTO files (path, folder, file, date, name, tid, kind, summary, mtime, size, "
                        "smtime, n_hands, last_hand, room) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (t["path"], folder, t["file"], t["date"], t["name"], t["id"], kind, json.dumps(summary),
                         sig[0], sig[1], sig[2], len(rows), parsed[-1][0].date if parsed else "", rm.NAME))
        if old is None:
            stats["new_files"] += 1
            stats["new_hands"] += len(rows)
        else:
            stats["updated_files"] += 1
            stats["new_hands"] += max(0, len(rows) - (old[3] or 0))
        stats["changed_paths"].append(t["path"])
        if progress:
            progress(k + 1, len(todo))
    present = {t["path"] for t in current}
    gone = [p for p in known if p not in present]
    if gone:
        with con:
            for p in gone:
                con.execute("DELETE FROM hands WHERE path=?", (p,))
                con.execute("DELETE FROM files WHERE path=?", (p,))
        stats["removed_files"] = len(gone)
        stats["changed_paths"] += gone
    with con:
        con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", ("refreshed:" + folder, str(time.time())))
    return stats


# --------------------------------------------------------------------------------------
# Lecture
# --------------------------------------------------------------------------------------
def tournaments(con, folder):
    """Fichiers du dossier, du plus récent au plus ancien : dicts (path, file, date, name, id, kind, summary, n_hands)."""
    out = []
    for path, file, date, name, tid, kind, summary, mtime, n in con.execute(
            "SELECT path, file, date, name, tid, kind, summary, mtime, n_hands FROM files WHERE folder=? "
            "ORDER BY date DESC, mtime DESC", (folder,)):
        out.append({"path": path, "file": file, "date": date, "name": name, "id": tid, "kind": kind,
                    "summary": json.loads(summary or "{}"), "mtime": mtime, "n_hands": n})
    return out


def hand_rows(con, path):
    """Mains d'un fichier, dans l'ordre : dicts (number, level, sb, bb, ante, cards, pos, net, pf_node, raw)."""
    cols = ("number", "level", "sb", "bb", "ante", "cards", "pos", "net", "pf_node", "raw")
    return [dict(zip(cols, r)) for r in con.execute(
        f"SELECT {', '.join(cols)} FROM hands WHERE path=? ORDER BY number", (path,))]


def load_hand(row):
    """Reconstruit la main (objet Hand) depuis une ligne de hand_rows."""
    hand = parse_hand(row["raw"].split("\n"))
    hand.number = row["number"]
    return hand


def review_records(con, src):
    """Situations « premier à parler » du héros (comme pf_review.collect_records, mais depuis la base)."""
    out = []
    cond, args = folder_filter(src, "f.folder")
    for (rec,) in con.execute("SELECT h.record FROM hands h JOIN files f ON f.path = h.path "
                              f"WHERE {cond} AND h.record IS NOT NULL", args):
        r = json.loads(rec)
        r["key"] = R.key_from_json(r["key"])
        out.append(r)
    return out


def counts(con, src):
    """(fichiers, mains, date de la dernière mise à jour la plus ancienne des sources)."""
    cond, args = folder_filter(src)
    n_files, n_hands = con.execute(f"SELECT COUNT(*), COALESCE(SUM(n_hands), 0) FROM files WHERE {cond}",
                                   args).fetchone()
    times = []
    for f in folders_of(src):
        row = con.execute("SELECT value FROM meta WHERE key=?", ("refreshed:" + f,)).fetchone()
        times.append(float(row[0]) if row else None)
    return n_files, n_hands, (None if not times or None in times else min(times))
