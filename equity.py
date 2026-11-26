"""
Équité exacte carte par carte (numpy, sans dépendance) : évaluateur 7 cartes vectorisé et partage des pots
(side pots compris) pour 2 joueurs ou plus.

- Board incomplet après le flop / la turn : énumération exacte de tous les tirages.
- Préflop : Monte-Carlo (n boards tirés au hasard, graine fixe pour des résultats reproductibles).

Cartes : 'Ah', 'Td', '7c'… -> entiers 0..51 (rang 0 = 2 … 12 = As, couleur = c % 4).
"""
from itertools import combinations

import numpy as np

RANKS = "23456789TJQKA"
SUITS = "cdhs"


def card_id(c):
    return RANKS.index(c[0].upper()) * 4 + SUITS.index(c[1].lower())


def _straight_high(mask):
    """Plus haute carte d'une quinte dans un masque de rangs (bits 0..12), -1 sinon. As = aussi 1 en bas."""
    wheel = (mask >> 12) & 1                                       # As compte aussi comme 1
    ext = (mask << 1) | wheel                                      # bit 0 = As bas, bit k+1 = rang k
    run = ext & (ext >> 1) & (ext >> 2) & (ext >> 3) & (ext >> 4)  # bit i : quinte de i à i+4 (en ext)
    hi = np.full(mask.shape, -1, dtype=np.int64)
    for i in range(9, -1, -1):                                     # quinte la plus haute d'abord
        hit = ((run >> i) & 1).astype(bool) & (hi < 0)
        hi[hit] = i + 3                                            # rang de la carte haute (ext i+4 -> rang i+3)
    return hi


def evaluate7(cards):
    """cards : tableau (B, 7) d'entiers 0..51. Renvoie un score (B,) : plus grand = meilleure main."""
    cards = np.asarray(cards, dtype=np.int64)
    B = cards.shape[0]
    r = cards // 4
    s = cards % 4
    counts = np.zeros((B, 13), dtype=np.int64)
    np.add.at(counts, (np.arange(B)[:, None], r), 1)
    suit_counts = np.zeros((B, 4), dtype=np.int64)
    np.add.at(suit_counts, (np.arange(B)[:, None], s), 1)
    rank_mask = ((counts > 0) * (1 << np.arange(13))).sum(axis=1)

    score = np.zeros(B, dtype=np.int64)
    cat = np.zeros(B, dtype=np.int64)

    def nib(*ranks):                       # 5 rangs -> 20 bits de départage
        v = np.zeros(B, dtype=np.int64)
        for k, x in enumerate(ranks):
            v |= (np.asarray(x, dtype=np.int64) & 15) << (4 * (4 - k))
        return v

    # tri des rangs par (nombre d'exemplaires, rang) décroissant
    key = np.where(counts > 0, counts * 16 + np.arange(13), -1)
    order = np.argsort(-key, axis=1)
    top_c = np.take_along_axis(counts, order, axis=1)
    g = order                                                     # rangs triés
    c1, c2 = top_c[:, 0], top_c[:, 1]

    # carte haute / paire / deux paires / brelan / full / carré
    high = nib(g[:, 0], g[:, 1], g[:, 2], g[:, 3], g[:, 4])
    res = high.copy()
    cat[:] = 0
    pair = (c1 == 2) & (c2 < 2)
    res = np.where(pair, nib(g[:, 0], g[:, 1], g[:, 2], g[:, 3], 0), res)
    cat = np.where(pair, 1, cat)
    two = (c1 == 2) & (c2 == 2)
    if two.any():
        # kicker : plus haut rang hors des deux paires (peut être une 3e paire)
        rk = np.arange(13)[None, :]
        rest = np.where((counts > 0) & (rk != g[:, [0]]) & (rk != g[:, [1]]), rk, -1).max(axis=1)
        res = np.where(two, nib(g[:, 0], g[:, 1], rest, 0, 0), res)
        cat = np.where(two, 2, cat)
    trips = (c1 == 3) & (c2 < 2)
    res = np.where(trips, nib(g[:, 0], g[:, 1], g[:, 2], 0, 0), res)
    cat = np.where(trips, 3, cat)
    full = (c1 == 3) & (c2 >= 2)
    res = np.where(full, nib(g[:, 0], g[:, 1], 0, 0, 0), res)
    cat = np.where(full, 6, cat)
    quads = c1 == 4
    if quads.any():
        rk = np.arange(13)[None, :]
        kick = np.where((counts > 0) & (rk != g[:, [0]]), rk, -1).max(axis=1)
        res = np.where(quads, nib(g[:, 0], kick, 0, 0, 0), res)
        cat = np.where(quads, 7, cat)

    # quinte
    st_hi = _straight_high(rank_mask)
    is_st = (st_hi >= 0) & (cat < 4)
    res = np.where(is_st, nib(st_hi, 0, 0, 0, 0), res)
    cat = np.where(is_st, 4, cat)

    # couleur / quinte flush
    fsuit = np.argmax(suit_counts, axis=1)
    has_f = suit_counts.max(axis=1) >= 5
    if has_f.any():
        in_f = (s == fsuit[:, None])
        fmask = (in_f * (1 << r)).sum(axis=1)
        sf_hi = _straight_high(fmask)
        # 5 plus hauts rangs de la couleur
        bits = ((fmask[:, None] >> np.arange(12, -1, -1)) & 1).astype(bool)
        ranks_desc = np.where(bits, np.arange(12, -1, -1), -1)
        top5 = -np.sort(-ranks_desc, axis=1)[:, :5]
        fl = has_f & (cat < 5)
        res = np.where(fl, nib(top5[:, 0], top5[:, 1], top5[:, 2], top5[:, 3], top5[:, 4]), res)
        cat = np.where(fl, 5, cat)
        sf = has_f & (sf_hi >= 0)
        res = np.where(sf, nib(sf_hi, 0, 0, 0, 0), res)
        cat = np.where(sf, 8, cat)

    score = (cat << 20) | res
    return score


def board_samples(dead, board, n_mc=20000, seed=0):
    """Tous les compléments possibles du board (exact si ≤ 2 cartes manquent), sinon n_mc tirages."""
    left = 5 - len(board)
    deck = np.array([c for c in range(52) if c not in dead], dtype=np.int64)
    base = np.array(board, dtype=np.int64)
    if left == 0:
        return base[None, :]
    if left <= 2:
        combos = np.array(list(combinations(deck, left)), dtype=np.int64)
        return np.concatenate([np.repeat(base[None, :], len(combos), axis=0), combos], axis=1)
    rng = np.random.default_rng(seed)
    pick = np.argpartition(rng.random((n_mc, len(deck))), left, axis=1)[:, :left]
    drawn = deck[pick]
    return np.concatenate([np.repeat(base[None, :], n_mc, axis=0), drawn], axis=1) if len(base) else drawn


def equities(hands, board, n_mc=20000, seed=0):
    """Équité de chaque main (part de pot attendue, égalités partagées), board éventuellement incomplet.
    hands : liste de 2 cartes par joueur, tous en jeu. Renvoie une liste de fractions (somme = 1).
    Préflop : calcul exact (preflop_equities) ; après le flop : énumération exacte des tirages."""
    if not board:
        return list(preflop_equities(hands))
    n = len(hands)
    return list(expected_winnings(hands, board, [1.0] * n, [True] * n, n_mc, seed) / n)


# --------------------------------------------------------------------------------------
# Équité préflop exacte, rapide (même idée que le calcul brut par rangs de calcul_brut_claude)
# --------------------------------------------------------------------------------------
_COMB = np.array([[1, 0, 0, 0, 0], [1, 1, 0, 0, 0], [1, 2, 1, 0, 0], [1, 3, 3, 1, 0], [1, 4, 6, 4, 1]], dtype=np.int64)  # C(n, k), n, k <= 4
_RANK_SETS = None


def _rank_multisets():
    """Les 6175 multisets de 5 rangs (au plus 4 exemplaires d'un rang) : (rangs triés (M, 5), comptes (M, 13))."""
    global _RANK_SETS
    if _RANK_SETS is None:
        from itertools import combinations_with_replacement
        ms = np.array([m for m in combinations_with_replacement(range(13), 5)
                       if max(m.count(r) for r in set(m)) <= 4], dtype=np.int64)
        counts = np.zeros((len(ms), 13), dtype=np.int64)
        np.add.at(counts, (np.arange(len(ms))[:, None], ms), 1)
        _RANK_SETS = (ms, counts)
    return _RANK_SETS


def _ms_key(counts):
    """Identifiant entier d'un multiset de rangs (comptes 0..4 par rang, en base 5)."""
    return (counts * (5 ** np.arange(13))).sum(axis=-1)


def _shares(boards, holes):
    """Part de pot de chaque joueur sur chaque board : (joueurs, boards)."""
    sc = np.stack([evaluate7(np.concatenate([np.repeat(h[None, :], len(boards), axis=0), boards], axis=1)) for h in holes])
    win = sc == sc.max(axis=0)[None, :]
    return win / win.sum(axis=0)[None, :]


def preflop_equities(hands):
    """Équité préflop EXACTE de mains précises (ex. [['As','Kh'], ['Jc','Tc']]) sur les C(n, 5) boards possibles,
    sans les énumérer un par un (~1,7 million en tête-à-tête) :
      (b) boards où une couleur compte : 3, 4 ou 5 cartes d'une couleur s au board ET un joueur qui peut faire couleur
          en s (k=3 : il a 2 cartes en s ; k=4 : au moins 1 ; k=5 : toujours). Énumérés par (rangs en s, rangs des
          autres cartes), pondérés par le nombre de vrais boards correspondants ;
      (a) tous les autres boards : personne n'a de couleur, seuls les rangs comptent. Les 6175 multisets de rangs,
          pondérés par leur nombre de vrais boards, moins ceux déjà comptés en (b).
    Les boards « représentatifs » évalués ont des couleurs choisies pour ne créer aucune couleur parasite."""
    from itertools import combinations, combinations_with_replacement
    holes = [np.array([card_id(c) for c in h], dtype=np.int64) for h in hands]
    dead = {int(c) for h in holes for c in h}
    avail = np.ones((13, 4), dtype=np.int64)                      # carte (rang, couleur) encore dans le paquet
    for c in dead:
        avail[c // 4, c % 4] = 0
    a = avail.sum(axis=1)                                           # cartes disponibles par rang

    ms, counts = _rank_multisets()
    total_w = np.prod(_COMB[a[None, :], counts], axis=1)            # vrais boards par multiset de rangs
    index = {int(k): i for i, k in enumerate(_ms_key(counts))}
    w_a = total_w.copy()

    acc = np.zeros(len(holes))
    n_boards = 0
    for s in range(4):
        hole_s = [int((h % 4 == s).sum()) for h in holes]
        suited = [r for r in range(13) if avail[r, s]]
        b = a - avail[:, s]                                         # cartes disponibles hors couleur s, par rang
        others = [x for x in range(4) if x != s]
        for k in (3, 4, 5):
            if max(hole_s) + k < 5:                                 # personne ne peut faire couleur : cas (a)
                continue
            R = np.array(list(combinations(suited, k)), dtype=np.int64)
            if 5 - k:
                M = np.array(list(combinations_with_replacement(range(13), 5 - k)), dtype=np.int64)
                mc = np.zeros((len(M), 13), dtype=np.int64)
                np.add.at(mc, (np.arange(len(M))[:, None], M), 1)
                wM = np.prod(_COMB[b[None, :], mc], axis=1)
                keep = wM > 0
                M, mc, wM = M[keep], mc[keep], wM[keep]
            else:                                                   # 5 cartes en s : rien d'autre au board
                M = np.zeros((1, 0), dtype=np.int64)
                mc, wM = np.zeros((1, 13), dtype=np.int64), np.ones(1, dtype=np.int64)
            iR = np.repeat(np.arange(len(R)), len(M))
            iM = np.tile(np.arange(len(M)), len(R))
            # board représentatif : cartes de la couleur s (vraies), autres cartes dans 2 couleurs distinctes ≠ s
            suited_cards = R[iR] * 4 + s
            off = M[iM] * 4 + np.array(others[:5 - k], dtype=np.int64)[None, :] if 5 - k else np.zeros((len(iR), 0), dtype=np.int64)
            boards = np.concatenate([suited_cards, off], axis=1)
            w = wM[iM]
            acc += (_shares(boards, holes) * w[None, :]).sum(axis=1)
            n_boards += int(w.sum())
            rc = mc[iM].copy()                                      # multiset de rangs complet de chaque board
            np.add.at(rc, (np.arange(len(iR))[:, None], R[iR]), 1)
            np.subtract.at(w_a, np.array([index[int(x)] for x in _ms_key(rc)]), w)

    # (a) : couleurs du board représentatif 0,1,2,3,0 -> au plus 2 par couleur, 4 avec la main : jamais de couleur
    keep = w_a > 0
    boards = ms[keep] * 4 + np.array([0, 1, 2, 3, 0], dtype=np.int64)[None, :]
    acc += (_shares(boards, holes) * w_a[keep][None, :]).sum(axis=1)
    n_boards += int(w_a[keep].sum())
    n_total = _COMB_BIG(52 - len(dead), 5)
    assert n_boards == n_total, (n_boards, n_total)                 # chaque board compté exactement une fois
    return acc / n_total


def _COMB_BIG(n, k):
    from math import comb
    return comb(n, k)


def expected_winnings(hands, board, contrib, active, n_mc=20000, seed=0):
    """Gain attendu (jetons récupérés) de chaque joueur, side pots compris.

    hands   : liste de 2 cartes par joueur (None pour un joueur couché)
    board   : cartes déjà sur la table au moment du tapis
    contrib : jetons mis au pot par chaque joueur (couchés compris : argent mort)
    active  : booléens, joueurs encore en jeu (cartes connues)
    """
    n = len(contrib)
    dead = {card_id(c) for h in hands if h for c in h} | {card_id(c) for c in board}
    boards = board_samples(dead, [card_id(c) for c in board], n_mc, seed)
    scores = np.full((n, len(boards)), -1, dtype=np.int64)
    for i in range(n):
        if active[i]:
            hole = np.array([card_id(c) for c in hands[i]], dtype=np.int64)
            scores[i] = evaluate7(np.concatenate([np.repeat(hole[None, :], len(boards), axis=0), boards], axis=1))
    c = np.asarray(contrib, dtype=float)
    act = np.asarray(active, dtype=bool)
    out = np.zeros(n)
    prev = 0.0
    for lv in np.unique(c[c > 0]):
        pot = (np.minimum(c, lv) - np.minimum(c, prev)).sum()      # tranche de pot entre prev et lv
        elig = act & (c >= lv)
        if pot <= 0 or not elig.any():
            prev = lv
            continue
        sc = np.where(elig[:, None], scores, -1)
        best = sc.max(axis=0)
        win = (sc == best[None, :]) & elig[:, None]
        share = pot / win.sum(axis=0)
        out += (win * share[None, :]).mean(axis=1)
        prev = lv
    return out
