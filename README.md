# HandEdge

Le tracker de mains gratuit pour **Mac et Windows** : résultats, courbe de profit, sessions, recherche de mains, replayer, stats
par position et EV all-in. Lit les historiques **Winamax** et **PokerStars**.

> Version de test (bêta). Logiciel libre sous licence **GPL-3.0** : le code source est dans ce dépôt.
> Site : https://freetrackerpoker.github.io/HandEdge/

## Télécharger

👉 **[Dernière version](https://github.com/FreeTrackerPoker/HandEdge/releases/latest)**

- **Mac** (puce Apple, M1 ou plus récent) : `HandEdge-x.y.z.dmg`
- **Windows 10 / 11** (64 bits) : `HandEdge-x.y.z-windows.zip`

## Installer sur Mac

1. Ouvre le fichier `.dmg` téléchargé.
2. Glisse **HandEdge** sur le dossier **Applications**.
3. Lance HandEdge depuis le dossier Applications.

### « HandEdge ne peut pas être ouvert » au premier lancement

L'application n'est pas encore signée par Apple. macOS la bloque donc la première fois :

1. Clique sur **OK** (ou **Terminé**).
2. Ouvre **Réglages Système → Confidentialité et sécurité**.
3. En bas, à côté de « HandEdge a été bloqué », clique sur **Ouvrir quand même**, puis confirme.

Il n'y a besoin de le faire qu'une seule fois.

### « Autoriser HandEdge à trouver des appareils sur les réseaux locaux ? »

Tu peux **refuser** : HandEdge n'en a pas besoin. La fenêtre de l'application parle uniquement à HandEdge lui-même,
sur ton ordinateur. La question vient du moteur d'affichage web utilisé par l'application.

## Installer sur Windows

1. Clic droit sur le fichier `…-windows.zip` → **Extraire tout**, par exemple dans **Documents**.
2. Dans le dossier extrait, lance **HandEdge.exe** (garde le dossier `_internal` à côté).
3. Si Windows affiche « Windows a protégé votre ordinateur » : **Informations complémentaires → Exécuter quand
   même** (l'application n'est pas encore signée).
4. Pour le retrouver facilement : clic droit sur HandEdge.exe → **Épingler à la barre des tâches**.

Pour une nouvelle version, remplace simplement l'ancien dossier : tes mains, notes et réglages sont gardés ailleurs
(`%APPDATA%\HandEdge`).

## Utiliser

- Les historiques Winamax et PokerStars sont **trouvés automatiquement** s'ils sont aux emplacements habituels.
- Sinon (export PokerTracker, copie d'un autre ordinateur…), ajoute le dossier depuis l'écran d'accueil ou le
  bouton **Sources des mains**.
- HandEdge **lit** tes historiques, il ne les modifie jamais.

## Tes données

Tout reste sur ton ordinateur : aucune donnée de jeu n'est envoyée sur internet. La seule connexion de HandEdge
sert à vérifier, une fois par jour, s'il existe une nouvelle version (une simple requête à GitHub, sans aucune
donnée). La base de HandEdge est rangée dans
`~/Library/Application Support/HandEdge` sur Mac et `%APPDATA%\HandEdge` sous Windows.

## Code source

HandEdge est écrit en Python (serveur local, lecture des historiques, base SQLite) et en HTML / JavaScript
(interface), affichée dans une fenêtre Qt (PySide6).

| Fichier ou dossier | Rôle |
|---|---|
| `rooms/` | Lecture des historiques, un module par salle (`winamax.py`, `pokerstars.py`) |
| `hand_db.py`, `tracker_data.py` | Import dans la base SQLite, résultats par tournoi |
| `equity.py`, `stats.py` | Équités exactes, EV all-in, statistiques |
| `tracker_server.py` | Serveur local (127.0.0.1) qui sert l'interface et les données |
| `tracker_app.py` | Application de bureau : fenêtre Qt qui affiche l'interface |
| `web/` | Interface (pages, graphiques, replayer) |
| `packaging/` | Construction de l'application Mac et Windows (PyInstaller) |
| `tools/demo_data.py` | Historiques Winamax fictifs, pour tester sans ses propres mains |
| `docs/` | Le site web du projet |

### Lancer depuis le code

Python 3.9 à 3.12.

```sh
# Mac / Linux
python3 -m venv venv
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python tracker_app.py          # application de bureau
./venv/bin/python tracker_server.py       # ou : dans le navigateur (options : --help)
```

```bat
:: Windows
py -3.12 -m venv venv
.\venv\Scripts\python -m pip install -r requirements.txt
.\venv\Scripts\python tracker_app.py
```

Pour tester sans tes propres mains : `./venv/bin/python tools/demo_data.py <dossier>`, puis
`./venv/bin/python tracker_server.py --folder <dossier>`.

### Construire l'application

- Mac : `./packaging/build_free.sh` → `dist/HandEdge-<version>.dmg`
- Windows : `powershell -ExecutionPolicy Bypass -File packaging\build_free.ps1` → `dist\HandEdge-<version>-windows.zip`

La version est lue dans `version.py`.

## Modèle open core

Tout ce qui est dans ce dépôt est libre et gratuit, et le restera. Des fonctionnalités payantes pourront s'ajouter
plus tard dans un module séparé, non publié ici (voir `extensions.py` : l'application le charge seulement s'il est
présent). Les versions téléchargeables gratuites sont construites à partir de ce dépôt seul.

## Licence

Copyright (C) 2026 FreeTrackerPoker

Ce programme est un logiciel libre : tu peux le redistribuer et le modifier selon les termes de la licence publique
générale GNU (GPL), version 3, publiée par la Free Software Foundation. Il est distribué SANS AUCUNE GARANTIE.
Voir le fichier [LICENSE](LICENSE).

Bibliothèques utilisées : PySide6 / Qt (LGPL-3.0), numpy (BSD-3-Clause), tzdata (Apache-2.0) et, pour la
construction seulement, PyInstaller (GPL-2.0 avec exception).

Winamax et PokerStars sont des marques de leurs propriétaires respectifs. HandEdge n'est affilié à aucune salle
de poker.
