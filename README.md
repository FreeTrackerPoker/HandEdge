# Free tracker poker

Tracker de mains gratuit pour Mac : résultats, courbe de profit, sessions, recherche de mains, replayer, stats
par position et EV all-in. Lit les historiques **Winamax** et **PokerStars**.

> Version de test (bêta). Ce dépôt ne sert qu'au téléchargement : le code source n'est pas publié ici.

## Télécharger

👉 **[Dernière version](https://github.com/FreeTrackerPoker/free-tracker-poker/releases/latest)** : fichier `Tracker-x.y.z.dmg`

Configuration requise : Mac avec puce Apple (M1 ou plus récent).

## Installer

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
sur ton Mac. La question vient du moteur d'affichage web utilisé par l'application.

## Utiliser

- Les historiques Winamax et PokerStars sont **trouvés automatiquement** s'ils sont aux emplacements habituels.
- Sinon (export PokerTracker, copie d'un autre ordinateur…), ajoute le dossier depuis l'écran d'accueil ou le
  bouton **Sources des mains**.
- Tracker **lit** tes historiques, il ne les modifie jamais.

## Tes données

Tout reste sur ton Mac : aucune donnée n'est envoyée sur internet. La base de Tracker est rangée dans
`~/Library/Application Support/Tracker`.
