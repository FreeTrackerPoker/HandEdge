# Free tracker poker

Tracker de mains gratuit pour **Mac et Windows** : résultats, courbe de profit, sessions, recherche de mains, replayer, stats
par position et EV all-in. Lit les historiques **Winamax** et **PokerStars**.

> Version de test (bêta). Ce dépôt ne sert qu'au téléchargement : le code source n'est pas publié ici.

## Télécharger

👉 **[Dernière version](https://github.com/FreeTrackerPoker/free-tracker-poker/releases/latest)**

- **Mac** (puce Apple, M1 ou plus récent) : `Tracker-x.y.z.dmg`
- **Windows 10 / 11** (64 bits) : `Tracker-x.y.z-windows.zip`

## Installer sur Mac

1. Ouvre le fichier `.dmg` téléchargé.
2. Glisse **Tracker** sur le dossier **Applications**.
3. Lance Tracker depuis le dossier Applications.

### « Tracker ne peut pas être ouvert » au premier lancement

L'application n'est pas encore signée par Apple. macOS la bloque donc la première fois :

1. Clique sur **OK** (ou **Terminé**).
2. Ouvre **Réglages Système → Confidentialité et sécurité**.
3. En bas, à côté de « Tracker a été bloqué », clique sur **Ouvrir quand même**, puis confirme.

Il n'y a besoin de le faire qu'une seule fois.

### « Autoriser Tracker à trouver des appareils sur les réseaux locaux ? »

Tu peux **refuser** : Tracker n'en a pas besoin. La fenêtre de l'application parle uniquement à Tracker lui-même,
sur ton ordinateur. La question vient du moteur d'affichage web utilisé par l'application.

## Installer sur Windows

1. Clic droit sur le fichier `…-windows.zip` → **Extraire tout**, par exemple dans **Documents**.
2. Dans le dossier extrait, lance **Tracker.exe** (garde le dossier `_internal` à côté).
3. Si Windows affiche « Windows a protégé votre ordinateur » : **Informations complémentaires → Exécuter quand
   même** (l'application n'est pas encore signée).
4. Pour le retrouver facilement : clic droit sur Tracker.exe → **Épingler à la barre des tâches**.

Pour une nouvelle version, remplace simplement l'ancien dossier : tes mains, notes et réglages sont gardés ailleurs
(`%APPDATA%\Tracker`).

## Utiliser

- Les historiques Winamax et PokerStars sont **trouvés automatiquement** s'ils sont aux emplacements habituels.
- Sinon (export PokerTracker, copie d'un autre ordinateur…), ajoute le dossier depuis l'écran d'accueil ou le
  bouton **Sources des mains**.
- Tracker **lit** tes historiques, il ne les modifie jamais.

## Tes données

Tout reste sur ton ordinateur : aucune donnée de jeu n'est envoyée sur internet. La seule connexion de Tracker
sert à vérifier, une fois par jour, s'il existe une nouvelle version (une simple requête à GitHub, sans aucune
donnée). La base de Tracker est rangée dans
`~/Library/Application Support/Tracker`.
