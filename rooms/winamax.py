"""
Salle Winamax : lecture des historiques de mains et des résumés de tournoi.

Fichiers : un fichier par tournoi ou partie cash, « 20230207_Trident(620269216)_real_holdem_no-limit.txt »,
avec à côté « …_summary.txt » (résumé, absent pour certains tournois). Une ré-entrée ajoute un bloc de plus dans
le même résumé. Montants en euros, heures des mains en UTC.
"""
import glob
import os
import re

from hand_model import Event, Hand, num

NAME = "winamax"
LABEL = "Winamax"
DEFAULT_DIR = os.path.expanduser("~/Library/Application Support/winamax/documents/accounts")
# Emplacements habituels du dossier « accounts » (un sous-dossier par pseudo, contenant « history ») :
# (motif, systèmes : "mac" / "win")
SEARCH_DIRS = (
    ("~/Library/Application Support/winamax/documents/accounts", "mac"),    # logiciel Winamax pour Mac
    ("~/Documents/Winamax Poker/accounts", "mac win"),                      # Windows (défaut), anciennes versions Mac
    ("~/OneDrive*/Documents/Winamax Poker/accounts", "win"),                # Documents synchronisés par OneDrive
    ("$APPDATA/winamax/documents/accounts", "win"),                         # équivalent Windows du chemin Mac
)
HAND_PREFIX = "Winamax Poker - "

RE_HEADER = re.compile(r"^Winamax Poker - (?P<kind>.*?) - HandId: #(?P<id>\S+) - (?P<game>.*?) "
                       r"\((?P<blinds>[^)]*)\) - (?P<date>\d{4}/\d\d/\d\d \d\d:\d\d:\d\d)")
RE_TABLE = re.compile(r"^Table: '(?P<name>.*)' (?P<max>\d+)-max .*Seat #(?P<button>\d+) is the button")
RE_SEAT = re.compile(r"^Seat (?P<seat>\d+): (?P<name>.+) \((?P<stack>[\d.]+)€?(?:, (?P<bounty>[\d.]+)€ bounty)?\)$")
RE_STREET = re.compile(r"^\*\*\* (?P<street>[A-Z /-]+) \*\*\*(?P<rest>.*)$")
RE_CARDS = re.compile(r"\[([^\]]*)\]")
RE_AMOUNT = r"([\d.]+)€?"


# --------------------------------------------------------------------------------------
# Dossiers et fichiers
# --------------------------------------------------------------------------------------
def find_folders(base=None):
    """Dossiers « history » des comptes Winamax trouvés sous base (par défaut : les emplacements habituels)."""
    if base and os.path.basename(base.rstrip("/\\")) == "history":
        return [base]
    out = []
    for pat in [base] if base else [p for p, _ in SEARCH_DIRS]:
        for root in sorted(glob.glob(os.path.expanduser(os.path.expandvars(pat)))):
            if not os.path.isdir(root):
                continue
            for acc in sorted(os.listdir(root)):
                d = os.path.join(root, acc, "history")
                if os.path.isdir(d) and d not in out:
                    out.append(d)
    return out


def list_files(folder):
    """Fichiers d'historique d'un dossier, du plus récent au plus ancien, avec leur résumé s'il existe."""
    out = []
    if not os.path.isdir(folder):
        return out
    for fn in os.listdir(folder):
        if not fn.endswith(".txt") or fn.endswith("_summary.txt"):
            continue
        path = os.path.join(folder, fn)
        m = re.match(r"^(\d{8})_(.*?)(?:\((\d+)\))?_real_", fn)
        date = m.group(1) if m else ""
        name = m.group(2) if m else fn
        summary_path = path[:-4] + "_summary.txt"
        out.append({"path": path, "file": fn, "date": f"{date[:4]}-{date[4:6]}-{date[6:]}" if date else "",
                    "name": name, "id": m.group(3) if m else "",
                    "summary_path": summary_path if os.path.exists(summary_path) else None,
                    "mtime": os.path.getmtime(path)})
    out.sort(key=lambda t: (t["date"], t["mtime"]), reverse=True)
    return out


def is_hand_header(line):
    return line.startswith(HAND_PREFIX)


def read_text(t):
    """Texte complet du fichier d'un élément de list_files."""
    with open(t["path"], encoding="utf-8", errors="replace") as f:
        return f.read()


# --------------------------------------------------------------------------------------
# Mains
# --------------------------------------------------------------------------------------
def _parse_blinds(text):
    nums = [float(x) for x in re.findall(r"[\d.]+", text)]
    if len(nums) >= 3:
        return nums[0], nums[1], nums[2]
    if len(nums) == 2:
        return 0.0, nums[0], nums[1]
    return 0.0, 0.0, 0.0


def _parse_action(rest):
    """Partie d'une ligne d'action après le nom du joueur -> (kind, amount, to, allin, cards) ou None."""
    allin = rest.endswith(" and is all-in")
    if allin:
        rest = rest[: -len(" and is all-in")]
    m = re.match(r"^posts (ante|small blind|big blind) " + RE_AMOUNT + "$", rest)
    if m:
        return {"ante": "ante", "small blind": "sb", "big blind": "bb"}[m.group(1)], num(m.group(2)), 0, allin, []
    if rest == "folds":
        return "fold", 0, 0, False, []
    if rest == "checks":
        return "check", 0, 0, False, []
    m = re.match(r"^(calls|bets) " + RE_AMOUNT + "$", rest)
    if m:
        return ("call" if m.group(1) == "calls" else "bet"), num(m.group(2)), 0, allin, []
    m = re.match(r"^raises " + RE_AMOUNT + " to " + RE_AMOUNT + "$", rest)
    if m:
        return "raise", num(m.group(1)), num(m.group(2)), allin, []
    m = re.match(r"^shows \[([^\]]*)\]", rest)
    if m:
        return "show", 0, 0, False, m.group(1).split()
    m = re.match(r"^collected " + RE_AMOUNT + " from", rest)
    if m:
        return "collect", num(m.group(1)), 0, False, []
    return None


def parse_hand(lines):
    m = RE_HEADER.match(lines[0])
    if not m:
        return None
    kind = m.group("kind")
    name = re.search(r'"([^"]*)"', kind)
    level = re.search(r"level: (-?\d+)", kind)
    ante, sb, bb = _parse_blinds(m.group("blinds"))
    hand = Hand(hand_id=m.group("id"), tournament=name.group(1) if name else kind,
                level=level.group(1) if level else "", ante=ante, sb=sb, bb=bb,
                date=m.group("date"), table="", max_seats=0, button=0, seats=[], room=NAME)
    street = "SEATS"
    names = []
    for line in lines[1:]:
        line = line.rstrip()
        if not line:
            continue
        t = RE_TABLE.match(line)
        if t:
            hand.table, hand.max_seats, hand.button = t.group("name"), int(t.group("max")), int(t.group("button"))
            continue
        s = RE_STREET.match(line)
        if s:
            st = s.group("street").strip()
            street = {"ANTE/BLINDS": "BLINDS", "PRE-FLOP": "PREFLOP", "SHOW DOWN": "SHOWDOWN"}.get(st, st)
            if street in ("FLOP", "TURN", "RIVER"):
                cards = [c for grp in RE_CARDS.findall(s.group("rest")) for c in grp.split()]
                new = cards[len(hand.board):]
                hand.board = cards
                hand.events.append(Event(street, "board", cards=new, text=line))
            continue
        if street == "SUMMARY":
            continue
        if street == "SEATS":
            seat = RE_SEAT.match(line)
            if seat:
                hand.seats.append({"seat": int(seat.group("seat")), "name": seat.group("name"),
                                   "stack": num(seat.group("stack")),
                                   "bounty": float(seat.group("bounty")) if seat.group("bounty") else None})
                names = sorted((x["name"] for x in hand.seats), key=len, reverse=True)
            continue
        m_esc = re.match(r"^Escape to Pot: total " + RE_AMOUNT, line)
        if m_esc:
            hand.escape = num(m_esc.group(1))
            continue
        if line.startswith("Dealt to "):
            for n in names:
                if line.startswith(f"Dealt to {n} ["):
                    hand.hero = n
                    hand.hero_cards = RE_CARDS.search(line).group(1).split()
            continue
        for n in names:
            if line.startswith(n + " "):
                parsed = _parse_action(line[len(n) + 1:])
                if parsed:
                    k, amount, to, allin, cards = parsed
                    hand.events.append(Event(street, k, n, amount, to, allin, cards, line))
                break
    return hand


def split_hands(text):
    """Texte d'un fichier -> blocs de texte, une main par bloc."""
    return [b.strip("\n") for b in re.split(r"\n(?=Winamax Poker - )", text.replace("\r\n", "\n"))]


def header_currency(first_line):
    return "EUR"


def fee_share(text):
    """Part des frais (rake) dans un buy-in : dernière part sur le total (« 0.93€ + 0.07€ » -> 0.07), 0 si une seule part."""
    parts = [float(x.replace(",", ".")) for x in re.findall(r"([\d.,]+)€", text or "")]
    return parts[-1] / sum(parts) if len(parts) >= 2 and sum(parts) > 0 else 0.0


def header_buyin_parts(first_line):
    """Parts du buy-in dans l'en-tête d'une main de tournoi (« buyIn: 0.40€ + 0.50€ + 0.10€ » -> [0.4, 0.5, 0.1])."""
    m = re.search(r"buyIn: (.*?) level", first_line)
    return [float(x.replace(",", ".")) for x in re.findall(r"([\d.,]+)€", m.group(1))] if m else []


def header_fee_share(first_line):
    """Part des frais dans le buy-in de l'en-tête d'une main de tournoi, 0 sinon."""
    m = re.search(r"buyIn: (.*?) level", first_line)
    return fee_share(m.group(1)) if m else 0.0


def header_buyin(first_line):
    """Buy-in total (€) lu dans l'en-tête d'une main de tournoi (« buyIn: 0.90€ + 0.10€ level: … »), 0 sinon."""
    m = re.search(r"buyIn: (.*?) level", first_line)
    return money(m.group(1)) if m else 0.0


# --------------------------------------------------------------------------------------
# Résumés de tournoi
# --------------------------------------------------------------------------------------
SUMMARY_KEYS = (("mode", "Mode"), ("buyin", "Buy-In"), ("players", "Registered players"), ("type", "Type"),
                ("speed", "Speed"), ("prizepool", "Prizepool"), ("played", "You played"),
                ("place", "You finished in"), ("won", "You won"))


def parse_summary(path):
    """Résumé de tournoi -> dict de textes bruts (buy-in, joueurs, place, gains…) ; dernier bloc si ré-entrées."""
    out = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                for key, label in SUMMARY_KEYS:
                    if line.startswith(label):
                        out[key] = line[len(label):].lstrip(" :")
    except OSError:
        pass
    return out


def summary_blocks(path):
    """Tous les blocs du résumé (un par entrée : une ré-entrée ajoute un bloc dans le même fichier),
    du premier au dernier, en textes bruts. [] si pas de résumé."""
    try:
        with open(path[:-4] + "_summary.txt", encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    blocks = []
    for chunk in text.split("Tournament summary")[1:]:
        out = {}
        for line in chunk.splitlines():
            line = line.strip()
            for key, label in SUMMARY_KEYS:
                if line.startswith(label):
                    out[key] = line[len(label):].lstrip(" :")
        blocks.append(out)
    return blocks


def money(text):
    """Somme des montants en € d'un texte (« 0.90€ + 0.90€ + 0.20€ » -> 2.0)."""
    return sum(float(x.replace(",", ".")) for x in re.findall(r"([\d.,]+)€", text or ""))


def tournament_money(summary):
    """dict(buyin, prize, bounty, place, players) d'après un bloc de résumé (montants en €)."""
    won = summary.get("won", "") or ""
    bounty = sum(float(x) for x in re.findall(r"Bounty ([\d.]+)€", won))
    prize = money(re.sub(r"Bounty [\d.]+€", "", won))
    place = re.match(r"(\d+)", summary.get("place", "") or "")
    players = re.match(r"(\d+)", summary.get("players", "") or "")
    buyin = money(summary.get("buyin"))
    return {"buyin": buyin, "fee": buyin * fee_share(summary.get("buyin")), "prize": prize, "bounty": bounty,
            "place": int(place.group(1)) if place else None, "players": int(players.group(1)) if players else None}


def played_seconds(text):
    """'1h 02min 5s' / '19min 19s' / '45s' -> secondes (0 si absent)."""
    total = 0
    for v, u in re.findall(r"(\d+)\s*(h|min|s)\b", text or ""):
        total += int(v) * {"h": 3600, "min": 60, "s": 1}[u]
    return total


def field_entries(block, players, ttype=""):
    """Nombre total d'entrées du tournoi (ré-entrées de tous les joueurs comprises), déduit du prize pool.

    Winamax n'écrit que le nombre de joueurs inscrits (« Registered players »), sans les ré-entrées. Or le prize pool
    vaut entrées × (1re part du buy-in) : « 0.90€ + 0.90€ + 0.20€ » = part prize pool + part bounty + frais
    (vérifié : la 2e part est le bounty de départ de chaque joueur ; Trident du 7/2/2023 : 633,60 € / 0,90 = 704 entrées,
    autant que 352 000 jetons en jeu / 500 de départ). Dans certains KO le prize pool dépasse de quelques centimes un
    multiple exact : on prend la partie entière (exact=False). Anciens KO à 2 parts : prize pool = moitié de la 1re part.
    Prize pool garanti (moins que les inscrits) : inconnu.
    Renvoie (entrées, exact) ou (None, False)."""
    try:
        pool = float(re.match(r"\s*([\d.]+)", block.get("prizepool") or "").group(1))
    except (AttributeError, ValueError):
        return None, False
    parts = [float(x) for x in re.findall(r"([\d.]+)\s*€", block.get("buyin") or "")]
    if len(parts) < 2 or parts[0] <= 0 or not players:
        return None, False
    x = pool / parts[0]
    n = round(x)
    exact = abs(x - n) < 1e-6
    if not exact:
        # quelques centimes de trop : vu seulement dans les KO (knockout, madtilt). Ailleurs, ou si le prize pool est
        # un montant rond (150 €, 10 000 €…), c'est une garantie Winamax : nombre d'entrées inconnu.
        if ttype not in ("knockout", "madtilt") or pool % 50 == 0:
            return None, False
        n = int(x + 1e-9)
    if n < players:
        # anciens KO (2021-2022) écrits « 1.80€ + 0.20€ » : la 1re part regroupe prize pool et bounty, moitié-moitié
        half = pool / (parts[0] / 2)
        if len(parts) == 2 and abs(half - round(half)) < 1e-6 and round(half) >= players:
            return round(half), True
        return None, False              # sinon : prize pool garanti par Winamax, on ne peut rien en déduire
    return n, exact


def results(path, kind, hands=None):
    """Résultat de chaque entrée du tournoi, au format commun du tracker, du premier au dernier bloc :
    [{buyin, prize, bounty, place, players, played (s), speed, type, field, field_exact, currency, entries}].
    [] si pas de résumé. hands (mains du fichier) : inutile pour Winamax, accepté pour l'interface commune."""
    out = []
    for b in summary_blocks(path):
        r = tournament_money(b)
        r["played"] = played_seconds(b.get("played"))
        r["speed"], r["type"] = b.get("speed", ""), b.get("type", "")
        r["currency"], r["entries"] = "EUR", 1
        r["field"], r["field_exact"] = (field_entries(b, r["players"], (b.get("type") or "").strip())
                                        if kind == "mtt" else (None, False))
        out.append(r)
    return out


KINDS = {"mtt": "MTT", "sng": "Expresso / Sit & Go", "cash": "Cash game"}


def tournament_kind(t, summary):
    """'mtt', 'sng' ou 'cash' : d'après le résumé (Mode : tt / sng), sinon d'après le nom du fichier."""
    mode = summary.get("mode", "").strip().lower()
    if mode == "tt":
        return "mtt"
    if mode == "sng":
        return "sng"
    if not t.get("id"):                       # pas de numéro de tournoi : partie cash (Colorado, Short Track…)
        return "cash"
    name = t["name"].lower()
    if "expresso" in name or "double or nothing" in name:
        return "sng"
    return "mtt"
