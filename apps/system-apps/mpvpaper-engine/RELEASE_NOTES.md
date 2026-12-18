# MPVpaper Engine 1.1.2

Cette version corrige les métadonnées de version du service et le diagnostic GNOME de l’installateur.

## Changements

- L’API du service annonce la version du paquet (`1.1.2`) au lieu de l’ancienne chaîne alpha.
- L’installateur reconnaît le backend GNOME MPV et indique que l’extension Engine doit être activée sous Wayland. MPV est vérifié comme dépendance requise pour GNOME.
- Changer entre **Remplir**, **Afficher l’image entière** et **Étendre** met immédiatement à jour le fond actif et enregistre le choix pour les lectures suivantes.
- Recherche et filtres occupent une rangée séparée de l’en-tête. Les boutons de fenêtre GNOME restent ainsi accessibles sur Bibliothèque, Images et Vidéos, même avec l’inspecteur ouvert.
- L’interface v2 devient l’entrée graphique principale. L’ancien point d’entrée reste disponible pour compatibilité et les commandes CLI sans ouvrir l’ancienne fenêtre.
- Sous GNOME Wayland, le HUD est rendu en sous-titre ASS par le lecteur MPV du fond. Aperçu et rafraîchissement mettent à jour ce rendu sans lancer l’overlay Layer Shell non pris en charge.
- L’extension GNOME suit les changements de taille de fenêtre et de moniteur pour aligner le lecteur sur la géométrie réelle de l’écran.

## Installation et mise à jour

Depuis le dépôt source, consultez le guide [MPVpaper Engine](README.md), puis exécutez :

```bash
./install-mpvpaper-engine.sh check
./install-mpvpaper-engine.sh install
```

Pour une installation existante via le checkout partiel, examinez d’abord les changements avec `./update.sh --dry-run`, puis lancez `./update.sh`.

## Tests et validation

- `test_service.py` : **25 tests réussis**; la réponse de version est comparée à `__version__`.
- Tests d’installation isolés : **6 tests réussis**, dont la détection GNOME et l’exigence de MPV.
- Catalogue : **12 tests réussis**; `bash -n`, `py_compile` et `git diff --check` réussis.

Cette release fournit les archives source ZIP et tar.gz de GitHub; elle ne publie pas de binaire autonome.
