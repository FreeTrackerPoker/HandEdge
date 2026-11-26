"""
Modèle commun d'une main, quelle que soit la salle (Winamax, PokerStars…).

Chaque module de rooms/ lit le format de sa salle et produit ces objets ; tout le reste (rejeu, stats, all-in EV,
revue push/fold) ne travaille que sur Hand et Event.
"""
from dataclasses import dataclass, field


def num(s):
    """'500' -> 500 ; '0.25' -> 0.25 (garde des entiers quand c'est possible, pour l'affichage)."""
    v = float(s)
    return int(v) if v.is_integer() else v


@dataclass
class Event:
    street: str            # "BLINDS", "PREFLOP", "FLOP", "TURN", "RIVER", "SHOWDOWN"
    kind: str              # ante, sb, bb, fold, check, call, bet, raise, show, collect, board
    player: str = ""
    amount: float = 0      # montant ajouté (ou gagné pour collect)
    to: float = 0          # pour raise : montant total de la mise après relance
    allin: bool = False
    cards: list = field(default_factory=list)
    text: str = ""         # ligne d'origine


@dataclass
class Hand:
    hand_id: str
    tournament: str
    level: str
    ante: float
    sb: float
    bb: float
    date: str              # « AAAA/MM/JJ HH:MM:SS », heure UTC
    table: str
    max_seats: int
    button: int
    seats: list            # [{seat, name, stack, bounty}]
    hero: str = ""
    hero_cards: list = field(default_factory=list)
    events: list = field(default_factory=list)
    board: list = field(default_factory=list)
    number: int = 0        # rang de la main dans le fichier (1, 2, ...)
    escape: float = 0      # argent ajouté au pot par la salle (parties « Escape » de Winamax)
    room: str = ""         # salle d'origine ("winamax", "pokerstars"…)

    def seat_of(self, name):
        return next(s for s in self.seats if s["name"] == name)
