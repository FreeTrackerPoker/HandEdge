"""
Reconstitution d'une main étape par étape (replayer), lien avec le solveur push/fold, et accès aux historiques.

La lecture des formats propres à chaque salle est dans rooms/ (rooms/winamax.py…) ; ce module garde les noms
historiques (parse_hand, parse_text, list_tournaments…) pour l'application Qt.

    from hand_history import list_tournaments, parse_file, replay_steps, pushfold_spot
    tournois = list_tournaments(DOSSIER)               # fichiers d'historique + résumé de tournoi
    mains = parse_file(tournois[0]["path"])            # liste de Hand
    etapes = replay_steps(mains[0])                    # états successifs de la table
    spot = pushfold_spot(mains[0])                     # situation push/fold du héros (ou None)
"""
import rooms
from hand_model import Event, Hand  # noqa: F401  (réexportés : anciens imports « from hand_history import Hand »)
from rooms import parse_hand, parse_text  # noqa: F401  (toutes salles)
from rooms.winamax import (DEFAULT_DIR as DEFAULT_HISTORY_DIR, KINDS, parse_summary,  # noqa: F401
                           tournament_kind)

RANK_ORDER = "23456789TJQKA"
GRID_RANKS = "AKQJT98765432"


def find_history_dirs(base=None):
    """Dossiers d'historiques Winamax (l'application Qt ne gère que Winamax)."""
    return rooms.winamax.find_folders(base)


def list_tournaments(folder):
    """Fichiers d'historique d'un dossier (salle détectée), du plus récent au plus ancien, avec leur résumé."""
    return rooms.for_folder(folder).list_files(folder)


def parse_file(path):
    """Toutes les mains d'un fichier d'historique (dans l'ordre du fichier)."""
    with open(path, encoding="utf-8", errors="replace") as f:
        return [h for h, _ in parse_text(f.read())]


# --------------------------------------------------------------------------------------
# Rejeu
# --------------------------------------------------------------------------------------
def fmt_chips(x):
    return f"{x:.2f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x)


def describe(e):
    if e.kind == "ante":
        return f"{e.player} paie l'ante {fmt_chips(e.amount)}"
    if e.kind == "sb":
        return f"{e.player} paie la petite blinde {fmt_chips(e.amount)}"
    if e.kind == "bb":
        return f"{e.player} paie la grosse blinde {fmt_chips(e.amount)}"
    tail = " (all-in)" if e.allin else ""
    return {"fold": f"{e.player} se couche",
            "check": f"{e.player} checke",
            "call": f"{e.player} suit {fmt_chips(e.amount)}{tail}",
            "bet": f"{e.player} mise {fmt_chips(e.amount)}{tail}",
            "raise": f"{e.player} relance à {fmt_chips(e.to)}{tail}",
            "show": (f"{e.player} jette ses cartes : {' '.join(e.cards)}" if "mucks" in (e.text or "")
                     else f"{e.player} montre {' '.join(e.cards)}"),
            "collect": f"{e.player} remporte {fmt_chips(e.amount)}",
            "return": f"Mise non payée rendue à {e.player} : {fmt_chips(e.amount)}",
            "board": f"{e.street.capitalize()} : {' '.join(e.cards)}"}.get(e.kind, e.text)


def replay_steps(hand):
    """Liste d'états successifs de la table. Chaque état :
       players : {nom: {stack, bet, folded, allin, cards, won}} ; pot (jetons déjà au milieu) ;
       board ; street ; text (action qui vient d'avoir lieu) ; actor."""
    players = {s["name"]: {"stack": s["stack"], "bet": 0, "folded": False, "allin": False,
                           "cards": list(hand.hero_cards) if s["name"] == hand.hero else [], "won": 0}
               for s in hand.seats}
    state = {"pot": hand.escape, "board": [], "street": "Début", "text": "Début de la main", "actor": ""}

    def snap():
        return {"players": {k: dict(v, cards=list(v["cards"])) for k, v in players.items()},
                "pot": state["pot"], "board": list(state["board"]), "street": state["street"],
                "text": state["text"], "actor": state["actor"]}

    def sweep():
        for p in players.values():
            state["pot"] += p["bet"]
            p["bet"] = 0

    steps = [snap()]
    posts = [e for e in hand.events if e.street == "BLINDS"]
    for e in posts:
        p = players[e.player]
        p["stack"] -= e.amount
        if e.kind == "ante":
            state["pot"] += e.amount
        else:
            p["bet"] += e.amount
        p["allin"] = p["allin"] or e.allin or p["stack"] <= 0
    if posts:
        state["street"] = "Préflop"
        state["text"] = "Antes et blindes posées"
        state["actor"] = ""
        steps.append(snap())

    showdown_shown = False
    collecting = False
    for e in hand.events:
        if e.street == "BLINDS":
            continue
        state["actor"] = e.player
        if e.kind == "board":
            sweep()
            state["board"] += e.cards
            state["street"] = e.street.capitalize()
            state["actor"] = ""
        elif e.kind == "show":
            players[e.player]["cards"] = list(e.cards)
            state["street"] = "Abattage"
            if not showdown_shown:
                sweep()
                showdown_shown = True
        elif e.kind == "return":                    # mise non payée rendue (PokerStars : « Uncalled bet … returned »)
            p = players[e.player]
            p["stack"] += e.amount
            p["bet"] -= e.amount
            if p["stack"] > 0:
                p["allin"] = False
        elif e.kind == "collect":
            if not collecting:
                sweep()
                collecting = True
            players[e.player]["stack"] += e.amount
            players[e.player]["won"] += e.amount
            state["pot"] -= e.amount
        else:
            p = players[e.player]
            if e.kind == "fold":
                p["folded"] = True
            elif e.kind in ("call", "bet"):
                p["stack"] -= e.amount
                p["bet"] += e.amount
            elif e.kind == "raise":
                p["stack"] -= e.to - p["bet"]
                p["bet"] = e.to
            if e.allin or (e.kind in ("call", "bet", "raise") and p["stack"] <= 0):
                p["allin"] = True
            if state["street"] == "Début":
                state["street"] = "Préflop"
        state["text"] = describe(e)
        steps.append(snap())
    if collecting and state["pot"] > 1e-9:          # ce qui reste au milieu : le rake
        state["text"] = f"Rake : {fmt_chips(round(state['pot'], 2))}"
        state["actor"] = ""
        state["pot"] = 0
        steps.append(snap())
    return steps


def hero_net(hand):
    """Gain net du héros sur la main (jetons), d'après le rejeu."""
    if not hand.hero:
        return 0
    final = replay_steps(hand)[-1]["players"][hand.hero]["stack"]
    return final - hand.seat_of(hand.hero)["stack"]


# --------------------------------------------------------------------------------------
# Lien avec le solveur push/fold
# --------------------------------------------------------------------------------------
def hand_class(cards):
    """['Ah', 'Kd'] -> ('AKo', indice 0..168 dans l'ordre de la grille 13x13)."""
    (r1, s1), (r2, s2) = (cards[0][0], cards[0][1]), (cards[1][0], cards[1][1])
    if RANK_ORDER.index(r1) < RANK_ORDER.index(r2):
        r1, r2, s1, s2 = r2, r1, s2, s1
    i, j = GRID_RANKS.index(r1), GRID_RANKS.index(r2)
    if r1 == r2:
        return r1 + r2, i * 13 + i
    if s1 == s2:
        return r1 + r2 + "s", i * 13 + j          # suited : au-dessus de la diagonale
    return r1 + r2 + "o", j * 13 + i              # offsuit : en dessous


def positions(hand):
    """Nom du joueur à chaque position : dict BTN/SB/BB (BTN absent en heads-up)."""
    pos = {}
    for e in hand.events:
        if e.kind == "sb" and "SB" not in pos:
            pos["SB"] = e.player
        elif e.kind == "bb" and "BB" not in pos:
            pos["BB"] = e.player
    btn = next((s["name"] for s in hand.seats if s["seat"] == hand.button), None)
    if len(hand.seats) == 3 and btn and btn not in pos.values():
        pos["BTN"] = btn
    return pos


def pushfold_spot(hand):
    """Situation du héros vue par le solveur push/fold, ou None si la main ne s'y prête pas.
    Renvoie dict(mode 'hu'/'3p', stacks en BB (avant mises) dans l'ordre du solveur, node, label, index,
    action du héros, explication)."""
    if not hand.hero or len(hand.hero_cards) != 2 or hand.bb <= 0 or len(hand.seats) not in (2, 3):
        return None
    pos = positions(hand)
    order = ["BTN", "SB", "BB"] if len(hand.seats) == 3 else ["SB", "BB"]
    if any(p not in pos for p in order):
        return None
    hero_pos = next((p for p, n in pos.items() if n == hand.hero), None)
    if hero_pos is None:
        return None
    stacks = [hand.seat_of(pos[p])["stack"] / hand.bb for p in order]
    pre = [e for e in hand.events if e.street == "PREFLOP" and e.kind in ("fold", "check", "call", "bet", "raise")]
    before, hero_action = [], None
    for e in pre:
        if e.player == hand.hero:
            hero_action = e
            break
        before.append(e)

    def act(position):
        """Action (avant le héros) d'un joueur : 'fold', 'push', 'call' ou 'autre'."""
        e = next((x for x in before if x.player == pos[position]), None)
        if e is None:
            return None
        if e.kind == "fold":
            return "fold"
        if e.kind == "raise" and e.allin:
            return "push"
        if e.kind == "call" and any(x.kind == "raise" and x.allin for x in before[:before.index(e)]):
            return "call"
        return "autre"

    node = None
    if len(order) == 3:
        if hero_pos == "BTN":
            node = "btn_push"
        elif hero_pos == "SB":
            node = {"fold": "sb_push", "push": "sb_call_btn"}.get(act("BTN"))
        else:
            node = {("fold", "push"): "bb_call_sb", ("push", "fold"): "bb_call_btn",
                    ("push", "call"): "bb_call_btn_sb"}.get((act("BTN"), act("SB")))
    else:
        if hero_pos == "SB":
            node = "push"
        else:
            node = "call" if act("SB") == "push" else None
    label, index = hand_class(hand.hero_cards)
    if hero_action is None:
        did = "aucune action (main finie avant son tour)"
    elif hero_action.kind == "fold":
        did = "fold"
    elif hero_action.allin and hero_action.kind in ("raise", "call", "bet"):
        did = "push" if hero_action.kind != "call" else "call"
    else:
        did = describe(hero_action).replace(hand.hero + " ", "")
    return {"mode": "3p" if len(order) == 3 else "hu", "stacks": stacks, "order": order, "node": node,
            "hero_pos": hero_pos, "label": label, "index": index, "hero_did": did,
            "ante": hand.ante, "sb": hand.sb, "bb": hand.bb,
            # prime de chaque joueur (€, ordre du solveur) dans les tournois KO, sinon None
            "bounties": [hand.seat_of(pos[p]).get("bounty") for p in order]}
