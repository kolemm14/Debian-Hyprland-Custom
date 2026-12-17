# MPVpaper Engine 1.1.0

MPVpaper Engine 1.1.0 améliore la lecture et la gestion des fonds sur plusieurs bureaux Linux, et rend les recommandations locales plus utiles.

## Nouveautés

- **GNOME Wayland** utilise le lecteur MPV natif d’Engine afin d’appliquer ses réglages de décodage et de lecture. L’extension Shell dédiée place le lecteur derrière le bureau. GNOME X11 dispose aussi d’un lecteur MPV dédié.
- **KDE Plasma** utilise le plugin Engine quand il est disponible, puis WalPE ou MPV selon la session et les composants installés. Des adaptateurs prennent également en charge X11.
- Les modes d’image et vidéo **Remplir**, **Afficher l’image entière** et **Étendre** sont disponibles.
- Les contrôles de fenêtre GNOME et le cycle fermer/réouvrir ont été corrigés. Fermer la fenêtre ne coupe pas le fond; le bouton **Arrêter** contrôle le lecteur séparément.
- La page **Découvrir → Pour vous** charge en arrière-plan des aperçus YouTube, MoeWalls, MotionBGS et Steam, les vérifie puis les met en cache. Les actualisations évitent les fonds déjà présentés et le classement diversifie les tags. Les retours **Aimer** et **Moins** restent pris en compte.
- L’installation et les mises à jour préservent mieux les choix et fichiers personnels; le Manager Deblestia reste facultatif.

## Installation et mise à jour

Depuis le dépôt source, consultez le guide [MPVpaper Engine](README.md), puis exécutez :

```bash
./install-mpvpaper-engine.sh check
./install-mpvpaper-engine.sh install
```

Le Manager n’est pas requis. Pour une installation existante via le checkout partiel, examinez d’abord les changements avec `./update.sh --dry-run`, puis lancez `./update.sh`.

## Tests et validation

- Suite MPVpaper Engine : depuis `apps/system-apps/mpvpaper-engine`, `python3 -m unittest discover -s tests -p 'test_*.py' -v` — **575 tests réussis**.
- Depuis la racine : `python3 -m unittest tests.test_mpvpaper_lifecycle tests.test_app_registry tests.test_component_catalog -v` — **27 tests réussis**; `python3 -m unittest tests.test_update_system -v` — **35 tests réussis**.
- Compilation Python, syntaxe Bash et `git diff --check` réussis.
- Les parcours GNOME Wayland et lecture vidéo ont été exercés sur la machine de développement. Les adaptateurs Plasma et X11 disposent de tests automatisés. Une validation visuelle indépendante sur chaque version de GNOME, Plasma, X11, GPU et configuration multi-écran reste à effectuer.

Cette release fournit les archives source ZIP et tar.gz de GitHub; elle ne publie pas de binaire autonome.
