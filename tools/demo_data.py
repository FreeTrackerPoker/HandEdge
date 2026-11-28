"""
Données de démonstration : historiques Winamax FICTIFS (joueurs, mains et résultats inventés), pour les captures
d'écran du site et pour tester HandEdge sans ses propres mains.

    ./venv/bin/python tools/demo_data.py <dossier de sortie> [--graine 7]

Le simulateur joue des parties complètes à 3 joueurs (Expresso, Expresso Nitro et plusieurs MTT à tables de 3, avec
ou sans primes KO ; noms de MTT inventés, sauf TRIDENT SPACE KO) avec de
vraies cartes, des décisions simples mais crédibles, tapis, abattages, pots secondaires et primes, et écrit chaque
main au format exact des historiques Winamax (mêmes lignes que les vrais fichiers). HandEdge les importe donc
comme de vraies mains : toutes les pages (résultats, sessions, stats, replayer, EV all-in) sont cohérentes.

On simule plus de tournois que nécessaire puis on en garde une sélection qui donne une progression présentable
(chaque tournoi est un fichier autonome : la sélection ne casse aucune cohérence). Rien ici ne vient de vraies mains.
"""
import argparse
import math
import os
import random
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import equity as EQ  # noqa: E402

HERO = "Hero"
RANKS = "23456789TJQKA"
RANK_NAMES = ["2", "3", "4", "5", "6", "7", "8", "9", "10", "Jack", "Queen", "King", "Ace"]
CATEGORIES = ["High card", "One pair", "Two pairs", "Trips", "Straight", "Flush", "Full house", "Four of a kind",
              "Straight flush"]
LEVELS = [(10, 20), (15, 30), (20, 40), (30, 60), (40, 80), (50, 100), (60, 120), (80, 160), (100, 200), (125, 250),
          (150, 300), (200, 400), (250, 500), (300, 600), (400, 800), (500, 1000), (600, 1200), (800, 1600),
          (1000, 2000), (1250, 2500), (1500, 3000), (2000, 4000), (2500, 5000)]
LEVELS_TEXT = "Levels : [" + ",".join(f"{a}-{b}:0:90:holdem-no-limit" for a, b in LEVELS) + "]"
EXPRESSO = [(0.25, "0.23€ + 0.02€"), (0.50, "0.46€ + 0.04€"), (1.0, "0.93€ + 0.07€"), (2.0, "1.86€ + 0.14€")]
# Sit & Go à 3 : (nom, durée d'un niveau en s, poids des buy-ins de EXPRESSO, poids du format)
SNG_FORMATS = [("Expresso", 180, [40, 35, 20, 5], 70), ("Expresso Nitro", 120, [30, 40, 25, 5], 30)]
# MTT (noms inventés, sauf TRIDENT SPACE KO) : (nom, buy-in total, KO ?, champ min-max, durée d'un niveau, poids)
MTT_FORMATS = [("TRIDENT SPACE KO", 1.0, True, (320, 1150), 240, 30),
               ("NIGHT TURBO", 0.5, False, (400, 1500), 180, 20),
               ("DEEP STACK", 2.0, False, (150, 600), 360, 15),
               ("MYSTERY KO", 5.0, True, (90, 350), 300, 15),
               ("FREEZEOUT 10", 10.0, False, (60, 250), 360, 8),
               ("SUNDAY MAIN KO", 3.0, True, (500, 2000), 300, 12)]
EXPRESSO_MULT = [(2, 70), (4, 15), (6, 8), (10, 5), (25, 1.5), (100, 0.5)]

SYL = ["ka", "ri", "to", "mo", "lu", "na", "ze", "po", "ki", "ra", "vo", "li", "su", "fe", "do", "ma", "ti", "ga", "be"]
WORDS = ["river", "flop", "nuts", "chip", "ace", "bluff", "shark", "fish", "king", "queen", "jack", "turbo", "allin",
         "tilt", "lucky", "cooler", "pocket", "blind", "ante", "felt"]


def fake_name(rng, used):
    """Pseudo inventé (syllabes + mot + chiffres) : improbable qu'il corresponde à un vrai joueur."""
    while True:
        style = rng.random()
        if style < 0.4:
            n = "".join(rng.choice(SYL) for _ in range(rng.randint(2, 3))).capitalize() + str(rng.randint(10, 999))
        elif style < 0.75:
            n = rng.choice(WORDS) + "_" + "".join(rng.choice(SYL) for _ in range(2)) + str(rng.randint(1, 99))
        else:
            n = rng.choice(WORDS).capitalize() + rng.choice(WORDS).capitalize() + str(rng.randint(1, 9999))
        if n not in used and n != HERO:
            used.add(n)
            return n


def money(x):
    """0.5 -> '0.50€', 1 -> '1€', 1394.4 -> '1394.40€' (comme Winamax)."""
    return f"{int(round(x))}€" if abs(x - round(x)) < 1e-9 else f"{x:.2f}€"


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


# --------------------------------------------------------------------------------------
# Force des mains (décisions des joueurs simulés)
# --------------------------------------------------------------------------------------
def chen(c1, c2):
    """Formule de Chen (force préflop), ~ -1 (72o) à 20 (AA)."""
    pts = {12: 10, 11: 8, 10: 7, 9: 6}
    r1, r2 = sorted((RANKS.index(c1[0]), RANKS.index(c2[0])), reverse=True)
    score = pts.get(r1, (r1 + 2) / 2)
    if r1 == r2:
        return max(5, score * 2)
    if c1[1] == c2[1]:
        score += 2
    gap = r1 - r2 - 1
    score -= [0, 1, 2, 4][min(gap, 3)] + (1 if gap >= 4 else 0)
    if gap <= 1 and r1 < 10:
        score += 1
    return score


def category(cards):
    """Catégorie de la meilleure main (0 carte haute … 8 quinte flush) pour 5 à 7 cartes."""
    ranks = [RANKS.index(c[0]) for c in cards]
    counts = sorted((ranks.count(r) for r in set(ranks)), reverse=True)
    suits = [c[1] for c in cards]
    flush = max(suits.count(s) for s in set(suits)) >= 5
    rs = set(ranks) | ({-1} if 12 in ranks else set())
    straight = any(all((r - k) in rs for k in range(5)) for r in rs)
    if counts[0] == 4:
        return 7
    if counts[0] == 3 and len(counts) > 1 and counts[1] >= 2:
        return 6
    if flush:
        return 5
    if straight:
        return 4
    if counts[0] == 3:
        return 3
    if counts[0] == 2 and len(counts) > 1 and counts[1] == 2:
        return 2
    return 1 if counts[0] == 2 else 0


def describe(score):
    cat = score >> 20
    top = (score >> 16) & 15
    return f"{CATEGORIES[cat]} : {RANK_NAMES[top]}"


# --------------------------------------------------------------------------------------
# Une main (2 à 6 joueurs) écrite au format Winamax
# --------------------------------------------------------------------------------------
class HandSim:
    def __init__(self, rng, players, button, sb, bb, ante, skill):
        self.rng, self.sb, self.bb, self.ante, self.skill = rng, sb, bb, ante, skill
        self.seats = [p for p in players if p["stack"] > 0]           # ordre des sièges
        n = len(self.seats)
        bi = next(i for i, p in enumerate(self.seats) if p["seat"] == button)
        self.btn = self.seats[bi]
        if n == 2:
            self.sbp, self.bbp = self.btn, self.seats[(bi + 1) % 2]
            self.pre_order, self.post_order = [self.btn, self.bbp], [self.bbp, self.btn]
        else:
            self.sbp, self.bbp = self.seats[(bi + 1) % n], self.seats[(bi + 2) % n]
            # préflop : du joueur après la grosse blinde jusqu'à elle ; après le flop : de la petite blinde au bouton
            self.pre_order = [self.seats[(bi + 3 + k) % n] for k in range(n)]
            self.post_order = [self.seats[(bi + 1 + k) % n] for k in range(n)]
        self.role = {id(self.btn): "button", id(self.sbp): "small blind", id(self.bbp): "big blind"}
        if n == 2:
            self.role[id(self.btn)] = "small blind"
        self.lines, self.total, self.street = [], {}, {}
        self.folded, self.allin = set(), set()
        self.start = {p["name"]: p["stack"] for p in self.seats}
        deck = [r + s for r in RANKS for s in "cdhs"]
        rng.shuffle(deck)
        self.cards = {p["name"]: [deck.pop(), deck.pop()] for p in self.seats}
        self.deck, self.board = deck, []

    # ---- jetons
    def put(self, p, amount):
        amount = min(amount, p["stack"])
        p["stack"] -= amount
        self.total[p["name"]] = self.total.get(p["name"], 0) + amount
        self.street[p["name"]] = self.street.get(p["name"], 0) + amount
        if p["stack"] == 0:
            self.allin.add(p["name"])
        return amount

    def live(self):
        return [p for p in self.seats if p["name"] not in self.folded]

    def can_act(self, p):
        return p["name"] not in self.folded and p["name"] not in self.allin

    def pot(self):
        return sum(self.total.values())

    # ---- décisions (simples : force de la main, profondeur, cote du pot)
    def decide(self, p, street, cur_bet, raises):
        name, stack = p["name"], p["stack"]
        mine = self.street.get(name, 0)
        to_call = cur_bet - mine
        eff = min(stack + mine, max(q["stack"] + self.street.get(q["name"], 0) for q in self.live() if q is not p)) / self.bb
        noise = self.rng.gauss(0, 1.2) + (self.skill if name == HERO else 0)
        rng = self.rng
        if street == "PREFLOP":
            s = chen(*self.cards[name]) + noise
            if to_call <= 0:                                              # grosse blinde, personne n'a relancé
                if s >= 11 and rng.random() < 0.6:
                    return ("raise", min(stack + mine, cur_bet + 2 * self.bb))
                return ("check",)
            if cur_bet <= self.bb:                                        # personne n'a relancé
                behind = len(self.pre_order) - 1 - self.pre_order.index(p)   # joueurs qui parlent encore après lui
                tight = 0.9 * max(0, behind - 2)                              # tables à 6 : plus serré en début de parole
                if eff <= 13:
                    thr = 7.5 + tight - (13 - eff) * 0.25 - (1.5 if p is self.btn and len(self.seats) == 3 else 0)
                    if s >= thr:
                        return ("raise", stack + mine)                    # tapis
                    if p is self.sbp and s >= 4 and rng.random() < 0.25:
                        return ("call",)
                    return ("fold",)
                if s >= (6.5 if p is self.btn else 7.5) + tight:
                    return ("raise", min(stack + mine, int(self.bb * rng.choice([2, 2, 2.2, 2.5]))))
                if p is self.sbp and s >= 5 and rng.random() < 0.35:
                    return ("call",)
                return ("fold",)
            # face à une relance
            big = to_call >= 0.4 * (stack + mine) or any(q["name"] in self.allin for q in self.live())
            if big or raises >= 2:
                thr = 9.5 if eff > 20 else 8 if eff > 10 else 6.5
                if to_call <= 0.15 * (self.pot()):                         # très bonne cote
                    thr -= 2
                return ("call",) if s >= thr else ("fold",)
            if s >= 10.5 and eff <= 30:
                return ("raise", stack + mine)
            return ("call",) if s >= 7 else ("fold",)
        # après le flop
        cat = category(self.cards[name] + self.board) + noise * 0.25
        pot = self.pot()
        if to_call <= 0:
            if cat >= 1 and rng.random() < 0.7 or rng.random() < 0.15:
                return ("bet", min(stack, max(self.bb, int(pot * rng.choice([0.5, 0.55, 0.66, 0.75])))))
            return ("check",)
        if cat >= 2 and raises < 2 and rng.random() < 0.35:
            return ("raise", stack + mine)
        if cat >= 1.6 or (cat >= 0.8 and to_call <= 0.8 * pot) or rng.random() < 0.08:
            return ("call",)
        return ("fold",)

    # ---- un tour d'enchères
    def betting(self, street, order, cur_bet):
        min_raise, raises = self.bb, 0
        pending = [p for p in order if self.can_act(p)]
        while pending and len(self.live()) > 1:
            p = pending.pop(0)
            if not self.can_act(p):
                continue
            others = [q for q in self.live() if q is not p and q["name"] not in self.allin]
            mine = self.street.get(p["name"], 0)
            if not others and mine >= cur_bet:
                continue
            act = self.decide(p, street, cur_bet, raises)
            name = p["name"]
            if act[0] == "fold" and cur_bet - mine <= 0:
                act = ("check",)
            if act[0] in ("raise", "bet") and not others:                 # personne à relancer : on suit
                act = ("call",) if cur_bet > mine else ("check",)
            if act[0] == "fold":
                self.folded.add(name)
                self.lines.append(f"{name} folds")
            elif act[0] == "check":
                if cur_bet > mine:
                    act = ("call",)
                else:
                    self.lines.append(f"{name} checks")
                    continue
            if act[0] == "call":
                paid = self.put(p, cur_bet - mine)
                self.lines.append(f"{name} calls {paid}" + (" and is all-in" if name in self.allin else ""))
            elif act[0] in ("raise", "bet"):
                to = min(act[1], p["stack"] + mine)
                if to < cur_bet + min_raise and to < p["stack"] + mine:
                    to = min(cur_bet + min_raise, p["stack"] + mine)
                if to <= cur_bet:                                         # pas assez pour relancer : il suit
                    paid = self.put(p, cur_bet - mine)
                    self.lines.append(f"{name} calls {paid}" + (" and is all-in" if name in self.allin else ""))
                    continue
                self.put(p, to - mine)
                tail = " and is all-in" if name in self.allin else ""
                if cur_bet == 0:
                    self.lines.append(f"{name} bets {to}{tail}")
                else:
                    self.lines.append(f"{name} raises {to - cur_bet} to {to}{tail}")
                min_raise = max(min_raise, to - cur_bet)
                cur_bet = to
                raises += 1
                i = order.index(p)
                pending = [q for q in order[i + 1:] + order[:i] if self.can_act(q)]

    # ---- la main entière
    def play(self, header, table_line, seat_line):
        L = [header, table_line] + [seat_line(p) for p in self.seats] + ["*** ANTE/BLINDS ***"]
        if self.ante:
            for p in self.post_order:
                a = self.put(p, self.ante)
                L.append(f"{p['name']} posts ante {a}" + (" and is all-in" if p["name"] in self.allin else ""))
        self.street = {}
        for p, amt, what in ((self.sbp, self.sb, "small blind"), (self.bbp, self.bb, "big blind")):
            if p["stack"] > 0:
                a = self.put(p, amt)
                L.append(f"{p['name']} posts {what} {a}" + (" and is all-in" if p["name"] in self.allin else ""))
        L.append(f"Dealt to {HERO} [{' '.join(self.cards[HERO])}]")
        L.append("*** PRE-FLOP *** ")
        self.lines = L
        self.betting("PREFLOP", self.pre_order, max(self.street.values() or [0]))
        for street, n in (("FLOP", 3), ("TURN", 1), ("RIVER", 1)):
            if len(self.live()) < 2:
                break
            prev = list(self.board)
            self.board += [self.deck.pop() for _ in range(n)]
            shown = f"[{' '.join(prev)}][{' '.join(self.board[len(prev):])}]" if prev else f"[{' '.join(self.board)}]"
            self.lines.append(f"*** {street} *** {shown}")
            self.street = {}
            if sum(1 for p in self.live() if p["name"] not in self.allin) >= 2:
                self.betting(street, self.post_order, 0)
        return self.finish()

    def finish(self):
        L, live = self.lines, self.live()
        total = self.pot()
        won, showed = {}, {}
        if len(live) == 1:
            w = live[0]
            w["stack"] += total
            won[w["name"]] = total
            L.append(f"{w['name']} collected {total} from pot")
        else:
            while len(self.board) < 5:                                    # tapis : le board se termine
                prev = list(self.board)
                n = 3 if not prev else 1
                self.board += [self.deck.pop() for _ in range(n)]
                st = {3: "FLOP", 4: "TURN", 5: "RIVER"}[len(self.board)]
                shown = f"[{' '.join(prev)}][{' '.join(self.board[len(prev):])}]" if prev else f"[{' '.join(self.board)}]"
                L.append(f"*** {st} *** {shown}")
            L.append("*** SHOW DOWN ***")
            scores = {}
            for p in live:
                sc = int(EQ.evaluate7([[EQ.card_id(c) for c in self.cards[p["name"]] + self.board]])[0])
                scores[p["name"]] = sc
                showed[p["name"]] = describe(sc)
                L.append(f"{p['name']} shows [{' '.join(self.cards[p['name']])}] ({showed[p['name']]})")
            # pots : par niveaux de mise des joueurs encore en jeu (Winamax : « main pot », « side pot 1 »…)
            levels = sorted({self.total[p["name"]] for p in live})
            slices, prev = [], 0
            for lv in levels:
                amt = sum(min(c, lv) - min(c, prev) for c in self.total.values())
                elig = [p for p in live if self.total[p["name"]] >= lv]
                if amt > 0:
                    slices.append((amt, elig))
                prev = lv
            out = []
            for k, (amt, elig) in enumerate(slices):
                best = max(scores[p["name"]] for p in elig)
                winners = [p for p in self.seats if p in elig and scores[p["name"]] == best]
                share, rest = divmod(amt, len(winners))
                label = "pot" if len(slices) == 1 else ("main pot" if k == 0 else f"side pot {k}")
                for i, w in enumerate(winners):
                    got = share + (rest if i == 0 else 0)
                    w["stack"] += got
                    won[w["name"]] = won.get(w["name"], 0) + got
                    out.append(f"{w['name']} collected {got} from {label}")
            L += out[::-1] if len(slices) > 1 else out
        L.append("*** SUMMARY ***")
        L.append(f"Total pot {total} | No rake")
        if self.board:
            L.append(f"Board: [{' '.join(self.board)}]")
        for p in self.seats:
            name, role = p["name"], self.role.get(id(p), "")
            r = f" ({role})" if role else ""
            if name in showed:
                cards = " ".join(self.cards[name])
                if won.get(name):
                    L.append(f"Seat {p['seat']}: {name}{r} showed [{cards}] and won {won[name]} with {showed[name]}")
                else:
                    L.append(f"Seat {p['seat']}: {name}{r} showed [{cards}] and lost with {showed[name]}")
            elif won.get(name):
                L.append(f"Seat {p['seat']}: {name}{r} won {won[name]}")
        busted = [p["name"] for p in self.seats if p["stack"] == 0]
        hero_won_vs = [n for n in busted if n != HERO and won.get(HERO)]
        return "\n".join(L), busted, hero_won_vs


def next_button(players, button):
    seats = sorted(p["seat"] for p in players if p["stack"] > 0)
    after = [s for s in seats if s > button]
    return after[0] if after else seats[0]


# --------------------------------------------------------------------------------------
# Tournois
# --------------------------------------------------------------------------------------
def play_expresso(rng, start, skill):
    name, level_s, price_w, _ = rng.choices(SNG_FORMATS, weights=[f[3] for f in SNG_FORMATS])[0]
    price, buyin_txt = rng.choices(EXPRESSO, weights=price_w)[0]
    tid = rng.randint(1_200_000_000, 1_999_999_999)
    hid = rng.randint(10 ** 18, 9 * 10 ** 18)
    used = set()
    seats = rng.sample([1, 2, 3], 3)
    players = [{"name": HERO, "stack": 500, "seat": seats[0]}] + \
              [{"name": fake_name(rng, used), "stack": 500, "seat": s} for s in seats[1:]]
    players.sort(key=lambda p: p["seat"])
    button = rng.choice([1, 2, 3])
    t, hands, place = start, [], None
    n = 1
    while sum(p["stack"] > 0 for p in players) > 1 and n < 250:
        lvl = min(int((t - start).total_seconds() // level_s), len(LEVELS) - 1)
        sb, bb = LEVELS[lvl]
        header = (f'Winamax Poker - Tournament "{name}" buyIn: {buyin_txt} level: {lvl + 1} - HandId: #{hid}-{n}-'
                  f'{int(t.timestamp())} - Holdem no limit ({sb}/{bb}) - {t:%Y/%m/%d %H:%M:%S} UTC')
        table = f"Table: '{name}({tid})#0' 3-max (real money) Seat #{button} is the button"
        h = HandSim(rng, players, button, sb, bb, 0, skill)
        text, busted, _ = h.play(header, table, lambda p: f"Seat {p['seat']}: {p['name']} ({p['stack']})")
        hands.append(text)
        alive = sum(p["stack"] > 0 for p in players)
        if HERO in busted:
            place = alive + 1
            break
        t += timedelta(seconds=rng.randint(18, 42))
        n += 1
        button = next_button(players, button)
    if place is None:
        place = 1 if next(p for p in players if p["name"] == HERO)["stack"] > 0 else 2
    mult = rng.choices([m for m, _ in EXPRESSO_MULT], weights=[w for _, w in EXPRESSO_MULT])[0]
    prize = mult * price if place == 1 else 0.0
    played = int((t - start).total_seconds()) + 25
    summary = [f"Winamax Poker - Tournament summary : {name}({tid})", f"Player : {HERO}", f"Buy-In : {buyin_txt}",
               "Registered players : 3", "Mode : sng", "Type : sitngo", f"Speed : {'nitro' if level_s < 180 else 'turbo'}", "Flight ID : 0", LEVELS_TEXT,
               f"Prizepool : {money(mult * price)}", f"Tournament started {start:%Y/%m/%d %H:%M:%S} UTC",
               f"You played {played // 60}min {played % 60}s ", f"You finished in {ordinal(place)} place"]
    if prize:
        summary.append(f"You won {money(prize)}")
    return {"name": name, "tid": tid, "start": start, "end": start + timedelta(seconds=played), "hands": hands,
            "summary": summary, "buyin": price, "won": prize, "place": place}


def play_mtt(rng, start, skill):
    """MTT à tables de 3 (TRIDENT SPACE KO, comme le vrai) ou de 6 (les autres), avec ou sans primes : on joue la table du héros ; les
    adversaires éliminés sont remplacés (rééquilibrage) ; place finale d'après la taille du champ restant."""
    tname, price, ko, (fmin, fmax), level_s, _ = rng.choices(MTT_FORMATS, weights=[f[5] for f in MTT_FORMATS])[0]
    rake = round(price * 0.1, 2)
    b0 = round(price * 0.5, 2) if ko else 0.0                          # prime de départ sur chaque tête
    to_pool = round(price - rake - b0, 2)                              # part du buy-in qui va au prize pool
    buyin_txt = f"{money(to_pool)} + {money(b0)} + {money(rake)}" if ko else f"{money(to_pool)} + {money(rake)}"
    field = rng.randint(fmin, fmax)
    tid = rng.randint(1_100_000_000, 1_199_999_999)
    hid = rng.randint(10 ** 18, 9 * 10 ** 18)
    size = 3 if tname.startswith("TRIDENT") else 6                    # joueurs par table
    table_no = rng.randint(1, field // size)
    used = set()

    def remaining(n):
        return max(1, int(field * math.exp(-n / 48)))

    def newcomer(seat, n):
        avg = 500 * field / remaining(n)
        return {"name": fake_name(rng, used), "stack": max(200, int(avg * rng.lognormvariate(0, 0.5))), "seat": seat,
                "bounty": round(b0 * (1 + rng.random() * n / 35), 2)}

    seats = rng.sample(range(1, size + 1), size)
    players = [{"name": HERO, "stack": 500, "seat": seats[0], "bounty": b0}] + \
              [{"name": fake_name(rng, used), "stack": 500, "seat": s, "bounty": b0} for s in seats[1:]]
    players.sort(key=lambda p: p["seat"])
    button, t, hands, n, cash_bounty, place = rng.choice(seats), start, [], 1, 0.0, None
    cap = rng.randint(95, 140)
    while n <= cap:
        lvl = min(int((t - start).total_seconds() // level_s), len(LEVELS) - 1)
        sb, bb = LEVELS[lvl]
        ante = max(1, int(bb * 0.15))
        header = (f'Winamax Poker - Tournament "{tname}" buyIn: {buyin_txt} level: {lvl + 1} - HandId: #{hid}-'
                  f'{n}-{int(t.timestamp())} - Holdem no limit ({ante}/{sb}/{bb}) - {t:%Y/%m/%d %H:%M:%S} UTC')
        table = f"Table: '{tname}({tid})#{table_no:04d}' {size}-max (real money) Seat #{button} is the button"
        h = HandSim(rng, players, button, sb, bb, ante, skill)
        seat_line = ((lambda p: f"Seat {p['seat']}: {p['name']} ({p['stack']}, {money(p['bounty'])} bounty)") if ko
                     else (lambda p: f"Seat {p['seat']}: {p['name']} ({p['stack']})"))
        text, busted, hero_ko = h.play(header, table, seat_line)
        hands.append(text)
        if HERO in busted:
            place = max(2, remaining(n))
            break
        hero = next(p for p in players if p["name"] == HERO)
        for name in busted:                                          # primes progressives : moitié en cash, moitié sur la tête
            victim = next(p for p in players if p["name"] == name)
            if ko and name in hero_ko:
                cash_bounty += victim["bounty"] / 2
                hero["bounty"] = round(hero["bounty"] + victim["bounty"] / 2, 2)
            i = players.index(victim)
            players[i] = newcomer(victim["seat"], n)
        t += timedelta(seconds=rng.randint(22, 48))
        n += 1
        button = next_button(players, button)
    if place is None:                                                # le héros a tenu jusqu'au bout de la simulation
        place = rng.choices([1, 2, 3, 4, 5, 6, 8, 10, 14, 20], weights=[6, 6, 7, 8, 8, 9, 10, 12, 14, 20])[0]
        if place == 1 and ko:
            cash_bounty += next(p for p in players if p["name"] == HERO)["bounty"]
    paid = max(3, int(field * 0.15))
    pool = round(field * to_pool, 2)
    weights = [1 / (k ** 0.95) for k in range(1, paid + 1)]
    prize = round(pool * weights[place - 1] / sum(weights), 2) if place <= paid else 0.0
    if 0 < prize < price * 1.2:
        prize = round(price * 1.2, 2)
    played = int((t - start).total_seconds()) + 30
    won = " + ".join(x for x in ([money(prize)] if prize else []) + ([f"Bounty {money(round(cash_bounty, 2))}"] if cash_bounty >= 0.01 else []))
    summary = [f"Winamax Poker - Tournament summary : {tname}({tid})", f"Player : {HERO}", f"Buy-In : {buyin_txt}",
               f"Registered players : {field}", "Mode : tt", f"Type : {'knockout' if ko else 'normal'}", "Speed : turbo", "Flight ID : 0",
               f"Prizepool : {money(pool)}", f"Tournament started {start:%Y/%m/%d %H:%M:%S} UTC",
               f"You played {played // 3600 and str(played // 3600) + 'h ' or ''}{played % 3600 // 60}min {played % 60}s ",
               f"You finished in {ordinal(place)} place"] + ([f"You won {won}"] if won else [])
    return {"name": tname, "tid": tid, "start": start, "end": start + timedelta(seconds=played),
            "hands": hands, "summary": summary, "buyin": price, "won": prize + cash_bounty, "place": place}


# --------------------------------------------------------------------------------------
# Calendrier et sélection
# --------------------------------------------------------------------------------------
def build(out, seed=7, first=datetime(2025, 11, 24), last=datetime(2026, 11, 22), target_roi={"sng": 0.10, "mtt": 0.15}):
    rng = random.Random(seed)
    # 1. sessions du soir (heure de Paris ~ UTC+1/+2) sur ~55 % des jours
    slots = []
    d = first
    while d <= last:
        if rng.random() < (0.45 if d.weekday() < 4 else 0.7):
            start = d.replace(hour=rng.choice([18, 19, 20, 20, 21, 21, 22]), minute=rng.randint(0, 59), tzinfo=timezone.utc)
            k = rng.randint(3, 9)
            t = start
            for _ in range(k):
                kind = "mtt" if rng.random() < 0.4 else "sng"
                slots.append((t, kind))
                t += timedelta(minutes=rng.randint(4, 11) if kind == "sng" else rng.randint(2, 6))
        d += timedelta(days=1)
    # 2. on simule ~4 tournois candidats par créneau, puis on choisit dans l'ordre pour suivre une courbe cible
    print(f"{len(slots)} tournois à placer, simulation des candidats…", flush=True)
    chosen, profit, invested = [], 0.0, 0.0
    by_kind = {"sng": [0.0, 0.0], "mtt": [0.0, 0.0]}                       # [profit, investi] par type
    by_fmt = {}                                                              # [profit, investi] par tournoi
    last = {}                                                                # dernier tournoi choisi, par type
    for i, (t, kind) in enumerate(slots):
        progress = i / max(1, len(slots) - 1)
        cands = [(play_mtt if kind == "mtt" else play_expresso)(rng, t, skill=1.0) for _ in range(4)]
        pk, ik = by_kind[kind]
        target = target_roi[kind] * (ik + cands[0]["buyin"]) * (0.4 + 0.6 * progress)  # chaque format monte doucement
        wave = (4 if kind == "sng" else 3) * math.sin(progress * 9 + (0 if kind == "sng" else 2))  # hauts et bas
        def dev(c):                                                           # écart à la courbe du type ET du tournoi
            pf, inf = by_fmt.get(c["name"], (0.0, 0.0))
            fmt_target = target_roi[kind] * (inf + c["buyin"]) * (0.4 + 0.6 * progress)
            repeat = 2.0 if c["name"] == last.get(kind) else 0.0                # varier les tournois d'affilée
            return abs(pk + c["won"] - c["buyin"] - target - wave) + abs(pf + c["won"] - c["buyin"] - fmt_target) + repeat
        cands.sort(key=dev)
        near = [c for c in cands if dev(c) < 8]                               # un peu de hasard, sans sortir de la courbe
        c = cands[0] if rng.random() < 0.8 or not near else rng.choice(near)
        chosen.append(c)
        by_kind[kind][0] += c["won"] - c["buyin"]
        by_kind[kind][1] += c["buyin"]
        last[kind] = c["name"]
        f = by_fmt.setdefault(c["name"], [0.0, 0.0])
        f[0] += c["won"] - c["buyin"]
        f[1] += c["buyin"]
        profit += c["won"] - c["buyin"]
        invested += c["buyin"]
        if i % 100 == 0:
            print(f"  {i}/{len(slots)} · profit {profit:+.2f} € · ROI {profit / invested:+.1%}", flush=True)
    # 3. écriture au format Winamax
    os.makedirs(out, exist_ok=True)
    n_hands = 0
    for c in chosen:
        base = os.path.join(out, f"{c['start']:%Y%m%d}_{c['name']}({c['tid']})_real_holdem_no-limit")
        with open(base + ".txt", "w", encoding="utf-8") as f:
            f.write("\n\n\n".join(c["hands"]) + "\n\n\n")
        with open(base + "_summary.txt", "w", encoding="utf-8") as f:
            f.write("\n".join(c["summary"]) + "\n\n")
        n_hands += len(c["hands"])
    print(f"{len(chosen)} tournois, {n_hands} mains · profit {profit:+.2f} € · ROI {profit / invested:+.1%} -> {out}")
    for k, (p, inv) in by_kind.items():
        print(f"  {k} : profit {p:+.2f} € · ROI {p / inv:+.1%}")
    for k, (p, inv) in sorted(by_fmt.items(), key=lambda x: -x[1][1]):
        print(f"    {k} : profit {p:+.2f} € · ROI {p / inv:+.1%}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Historiques Winamax fictifs (démonstration)")
    ap.add_argument("out")
    ap.add_argument("--graine", type=int, default=7)
    a = ap.parse_args()
    build(a.out, a.graine)
