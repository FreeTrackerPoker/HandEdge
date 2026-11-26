"""
Statistiques du héros (sans Qt, testable) : préflop par position (VPIP, PFR, 3-bet, vol, fold face au vol,
abattage, BB/100) et résultats financiers par type / format de tournoi (ROI, ITM, primes).

Les stats de chaque main sont calculées une fois (hand_stats) et gardées dans la base SQLite (colonne stats).
"""
import json
import re
import time

from hand_history import positions, replay_steps

AGGR = ("bet", "raise")
VOLUNTARY = ("call", "bet", "raise")
PERIODS = {"all": "Toute la période", "year": "Cette année", "365": "12 derniers mois",
           "90": "3 derniers mois", "30": "30 derniers jours"}
TABLE_SIZES = {"": "Toutes tables", "2": "Heads-up (2 joueurs)", "3": "3 joueurs", "4+": "4 joueurs et plus"}
POS_ORDER = ["UTG", "UTG+1", "MP", "CO", "BTN", "SB", "BB"]


# --------------------------------------------------------------------------------------
# Une main
# --------------------------------------------------------------------------------------
def position_labels(hand):
    """Nom -> position (BTN, SB, BB, CO, MP, UTG…). En heads-up, le bouton est le SB."""
    pos = positions(hand)
    labels = {name: p for p, name in pos.items()}
    if len(hand.seats) <= 3:
        return labels
    seats = sorted(hand.seats, key=lambda s: s["seat"])
    btn_i = next((i for i, s in enumerate(seats) if s["seat"] == hand.button), 0)
    ring = [s["name"] for s in seats[btn_i:] + seats[:btn_i]]      # du bouton dans le sens du jeu
    labels.setdefault(ring[0], "BTN")
    others = [n for n in ring if n not in labels]                    # entre le BB et le bouton, dans l'ordre de parole
    # le premier à parler est UTG, le dernier avant le bouton CO, l'avant-dernier MP, ceux du milieu UTG+1
    # (6 joueurs : UTG, MP, CO ; 5 joueurs : UTG, CO ; 4 joueurs : CO)
    for k, n in enumerate(others):
        last = len(others) - 1 - k
        labels[n] = "CO" if last == 0 else "UTG" if k == 0 else "MP" if last == 1 else "UTG+1"
    return labels


def hand_stats(hand, steps=None):
    """Statistiques du héros pour une main (dict de compteurs 0/1 + gains), ou None sans héros."""
    hero = hand.hero
    if not hero or hand.bb <= 0:
        return None
    labels = position_labels(hand)
    pos = labels.get(hero, "")
    n = len(hand.seats)
    pre = [e for e in hand.events if e.street == "PREFLOP" and e.kind in ("fold", "check", "call", "bet", "raise")]
    mine = [i for i, e in enumerate(pre) if e.player == hero]
    st = {"n": n, "pos": pos, "vpip_o": 0, "vpip": 0, "pfr": 0, "tb_o": 0, "tb": 0, "st_o": 0, "st": 0,
          "fs_o": 0, "fs": 0, "sf": 0, "sd": 0, "wsd": 0}
    if mine:                                       # une marche (tout le monde se couche avant le BB) ne compte pas
        st["vpip_o"] = 1
        st["vpip"] = int(any(pre[i].kind in VOLUNTARY for i in mine))
        st["pfr"] = int(any(pre[i].kind in AGGR for i in mine))
        first = mine[0]
        before = pre[:first]
        # vol : premier à ouvrir depuis le CO, le bouton ou le SB (tout le monde s'est couché avant)
        steal_pos = {"CO", "BTN", "SB"} if n >= 4 else {"BTN", "SB"}
        if pos in steal_pos and all(e.kind == "fold" for e in before):
            st["st_o"] = 1
            st["st"] = int(pre[first].kind in AGGR)
        # fold au BB face à un vol : une seule relance, venant d'une position de vol, avec des folds avant et après
        if pos == "BB":
            raises = [e for e in before if e.kind in AGGR]
            if len(raises) == 1 and all(e.kind == "fold" for e in before if e is not raises[0]) \
                    and labels.get(raises[0].player) in steal_pos:
                st["fs_o"] = 1
                st["fs"] = int(pre[first].kind == "fold")
        # 3-bet : le héros fait face à exactement une relance (d'un autre joueur)
        for i in mine:
            raises = [e for e in pre[:i] if e.kind in AGGR]
            if len(raises) == 1 and raises[0].player != hero:
                st["tb_o"] = 1
                st["tb"] = int(pre[i].kind in AGGR)
                break
            if len(raises) > 1:
                break
    steps = steps or replay_steps(hand)
    final = steps[-1]["players"][hero]
    start = hand.seat_of(hero)["stack"]
    folded_pre = any(e.player == hero and e.kind == "fold" for e in pre)
    has_flop = any(e.kind == "board" and e.street == "FLOP" for e in hand.events)
    st["sf"] = int(has_flop and not folded_pre)
    live = [p for p in steps[-1]["players"].values() if not p["folded"]]
    showdown = any(e.kind == "show" for e in hand.events) and len(live) >= 2
    st["sd"] = int(showdown and not final["folded"] and st["sf"])
    st["wsd"] = int(st["sd"] and final["won"] > 0)
    st["net_bb"] = (final["stack"] - start) / hand.bb
    return st


# --------------------------------------------------------------------------------------
# Résumés de tournoi
# --------------------------------------------------------------------------------------
# Montants des résumés Winamax (l'onglet Stats de l'application Qt ne gère que Winamax)
from rooms.winamax import money as _money, tournament_money  # noqa: E402,F401


# --------------------------------------------------------------------------------------
# Regroupements
# --------------------------------------------------------------------------------------
def period_start(period):
    """Date de début (AAAA-MM-JJ) d'une période, ou '' pour toute la période."""
    now = time.time()
    if period == "year":
        return time.strftime("%Y-01-01")
    if period in ("365", "90", "30"):
        return time.strftime("%Y-%m-%d", time.localtime(now - int(period) * 86400))
    return ""


def size_ok(n, size):
    return not size or (size == "4+" and n >= 4) or str(n) == size


def preflop_table(con, folder, kind="", period="all", size=""):
    """Stats préflop par position (+ ligne Total). Renvoie (lignes, ordre des positions)."""
    start = period_start(period).replace("-", "/")
    q = ("SELECT h.stats FROM hands h JOIN files f ON f.path = h.path WHERE f.folder=? AND h.stats IS NOT NULL"
         + (" AND f.kind=?" if kind else "") + (" AND h.date >= ?" if start else ""))
    args = [folder] + ([kind] if kind else []) + ([start] if start else [])
    agg = {}
    for (js,) in con.execute(q, args):
        st = json.loads(js)
        if not size_ok(st["n"], size):
            continue
        pos = st["pos"] or "?"
        if st["n"] == 2:
            pos += " (HU)"
        for key in (pos, "Total"):
            a = agg.setdefault(key, {"hands": 0, "net_bb": 0.0})
            a["hands"] += 1
            a["net_bb"] += st["net_bb"]
            for k in ("vpip_o", "vpip", "pfr", "tb_o", "tb", "st_o", "st", "fs_o", "fs", "sf", "sd", "wsd"):
                a[k] = a.get(k, 0) + st[k]

    def rank(p):
        base = p.replace(" (HU)", "")
        return (p.endswith("(HU)"), POS_ORDER.index(base) if base in POS_ORDER else 99, p)

    order = sorted((p for p in agg if p != "Total"), key=rank) + (["Total"] if "Total" in agg else [])
    return agg, order


def ratio(a, b):
    return a / b if b else None


def results_tree(con, folder, kind="", period="all"):
    """Résultats par type puis par format (nom du tournoi) : dict type -> {total, formats: {nom: stats}}."""
    start = period_start(period)
    q = ("SELECT kind, name, summary, path FROM files WHERE folder=?" + (" AND kind=?" if kind else "")
         + (" AND date >= ?" if start else ""))
    args = [folder] + ([kind] if kind else []) + ([start] if start else [])
    tree = {}

    def add(d, m):
        d["n"] += 1
        d["buyin"] += m["buyin"]
        d["prize"] += m["prize"]
        d["bounty"] += m["bounty"]
        d["itm"] += int(m["prize"] > 0)
        if m["place"]:
            d["places"].append(m["place"])

    blank = lambda: {"n": 0, "buyin": 0.0, "prize": 0.0, "bounty": 0.0, "itm": 0, "places": []}  # noqa: E731
    cash_paths = []
    for k, name, summary, path in con.execute(q, args):
        if k == "cash":
            cash_paths.append((name, path))
            continue
        m = tournament_money(json.loads(summary or "{}"))
        node = tree.setdefault(k, {"total": blank(), "formats": {}})
        add(node["total"], m)
        add(node["formats"].setdefault(name, blank()), m)
    for name, path in cash_paths:                  # cash game : gains = jetons gagnés (déjà en €)
        net = con.execute("SELECT COALESCE(SUM(net), 0), COUNT(*) FROM hands WHERE path=?", (path,)).fetchone()
        node = tree.setdefault("cash", {"total": blank(), "formats": {}})
        for d in (node["total"], node["formats"].setdefault(name, blank())):
            d["n"] += 1
            d["prize"] += net[0]
            d.setdefault("hands", 0)
            d["hands"] += net[1]
    return tree
