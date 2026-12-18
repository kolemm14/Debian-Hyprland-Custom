# MPVpaper Engine 1.1.1

Cette version améliore l'interface et le rendu du fond sous GNOME, et corrige plusieurs problèmes d'utilisation.

## Correctifs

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

- Tests ciblés HUD et lecture : `test_playback.py` — **38 réussis**, `test_hud_overlay.py` — **6 réussis**, `test_service.py` — **25 réussis**.
- Tests GUI/backend et catalogue exécutés précédemment dans cette branche; compilation Python et `git diff --check` réussis.
- Lecteur GNOME actif vérifié via MPV IPC avec le sous-titre ASS du HUD sélectionné. La validation visuelle du placement reste à confirmer sur les configurations d’écran prises en charge.

Cette release fournit les archives source ZIP et tar.gz de GitHub; elle ne publie pas de binaire autonome.
