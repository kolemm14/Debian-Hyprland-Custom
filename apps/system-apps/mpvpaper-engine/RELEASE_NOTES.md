# MPVpaper Engine 1.3.4

Cette version apporte une correction ciblée à la gestion de la bibliothèque multimédia.

## Correctifs

- **Suppression des vidéos optimisées :** les fichiers du cache `media-optimized` peuvent désormais être envoyés à la corbeille depuis l'application.
- **Racines personnalisées :** le cache des médias optimisés est pris en compte même lorsque des racines de bibliothèque personnalisées sont configurées.
- **Protection des médias :** les protections existantes concernant les fonds d'écran actifs et configurés sont conservées.
- **Tests de régression :** ajout de tests pour la suppression des médias optimisés et les chemins gérés par le service.

---

# MPVpaper Engine 1.3.3

MPVpaper Engine est une application de bureau Linux permettant de gérer et de lire des fonds d’écran animés et vidéo dans les environnements de bureau pris en charge.

## Démonstration vidéo

Découvrez MPVpaper Engine en action sur différents environnements Linux, notamment GNOME, KDE Plasma, Hyprland, Fedora et XFCE.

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

---

## Nouveautés

### Compatibilité Linux et installation

- **Détection multi-distribution des gestionnaires de paquets :** prise en charge d’APT / APT-GET sur Debian et Ubuntu et leurs dérivées, de DNF / DNF5 sur Fedora et ses dérivées, et de Pacman sur Arch et ses dérivées.
- **Détection améliorée des distributions :** lecture de `/etc/os-release`, notamment `ID` et `ID_LIKE`, pour identifier les familles prises en charge.
- **Correspondance des paquets :** résolution des noms de paquets propres à chaque famille au lieu de supposer qu’ils sont identiques partout.
- **Installation plus sûre :** aucun gestionnaire de paquets incompatible n’est exécuté sur une distribution non reconnue.
- **Installateur centralisé :** un seul installateur principal pour MPVpaper Engine, sans multiplier les installateurs par distribution.

### Navigateur intégré

- **Intégration WebKitGTK 6.0 :** fournit le moteur de rendu du navigateur intégré dans la section Découvrir.
- **Profil d’installation normal :** inclut par défaut le paquet WebKitGTK correspondant.
- **Diagnostic runtime :** vérifie la disponibilité avec Python GI et signale les composants WebKit absents ou incompatibles.
- **Installation minimale :** l’option `--minimal` permet d’omettre le navigateur intégré.

| Famille de distributions | Paquet WebKitGTK |
|---|---|
| Debian / Ubuntu | `gir1.2-webkit-6.0` |
| Fedora | `webkitgtk6.0` |
| Arch Linux | `webkitgtk-6.0` |

### Thèmes et interface

- **Thèmes automatique, clair et sombre :** gestion améliorée avec `Adw.StyleManager`.
- **Contraste amélioré :** palettes de couleurs revues pour améliorer la lisibilité des textes et des contrôles.
- **Accents dynamiques :** conservation des couleurs issues du fond d’écran sans compromettre la lisibilité.
- **Interface responsive :** adaptation de l’interface et de la grille à la taille de la fenêtre.
- **Commandes natives de fenêtre :** ajout des commandes réduire, agrandir/restaurer et fermer.
- **Tri de la bibliothèque :** classement par Récent, A–Z ou Taille, avec mémorisation du choix.

### Intégration aux bureaux et HUD

- Amélioration de la configuration et du comportement du HUD sous X11 et les environnements Wayland pris en charge.
- Détection améliorée des sessions Hyprland.
- Détection et gestion améliorées de l’intégration XFCE.
- Correction du nettoyage des signaux de l’extension GNOME lors des changements de moniteurs.
- Correction de la transmission des profils de lecture aux backends MPV de GNOME Wayland et X11.

L’intégration dépend toujours des capacités du compositeur, du serveur d’affichage et du backend de lecture utilisé.

### Importation de médias et de projets locaux

- Ajout d’une action dédiée à l’importation de fichiers image et vidéo.
- Amélioration du parcours d’importation des projets locaux.
- Prise en charge des dossiers de projets compatibles contenant des médias sans exiger un manifeste `project.json`.
- Synchronisation améliorée de la bibliothèque après importation.
- Distinction entre importer un média, le sélectionner et l’appliquer comme fond d’écran.

### Téléchargements et optimisation vidéo

- Amélioration des téléchargements HTTPS directs et des téléchargements par URL via l’environnement yt-dlp privé d’Engine.
- Affichage d’informations de progression plus détaillées : taille téléchargée, vitesse et temps restant estimé lorsqu’ils sont disponibles.
- Amélioration du suivi des phases et de l’annulation des téléchargements.
- Ajout du suivi de conversion FFmpeg via `-progress pipe:1`.
- Suivi amélioré des conversions 1080p H.264.
- Nommage des fichiers optimisés basé sur le nom du média original.
- Conservation du média original en cas d’échec de l’optimisation.
- Amélioration des notifications de fin et du nettoyage des fichiers temporaires.

### Fiabilité et tests

- Amélioration des messages d’erreur de la corbeille et des opérations de restauration, y compris pour les projets de scènes.
- Amélioration du diagnostic des dépendances et des simulations d’installation isolées.
- Ajout de tests automatisés pour les thèmes, la progression des téléchargements, l’analyse de progression FFmpeg, le tri de la bibliothèque et le nommage des fichiers optimisés.
- Extension des tests du HUD, des intégrations de bureau, des commandes de lecture et de l’installation multi-distribution.

---

## Téléchargement et installation

MPVpaper Engine 1.3.3 est distribué sous forme de code source depuis le dépôt GitHub. Aucun binaire autonome AppImage, DEB ou RPM n’est joint à cette release.

### Option 1 — Cloner le tag de la release

```bash
git clone --depth 1 --branch mpvpaper-engine-v1.3.3 \
  https://github.com/kolemm14/Debian-Hyprland-Custom.git

cd Debian-Hyprland-Custom

./install-mpvpaper-engine.sh install
```

### Option 2 — Télécharger l’archive TAR.GZ

```bash
curl -fL -O \
  https://github.com/kolemm14/Debian-Hyprland-Custom/archive/refs/tags/mpvpaper-engine-v1.3.3.tar.gz

tar -xzf mpvpaper-engine-v1.3.3.tar.gz

cd Debian-Hyprland-Custom-mpvpaper-engine-v1.3.3

./install-mpvpaper-engine.sh install
```

### Option 3 — Télécharger l’archive ZIP

```bash
curl -fL -O \
  https://github.com/kolemm14/Debian-Hyprland-Custom/archive/refs/tags/mpvpaper-engine-v1.3.3.zip

unzip mpvpaper-engine-v1.3.3.zip

cd Debian-Hyprland-Custom-mpvpaper-engine-v1.3.3

./install-mpvpaper-engine.sh install
```

### Installation minimale

Pour installer l’application sans le navigateur WebKitGTK intégré :

```bash
./install-mpvpaper-engine.sh install --minimal
```

### Diagnostic de l’installation

Pour vérifier les dépendances détectées sur le système :

```bash
./install-mpvpaper-engine.sh check
```

L’installateur utilise le gestionnaire de paquets détecté sur les distributions prises en charge. Certains composants absents des dépôts officiels d’une distribution peuvent nécessiter une installation manuelle.

---

## Compatibilité et limites

- La prise en charge d’un gestionnaire de paquets ne garantit pas une intégration identique sur toutes les distributions Linux.
- La lecture des fonds d’écran dépend du compositeur, du serveur d’affichage et du backend disponibles.
- GNOME, KDE Plasma, XFCE et Hyprland peuvent nécessiter des mécanismes d’intégration différents.
- WebKitGTK 6.0 est inclus dans le profil d’installation normal. Le profil minimal l’omet ; sans WebKitGTK, la bibliothèque et la lecture restent disponibles, mais pas le navigateur intégré.
- Certains composants facultatifs et certaines dépendances tierces peuvent nécessiter une configuration manuelle.
- yt-dlp ne contourne pas les contenus privés, payants, protégés par DRM ou nécessitant une authentification. Les restrictions du fournisseur peuvent également empêcher l’accès.
- La compatibilité des fournisseurs dépend de yt-dlp et peut évoluer avec ses mises à jour.
- Cette release fournit des archives de code source. Elle ne contient pas de binaire autonome AppImage, DEB ou RPM.

---

## Validation

Cette version ajoute et étend les tests automatisés portant sur l’installation, la détection des dépendances, les téléchargements, la progression FFmpeg, les thèmes, le HUD et les intégrations aux bureaux.

Les vérifications statiques et d’installation consignées comprennent :

- Vérification de la syntaxe Bash avec `bash -n`.
- Compilation Python avec `compileall`.
- Vérification des espaces et des correctifs Git avec `git diff --check`.
- Simulations isolées des parcours d’installation et de restauration multi-distribution.

Ces vérifications ne signifient pas que chaque distribution et chaque environnement de bureau ont été testés sur matériel réel. Consultez les résultats CI du dépôt et les précisions de compatibilité pour connaître le périmètre exact des validations.

---

## Liens du projet

- **Dépôt GitHub :** https://github.com/kolemm14/Debian-Hyprland-Custom
- **Release 1.3.3 :** https://github.com/kolemm14/Debian-Hyprland-Custom/releases/tag/mpvpaper-engine-v1.3.3
- **Démonstration vidéo :** https://youtu.be/eOYDskgvTQs

Merci d’utiliser et de soutenir MPVpaper Engine !
