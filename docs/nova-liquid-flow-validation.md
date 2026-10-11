# Validation Nova 2 Liquid Flow — 8 octobre 2026

## Périmètre réel

Tests effectués sur cette machine Debian 13 avec Intel UHD Graphics 620,
GTK 3.24.49, gtk-layer-shell 0.9.0 et Hyprland 0.53.3. Un second Hyprland a été
lancé avec le backend Wayland dans un runtime temporaire distinct. La tentative
initiale de démarrage directement avec le backend headless a échoué
(`CBackend::create() failed`). L'ajout d'une sortie virtuelle headless **dans** le
compositeur imbriqué fonctionne et a servi aux tests multi-écran.

La barre installée de l'utilisateur n'a pas été remplacée. Les changements
locaux antérieurs, notamment la mini-barre, les configurations Nova et les autres
projets du dépôt, ont été conservés.

## Tests exécutés

Commande principale :

```sh
NOVA_TEST_RUNTIME=/tmp/nlf NOVA_TEST_DISPLAY=wayland-1 bash tests/nova-mini/run.sh
```

| Vérification | Résultat |
| --- | --- |
| Compilation C `-Wall -Wextra -Werror` du module partagé | Réussie |
| 11 tests Python : paramètres, héritage des anciens réglages, modules et actions inchangés, profils, plein écran par espace visible, menus, cycle de vie | Réussis |
| Cinématique C : sept états, extrémités exactes, inversion position/vitesse, décalage, dépassement amorti ≤ 4 px pour 40 à 1200 px de déplacement | Réussie |
| Géométrie C : 84 contours intermédiaires, largeurs 60/1280/1920/2560, masques symétriques, passage en plein écran | Réussie |
| GTK réel : entrée/sortie, clic, maintien pendant glisser, menu ouvert, clavier/focus, annulation, inversion, réduction des mouvements, nettoyage | Réussie |
| Vraie Waybar : survol du bord, cycle complet, plein écran bloqué, ouverture volontaire, maintien/libération de menu, inversion du repli | Réussie |
| Deux sorties : états indépendants, changement de résolution/échelle sans changer de PID, retrait/rebranchement virtuel, sockets supprimés à l'arrêt | Réussie |
| Syntaxe Bash et compilation Python des fichiers concernés | Réussies |
| Vérification de régression élargie : setup, scripts setup, mise à jour du dépôt et système de mise à jour | **52 réussites, 1 échec** |

Échec élargi :
`tests/test_repository_update.py::RepositoryUpdateTests::test_real_pull_fast_forwards_and_refuses_divergence`.
Le test attend `checkout/version` après l'exécution d'`update.sh` ; ce fichier
n'existe pas. `update.sh`, `core/update` et ce test sont inchangés par le travail
Liquid Flow. Ce résultat est signalé, pas transformé en réussite ni corrigé
hors du périmètre Nova.

Le test GTK appelle les gestionnaires avec des événements GTK dans une vraie
session ; le test Waybar utilise le pointeur du compositeur imbriqué et le
protocole local du module. Il ne simule pas chaque action métier des modules Nova.
Des captures ont été inspectées pour l'expansion, la mini-barre et le masquage ;
le masquage ne laisse ni barre ni ombre visible dans cette configuration.

## Mesures avant/après

Fixture identique de cinq modules Waybar (quatre textes et une horloge à 1 Hz),
sortie imbriquée 938 × 490 à échelle 2, délais de test 400/300 ms. CPU et RSS
proviennent de `/proc/<pid>/stat` du processus Waybar ; le compositeur et le
superviseur sont exclus. Le CPU est exprimé en pourcentage **d'un cœur**, pas du
processeur entier. Les temps CPU ont une résolution de 10 ms.

L'ancienne référence a été compilée à partir d'une copie du `module.c` présent
avant les modifications. Elle réalise un fondu/glissement de 220 ms, sans
morphing ni ressort. Ses durées et son travail graphique diffèrent : cette
comparaison décrit le coût ajouté, ce n'est pas une preuve d'équivalence.
Le scénario de survol n'est pas utilisé pour mesurer l'ancienne référence, dont
le cycle automatique a été instable lors d'un essai ; le benchmark avant utilise
les commandes volontaires de maintien/libération.

| Mesure, cinq cycles volontaires | Avant | Liquid Flow ECO |
| --- | ---: | ---: |
| Durée totale, attentes comprises | 6,171 s | 12,217 s |
| CPU Waybar sur les cycles | 0,430 s | 1,360 s |
| CPU moyen d'un cœur | 6,97 % | 11,13 % |
| RSS après échauffement | 49 964 Kio | 50 432 Kio |
| RSS à la fin | 50 220 Kio | 50 432 Kio |
| CPU sur 2 s masquées | 0,030 s | 0,000 s à la résolution du compteur |
| Ticks d'animation ajoutés durant ces 2 s masquées | Non instrumenté | 0 |
| Ticks durant les cinq cycles | Non instrumenté | 270 |

Les cinq relevés RSS Liquid Flow sont tous à 50 432 Kio. L'ancien processus
ajoute 256 Kio au premier cycle puis reste stable. Cela vérifie cette courte
séquence, pas l'absence de toute fuite à long terme. Le plafond ECO est 30 Hz ;
le nombre de ticks sur un cycle comprenant des attentes n'est pas une mesure
de la fréquence d'affichage du GPU.

### Séquence de vingt cycles

Une exécution supplémentaire du module final a terminé les vingt cycles en
48,434 s : 4,740 s CPU (9,79 % d'un cœur), 1 074 ticks, **29,81 ticks/s** durant
les périodes animées mesurées avec l'horloge GTK. Cette valeur mesure les
callbacks acceptés par le moteur, pas les images effectivement présentées par
le compositeur. Le RSS passe de 49 860 à 50 040 Kio au troisième cycle puis reste
à 50 040 Kio pour les dix-sept cycles suivants. Au repos masqué : aucun tick et
0,010 s CPU sur 2 s, provenant du processus Waybar complet.

Un premier essai long a été interrompu par le retour du pointeur dans la fenêtre
imbriquée et l'apparition d'un tooltip : le module maintenait correctement Nova
ouverte. Le banc a été rendu déterministe pour les phases d'inactivité en
replaçant le pointeur hors de Nova et en désactivant le tooltip de son horloge.
Les tests de maintien par menu restent exécutés séparément.

## Reproduction et essais restants

```sh
bash config/waybar/nova-mini/build.sh /tmp/nova-liquid.so
python3 tests/nova-mini/integration.py \
  --runtime /tmp/nlf --module /tmp/nova-liquid.so \
  --cycles 20 --fps 30 --result /tmp/liquid-measurements.json
```

Exemple de lancement du compositeur imbriqué (dans un autre terminal, depuis
la session Wayland ; aucun fichier de configuration personnel n'est utilisé) :

```sh
mkdir -p /tmp/nlf
chmod 700 /tmp/nlf
printf '%s\n' 'monitor = , preferred, auto, 1' > /tmp/nlf.conf
AQ_BACKEND=wayland WAYLAND_DISPLAY="$XDG_RUNTIME_DIR/$WAYLAND_DISPLAY" \
  XDG_RUNTIME_DIR=/tmp/nlf Hyprland --config /tmp/nlf.conf
```

Le runtime doit appartenir à un Hyprland de test déjà lancé, distinct du bureau
courant. Les scripts d'intégration refusent le runtime courant. Ils n'installent
aucun fichier utilisateur. `--baseline` permet de mesurer un ancien module mais
n'exécute pas les assertions propres au nouveau protocole.

À valider manuellement : les modules complets et leurs actions, les menus
externes et sous-menus propres à l'installation, les fenêtres normales/maximisées
avec applications réelles, un jeu/lecteur en plein écran et le direct scanout,
les connexions physiques, les variations de charge GPU, les profils 60/144 Hz,
les changements de palette pendant une transition. Les tests de politique
plein écran injectent l'état IPC dans le module et vérifient séparément le
classement des snapshots Hyprland ; ils ne constituent pas un essai de jeu.

## Fichiers de cette intervention

Modifiés dans la base locale existante :

- `config/waybar/nova-mini/module.c` : dessin organique, états, ressorts, interactions, régions d'entrée et statistiques.
- `config/waybar/nova-mini/controller.py` : configuration imbriquée, événements et priorité plein écran, notification.
- `config/waybar/nova-mini/settings.json` : bloc de paramètres Liquid Flow.
- `config/waybar/nova-mini/launch.sh` : recompilation si l'en-tête change.
- `tests/nova-mini/test_geometry.c`, `tests/nova-mini/check-live.py` : géométrie et nouveau comportement overlay.
- `docs/nova-mini-bar.md`, `docs/DEBLESTIA-NOVA-2.md` : utilisation et intégration.

Ajoutés :

- `config/waybar/nova-mini/liquid.h`, `liquid_config.py` : cinématique pure, validation et politique.
- `tests/nova-mini/test_liquid.c`, `test_liquid_config.py`, `test_interactions.c`.
- `tests/nova-mini/integration.py`, `integration_supervisor.py`, `run.sh`.
- `docs/nova-liquid-flow-validation.md` : ce rapport.

Ces distinctions portent sur l'état observé au début de l'intervention :
`nova-mini` et certains tests/docs étaient déjà non suivis par Git. Aucun commit
ni déploiement n'a été réalisé. Les installateurs existants copient déjà le
répertoire complet et protègent `settings.json` ; ils n'ont pas nécessité de
nouvelle modification.

Références API utilisées : [dessin des widgets GTK3](https://docs.gtk.org/gtk3/method.Widget.draw.html),
[modèle de dessin GTK3](https://docs.gtk.org/gtk3/drawing-model.html),
[API gtk-layer-shell](https://github.com/wmww/gtk-layer-shell/blob/master/include/gtk-layer-shell.h).
