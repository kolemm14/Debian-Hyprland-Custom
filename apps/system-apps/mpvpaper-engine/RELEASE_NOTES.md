# MPVpaper Engine 1.3.3

### Video Demonstration

Watch MPVpaper Engine in action across different Linux desktop environments, including GNOME, KDE Plasma, Hyprland, Fedora and XFCE.

[![Watch the video](https://img.youtube.com/vi/eOYDskgvTQs/hqdefault.jpg)](https://youtu.be/eOYDskgvTQs)

▶ Watch the video: https://youtu.be/eOYDskgvTQs

## Modifications

- **Support multi-distributions Linux** : prise en charge d’`apt` / `apt-get` (Debian/Ubuntu et dérivés), `dnf` / `dnf5` (Fedora et dérivés) et `pacman` (Arch Linux et dérivés) dans l’installateur et le diagnostic des dépendances.
- **Navigateur intégré WebKitGTK 6.0** : installation automatique dans le profil normal (`gir1.2-webkit-6.0`, `webkitgtk6.0`, `webkitgtk-6.0`), diagnostic Python GI dédié dans `dependency_advisor.py` et option `--minimal` conservée.
- **Thèmes clair, sombre et automatique** : palette unifiée via `Adw.StyleManager` avec contraste WCAG AA et compatibilité du thème dynamique.
- **Compatibilité HUD améliorée** : prise en charge affinée sous X11, Wayland et Hyprland.
- **Importation locale améliorée** : bouton dédié pour importer directement une image, une vidéo ou un `project.json`, et prise en charge des dossiers de médias sans manifeste.
- **Suivi des téléchargements et conversions FFmpeg** : progression temps réel (`yt-dlp` et FFmpeg `-progress pipe:1` en 1080p H.264), séparation claire des phases, nommage dérivé du fichier original et notifications de fin sans doublon.
- **Interface responsive et tri de la bibliothèque** : contrôles de fenêtre natifs, adaptation de la grille et tri par **Récent**, **A–Z** et **Taille**.
- **Téléchargement par URL** : analyse des métadonnées, environnement `yt-dlp` privé et choix de qualité.
- **Corrections et tests** : fiabilisation de la corbeille (erreurs visibles, restauration des scènes), correction de la fuite de signal de l’extension GNOME et ajout de tests automatisés.

## Compatibilité et limites

- `yt-dlp` ne contourne pas les contenus privés, payants, protégés par DRM ou nécessitant une authentification. Les restrictions du fournisseur peuvent aussi empêcher l’accès normal à une vidéo.
- La compatibilité des fournisseurs dépend de `yt-dlp` et peut évoluer en amont.
- Cette release fournit les sources du dépôt, pas de binaire autonome.

## Validation

- Suite de tests automatisés MPVpaper Engine exécutée (660 tests) et vérifications de syntaxe (`bash -n`, `compileall`, `git diff --check`) validées.
- Installation et restauration testées par simulation multi-distributions.
