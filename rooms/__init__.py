"""
Salles de poker prises en charge. Chaque module (rooms/winamax.py…) fournit la même interface :

    NAME, LABEL, SEARCH_DIRS    emplacements habituels des historiques : ((motif glob, "mac win"), …)
    find_folders(base)          dossiers d'historiques trouvés sur la machine (base : un dossier précis)
    list_files(folder)          fichiers de mains : dicts (path, file, date, name, id, summary_path, mtime)
    is_hand_header(line)        cette ligne commence-t-elle une main de cette salle ?
    split_hands(text)           texte d'un fichier -> blocs, une main par bloc
    parse_hand(lines)           lignes d'une main -> hand_model.Hand (ou None)
    read_text(t)                texte des mains d'un élément de list_files
    header_buyin(first_line)    buy-in total lu dans l'en-tête d'une main de tournoi (0 si absent)
    header_currency(first_line) devise de la main ('EUR', 'USD'… ; '' = pas d'argent réel)
    parse_summary(path)         résumé -> dict de textes bruts (gardé tel quel dans la base)
    tournament_kind(t, summary) 'mtt', 'sng' ou 'cash'
    results(path, kind, hands)  résultat de chaque entrée, au format commun (voir winamax.results) ;
                                hands = fonction qui renvoie le texte des mains du fichier (lu seulement si utile)

Le reste du tracker n'utilise que ces fonctions et le modèle commun (hand_model).
"""
import os
import sys

from . import pokerstars, winamax

ROOMS = {winamax.NAME: winamax, pokerstars.NAME: pokerstars}
DEFAULT = winamax.NAME


def get(name):
    return ROOMS.get(name or DEFAULT, ROOMS[DEFAULT])


def for_hand(first_line):
    """Salle d'une main d'après sa première ligne (None si inconnue)."""
    for room in ROOMS.values():
        if room.is_hand_header(first_line):
            return room
    return None


def for_folder(folder, strict=False):
    """Salle d'un dossier d'historiques, d'après la première main des premiers fichiers lisibles.
    Winamax par défaut, ou None si strict et qu'aucune main reconnue n'est trouvée."""
    try:
        names = sorted(f for f in os.listdir(folder) if f.endswith(".txt"))
    except OSError:
        names = []
    for fn in names[:200]:
        try:
            with open(os.path.join(folder, fn), encoding="utf-8-sig", errors="replace") as f:
                head = f.read(2000)
        except OSError:
            continue
        for line in head.splitlines():
            if line.strip():
                room = for_hand(line.strip())
                if room:
                    return room
                break
    return None if strict else ROOMS[DEFAULT]


def find_in(folder, depth=3):
    """Dossiers d'historiques dans folder ou ses sous-dossiers (jusqu'à depth niveaux) : [(salle, dossier)].
    Sert quand on choisit un dossier parent (copie complète du dossier Winamax, d'un disque…)."""
    room = for_folder(folder, strict=True)
    if room:
        return [(room, folder)]
    if depth <= 0:
        return []
    out = []
    try:
        subs = sorted(e.path for e in os.scandir(folder) if e.is_dir() and not e.name.startswith("."))
    except OSError:
        return []
    for d in subs[:200]:
        out += find_in(d, depth - 1)
    return out


def search_locations():
    """Emplacements habituels vérifiés sur ce système (pour l'aide du premier lancement) : [(salle, chemin)]."""
    system = "win" if sys.platform == "win32" else "mac"
    return [(room.LABEL, os.path.expanduser(os.path.expandvars(pat)))
            for room in ROOMS.values() for pat, systems in room.SEARCH_DIRS if system in systems.split()]


def find_sources():
    """Toutes les sources trouvées sur la machine : [(nom de la salle, dossier)]."""
    return [(name, d) for name, room in ROOMS.items() for d in room.find_folders()]


def parse_hand(lines):
    """Lignes d'une main, quelle que soit la salle -> Hand (None si format inconnu)."""
    if not lines:
        return None
    room = for_hand(lines[0].lstrip("﻿"))
    return room.parse_hand(lines) if room else None


def parse_text(text, room=None):
    """Mains d'un texte d'historique -> liste de (Hand, texte brut de la main), numérotées 1, 2…"""
    out = []
    text = text.lstrip("﻿")
    rooms = [room] if room else list(ROOMS.values())
    for r in rooms:
        for block in r.split_hands(text):
            lines = block.split("\n")
            if lines and r.is_hand_header(lines[0]):
                h = r.parse_hand(lines)
                if h is not None and h.seats:
                    h.number = len(out) + 1
                    out.append((h, block))
        if out:
            break
    return out
