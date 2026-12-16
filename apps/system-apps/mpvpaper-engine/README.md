# MPVpaper Engine

MPVpaper Engine est une application de bureau Linux (GTK4 + Libadwaita) pour gérer une bibliothèque locale de fonds vidéo et images, les appliquer par écran via `mpvpaper`/MPV et contrôler la lecture de manière fiable.

## Télécharger et installer

La release autonome de MPVpaper Engine est déclenchée par un tag `mpvpaper-engine-v*`, indépendamment de la release de l’installateur Debian (`v*`). GitHub fournit automatiquement les archives source ZIP et tar.gz. Téléchargez les sources de l’application avec un clone partiel du dépôt :

```bash
git clone --depth 1 --filter=blob:none --sparse \
  https://github.com/kolemm14/Debian-Hyprland-Custom.git mpvpaper-engine
cd mpvpaper-engine
git sparse-checkout set install-mpvpaper-engine.sh update.sh core/update manifests \
  apps/system-apps/mpvpaper-engine
./install-mpvpaper-engine.sh check
./install-mpvpaper-engine.sh install
```

L’action `check` liste les dépendances système manquantes avant l’installation.
Après installation, lancez l’application avec :

```bash
mpvpaper-engine
```

L’installateur place Engine dans `~/.local/lib/mpvpaper-engine`, crée les commandes dans `~/.local/bin`, installe le service utilisateur systemd et conserve une sauvegarde avant remplacement. Pour retirer Engine et restaurer les fichiers suivis par l’installateur :

```bash
./install-mpvpaper-engine.sh restore
```

Gardez le clone partiel pour les mises à jour et la restauration. Il contient `update.sh` et les règles de propriété nécessaires à ces opérations.

## Fonctions

- Bibliothèque locale avec favoris, playlists, historique et filtres (`Live · vidéos`, `Images`, `Scènes`).
- Fonds vidéo et images appliqués par écran avec contrôles de lecture via l'IPC MPV et unités `systemd-run --user`.
- Navigateur WebKit intégré et recommandations locales (`Pour vous`).
- Téléchargements `yt-dlp` et HTTP directs suivis par progression et annulables, avec vérification de résolution, reprise et nettoyage des fichiers `.part` en cas d’interruption.
- Source YouTube pour consulter titre, chaîne et miniature via oEmbed, ouvrir la vidéo et importer un fichier vidéo local ou un lien direct HTTPS fourni par une source autorisée. Le téléchargement de flux YouTube reste désactivé ; les conditions d’utilisation et droits du créateur doivent être respectés. Voir [Commandes et espaces de fichiers](docs/controls-and-library.md).
- Gestionnaire de tâches asynchrone avec journal persistant et arrêt propre des processus enfants.
- Runtimes MPVpaper et Linux Wallpaper Engine (scènes), selon leur disponibilité locale.
- Le navigateur intégré est facultatif : sans WebKitGTK 6.0, la bibliothèque et la lecture restent disponibles.
- HUD de bureau optionnel et intégration de thème.
- Service local protégé par socket Unix (`0700`/`0600`).

## Tests et développement

Depuis la racine du dépôt :

```bash
python3 -m compileall -q apps/system-apps/mpvpaper-engine/mpvpaper_engine
python3 -m unittest discover -s apps/system-apps/mpvpaper-engine/tests
```

## Arborescence

```text
apps/system-apps/mpvpaper-engine/
├── mpvpaper_engine/   # service, IPC Unix, lecture MPV, bibliothèque et téléchargement
├── tests/             # tests Python du moteur et de ses runtimes
├── manifest.yaml      # cycle d’installation et métadonnées
└── README.md
```

Le Hub web communautaire publié séparément se trouve dans [`mpvpaper-hub/`](../../../mpvpaper-hub/README.md) ; il n’est pas intégré à Engine et n’est pas requis pour utiliser l’application.
