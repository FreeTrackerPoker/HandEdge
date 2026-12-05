"""
Données du tracker web (sans Qt, testable) : liste des tournois avec leurs montants, et série main par main
des gains en BB. Les regroupements et filtres sont faits côté navigateur (web/agg.js).
"""
import datetime
import json
import os
import re
import sqlite3
import zlib

import paths
import rooms
from hand_db import folder_filter
from hand_history import parse_hand, replay_steps

_cache = {}           # chemin -> (signature, résultat) : évite de relire résumés et mains à chaque reconstruction
# ... gardé aussi sur le disque d'un lancement à l'autre (sinon ~2 s au démarrage à relire résumés et fichiers PokerStars)
LIST_CACHE_PATH = paths.data("tracker_list_cache.pkl")
_list_cache_state = {"loaded": False, "dirty": False}


def _code_key():
    """Empreinte du code qui calcule les résultats (ce module et les salles) : le cache disque est jeté dès que ce
    code change (correction d'un lecteur de résumés…). Application compilée sans les sources : numéro de version."""
    import hashlib
    import version
    h = hashlib.sha1(version.VERSION.encode())
    here = os.path.dirname(os.path.abspath(__file__))
    for f in [os.path.abspath(__file__)] + sorted(glob_rooms(here)):
        try:
            with open(f, "rb") as fh:
                h.update(fh.read())
        except OSError:
            pass
    return h.hexdigest()


def glob_rooms(here):
    import glob
    return glob.glob(os.path.join(here, "rooms", "*.py"))


def _load_list_cache():
    import pickle
    _list_cache_state["loaded"] = True
    try:
        with open(LIST_CACHE_PATH, "rb") as f:
            key, data = pickle.load(f)
        if key == _code_key():
            for path, entry in data.items():
                _cache.setdefault(path, entry)
    except (OSError, EOFError, ValueError, TypeError, pickle.UnpicklingError, AttributeError, ImportError):
        pass


def _save_list_cache(seen):
    import pickle
    data = {p: _cache[p] for p in seen if p in _cache}
    tmp = LIST_CACHE_PATH + ".tmp"
    try:
        with open(tmp, "wb") as f:
            pickle.dump((_code_key(), data), f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, LIST_CACHE_PATH)
        _list_cache_state["dirty"] = False
    except OSError:
        pass


def default_sources(con=None):
    """Sources d'historiques trouvées sur la machine : [(salle, dossier)]."""
    return rooms.find_sources()


def stack_resets(con, path, room):
    """(nombre de fois où le stack du héros repart de 0 = ré-entrées vues dans les mains, buy-in de l'en-tête,
    part des frais dans ce buy-in)."""
    resets, prev_end, buyin, fee = 0, None, 0.0, 0.0
    for net, raw in con.execute("SELECT net, raw FROM hands WHERE path=? ORDER BY number", (path,)):
        if not buyin:
            first = raw[:300].split("\n", 1)[0]
            buyin = room.header_buyin(first)
            fee = room.header_fee_share(first) if hasattr(room, "header_fee_share") else 0.0
        hero = re.search(r"^Dealt to (.+?) \[", raw, re.M)
        seat = hero and re.search(r"^Seat \d+: " + re.escape(hero.group(1)) + r" \(([\d.]+)", raw, re.M)
        if not seat:
            prev_end = None
            continue
        stack = float(seat.group(1))
        if prev_end is not None and prev_end <= 0 < stack:
            resets += 1
        prev_end = stack + (net or 0)
    return resets, buyin, fee


def missing_summary(con, path, room):
    """Tournoi sans fichier résumé (fréquent en Trident Space KO) : buy-in lu dans l'en-tête de la dernière main,
    et 'bust' si le héros n'a plus de jetons à la fin, sinon 'unknown' (résultat inconnu, gain compté 0).
    Renvoie (buy-in, statut, devise)."""
    row = con.execute("SELECT raw FROM hands WHERE path=? ORDER BY number DESC LIMIT 1", (path,)).fetchone()
    if not row:
        return 0.0, "unknown", ""
    lines = row[0].split("\n")
    buyin = room.header_buyin(lines[0])
    cur = room.header_currency(lines[0])
    try:
        hand = parse_hand(lines)
        left = replay_steps(hand)[-1]["players"][hand.hero]["stack"] if hand.hero else None
    except Exception:          # main illisible : on ne conclut rien
        left = None
    return buyin, ("bust" if left == 0 else "unknown"), cur


RAKE_RE = re.compile(r"\| Rake [^\d]*([\d.,]+)")
# lignes du déroulé seulement (« X collected 0.19€ from pot ») : PokerStars répète « collected » dans le résumé (« Seat 1: X … »)
COLLECT_RE = re.compile(r"^(?!Seat \d+: )(.+?) collected \D*([\d.,]+)\S* from ", re.M)


def _amount(v):
    """Montant écrit « 1,234.50 », « 0.05 » ou « 0,05 » -> float (virgule = décimales si suivie de 1 ou 2 chiffres)."""
    if "," in v and "." not in v and re.search(r",\d{1,2}$", v):
        return float(v.replace(",", "."))
    return float(v.replace(",", ""))


STAKES_RE = re.compile(r"\(([^()/]*\d[^()/]*)/([^()/]*\d[^()/]*)\)")


def hand_rake(raw):
    """Rake payé par le héros sur une main de cash (€) : sur un pot qu'il gagne, le rake au prorata de sa part."""
    rk = RAKE_RE.search(raw)
    hero = rk and re.search(r"^Dealt to (.+?) \[", raw, re.M)
    if not hero:
        return 0.0
    won = [(n, _amount(v)) for n, v in COLLECT_RE.findall(raw)]
    all_won = sum(v for _, v in won)
    mine = sum(v for n, v in won if n == hero.group(1))
    return _amount(rk.group(1)) * mine / all_won if mine and all_won else 0.0


def cash_stakes(first_line):
    """Limites d'une table de cash d'après l'en-tête d'une main : (petite blinde, grosse blinde) ou None."""
    m = STAKES_RE.search(first_line)
    if not m:
        return None
    try:
        return [float(re.sub(r"[^\d.]", "", x.replace(",", "."))) for x in m.groups()]
    except ValueError:
        return None


CASH_GAP_MIN = 30      # même pause que les sessions (web/app.js : A.sessions(list, 30))


def cash_sittings(con, path, gap_min=CASH_GAP_MIN):
    """Winamax met toute une journée de cash à une table dans un seul fichier : on le découpe en assises dès qu'il y a
    plus de gap_min minutes sans main. Chaque assise : {start, end (UTC), hands, prize (€), net_bb}."""
    out, last = [], None
    for d, net, bb, raw in con.execute("SELECT date, net, json_extract(stats, '$.net_bb'), raw FROM hands WHERE path=? "
                                       "ORDER BY date, number", (path,)):
        if not d:
            continue
        d = d.replace("/", "-")
        t = datetime.datetime.strptime(d[:19], "%Y-%m-%d %H:%M:%S")
        if last is None or (t - last).total_seconds() > gap_min * 60:
            out.append({"start": d, "end": d, "hands": 0, "prize": 0.0, "net_bb": 0.0, "fee": 0.0})
        cur = out[-1]
        cur["end"] = d
        cur["hands"] += 1
        cur["prize"] += net or 0.0
        cur["net_bb"] += bb or 0.0
        cur["fee"] += hand_rake(raw or "")
        last = t
    for x in out:
        x["prize"], x["net_bb"], x["fee"] = round(x["prize"], 2), round(x["net_bb"], 4), round(x["fee"], 4)
    return out


def tournament_list(con, src):
    """Tous les fichiers (tournois + parties cash) du dossier, du plus ancien au plus récent.

    Chaque élément : id (index), path, name, kind, date (AAAA-MM-JJ, date du fichier), start / end (première et
    dernière main, heure UTC), buyin, prize, bounty (€), place, players, hands, net_bb, speed, type.
    status : 'ok', 'bust' (pas de résumé, éliminé) ou 'unknown' (pas de résumé, encore des jetons à la fin).
    entries : nombre d'entrées du héros (ses ré-entrées comprises) = max(résumés dans le fichier, remises à zéro du stack + 1) ;
    field / field_exact : nombre total d'entrées du tournoi, tous joueurs (voir rooms.winamax.field_entries), MTT seulement ;
    room : salle d'origine. src : dossier, liste de dossiers ou liste de (salle, dossier).
    buyin / prize / bounty sont la somme sur toutes les entrées.
    Pour le cash, prize = somme des gains des mains (déjà en €) et buyin = 0, comme l'onglet Stats.
    """
    if not _list_cache_state["loaded"]:
        _load_list_cache()
    seen = []
    cond, args = folder_filter(src, "f.folder")
    agg = {p: (n, s or 0.0, eur or 0.0, d0, d1) for p, n, s, eur, d0, d1 in con.execute(
        "SELECT h.path, COUNT(*), SUM(json_extract(h.stats, '$.net_bb')), SUM(h.net), MIN(h.date), MAX(h.date) "
        f"FROM hands h JOIN files f ON f.path = h.path WHERE {cond} GROUP BY h.path", args)}
    rows = []
    cond, args = folder_filter(src)
    for path, name, kind, date, mtime, smtime, n_files, room_name in con.execute(
            f"SELECT path, name, kind, date, mtime, smtime, n_hands, room FROM files WHERE {cond}", args):
        room = rooms.get(room_name)
        n, net_bb, net_eur, d0, d1 = agg.get(path, (0, 0.0, 0.0, "", ""))
        seen.append(path)
        status, entries, played, speed, ttype, currency = "ok", 1, 0, "", "", "EUR"
        field, field_exact = None, False
        parts = None
        if kind == "cash":
            m = {"buyin": 0.0, "prize": net_eur, "bounty": 0.0, "place": None, "players": None}
            sig = ("cash", mtime, n_files)
            if _cache.get(path, (None,))[0] != sig:
                first = con.execute("SELECT substr(raw, 1, 300) FROM hands WHERE path=? LIMIT 1", (path,)).fetchone()
                _cache[path] = (sig, (cash_sittings(con, path), cash_stakes(first[0].split("\n", 1)[0]) if first else None))
                _list_cache_state["dirty"] = True
            parts, stakes = _cache[path][1]
            m["fee"] = sum(x["fee"] for x in parts)
            if room.NAME != "winamax":                 # devise de la table (Winamax : toujours l'euro)
                first = con.execute("SELECT substr(raw, 1, 300) FROM hands WHERE path=? LIMIT 1", (path,)).fetchone()
                currency = room.header_currency(first[0].split("\n", 1)[0]) if first else ""
        else:
            sig = (mtime, smtime, n_files)
            if _cache.get(path, (None,))[0] != sig:
                raws = lambda p=path: [r for (r,) in con.execute(              # noqa: E731
                    "SELECT raw FROM hands WHERE path=? ORDER BY number", (p,))]
                blocks = room.results(path, kind, raws)    # une entrée par bloc de résumé, format commun
                resets, hdr_buyin, hdr_fee = stack_resets(con, path, room)
                miss = missing_summary(con, path, room) if not blocks else None
                _cache[path] = (sig, (blocks, resets, hdr_buyin, hdr_fee, miss))
                _list_cache_state["dirty"] = True
            blocks, resets, hdr_buyin, hdr_fee, miss = _cache[path][1]
            covered = sum(b.get("entries", 1) for b in blocks)        # entrées déjà comptées par les résumés
            entries = max(covered, resets + 1)
            if blocks:
                m = dict(blocks[-1])                   # place finale = dernier résumé (dernière entrée)
                for k in ("buyin", "prize", "bounty"):
                    m[k] = sum(x[k] for x in blocks)
                m["fee"] = sum(x.get("fee", x["buyin"] * hdr_fee) for x in blocks)
                m["buyin"] += (entries - covered) * hdr_buyin           # ré-entrée sans résumé
                m["fee"] += (entries - covered) * hdr_buyin * hdr_fee
                currency = m.get("currency", "EUR")
                played = sum(b["played"] for b in blocks)
                speed, ttype = m["speed"], m["type"]
                field, field_exact = m["field"], m["field_exact"]
            else:
                status = miss[1]
                currency = miss[2]
                m = {"buyin": (miss[0] or hdr_buyin) * entries, "prize": 0.0, "bounty": 0.0, "place": None,
                     "players": None}
                m["fee"] = m["buyin"] * hdr_fee
        rows.append({
            "path": path, "name": name, "kind": kind, "date": date,
            "start": (d0 or "").replace("/", "-"), "end": (d1 or "").replace("/", "-"),
            "buyin": round(m["buyin"], 2), "fee": round(m.get("fee", 0.0), 4), "prize": round(m["prize"], 2), "bounty": round(m["bounty"], 2),
            "place": m["place"], "players": m["players"], "hands": n, "net_bb": round(net_bb, 4),
            "speed": speed, "type": ttype, "status": status, "entries": entries, "played": played, "_mtime": mtime,
            "field": field, "field_exact": field_exact, "room": room.NAME, "currency": currency,
        })
        if kind == "cash":
            rows[-1]["stakes"] = stakes
        if parts and len(parts) > 1:
            rows[-1]["parts"] = parts
    if _list_cache_state["dirty"]:
        _save_list_cache(seen)
    rows.sort(key=lambda r: (r["start"] or r["date"] + " 99", r["_mtime"]))
    for i, r in enumerate(rows):
        r["id"] = i
        del r["_mtime"]
    return rows


def hand_series(con, src, tournaments, hids=None):
    """Gains en BB de chaque main, dans l'ordre chronologique : {"t": [id tournoi...], "bb": [gain...]}.
    Si hids est une liste, on y ajoute l'identifiant de la main donné par la salle (même ordre)."""
    ids = {t["path"]: t["id"] for t in tournaments}
    t_out, bb_out = [], []
    cond, args = folder_filter(src, "f.folder")
    for path, net_bb, hid in con.execute(
            "SELECT h.path, json_extract(h.stats, '$.net_bb'), h.hand_id FROM hands h JOIN files f ON f.path = h.path "
            f"WHERE {cond} AND h.stats IS NOT NULL ORDER BY h.date, h.path, h.number", args):
        if path in ids:
            t_out.append(ids[path])
            bb_out.append(round(net_bb or 0.0, 4))   # 4 décimales : à 2, les .xx5 biaisent le cumul
            if hids is not None:
                hids.append(hid)
    return {"t": t_out, "bb": bb_out}


ACT_CODE = {"fold": "F", "check": "X", "call": "C", "bet": "B", "raise": "R"}


def tournament_detail(con, path):
    """Mains d'un fichier pour la fiche tournoi, dans l'ordre : stack du héros avant la main, cartes, position,
    actions du héros par tour (F/X/C/B/R, '+' = tapis), board, gain. Plus les stats préflop du tournoi."""
    from stats import position_labels
    rows = con.execute("SELECT number, date, level, sb, bb, ante, net, stats, raw FROM hands WHERE path=? "
                       "ORDER BY number", (path,)).fetchall()
    hands, tot = [], {"vpip_o": 0, "vpip": 0, "pfr": 0, "sd": 0, "wsd": 0}
    for number, date, level, sb, bb, ante, net, st, raw in rows:
        try:
            h = parse_hand(raw.split("\n"))
        except Exception:
            continue
        st = json.loads(st) if st else {}
        for k in tot:
            tot[k] += st.get(k, 0)
        hero = h.hero
        acts = {}
        for e in h.events:
            if e.player == hero and e.kind in ACT_CODE:
                acts.setdefault(e.street, "")
                acts[e.street] += ACT_CODE[e.kind] + ("+" if e.allin else "")
        seat = h.seat_of(hero) if hero else {"stack": 0}
        hands.append({
            "n": number, "time": (date or "").replace("/", "-"), "level": level, "sb": sb, "bb": bb, "ante": ante,
            "players": len(h.seats), "pos": position_labels(h).get(hero, "") if hero else "",
            "cards": list(h.hero_cards), "stack": seat["stack"], "net": net,
            "net_bb": round(st.get("net_bb", net / bb if bb else 0), 2),
            "acts": [acts.get(s, "") for s in ("PREFLOP", "FLOP", "TURN", "RIVER")],
            "board": list(h.board), "sd": st.get("sd", 0),
        })
    return {"hands": hands, "stats": tot}


def hand_text(con, path, number):
    row = con.execute("SELECT raw FROM hands WHERE path=? AND number=?", (path, number)).fetchone()
    return row[0] if row else ""


# --------------------------------------------------------------------------------------
# Index de toutes les mains (recherche, replayer) — cache disque par fichier
# --------------------------------------------------------------------------------------
INDEX_PATH = paths.data("tracker_cache.pkl")
INDEX_VERSION = "3"   # 3 : noms des positions UTG/MP corrigés
INDEX_COLS = ["t", "n", "time", "hid", "cards", "hc", "pos", "players", "stack_bb", "eff_bb", "net_bb",
              "pfx", "pf", "post", "allin", "sd", "board",
              "vo", "v", "p", "tbo", "tb", "sto", "st", "fso", "fs", "sf", "wsd"]     # compteurs préflop (stats.hand_stats)
STAT_KEYS = ("vpip_o", "vpip", "pfr", "tb_o", "tb", "st_o", "st", "fs_o", "fs", "sf", "wsd")


def preflop_decision(h):
    """Première décision préflop du héros : (catégorie, codes de toutes ses actions préflop).
    Catégories : Walk, Fold, Check, Limp, Open, Open tapis, Call, Call tapis, Relance, Relance tapis."""
    pre = [e for e in h.events if e.street == "PREFLOP" and e.kind in ACT_CODE]
    codes = "".join(ACT_CODE[e.kind] + ("+" if e.allin else "") for e in pre if e.player == h.hero)
    first = next((i for i, e in enumerate(pre) if e.player == h.hero), None)
    if first is None:
        return "Walk", codes
    e = pre[first]
    raised = any(x.kind in ("raise", "bet") for x in pre[:first])
    if e.kind == "fold":
        return "Fold", codes
    if e.kind == "check":
        return "Check", codes
    if e.kind == "call":
        if not raised:
            return "Limp", codes
        return ("Call tapis" if e.allin else "Call"), codes
    if not raised:
        return ("Open tapis" if e.allin else "Open"), codes
    return ("Relance tapis" if e.allin else "Relance"), codes


def _index_file(con, path, tid):
    from hand_history import hand_class
    from stats import position_labels
    out = []
    for number, date, net, st, raw in con.execute(
            "SELECT number, date, net, stats, raw FROM hands WHERE path=? ORDER BY number", (path,)):
        try:
            h = parse_hand(raw.split("\n"))
        except Exception:
            h = None
        if not h or not h.hero or h.bb <= 0:
            continue
        st = json.loads(st) if st else {}
        hero_stack = h.seat_of(h.hero)["stack"]
        others = [s["stack"] for s in h.seats if s["name"] != h.hero]
        pfx, pf = preflop_decision(h)
        post, allin = [], ""
        for street in ("PREFLOP", "FLOP", "TURN", "RIVER"):
            acts = [e for e in h.events if e.street == street and e.player == h.hero and e.kind in ACT_CODE]
            if street != "PREFLOP":
                post.append("".join(ACT_CODE[e.kind] + ("+" if e.allin else "") for e in acts))
            if not allin and any(e.allin for e in acts):
                allin = street
        try:
            hc = hand_class(h.hero_cards)[0] if len(h.hero_cards) == 2 else ""
        except Exception:
            hc = ""
        out.append([tid, number, (date or "").replace("/", "-"), h.hand_id, "".join(h.hero_cards), hc,
                    position_labels(h).get(h.hero, ""), len(h.seats), round(hero_stack / h.bb, 1),
                    round(min(hero_stack, max(others or [0])) / h.bb, 1),
                    round(st.get("net_bb", (net or 0) / h.bb), 4), pfx, pf, "/".join(post).rstrip("/"),
                    allin, int(st.get("sd", 0)), len(h.board)] + [int(st.get(k, 0)) for k in STAT_KEYS])
    return out


def hand_index(con, src, tournaments, progress=None):
    """Toutes les mains du héros (une liste par colonne INDEX_COLS), avec cache disque par fichier."""
    import pickle
    try:
        with open(INDEX_PATH, "rb") as f:
            cache = pickle.load(f)
        if cache.get("version") != INDEX_VERSION:
            cache = {"version": INDEX_VERSION, "files": {}}
    except (OSError, EOFError, pickle.UnpicklingError, AttributeError):
        cache = {"version": INDEX_VERSION, "files": {}}
    cond, args = folder_filter(src)
    sigs = {p: (m, n) for p, m, n in con.execute(f"SELECT path, mtime, n_hands FROM files WHERE {cond}", args)}
    rows, dirty = [], False
    for k, t in enumerate(tournaments):
        path = t["path"]
        entry = cache["files"].get(path)
        if not entry or entry[0] != sigs.get(path):
            entry = (sigs.get(path), _index_file(con, path, 0))
            cache["files"][path] = entry
            dirty = True
            if progress:
                progress(k + 1, len(tournaments))
        for r in entry[1]:
            r = list(r)
            r[0] = t["id"]
            rows.append(r)
    for p in [p for p in cache["files"] if p not in sigs]:
        del cache["files"][p]
        dirty = True
    if dirty:
        tmp = INDEX_PATH + ".tmp"
        with open(tmp, "wb") as f:
            pickle.dump(cache, f, protocol=pickle.HIGHEST_PROTOCOL)
        os.replace(tmp, INDEX_PATH)
    rows.sort(key=lambda r: (r[2], r[0], r[1]))
    return {"cols": INDEX_COLS, "rows": rows}


def replay(con, path, number, equities=True):
    """Tout ce qu'il faut au replayer web pour une main : sièges, positions, états successifs.
    equities=False : sans les équités par étape (calcul de 50 à 150 ms quand des cartes sont montrées) : la page
    affiche la main tout de suite et les demande ensuite à part (replay_equities), seulement si on reste dessus."""
    from stats import position_labels
    row = con.execute("SELECT raw, net, date FROM hands WHERE path=? AND number=?", (path, number)).fetchone()
    if not row:
        return None
    h = parse_hand(row[0].split("\n"))
    steps = replay_steps(h)
    if equities:
        add_step_equities(steps)
    return {"hero": h.hero, "hid": h.hand_id, "seats": h.seats, "button": h.button, "max_seats": h.max_seats,
            "sb": h.sb, "bb": h.bb, "ante": h.ante, "level": h.level, "table": h.table, "board": h.board,
            "time": (row[2] or "").replace("/", "-"), "net": row[1], "positions": position_labels(h),
            "cards": h.hero_cards, "steps": steps, "raw": row[0]}


_EQ_CACHE = {}          # (chemin, n° de main) -> équités par étape (les mains ne changent pas : gardées en mémoire)


def replay_equities(con, path, number):
    """Équités par étape du replayer : liste alignée sur les étapes de replay() (None = pas d'équité à cette étape)."""
    key = (path, number)
    if key not in _EQ_CACHE:
        r = replay(con, path, number, equities=False)
        if not r:
            return None
        add_step_equities(r["steps"])
        if len(_EQ_CACHE) > 2000:
            _EQ_CACHE.clear()
        _EQ_CACHE[key] = [st.get("eq") for st in r["steps"]]
    return _EQ_CACHE[key]


def add_step_equities(steps):
    """Ajoute à chaque étape step["eq"] = {joueur: équité} quand toutes les mains encore en jeu sont connues
    (montrées à un moment de la main), sur le board de l'étape. Rien sinon (une main inconnue fausserait le calcul)."""
    import equity as EQ
    known = {}
    for st in steps:
        for name, p in st["players"].items():
            if p.get("cards"):
                known[name] = p["cards"]
    memo = {}
    for st in steps:
        active = sorted(n for n, p in st["players"].items() if not p.get("folded"))
        if len(active) < 2 or any(n not in known for n in active):
            continue
        key = (tuple(active), tuple(st["board"]))
        if key not in memo:
            eq = EQ.equities([known[n] for n in active], st["board"])
            memo[key] = {n: round(float(e), 4) for n, e in zip(active, eq)}
        st["eq"] = memo[key]


# --------------------------------------------------------------------------------------
# Tags et notes (base séparée : jamais effacée quand hands.sqlite est reconstruite)
# --------------------------------------------------------------------------------------
USER_DB = paths.data("tracker_user.sqlite")


def user_db():
    con = sqlite3.connect(USER_DB, timeout=30)
    con.execute("CREATE TABLE IF NOT EXISTS notes (hid TEXT PRIMARY KEY, tags TEXT, note TEXT, updated REAL)")
    return con


def all_notes():
    con = user_db()
    try:
        return {hid: {"tags": json.loads(tags or "[]"), "note": note or ""}
                for hid, tags, note in con.execute("SELECT hid, tags, note FROM notes")}
    finally:
        con.close()


def save_note(hid, tags, note):
    import time
    tags = sorted({str(t).strip()[:40] for t in (tags or []) if str(t).strip()})
    note = (note or "").strip()[:5000]
    con = user_db()
    try:
        with con:
            if tags or note:
                con.execute("INSERT OR REPLACE INTO notes VALUES (?, ?, ?, ?)", (hid, json.dumps(tags), note, time.time()))
            else:
                con.execute("DELETE FROM notes WHERE hid=?", (hid,))
    finally:
        con.close()
    return {"tags": tags, "note": note}


# --------------------------------------------------------------------------------------
# All-in EV : gain « mérité » quand le tapis est payé avant la river et que les cartes sont connues
# --------------------------------------------------------------------------------------
EV_PATH = paths.data("tracker_ev.pkl")
EV_VERSION = "1"
EV_SAMPLES = 10000                    # tirages Monte-Carlo pour un tapis préflop (exact après le flop)


def allin_ev_hand(h):
    """None si la main n'est pas un tapis avec abattage avant la river ; sinon dict :
    ev (gain attendu - gain réel, jetons), eq (part de pot attendue du héros), street, contrib, won."""
    import equity as EQ
    if not h.hero:
        return None
    steps = replay_steps(h)
    final = steps[-1]["players"]
    active = [s["name"] for s in h.seats if not final[s["name"]]["folded"]]
    if h.hero not in active or len(active) < 2 or any(len(final[p]["cards"]) != 2 for p in active):
        return None
    vol = [i for i, e in enumerate(h.events) if e.kind in ("call", "bet", "raise", "check")]
    last = vol[-1] if vol else -1
    street = h.events[last].street if last >= 0 else "PREFLOP"
    if street in ("RIVER", "SHOWDOWN"):
        return None
    n_board = sum(len(e.cards) for e in h.events[:last + 1] if e.kind == "board") if last >= 0 else 0
    # état juste avant le premier encaissement : mises terminées
    k = next((i for i, st in enumerate(steps) if any(p["won"] > 0 for p in st["players"].values())), len(steps))
    before = steps[k - 1]["players"]
    if sum(1 for p in active if before[p]["stack"] > 1e-9) > 1:     # deux joueurs ont encore des jetons : pas un tapis
        return None
    names = [s["name"] for s in h.seats]
    init = {s["name"]: s["stack"] for s in h.seats}
    contrib = [init[p] - before[p]["stack"] for p in names]
    won = [final[p]["won"] for p in names]
    if abs(sum(contrib) + h.escape - sum(won)) > 0.01:             # pot non conservé (rake, cas bizarre) : on s'abstient
        return None
    exp = EQ.expected_winnings([final[p]["cards"] if p in active else None for p in names], h.board[:n_board],
                               contrib, [p in active for p in names], n_mc=EV_SAMPLES,
                               seed=zlib.crc32(h.hand_id.encode()))          # graine stable : résultats reproductibles
    i = names.index(h.hero)
    pot = sum(contrib)
    return {"ev": float(exp[i] - won[i]), "eq": float(exp[i] / pot) if pot else 0.0, "street": street,
            "players": len(active), "pot": float(pot)}


def allin_ev(con, src, tournaments, progress=None):
    """{hand_id: [écart EV en BB (attendu - réel), équité, tour du tapis, joueurs, pot en BB]} pour les tapis éligibles
    (tournois seulement : en cash le rake fausse le partage). Cache disque par fichier."""
    import pickle
    try:
        with open(EV_PATH, "rb") as f:
            cache = pickle.load(f)
        if cache.get("version") != EV_VERSION:
            raise ValueError
    except (OSError, EOFError, ValueError, pickle.UnpicklingError, AttributeError):
        cache = {"version": EV_VERSION, "files": {}}
    cond, args = folder_filter(src)
    sigs = {p: (m, n) for p, m, n in con.execute(f"SELECT path, mtime, n_hands FROM files WHERE {cond}", args)}
    todo = [t for t in tournaments if t["kind"] != "cash" and cache["files"].get(t["path"], (None,))[0] != sigs.get(t["path"])]
    if todo and progress:
        progress(0, len(todo))                                   # vrai calcul : la page l'annonce
    for k, t in enumerate(todo):
        res = {}
        for (raw,) in con.execute("SELECT raw FROM hands WHERE path=? AND raw LIKE '%all-in%' ORDER BY number", (t["path"],)):
            try:
                h = parse_hand(raw.split("\n"))
                r = allin_ev_hand(h) if h and h.bb > 0 else None
            except Exception:
                r = None
            if r:
                res[h.hand_id] = [round(r["ev"] / h.bb, 4), round(r["eq"], 4), r["street"], r["players"], round(r["pot"] / h.bb, 2)]
        cache["files"][t["path"]] = (sigs.get(t["path"]), res)
        if progress:
            progress(k + 1, len(todo))
        if (k + 1) % 100 == 0 or k + 1 == len(todo):           # sauvegarde régulière : rien n'est perdu si on quitte
            tmp = EV_PATH + ".tmp"
            with open(tmp, "wb") as f:
                pickle.dump(cache, f, protocol=pickle.HIGHEST_PROTOCOL)
            os.replace(tmp, EV_PATH)
    out = {}
    for t in tournaments:
        out.update(cache["files"].get(t["path"], (None, {}))[1])
    return out
