# MPVpaper Engine 1.3.1

Version corrective : cadrage GNOME Wayland adapté à la géométrie détectée de chaque écran.

## Modifications

- MPV reçoit à son lancement la largeur et la hauteur de la sortie ciblée. Le fond couvre ainsi les écrans dont la résolution diffère de celle du média, y compris les écrans non Full HD.
- Ajout d’une régression ciblée qui vérifie une sortie 2560×1440 et sa position sur un bureau multi-écrans.
- Documentation de l’application réorganisée et précisions sur les dépendances déclarées par l’installateur.

## Compatibilité et limites

- L’extension GNOME repositionne et redimensionne l’acteur lors des changements de moniteur. MPV reçoit la géométrie de sortie au lancement; après un changement de résolution, redémarrez la sortie si le lecteur ne prend pas immédiatement la nouvelle taille.
- L’extension GNOME utilise des API Shell internes. Les contrôles automatisés ne remplacent pas une vérification visuelle selon les versions GNOME, les configurations multi-écrans et les pilotes graphiques.

## Validation

- Tests ciblés multi-bureau : 17 réussis.
- Compilation Python et `git diff --check` : réussis.
- La géométrie MPV active sur l’écran eDP-1 a été vérifiée par IPC à 1920×1080. Une capture visuelle GNOME n’était pas disponible pour cette validation.

GitHub fournit les archives source ZIP et tar.gz; cette release ne fournit pas de binaire autonome.
