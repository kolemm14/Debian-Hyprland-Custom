# MPVpaper Engine

[Français](README.md) · [English](README.en.md)

MPVpaper Engine est une application de bureau Linux (GTK4 + Libadwaita) pour gérer une bibliothèque locale de fonds vidéo et images, les appliquer par écran via `mpvpaper`/MPV et contrôler la lecture de manière fiable.

## Version et compatibilité

La version **1.3.4** conserve les dernières améliorations de l’installation, de l’intégration aux bureaux, du navigateur intégré, des thèmes, de l’importation locale, des téléchargements et de l’optimisation vidéo. L’installateur détecte les systèmes APT, DNF/DNF5 et Pacman pris en charge et résout les noms de paquets propres à chaque distribution. WebKitGTK 6.0 fournit le moteur du navigateur intégré et est installé avec le profil normal ; l’option `--minimal` permet de l’omettre. L’application améliore également le suivi des téléchargements et des conversions FFmpeg, l’adaptation de l’interface et le tri persistant de la bibliothèque. Cette version corrige également la mise à la corbeille des vidéos optimisées.

La compatibilité dépend toujours du backend et de l’environnement de bureau. GNOME, Plasma, Hyprland et XFCE n’utilisent pas tous les mêmes mécanismes d’intégration des fonds d’écran ; consultez les précisions et limites ci-dessous.

**GNOME Wayland utilise le lecteur MPV natif d’Engine et son extension Shell dédiée.** Un seul acteur MPV est placé dans le groupe d’arrière-plan, sans clone concurrent. MPV applique les profils Engine de décodage matériel et de performance et désactive son OSC pour éviter les commandes de lecture visibles sur le fond. Installez et activez l’extension depuis Réglages → Intégration GNOME Wayland d’Engine. Cette intégration utilise des API internes GNOME Shell et peut nécessiter une reconnexion après une mise à jour majeure de GNOME. GNOME X11 utilise également le lecteur MPV dédié. Plasma utilise le plugin Engine lorsqu'il est présent; sinon WalPE lorsqu'il est installé, et MPV sur Plasma X11 comme repli. WalPE ne permet pas l'arrêt individuel d'une sortie via sa CLI, donc l'arrêt d'un seul écran est refusé pour ce runtime afin de préserver les autres. Sway/Niri et les autres Wayland ne sont pas déclarés compatibles sans moteur WalPE présent et sorties confirmées.

Pour la lecture sur la cible Hyprland, `mpvpaper`, `hyprctl`, `systemd --user`/`systemd-run` et `ffmpeg` sont nécessaires. `ffmpegthumbnailer` améliore les miniatures ; l'installateur le vérifie actuellement comme dépendance requise. `./install-mpvpaper-engine.sh check` vérifie les dépendances communes et signale `mpvpaper`/`hyprctl` manquants lorsqu'une session Hyprland est détectée. GTK4 et Libadwaita sont requis pour l'interface ; **WebKitGTK 6.0** fournit le moteur du navigateur intégré (« Découvrir ») et est installé par défaut avec le profil normal (`gir1.2-webkit-6.0` sur Debian/Ubuntu, `webkitgtk6.0` sur Fedora, `webkitgtk-6.0` sur Arch Linux). Utilisez `./install-mpvpaper-engine.sh install --minimal` pour une installation minimale sans navigateur intégré. Le HUD reste facultatif.

Au lancement, l’application vérifie aussi les dépendances runtime manquantes et permet d’installer les requises ou toutes les options détectées. L’installation graphique passe par Polkit (`pkexec`) sur les distributions APT, DNF et Pacman reconnues; aucune installation n’est lancée sans votre choix et l’autorisation du système. Si Polkit n’est pas disponible, l’application affiche une commande à lancer manuellement. Le diagnostic peut être relancé depuis **Réglages → Dépendances système**.

## Démonstration

<p align="center">
  <a href="https://youtu.be/eOYDskgvTQs">
    <img
      src="https://img.youtube.com/vi/eOYDskgvTQs/hqdefault.jpg"
      alt="MPVpaper Engine — Démonstration vidéo"
      width="720"
    />
  </a>
  <br />
  <strong><a href="https://youtu.be/eOYDskgvTQs">▶ Regarder MPVpaper Engine sur YouTube</a></strong>
</p>

## Télécharger et installer

La release autonome de MPVpaper Engine est déclenchée par un tag `mpvpaper-engine-v*`, indépendamment de la release de l’installateur Debian (`v*`). GitHub fournit automatiquement les archives source ZIP et tar.gz. Téléchargez les sources de l’application avec un clone partiel du dépôt :

```bash
git clone --depth 1 --filter=blob:none --sparse \
  --branch mpvpaper-engine-v1.3.4 \
  https://github.com/kolemm14/Debian-Hyprland-Custom.git \
  mpvpaper-engine-test
cd mpvpaper-engine-test
git sparse-checkout set \
  core/update \
  manifests \
  apps/system-apps/mpvpaper-engine
test -f install-mpvpaper-engine.sh
test -f installation-guidee.sh
test -f update.sh
test -f core/update/record.sh
test -f core/update/main.py
test -f manifests/update-files.json
test -f apps/system-apps/mpvpaper-engine/install-hud-fonts.sh
./installation-guidee.sh
# Sélectionnez « 4) MPVpaper Engine » et confirmez l’installation.
```

Le parcours guidé contrôle les dépendances système avant l’installation.
L’installateur crée un environnement Python privé avec les versions stables de
`yt-dlp[default,curl-cffi]` et `yt-dlp-ejs`, puis détecte Deno 2.3+ ou Node.js
22+ pour les défis JavaScript. Sans runtime compatible, le diagnostic signale
que les téléchargements yt-dlp ne sont pas opérationnels.
Après installation, lancez l’application avec :

```bash
mpvpaper-engine
```

L’installateur place Engine dans `~/.local/lib/mpvpaper-engine`, crée les commandes dans `~/.local/bin`, installe le service utilisateur systemd et conserve une sauvegarde avant remplacement. Pour retirer Engine et restaurer les fichiers suivis par l’installateur :

```bash
./install-mpvpaper-engine.sh restore
```

Gardez le clone partiel pour les mises à jour et la restauration. Il contient `update.sh` et les règles de propriété nécessaires à ces opérations. Avant une mise à jour, examinez les changements prévus puis appliquez-les :

```bash
./update.sh --dry-run
./update.sh
```

## Propriétés, sauvegarde et restauration

- Les fichiers du programme sont gérés sous `~/.local/lib/mpvpaper-engine/`.
- Les commandes et entrées desktop sont gérées sous `~/.local/bin/` et `~/.local/share/applications/`.
- Les unités utilisateur sont gérées sous `${XDG_CONFIG_HOME:-~/.config}/systemd/user/`.
- Les configurations et données utilisateur restent hors propriété du programme : bibliothèque, favoris, profils, configurations `~/.config/mpvpaper-engine/` et médias utilisateur.
- `./update.sh --dry-run` doit précéder une mise à jour. Une modification utilisateur non gérée reste conservée ou devient une proposition `.new`.
- Les transactions de mise à jour sont journalisées dans `${XDG_DATA_HOME:-~/.local/share}/debian-hyprland-custom/backups/` et récupèrent automatiquement une transaction interrompue.
- `./install-mpvpaper-engine.sh restore` délègue au rollback/restore du dépôt central. Sans fichier de propriété enregistré, il refuse de supprimer des fichiers potentiellement inconnus.
- Une mise à jour répétée conserve l’état actif/enabled des unités; elle ne force pas le démarrage d’un service ou timer auparavant désactivé.

## Fonctions

- Bibliothèque locale avec favoris, playlists, historique et filtres (`Live · vidéos`, `Images`, `Scènes`).
- Fonds vidéo et images appliqués par écran avec contrôles de lecture via l'IPC MPV et unités `systemd-run --user`.
- Navigateur WebKit intégré et recommandations locales (`Pour vous`).
- Téléchargements `yt-dlp` et HTTP directs suivis par progression et annulables, avec vérification de résolution, reprise et nettoyage des fichiers `.part` en cas d’interruption. `yt-dlp` est plafonné à quatre fragments simultanés pour limiter la concurrence avec la lecture vidéo; cette limite est fixe.
- Page **Télécharger par URL** : analyse des métadonnées avec yt-dlp (oEmbed en repli pour YouTube), téléchargement d’une vidéo unique, liens directs HTTPS vers les fichiers vidéo, choix de qualité et dossier, progression et annulation. Les métadonnées disponibles (URL originale, fournisseur, titre et créateur) sont conservées dans la bibliothèque. Respectez les droits et conditions applicables.
- Importation de médias et de projets locaux, avec sélection directe d’images/vidéos et prise en charge des dossiers de projets compatibles.
- Interface GTK4/Libadwaita responsive, commandes natives de fenêtre et tri de la bibliothèque par Récent, A–Z et Taille.
- Gestionnaire de tâches asynchrone avec journal persistant et arrêt propre des processus enfants.
- Runtimes MPVpaper et Linux Wallpaper Engine (scènes), selon leur disponibilité locale.
- Le navigateur intégré est inclus dans le profil d’installation normal. Il est omis avec le profil `--minimal` ; sans WebKitGTK 6.0, la bibliothèque et la lecture restent disponibles.
- HUD de bureau optionnel et intégration de thème.
- Service local protégé par socket Unix (`0700`/`0600`).

### Lecture et gestion de la bibliothèque

La bibliothèque locale distingue vidéos, images, scènes et projets Web. Les
affectations et commandes de lecture sont propres à chaque écran ; le choix
« Tous les écrans » est une action explicite sur toutes les sorties détectées.
Les réglages de lecture incluent pause/reprise, volume, muet, vitesse, boucle,
cadrage, saturation et profil lorsque le backend concerné les prend en charge.
Favoris, historique et playlists sont conservés dans la base locale.

MPVpaper lit les médias image/vidéo. Les projets Scene locaux peuvent être
exécutés avec le runtime optionnel `linux-wallpaperengine`; les commandes MPV ne
s'appliquent pas à ces scènes. Les projets Web peuvent être recensés et inspectés,
mais leur exécution est bloquée. Steam Workshop n'est pas une promesse de rendu
universel : les imports vidéo/image, les scènes et les pages Web suivent des
parcours et compatibilités différents.

### Profils, analyse et conversion

Les profils de lecture disponibles sont `AUTO`, `ECO`, `BALANCED`, `PERFORMANCE`,
`ULTRA` et `QUALITY`. `AUTO` utilise les informations disponibles sur CPU,
mémoire, alimentation, écrans et média ; il peut choisir un profil de rendu,
mais ne prouve pas qu'un codec sera décodé matériellement sur le GPU. Les limites
et différences par backend sont détaillées dans
[Performances et consommation des ressources](./docs/performance.md).

FFprobe enrichit l'analyse média lorsqu'il est disponible ; les résultats sont
mis en cache et les données inconnues ne sont pas inventées en cas d'échec.
L'optimisation vidéo est une action explicite en tâche de fond, limitée à une
conversion à la fois. Elle produit une copie optimisée et conserve l'original.
Le MP4/H.264 standard est avec perte ; les sources HDR ou avec transparence sont
refusées par ce parcours plutôt que converties en prétendant préserver ces
propriétés. La limite de hauteur d'un profil ajuste le rendu et ne réduit pas
nécessairement le coût de décodage de la source.

### Découvrir, téléchargements et Steam

**Découvrir** utilise un navigateur WebKit intégré facultatif et des suggestions
locales. Les recommandations tirent des signaux de bibliothèque locaux ; elles
ne constituent pas un catalogue Hub intégré ni une recherche universelle.
L'application Hub communautaire est un projet séparé dans
[`mpvpaper-hub/`](../../../mpvpaper-hub/README.md). Le navigateur WebKit peut
être indisponible si son paquet n'est installé.

Les téléchargements HTTP directs autorisés sont annulables et peuvent reprendre
si le serveur accepte les requêtes Range. La page « Télécharger par URL » utilise
l’environnement yt-dlp privé d’Engine, yt-dlp-ejs et Deno 2.3+ ou Node.js 22+.
Elle ne contourne ni DRM, ni accès privé, ni contenus payants, ni authentification.
La page accepte une URL vidéo prise en charge par yt-dlp ou une URL HTTPS directe
vers un fichier vidéo ; elle ne demande pas de licence ni de confirmation à chaque
téléchargement. Respectez les droits et conditions applicables. Les options de
résolution ne peuvent pas créer une qualité absente de la source.

Pour Steam Workshop, Engine vérifie d'abord les contenus locaux et les états de
téléchargement Steam avant d'importer. Le parcours client Steam et ses conditions
sont décrits dans [Import depuis le client Steam](./docs/steam_local.md). Le
résolveur, les types Video/Image/Scene/Web et les limites des aperçus sont dans
[Steam Workshop](./docs/steam_workshop.md). `steamcmd` est facultatif ; certains
contenus nécessitent un compte Steam authentifié et un abonnement valide. Les
aperçus miniatures ne sont pas traités comme des fonds complets.

### Thèmes, HUD et commandes

La synchronisation de thème peut être désactivée, exécutée à l'application d'un
fond, ou maintenue en mode continu selon la configuration. Elle dépend des outils
de thème présents sur le bureau et n'interrompt pas le fond lors d'un échec.
Le HUD est une surface Wayland séparée et optionnelle, indépendante de l'image
animée ; il nécessite GTK3 et GTK Layer Shell en plus de la GUI GTK4. Voir le
[guide HUD](../../../docs/MPVPAPER-HUD.md).

Quelques commandes du client :

```bash
mpvpaper-engine
mpvpaper-enginectl status --json
mpvpaper-enginectl current --output eDP-1 --json
mpvpaper-enginectl outputs --json
mpvpaper-enginectl list --json
mpvpaper-enginectl pause --output eDP-1
mpvpaper-enginectl resume --output eDP-1
mpvpaper-enginectl profile --output eDP-1 --profile eco
MPVPAPER_ENGINE_DEBUG=1 mpvpaper-engine
```

Les commandes Workshop dédiées et le contrat de profil externe sont documentés
dans [Steam Workshop](./docs/steam_workshop.md) et
[Hub et préférences](./docs/hub-preferences.md).

### Dépannage et limites

- Lancez `./install-mpvpaper-engine.sh check` depuis la racine du dépôt pour
  vérifier les prérequis déclarés.
- Pour les erreurs de lecture, comparez backend, sortie, codec et diagnostic
  FFprobe. Une option de décodage matériel ne garantit pas la prise en charge
  effective par le pilote.
- Pour une erreur de service, consultez
  `journalctl --user -u mpvpaper-engine.service` et les journaux tournants sous
  `~/.cache/mpvpaper-engine/logs/`.
- Pour un écran non détecté, vérifiez l'environnement de la session et les
  commandes du compositeur (`hyprctl` sur Hyprland). La compatibilité est
  spécifique au bureau et au backend ; les autres Wayland ne sont pas déclarés
  compatibles par défaut.
- Sans WebKitGTK, l'interface bibliothèque et la lecture restent utilisables,
  mais Découvrir intégré n'est pas disponible. Sans GTK Layer Shell, le HUD
  optionnel ne peut pas s'afficher.

Les scènes Scene nécessitent leur runtime propre ; les projets Web ne sont pas
exécutables. Les limitations précises d'analyse, de pause plein écran, de rendu
et de conversion sont maintenues dans le [rapport de performances](./docs/performance.md)
et le guide [runtimes locaux](./docs/local_runtimes.md).

Pour les commandes de bibliothèque, d'import et de lecture détaillées, voir
[Commandes et espaces de fichiers](./docs/controls-and-library.md). Les
préférences et données utilisateur ne sont pas supprimées par une mise à jour ;
le processus de sauvegarde et restauration est décrit plus haut.

## Tests et développement

Depuis la racine du dépôt :

```bash
python3 -m compileall -q apps/system-apps/mpvpaper-engine/mpvpaper_engine
python3 -m unittest discover -s apps/system-apps/mpvpaper-engine/tests
python3 -m unittest discover -s tests -p test_mpvpaper_lifecycle.py
python3 -m unittest discover -s tests -p test_update_system.py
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
