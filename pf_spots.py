"""
Situations push/fold du héros, lues dans les mains (aucun calcul de solveur ici).

Fait partie du cœur gratuit : la base de mains (hand_db) enregistre ces situations à l'import, si bien que le
module push/fold (extras/ : revue, solveur) les trouve déjà prêtes, sans réimport, quand il est activé.
"""
import math

import numpy as np

import rooms
from hand_history import parse_file, pushfold_spot

STACK_STEP = 0.5                       # arrondi des stacks (BB)
ANTE_STEP = 0.025                      # arrondi de l'ante (fraction de BB)
FIRST_IN = ("btn_push", "sb_push", "push")
POS_LABEL = {("3p", "btn_push"): "BTN (3 j.)", ("3p", "sb_push"): "SB (3 j.)", ("hu", "push"): "SB (HU)"}


# --------------------------------------------------------------------------------------
# Collecte
# --------------------------------------------------------------------------------------
def solve_key(spot):
    """Clé de calcul : stacks plafonnés (au-delà du plus gros adversaire, les jetons ne comptent pas)
    puis arrondis, rapport sb/bb, ante/bb arrondie."""
    st = np.asarray(spot["stacks"], dtype=float)
    capped = [min(s, max(np.delete(st, i))) for i, s in enumerate(st)]
    ante = round(round(spot["ante"] / spot["bb"] / ANTE_STEP) * ANTE_STEP, 4)
    # un stack doit couvrir au moins sa blinde et son ante (sinon le joueur est all-in d'office)
    floor = math.ceil((1.0 + ante) / STACK_STEP) * STACK_STEP
    stacks = tuple(max(floor, round(c / STACK_STEP) * STACK_STEP) for c in capped)
    return (spot["mode"], stacks, round(spot["sb"] / spot["bb"], 3), ante)


def hero_first_action(hand):
    return next((e for e in hand.events if e.street == "PREFLOP" and e.player == hand.hero
                 and e.kind in ("fold", "check", "call", "bet", "raise")), None)


def effective_stack(spot):
    """Stack effectif du héros (BB) face aux joueurs encore en jeu derrière lui."""
    st = dict(zip(spot["order"], spot["stacks"]))
    hero = st[spot["hero_pos"]]
    if spot["node"] == "btn_push":
        others = [st["SB"], st["BB"]]
    else:                                        # SB : seul le BB reste
        others = [st["BB"]]
    return min(hero, max(others))


def classify(hand, spot, eff_bb):
    """'push', 'fold' ou 'autre' (limp, min-raise…). Une relance qui engage presque tout le stack
    effectif compte comme un push."""
    e = hero_first_action(hand)
    if e is None:
        return None
    if e.kind == "fold":
        return "fold"
    if e.kind in ("raise", "bet") and (e.allin or (e.to or e.amount) >= 0.85 * eff_bb * hand.bb):
        return "push"
    return "autre"


def record_for(hand, path, tournament, kind, spot=None):
    """Situation « premier à parler » du héros dans cette main (dict), ou None."""
    spot = spot if spot is not None else pushfold_spot(hand)
    if not spot or spot["node"] not in FIRST_IN:
        return None
    eff = effective_stack(spot)
    action = classify(hand, spot, eff)
    if action is None:
        return None
    return {"path": path, "tournament": tournament, "kind": kind, "date": hand.date,
            "number": hand.number, "hand_id": hand.hand_id, "node": spot["node"], "mode": spot["mode"],
            "pos": POS_LABEL[(spot["mode"], spot["node"])], "label": spot["label"],
            "index": spot["index"], "cards": " ".join(hand.hero_cards), "stacks": spot["stacks"],
            "order": spot["order"], "eff": eff, "action": action, "key": solve_key(spot),
            "bounties": spot.get("bounties"), "bb": spot["bb"]}


def key_from_json(k):
    """Clé relue depuis JSON (listes) -> tuple hashable identique à solve_key."""
    mode, stacks, sb, ante = k
    return (mode, tuple(float(x) for x in stacks), sb, ante)


def collect_records(folder, kinds=None, progress=None):
    """Toutes les situations « premier à parler » du héros, lues directement dans les fichiers
    (sans base de données). kinds : ensemble de types ('mtt', 'sng', 'cash')."""
    out = []
    room = rooms.for_folder(folder)
    tournaments = room.list_files(folder)
    for k, t in enumerate(tournaments):
        summary = room.parse_summary(t["summary_path"]) if t["summary_path"] else {}
        kind = room.tournament_kind(t, summary)
        if kinds and kind not in kinds:
            continue
        for hand in parse_file(t["path"]):
            r = record_for(hand, t["path"], t["name"], kind)
            if r is not None:
                out.append(r)
        if progress and k % 20 == 0:
            progress(k + 1, len(tournaments))
    return out
