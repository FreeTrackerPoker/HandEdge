"""
Salle PokerStars : lecture des historiques de mains et des résumés de tournoi.

Mains : format PokerStars (« PokerStars Hand #… » ou l'ancien « PokerStars Game #… »), y compris quand elles ont été
exportées par un tracker (PokerTracker 4 regroupe plusieurs tournois par fichier). Seul le Hold'em est lu (pas le
6+ Hold'em, dont l'ordre des mains diffère). Les heures sont converties en UTC (heure ET entre crochets en priorité).

Un « fichier » du tracker = un tournoi (ou une table de cash game par jour) : les mains d'un même tournoi sont
regroupées même si elles sont réparties sur plusieurs fichiers du dossier. Son chemin est virtuel :
<dossier>/#T<numéro du tournoi> (ou #C<table>_<date> en cash).

Résumés : format PokerStars d'origine (« PokerStars Tournament #… », dossier TournSummary à côté de HandHistory ou
dans le même dossier) et exports PokerTracker 4 (« PokerTracker 4 Tournament Summary »). Sans résumé, la place et
les gains sont lus dans les mains (« … finished the tournament in 2nd place and received €1.00 »), et les bounties
gagnés aussi (« … wins €0.23 for eliminating … »).
"""
import glob
import os
import re
from datetime import datetime, timezone

from hand_model import Event, Hand, num

NAME = "pokerstars"
LABEL = "PokerStars"
# Emplacements habituels du dossier « HandHistory » (un sous-dossier par pseudo) ; PokerStars* couvre les
# variantes du logiciel (PokerStars, PokerStars.FR, PokerStarsFR, PokerStars.EU…).
# (motif, systèmes : "mac" / "win")
SEARCH_DIRS = (
    ("~/Library/Application Support/PokerStars*/HandHistory", "mac"),
    ("$LOCALAPPDATA/PokerStars*/HandHistory", "win"),
    ("C:/Program Files*/PokerStars*/HandHistory", "win"),                   # anciennes installations
)

RE_HEAD = re.compile(r"^PokerStars (?:Zoom )?(?:Hand|Game) #(?P<id>\d+):")
RE_TABLE = re.compile(r"^Table '(?P<name>[^']*)'(?: (?P<max>\d+)-max)?.*?Seat #(?P<button>\d+) is the button")
RE_SEAT = re.compile(r"^Seat (?P<seat>\d+): (?P<name>.*) \((?P<stack>[$€£]?[\d.,]+)(?: in chips)?"
                     r"(?:, (?P<bounty>[$€£]?[\d.,]+) bounty)?\)(?P<rest>.*)$")
RE_STREET = re.compile(r"^\*\*\* (?P<street>[A-Z ]+?) \*\*\*(?P<rest>.*)$")
RE_CARDS = re.compile(r"\[([^\]]*)\]")
RE_DATE = re.compile(r"(\d{4}/\d{1,2}/\d{1,2})\s*-?\s*(\d{1,2}:\d{2}:\d{2})\s*\(?([A-Z]{2,5})?\)?")
AMT = r"[$€£₹]?([\d.,]+)"
CURRENCIES = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR"}
TZ = {"ET": "America/New_York", "EST": "America/New_York", "EDT": "America/New_York",
      "CET": "Europe/Paris", "CEST": "Europe/Paris", "WET": "Europe/Lisbon", "WEST": "Europe/Lisbon",
      "EET": "Europe/Helsinki", "EEST": "Europe/Helsinki", "BST": "Europe/London", "MSK": "Europe/Moscow",
      "UTC": "UTC", "GMT": "UTC"}
ROMAN = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}


# --------------------------------------------------------------------------------------
# Outils
# --------------------------------------------------------------------------------------
def amount(s):
    """'€1,234.50' / '1500' -> nombre (sans devise ni séparateur de milliers)."""
    return num(re.sub(r"[^\d.]", "", s).strip(".") or "0")          # « €0.96. » en fin de phrase


def roman(s):
    if s.isdigit():
        return s
    total, prev = 0, 0
    for ch in reversed(s):
        v = ROMAN.get(ch, 0)
        total += -v if v < prev else v
        prev = max(prev, v)
    return str(total)


def to_utc(line):
    """Date d'une ligne PokerStars -> « AAAA/MM/JJ HH:MM:SS » en UTC (heure ET entre crochets en priorité)."""
    found = RE_DATE.findall(line)
    if not found:
        return ""
    pick = next((f for f in found if f[2] in ("ET", "EST", "EDT")), None) or next((f for f in found if f[2] in TZ), found[0])
    d, t, tz = pick
    dt = datetime.strptime(f"{d} {t}", "%Y/%m/%d %H:%M:%S")
    if tz in TZ:
        try:
            from zoneinfo import ZoneInfo
            dt = dt.replace(tzinfo=ZoneInfo(TZ[tz])).astimezone(timezone.utc)
        except Exception:                    # pas de base des fuseaux : on garde l'heure lue
            pass
    return dt.strftime("%Y/%m/%d %H:%M:%S")


def local_date(line):
    """Date du jour (AAAA-MM-JJ) telle qu'affichée en premier dans la ligne (heure du joueur)."""
    m = RE_DATE.search(line)
    if not m:
        return ""
    y, mo, d = m.group(1).split("/")
    return f"{y}-{int(mo):02d}-{int(d):02d}"


def money_parts(text):
    """'€0.23+€0.23+€0.04 EUR' / '$0.92/$0.08 USD' -> ([0.23, 0.23, 0.04], 'EUR'). Freeroll, FPP, jetons fictifs :
    ([…], '') (pas de l'argent réel)."""
    text = text or ""
    cur = next((c for sym, c in CURRENCIES.items() if sym in text), "")
    if not cur:
        m = re.search(r"\b(EUR|USD|GBP|INR)\b", text)
        cur = m.group(1) if m else ""
    if re.search(r"\b(FPP|SC)\b", text):
        cur = ""
    parts = [float(x.replace(",", "")) for x in re.findall(r"[$€£₹]?(\d[\d,]*\.?\d*)", text.split(" Hold")[0])]
    return parts, cur


# --------------------------------------------------------------------------------------
# Mains
# --------------------------------------------------------------------------------------
def is_hand_header(line):
    return bool(RE_HEAD.match(line))


def is_holdem(first_line):
    return "Hold'em" in first_line and "6+ Hold" not in first_line


def _parse_action(rest):
    """Partie après « nom: » -> (kind, amount, to, allin, cards) ou None."""
    allin = " and is all-in" in rest
    rest = rest.replace(" and is all-in", "")
    rest = re.sub(r" and has reached the .* cap$", "", rest)
    m = re.match(r"^posts (the ante|small blind|big blind) " + AMT + "$", rest)
    if m:
        return {"the ante": "ante", "small blind": "sb", "big blind": "bb"}[m.group(1)], amount(m.group(2)), 0, allin, []
    m = re.match(r"^posts small & big blinds " + AMT + "$", rest)
    if m:
        return "sbbb", amount(m.group(1)), 0, allin, []
    if rest == "folds" or rest.startswith("folds ["):
        return "fold", 0, 0, False, []
    if rest == "checks":
        return "check", 0, 0, False, []
    m = re.match(r"^(calls|bets) " + AMT + "$", rest)
    if m:
        return ("call" if m.group(1) == "calls" else "bet"), amount(m.group(2)), 0, allin, []
    m = re.match(r"^raises " + AMT + " to " + AMT + "$", rest)
    if m:
        return "raise", amount(m.group(1)), amount(m.group(2)), allin, []
    m = re.match(r"^shows \[([^\]]*)\]", rest)
    if m:
        return "show", 0, 0, False, m.group(1).split()
    if rest == "mucks hand":                     # cartes données plus bas dans le résumé (« mucked [7d Th] ») si connues
        return "muck", 0, 0, False, []
    return None


def parse_hand(lines):
    head = lines[0].lstrip("﻿").strip()
    m = RE_HEAD.match(head)
    if not m or not is_holdem(head):
        return None
    tid = re.search(r"Tournament #(\d+)", head)
    level = re.search(r"Level ([IVXLCDM]+|\d+)", head)
    blinds = next((p for p in re.findall(r"\(([^()]*/[^()]*)\)", head)), "")
    bl = [amount(x) for x in re.findall(r"[$€£₹]?(\d[\d,]*\.?\d*)", blinds)]
    sb, bb = (bl[0], bl[1]) if len(bl) >= 2 else (0, 0)
    hand = Hand(hand_id=m.group("id"), tournament=f"Tournoi #{tid.group(1)}" if tid else "Cash game",
                level=roman(level.group(1)) if level else "", ante=0.0, sb=sb, bb=bb, date=to_utc(head),
                table="", max_seats=0, button=0, seats=[], room=NAME)
    street = "SEATS"
    names = []
    out_of_hand = set()
    dealt = False
    total_pot = None
    mucked = {}                                     # joueur -> cartes jetées à l'abattage (résumé « mucked [..] »)
    for line in lines[1:]:
        line = line.strip()
        if not line:
            continue
        t = RE_TABLE.match(line)
        if t:
            hand.table, hand.button = t.group("name"), int(t.group("button"))
            hand.max_seats = int(t.group("max")) if t.group("max") else 0
            continue
        s = RE_STREET.match(line)
        if s:
            st = s.group("street").strip()
            if st.startswith("SECOND"):                   # « run it twice » : on ne garde que le premier tableau
                street = "SECOND"
                continue
            st = st.replace("FIRST ", "")
            street = {"HOLE CARDS": "PREFLOP", "SHOW DOWN": "SHOWDOWN"}.get(st, st)
            if street in ("FLOP", "TURN", "RIVER"):
                cards = [c for grp in RE_CARDS.findall(s.group("rest")) for c in grp.split()]
                new = cards[len(hand.board):]
                hand.board = cards
                hand.events.append(Event(street, "board", cards=new, text=line))
            continue
        if street == "SUMMARY":
            mt = re.match(r"^Total pot " + AMT, line)
            if mt:
                total_pot = float(amount(mt.group(1)))
            mm = re.search(r" mucked \[([^\]]*)\]", line)
            if mm and line.startswith("Seat "):
                for n in names:
                    if re.match(r"^Seat \d+: " + re.escape(n) + " ", line):
                        mucked[n] = mm.group(1).split()
                        break
            continue
        if street == "SECOND":
            continue
        if street == "SEATS" and line.startswith("Seat "):
            seat = RE_SEAT.match(line)
            if seat:
                if "out of hand" in seat.group("rest"):
                    out_of_hand.add(seat.group("name"))
                    continue
                hand.seats.append({"seat": int(seat.group("seat")), "name": seat.group("name"),
                                   "stack": amount(seat.group("stack")),
                                   "bounty": float(amount(seat.group("bounty"))) if seat.group("bounty") else None})
                names = sorted((x["name"] for x in hand.seats), key=len, reverse=True)
            continue
        if line.startswith("Dealt to "):
            for n in names:
                if line.startswith(f"Dealt to {n} [") and not dealt:
                    cards = RE_CARDS.search(line).group(1).split()
                    if len(cards) == 2:
                        hand.hero, hand.hero_cards, dealt = n, cards, True
            continue
        mr = re.match(r"^Uncalled bet \(" + AMT + r"\) returned to (.+)$", line)
        if mr and mr.group(2) in names:
            hand.events.append(Event(street, "return", mr.group(2), amount(mr.group(1)), text=line))
            continue
        for n in names:
            if line.startswith(n + ": "):
                parsed = _parse_action(line[len(n) + 2:])
                if parsed:
                    k, amt, to, allin, cards = parsed
                    ev_street = "BLINDS" if k in ("ante", "sb", "bb", "sbbb") and street in ("SEATS", "BLINDS") else street
                    if ev_street == "BLINDS":
                        street = "BLINDS"
                    if k == "sbbb":                     # cash : petite blinde morte + grosse blinde
                        hand.events.append(Event(ev_street, "ante", n, amt - hand.bb, 0, False, [], line))
                        k, amt = "bb", hand.bb
                    if k == "ante":
                        hand.ante = max(hand.ante, amt)
                    hand.events.append(Event(ev_street, k, n, amt, to, allin, cards, line))
                break
            if line.startswith(n + " collected "):
                mc = re.match(r"^collected " + AMT + " from", line[len(n) + 1:])
                if mc:
                    hand.events.append(Event(street, "collect", n, amount(mc.group(1)), text=line))
                break
    # « X: mucks hand » : cartes connues par le résumé -> elles deviennent un « show » (au même moment de la main) ;
    # sinon l'événement est retiré (rien d'utile à rejouer)
    for e in hand.events:
        if e.kind == "muck" and e.player in mucked and e.player != hand.hero:
            e.kind, e.cards = "show", mucked[e.player]
    hand.events = [e for e in hand.events if e.kind != "muck"]
    if not hand.max_seats:
        hand.max_seats = max([s["seat"] for s in hand.seats] + [len(hand.seats)])
    if tid and hand.seats and all(s["bounty"] is None for s in hand.seats):
        # KO à prime fixe : PokerStars n'écrit pas la prime sur les sièges -> 2e part du buy-in de l'en-tête
        hb = re.search(r"Tournament #\d+, (.*?) Hold'em", head)
        parts = money_parts(hb.group(1))[0] if hb else []
        if len(parts) == 3:
            for s in hand.seats:
                s["bounty"] = parts[1]
    if not any(e.kind == "return" for e in hand.events):
        _implicit_return(hand, total_pot)             # historique qui n'écrit pas les mises rendues (voir ci-dessous)
    return hand


def _implicit_return(hand, total_pot=None):
    """Les anciens historiques (avant ~2008) n'écrivent pas « Uncalled bet (…) returned to … » : la part d'une mise
    que personne n'a payée revient pourtant à son auteur. On l'ajoute avant le premier encaissement. Montant :
    mises - « Total pot » du résumé de la main (exact, side pots compris) ; sans total, l'écart entre les deux plus
    gros engagements."""
    k = next((i for i, e in enumerate(hand.events) if e.kind == "collect"), None)
    if k is None:
        return
    put, street_bet = {}, {}
    street = None
    for e in hand.events[:k]:
        tour = "PREFLOP" if e.street == "BLINDS" else e.street        # les blindes comptent dans la mise préflop
        if tour != street:
            street_bet, street = {}, tour
        if e.kind in ("ante", "sb", "bb", "call", "bet"):
            put[e.player] = put.get(e.player, 0) + e.amount
            if e.kind != "ante":
                street_bet[e.player] = street_bet.get(e.player, 0) + e.amount
        elif e.kind == "raise":
            add = e.to - street_bet.get(e.player, 0)
            put[e.player] = put.get(e.player, 0) + add
            street_bet[e.player] = e.to
        elif e.kind == "return":
            put[e.player] = put.get(e.player, 0) - e.amount
    if len(put) < 2:
        return
    ranked = sorted(put.items(), key=lambda kv: kv[1], reverse=True)
    extra = ranked[0][1] - ranked[1][1]
    if total_pot is not None:
        extra = min(extra, sum(put.values()) - total_pot)
    if extra > 1e-9:
        hand.events.insert(k, Event(hand.events[k - 1].street, "return", ranked[0][0], num(round(extra, 2)),
                                    text="(mise non payée rendue, implicite dans l'historique)"))


def split_hands(text):
    """Texte d'un fichier -> blocs de texte, une main par bloc."""
    text = text.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n")
    return [b.strip("\n").strip() for b in re.split(r"\n(?=PokerStars (?:Zoom )?(?:Hand|Game) #)", text)]


def header_buyin(first_line):
    """Buy-in total lu dans l'en-tête d'une main de tournoi (« Tournament #…, €0.23+€0.23+€0.04 EUR »), 0 sinon."""
    m = re.search(r"Tournament #\d+, (.*?) (?:Hold'em|Omaha|Razz|Stud|Mixed|Triple|5 Card|Courchevel|8-Game|HORSE)",
                  first_line)
    if not m or "Freeroll" in m.group(1):
        return 0.0
    parts, cur = money_parts(m.group(1))
    return round(sum(parts), 2) if cur else 0.0


def header_buyin_parts(first_line):
    """Parts du buy-in dans l'en-tête d'une main de tournoi (« €0.23+€0.23+€0.04 EUR » -> [0.23, 0.23, 0.04])."""
    m = re.search(r"Tournament #\d+, (.*?) (?:Hold'em|Omaha|Razz|Stud|Mixed|Triple|5 Card|Courchevel|8-Game|HORSE)",
                  first_line)
    if not m or "Freeroll" in m.group(1):
        return []
    parts, cur = money_parts(m.group(1))
    return parts if cur else []


def header_fee_share(first_line):
    """Part des frais dans le buy-in de l'en-tête (« €0.93+€0.07 EUR » -> 0.07), 0 si une seule part ou freeroll."""
    m = re.search(r"Tournament #\d+, (.*?) (?:Hold'em|Omaha|Razz|Stud|Mixed|Triple|5 Card|Courchevel|8-Game|HORSE)",
                  first_line)
    if not m or "Freeroll" in m.group(1):
        return 0.0
    parts, cur = money_parts(m.group(1))
    return parts[-1] / sum(parts) if cur and len(parts) >= 2 and sum(parts) > 0 else 0.0


def header_currency(first_line):
    m = re.search(r"Tournament #\d+, (.*?) Hold'em", first_line)
    if m:
        return "" if "Freeroll" in m.group(1) else money_parts(m.group(1))[1]
    m = re.search(r"\(([^()]*/[^()]*)\)", first_line)          # cash : « ($0.01/$0.02 USD) »
    return money_parts(m.group(1))[1] if m else ""


# --------------------------------------------------------------------------------------
# Dossiers, fichiers et regroupement par tournoi
# --------------------------------------------------------------------------------------
def find_folders(base=None):
    """Dossiers d'historiques PokerStars du logiciel PokerStars (un par compte), s'il est installé."""
    out = []
    pats = [base] if base else [p for p, _ in SEARCH_DIRS]
    for pat in pats:
        for root in sorted(glob.glob(os.path.expanduser(os.path.expandvars(pat)))):
            if os.path.basename(root) == "HandHistory":
                out += [d for d in sorted(glob.glob(os.path.join(root, "*"))) if os.path.isdir(d)]
    return sorted(set(out))


_scan_cache = {}       # chemin réel -> ((mtime, taille), {"hands": [...], "summary": tid ou None})


def _first_line(path, size=400):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            return f.read(size)
    except OSError:
        return ""


def _summary_tid(head):
    m = re.search(r"PokerStars Tournament #(\d+)", head) or re.search(r"Tournament #:\s*(\d+)", head)
    if m and ("PokerStars Tournament #" in head or "Tournament Summary" in head):
        return m.group(1)
    return None


def _scan(path):
    """Mains d'un fichier réel : [(clé de groupe, n° de main, date UTC, date locale, bloc de texte)] (en cache)."""
    try:
        st = os.stat(path)
    except OSError:
        return {"hands": [], "summary": None}
    sig = (st.st_mtime, st.st_size)
    hit = _scan_cache.get(path)
    if hit and hit[0] == sig:
        return hit[1]
    head = _first_line(path)
    res = {"hands": [], "summary": _summary_tid(head)}
    if res["summary"] is None:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
        for block in split_hands(text):
            first = block.split("\n", 1)[0]
            m = RE_HEAD.match(first)
            if not m or not is_holdem(first):
                continue
            tid = re.search(r"Tournament #(\d+)", first)
            if tid:
                key = "T" + tid.group(1)
            else:                                        # cash : une table par jour
                tm = re.search(r"^Table '([^']*)'", block, re.M)
                key = "C" + re.sub(r"[^\w-]+", "_", tm.group(1) if tm else "table") + "_" + local_date(first)
            res["hands"].append((key, int(m.group("id")), to_utc(first), local_date(first), block))
    _scan_cache[path] = (sig, res)
    return res


def _summary_dirs(folder):
    """Dossiers où chercher les résumés : le dossier lui-même, et TournSummary/<compte> à côté de HandHistory."""
    out = [folder]
    if "HandHistory" in folder:
        alt = folder.replace("HandHistory", "TournSummary")
        if os.path.isdir(alt):
            out.append(alt)
    return out


def _txt_files(folder):
    try:
        return [os.path.join(folder, f) for f in sorted(os.listdir(folder)) if f.lower().endswith(".txt")]
    except OSError:
        return []


_groups = {}           # dossier -> {chemin virtuel: entrée complète (avec les blocs)}


def list_files(folder):
    """Un élément par tournoi (ou table de cash par jour) trouvé dans le dossier, du plus récent au plus ancien."""
    summaries = {}
    for d in _summary_dirs(folder):
        for p in _txt_files(d):
            info = _scan(p)
            if info["summary"]:
                summaries.setdefault(info["summary"], p)
    groups = {}
    for p in _txt_files(folder):
        info = _scan(p)
        if info["summary"]:
            continue
        mtime = os.path.getmtime(p)
        for key, hid, utc, day, block in info["hands"]:
            g = groups.setdefault(key, {"hands": {}, "files": set(), "mtime": 0.0, "day": day, "utc": utc})
            g["hands"].setdefault(hid, (utc, block))          # même main dans deux fichiers : une seule fois
            g["files"].add(os.path.basename(p))
            g["mtime"] = max(g["mtime"], mtime)
            if utc < g["utc"]:
                g["utc"], g["day"] = utc, day
    out, keep = [], {}
    for key, g in groups.items():
        tid = key[1:] if key[0] == "T" else ""
        spath = summaries.get(tid) if tid else None
        blocks = [b for _, (u, b) in sorted(g["hands"].items(), key=lambda kv: (kv[1][0], kv[0]))]
        entry = {"path": os.path.join(folder, "#" + key), "file": sorted(g["files"])[0], "date": g["day"],
                 "id": tid, "summary_path": spath, "mtime": g["mtime"], "size": sum(len(b) for b in blocks),
                 "_blocks": blocks}
        entry["name"], entry["kind"] = describe(entry, parse_summary(spath) if spath else {})
        out.append(entry)
        keep[entry["path"]] = entry
    _groups[folder] = keep
    out.sort(key=lambda t: (t["date"], t["mtime"]), reverse=True)
    return out


def read_text(t):
    """Texte (mains du tournoi, dans l'ordre) d'un élément de list_files."""
    blocks = t.get("_blocks")
    if blocks is None:
        folder = os.path.dirname(t["path"])
        list_files(folder)
        blocks = _groups.get(folder, {}).get(t["path"], {}).get("_blocks", [])
    return "\n\n\n".join(blocks)


# --------------------------------------------------------------------------------------
# Résumés
# --------------------------------------------------------------------------------------
def parse_summary(path):
    """Résumé (PokerStars d'origine ou export PokerTracker 4) -> dict de champs (textes et nombres simples)."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            text = f.read().replace("\r\n", "\n").replace("\r", "\n")
    except (OSError, TypeError):
        return {}
    if "Tournament Summary" in text.split("\n", 1)[0]:
        return _parse_pt4(text)
    return _parse_native(text)


def _parse_pt4(text):
    g = lambda k: (re.search(rf"^{k}:\s*(.*)$", text, re.M) or [None, ""])[1].strip()   # noqa: E731
    out = {"format": "pt4", "tid": g("Tournament #"), "buyin": g("Buyin"), "bounty_part": g("Bounty"), "fee": g("Fee"),
           "prizepool": g("Prize Pool"), "table_type": g("Table Type"), "players": g("Players"),
           "started": g("Started"), "finished": g("Finished"), "places": []}
    for m in re.finditer(r"^Place: (\d+), Player: (.*?), Won: ([^,]*),(?: Bounties: (\d+),)?", text, re.M):
        out["places"].append({"place": int(m.group(1)), "name": m.group(2), "won": m.group(3), "bounties": int(m.group(4) or 0)})
    return out


def _parse_native(text):
    out = {"format": "native", "places": []}
    m = re.search(r"Tournament #(\d+), (.*)$", text, re.M)
    if m:
        out["tid"], out["game"] = m.group(1), m.group(2).strip()
    for key, pat in (("buyin", r"^Buy-In: (.*)$"), ("players", r"^(\d+) players"), ("prizepool", r"^Total Prize Pool: (.*)$"),
                     ("started", r"^Tournament started (.*)$"), ("finished", r"^Tournament finished (.*)$"),
                     ("added", r"^(.*) added to the prize pool"), ("place_text", r"You finished (?:the tournament )?in (\d+)\w\w place"),
                     ("reentries", r"You made (\d+) re-entries for a total of (.*?)\.?$"),
                     ("rebuys", r"You made (\d+) rebuys(?: and (\d+) addons)? for a total of (.*?)\.?$"),
                     ("bounties", r"You collected (\d+) bounties for a total of (.*?)\.?$"),
                     ("award", r"A (\w+ [\d.,]+) award has been credited")):
        mm = re.search(pat, text, re.M)
        if mm:
            out[key] = mm.groups() if len(mm.groups()) > 1 else mm.group(1)
    out["satellite"] = bool(re.search(r"Satellite|Target Tournament", text))
    out["freeroll"] = "Freeroll" in text[:400]
    for m in re.finditer(r"^[ \t]+(\d+): (.*?) \(([^()\n]*)\),[ \t]*(.*)$", text, re.M):     # pas de saut de ligne
        out["places"].append({"place": int(m.group(1)), "name": m.group(2), "won": m.group(4).strip()})
    return out


def describe(t, summary):
    """(nom affiché, type 'mtt' / 'sng' / 'cash') d'un tournoi d'après son résumé et ses mains."""
    if not t.get("id"):
        return "Cash game", "cash"
    blocks = t.get("_blocks") or []
    first = blocks[0].split("\n", 1)[0] if blocks else ""
    max_seats = 0
    tables = set()
    for b in blocks[:400]:
        m = re.search(r"^Table '([^']*)'(?: (\d+)-max)?", b, re.M)
        if m:
            tables.add(m.group(1))
            max_seats = max(max_seats, int(m.group(2) or 0))
    tt = (summary.get("table_type") or "").upper()
    head_buy = re.search(r"Tournament #\d+, (.*?) Hold'em", first)
    parts = money_parts(head_buy.group(1))[0] if head_buy else []
    bounty = len(parts) >= 3 or "BOUNTY" in tt or "PROGBOUNT" in tt or bool(summary.get("bounties"))
    freeroll = "Freeroll" in first or summary.get("freeroll")
    try:
        players = int(re.match(r"\d+", str(summary.get("players") or "")).group())
    except (AttributeError, TypeError):
        players = 0
    if tt:
        sng = tt.startswith("STT")
    else:
        sng = (players and players <= 10) or (not players and len(tables) <= 1 and max_seats and max_seats <= 10
                                                 and all(re.search(r"^Table '\S+ 1'", b, re.M) for b in blocks[:50]))
    if sng:
        lottery = "LOTTERY" in tt
        if not lottery and summary.get("format") == "native" and players == 3:
            pp, _ = money_parts(str(summary.get("prizepool", "")))
            bp, _ = money_parts(str(summary.get("buyin", "")))
            lottery = bool(pp and bp and abs(pp[0] - 3 * bp[0]) > 0.011)
        if lottery:
            return "Spin & Go", "sng"
        name = f"Sit & Go {max_seats or players or ''}-max".replace(" -max", "")
        if "HYPER" in tt:
            name += " Hyper"
        elif "TURBO" in tt:
            name += " Turbo"
        return name + (" KO" if bounty else ""), "sng"
    name = "MTT"
    if "Zoom Tournament" in first:
        name += " Zoom"
    if max_seats and max_seats <= 6:
        name += f" {max_seats}-max"
    if bounty:
        name += " KO"
    if summary.get("satellite") or "SATELLITE" in tt:
        name += " Satellite"
    if "REBUY" in tt:
        name += " Rebuy"
    if freeroll:
        name += " Freeroll"
    return name, "mtt"


def tournament_kind(t, summary):
    return t.get("kind") or describe(t, summary)[1]


def _played(summary):
    try:
        a, b = to_utc(summary.get("started") or ""), to_utc(summary.get("finished") or "")
        if a and b:
            return max(0, int((datetime.strptime(b, "%Y/%m/%d %H:%M:%S") - datetime.strptime(a, "%Y/%m/%d %H:%M:%S")).total_seconds()))
    except (TypeError, ValueError):
        pass
    return 0


def _hand_facts(hands):
    """Ce que disent les mains : héros, buy-in et devise de l'en-tête, place et gain finals, bounties gagnés."""
    out = {"hero": "", "buyin": 0.0, "currency": "", "place": None, "prize": None, "bounty": 0.0, "seats": 0, "speed": "",
           "out": False, "rebuys": 0, "rebuy_cost": 0.0, "own_bounty": None}
    if not hands:
        return out
    first = hands[0].split("\n", 1)[0]
    out["buyin"], out["currency"] = header_buyin(first), header_currency(first)
    for raw in hands:
        m = re.search(r"^Dealt to (.+?) \[\S\S \S\S\]", raw, re.M)
        if m:
            out["hero"] = m.group(1)
            break
    hero = re.escape(out["hero"]) if out["hero"] else None
    if hands:
        out["seats"] = len(re.findall(r"^Seat \d+: .* in chips", hands[0].split("*** HOLE CARDS ***")[0], re.M))
    if not hero:
        return out
    m = re.search(rf"^Seat \d+: {hero} \([^)]*?, {AMT} bounty\)", hands[0], re.M)
    if m:
        out["own_bounty"] = float(amount(m.group(1)))          # bounty de départ du héros (KO)
    for raw in hands:
        for m in re.finditer(rf"^{hero} wins .* their own bounty increases by {AMT} to {AMT}", raw, re.M):
            out["own_bounty"] = float(amount(m.group(2)))      # KO progressif : son bounty grossit
        for m in re.finditer(rf"^{hero} wins (?:the )?{AMT}(?: bounty)? for eliminating", raw, re.M):
            out["bounty"] += float(amount(m.group(1)))
        for m in re.finditer(rf"^{hero} (?:re-buys|takes the add-on) and receives [\d,]+ chips for {AMT}", raw, re.M):
            out["rebuys"] += 1
            out["rebuy_cost"] += float(amount(m.group(1)))
        if re.search(rf"^{hero} finished the tournament", raw, re.M):
            out["out"] = True                              # éliminé (la place n'est pas toujours écrite)
        m = re.search(rf"^{hero} finished the tournament in (\d+)\w\w place(?: and received {AMT})?", raw, re.M)
        if m:
            out["place"] = int(m.group(1))
            out["prize"] = float(amount(m.group(2))) if m.group(2) else 0.0
        m = re.search(rf"^{hero} wins the tournament(?: and receives {AMT})?", raw, re.M)
        if m:
            out["place"] = 1
            out["prize"] = float(amount(m.group(1))) if m.group(1) else None     # montant parfois absent
    if out["own_bounty"] is None:                            # KO fixe : bounty pas écrit sur le siège -> 2e part du buy-in
        hb = re.search(r"Tournament #\d+, (.*?) Hold'em", first)
        parts = money_parts(hb.group(1))[0] if hb else []
        if len(parts) == 3:
            out["own_bounty"] = parts[1]
    if out["place"] == 1 and out["own_bounty"]:
        out["bounty"] += out["own_bounty"]                     # le vainqueur garde son propre bounty
    out["bounty"] = round(out["bounty"], 2)
    return out


def results(path, kind, hands=None):
    """Résultat du tournoi au format commun : [{buyin, prize, bounty, place, players, played, speed, type, field,
    field_exact, currency, entries}] (une seule « entrée » : les ré-entrées et rebuys sont dans les montants),
    ou [] si ni le résumé ni les mains ne donnent de résultat."""
    hands = hands() if callable(hands) else (hands or [])
    facts = _hand_facts(hands)
    folder = os.path.dirname(path)
    entry = _groups.get(folder, {}).get(path)
    if entry is None:
        list_files(folder)
        entry = _groups.get(folder, {}).get(path)
    spath = entry.get("summary_path") if entry else None
    s = parse_summary(spath) if spath else {}
    tt = (s.get("table_type") or "").upper()
    speed = "hyper" if "HYPER" in tt else "super-turbo" if "SUPER-TURBO" in tt else "turbo" if "TURBO" in tt else ""
    ttype = "knockout" if ("BOUNTY" in tt or "PROGBOUNT" in tt or s.get("bounties") or facts["bounty"]
                           or (entry and "KO" in entry.get("name", ""))) else ""
    out = {"buyin": facts["buyin"], "prize": facts["prize"] or 0.0, "bounty": facts["bounty"], "place": facts["place"],
           "players": None, "played": _played(s), "speed": speed, "type": ttype, "field": None, "field_exact": False,
           "currency": facts["currency"], "entries": 1}
    if s.get("format") == "pt4":
        buy, cur = money_parts(" ".join([s.get("buyin", ""), s.get("bounty_part", ""), s.get("fee", "")]))
        out["buyin"], out["currency"] = round(sum(buy), 2), cur or out["currency"]
        out["players"] = int(s["players"]) if str(s.get("players", "")).isdigit() else None
        me = next((p for p in s["places"] if p["name"] == facts["hero"]), None)
        if me and facts["prize"] is None:                    # les mains font foi ; le résumé complète
            out["prize"] = float(amount(me["won"])) if re.search(r"\d", me["won"]) else 0.0
        if me:
            # PokerTracker met parfois une place fantaisiste en MTT (6e sur 1 880 sans gain, éliminé à la 37e main) :
            # on ne la garde que si les mains ne disent rien et que la place est crédible
            if facts["place"] is None and me["place"] and (kind == "sng" or out["prize"] > 0):
                out["place"] = me["place"]
            if not facts["bounty"] and me["bounties"]:           # KO fixe : nombre × montant du bounty
                out["bounty"] = round(me["bounties"] * sum(money_parts(s.get("bounty_part", ""))[0]), 2)
    elif s.get("format") == "native":
        buy, cur = money_parts(s.get("buyin", ""))
        out["currency"] = cur or out["currency"]
        out["buyin"] = round(sum(buy), 2) if cur else 0.0
        if s.get("reentries"):
            n, total = s["reentries"]
            out["entries"] += int(n)
            out["buyin"] += sum(money_parts(total)[0])
        if s.get("rebuys"):
            n, addons, total = s["rebuys"]
            out["entries"] += int(n) + int(addons or 0)
            out["buyin"] += sum(money_parts(total)[0])
        out["players"] = int(s["players"]) if s.get("players") else None
        place = int(s["place_text"]) if s.get("place_text") else out["place"]
        out["place"] = place
        me = next((p for p in s["places"] if p["place"] == place), None) if place else None
        if me:
            won = money_parts(me["won"])[0]
            out["prize"] = won[0] if won and not me["won"].startswith("still") else 0.0
        elif s.get("award"):                              # résumé reçu par e-mail : « A EUR 0.90 award … »
            out["prize"] = sum(money_parts(s["award"])[0])
        if s.get("bounties"):
            out["bounty"] = sum(money_parts(s["bounties"][1])[0])
        if s.get("players") and len(s["places"]) > int(s["players"]):
            out["field"], out["field_exact"] = len(s["places"]), True
    elif out["place"] is None:
        return []                                        # ni résumé ni fin de tournoi dans les mains
    if facts["rebuys"] and not s.get("rebuys"):          # rebuys / add-ons lus dans les mains
        out["buyin"] += facts["rebuy_cost"]
        out["entries"] += facts["rebuys"]
    if out["players"] is None and kind == "sng" and facts["seats"]:
        out["players"] = facts["seats"]
    out["buyin"] = round(out["buyin"], 2)
    return [out]
