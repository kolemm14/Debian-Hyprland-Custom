# MPVpaper Engine 1.3.0

Version stable avec adaptation de la lecture, optimisation média plus sûre et correction du renderer GNOME Wayland.

## Modifications

- Ajout d’une analyse média mise en cache et d’une évaluation prudente de compatibilité. AUTO peut réduire le profil pour les médias exigeants ou incertains; les profils manuels restent appliqués.
- Détection matérielle élargie : quotas CPU, mémoire/cgroups, batterie, moteur graphique et charge cumulée des écrans. Les capacités inconnues restent inconnues et ne sont pas interprétées comme une preuve de décodage matériel.
- Envoi des conversions vidéo au gestionnaire de tâches de fond, avec travail FFmpeg borné, annulation par l’API des tâches, validation du cache, vérification des sorties et conservation des originaux. Les formats d’image déclarés par l’optimiseur, dont PNG sans perte, sont acceptés.
- Réduction des scans et analyses répétés de la bibliothèque, limitation des workers GUI selon les ressources disponibles et correction de la résolution de téléchargement AUTO.
- Désactivation de l’OSC MPV sous GNOME Wayland. L’extension Shell place désormais un seul acteur MPV dans le groupe d’arrière-plan, au lieu d’afficher simultanément le clone du renderer et l’acteur déplacé.
- Icône arrondie avec coins extérieurs transparents, installée sous le nom attendu par le lanceur.
- Correction de l’installateur : une unité systemd utilisateur désactivée ne fait plus échouer l’installation avant la mise à jour du marqueur de version.

## Compatibilité et limites

- Les profils MPV s’appliquent aux backends MPV. Plasma Qt Multimedia n’expose pas les mêmes réglages; Engine refuse les changements de profil sur ce backend plutôt que de remplacer le lecteur.
- L’évaluation média reste prudente et ne garantit pas le décodage de chaque codec/profil par un pilote donné. Le basculement runtime vers un décodeur logiciel et la vérification par média ne sont pas fournis.
- La conversion vidéo est une opération avec perte explicitement demandée; l’original est conservé et le chemin H.264 standard refuse les vidéos HDR ou avec alpha. L’interface GTK n’expose pas encore de politique de conversion ni de commande d’annulation; l’annulation reste disponible par l’API des tâches.
- L’extension GNOME utilise des API Shell internes. Les contrôles automatisés ne remplacent pas la vérification visuelle sur différentes versions de GNOME, configurations multi-écrans, GPU et écrans HDR.

## Validation

- Suite Python Engine : `python3 -m unittest discover -s tests -v` — 609 tests réussis sur l’arbre final.
- Syntaxe de l’extension GNOME : `node --input-type=module --check` — réussie après la correction mono-acteur.
- Régression ciblée géométrie GNOME : réussie après la correction mono-acteur.
- Compilation Python, syntaxe shell, syntaxe JS et `git diff --check` réussis. Une vérification visuelle GNOME multi-écrans et sur d’autres versions de Shell reste hors de cette suite automatisée.

GitHub fournit les archives source ZIP et tar.gz; cette release ne fournit pas de binaire autonome.
