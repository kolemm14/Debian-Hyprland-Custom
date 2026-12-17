# Nova 2 Liquid Flow

> Mise à jour storyboard : voir [horloge et validation](nova-storyboard-validation.md).
> Le défaut est désormais point rouge, horloge et chevron ; les descriptions
> des trois commandes et du fond presque opaque ci-dessous décrivent la version antérieure.

Nova 2 utilise les widgets Waybar existants et un module GTK3/Cairo léger. Aucun
moteur Qt, shader propriétaire ou nouveau service de rendu n'est nécessaire.
Le contrôleur Python existant conserve une Waybar par moniteur et écoute l'IPC
Hyprland. Les paramètres utilisateur déjà présents ne sont pas écrasés.

## Utilisation

Approcher le bord supérieur : après 100 ms dans la zone de 6 pixels logiques,
une goutte attachée au bord s'élargit puis se détache en mini-barre Liquid Glass.
La capsule existante mesure 190 × 32 px et accueille trois commandes compactes :
bureau actif, heure et lecture/pause, avec un chevron pour ouvrir Nova. Les autres
modules restent dans NOVA_FULL. Son fond sombre conserve 96 à 98 % d’opacité
et adapte sa teinte au thème, avec du texte clair pour masquer les titres sous-jacents.
Les informations proviennent des widgets Nova déjà chargés, sans second timer
de collecte. La date complète reste dans l'infobulle de l'heure.

Un clic sur une commande réutilise son action Nova et ouvre les îlots. La flèche
ouvre uniquement Nova ; un clic sur le fond de la capsule l'ouvre également.
La molette sur le volume ou les bureaux est transmise au module d'origine et
permet d'agir en restant compact. Tab/Maj+Tab et les flèches permettent de
parcourir les boutons ; Entrée/Espace active le bouton focalisé. Les infobulles
ne déclenchent pas l'expansion. **Super+Ctrl+F8** ouvre directement les îlots. Le raccourci est installé uniquement s'il n'est pas déjà occupé.

Les îlots partent du centre vers leurs allocations GTK réelles, avec des ponts
Bézier qui s'amincissent puis se séparent. Un ressort amorti accompagne chaque
îlot ; les départs sont décalés selon leur distance au centre. Le repli parcourt
la transformation inverse. Les modules restent chargés avec leurs actions,
menus, icônes, données et configuration.

Par défaut, après 4 secondes sans interaction Nova, les îlots fusionnent en
mini-barre ; après 2 secondes supplémentaires, elle se contracte et remonte.
Les anciens délais restent utilisés dans les anciens fichiers sans nouvelles
valeurs explicites. Le mouvement de souris dans une autre application ne
prolonge pas ces délais. Les menus, captures GTK, glisser-déposer et interactions
clavier suspendent la fermeture. Échap replie la barre ; quitter le focus libère
le maintien clavier.

```sh
python3 ~/.config/waybar/nova-mini/controller.py open --output eDP-1
python3 ~/.config/waybar/nova-mini/controller.py status
python3 ~/.config/waybar/nova-mini/controller.py notify --output eDP-1
python3 ~/.config/waybar/nova-mini/controller.py always
python3 ~/.config/waybar/nova-mini/controller.py mini
```

`notify` appelle seulement la mini-barre et ne révèle rien en plein écran.
`always` rétablit la barre complète permanente et sa réservation d'espace ;
`mini` réactive le cycle automatique. Sans `--output`, ces deux commandes
persistent le mode, comme auparavant. Les autres commandes ne changent pas le
fichier de réglages. `open` sans écran sélectionne l'écran focalisé.

## Installation

Depuis le dépôt :

```sh
bash install-deblestia-nova2.sh check
bash install-deblestia-nova2.sh install
```

Compilation seule, sans installation ni remplacement de la barre active :

```sh
bash config/waybar/nova-mini/build.sh /tmp/nova-mini.so
```

Dépendances déjà utilisées par la mini-barre : `build-essential`, `pkg-config`,
`libgtk-3-dev`, `libgtk-layer-shell-dev`, Python 3, Waybar et Hyprland. Cairo et
Pango sont fournis par GTK3. Aucune nouvelle dépendance par rapport à cette base.
Le lanceur recompile aussi lorsque `liquid.h` ou `compact.h` change. En cas d'échec de
compilation il retrouve la Waybar normale. L'installateur sauvegarde et restaure
le `settings.json` existant.

## Configuration JSON

Fichier installé : `~/.config/waybar/nova-mini/settings.json`.
Le bloc `nova_liquid_flow` du fichier fourni dans le dépôt contient tous les
réglages, dans le format JSON existant (aucun YAML additionnel).

| Section | Réglages et valeurs par défaut |
| --- | --- |
| `enabled` | `true` ; `false` conserve une mini-barre avec transitions immédiates |
| `compact` | `width_px: 190` (160–210), `height_px: 32` (30–36), `modules`: `workspaces`, `clock`, `custom-media-play-pause` ; trois commandes présentes au maximum |
| `activation` | `mode: "top_edge"` ou `"manual"`, `edge_size_px: 6`, `trigger_delay_ms: 100` |
| `appearance` | `slime_effect`, `glass_effect`, `dynamic_colors`: `true` ; `accent_color: "auto"` |
| `animation` | `appearance_duration_ms: 380`, `expansion_duration_ms: 450`, `collapse_duration_ms: 400`, `retraction_duration_ms: 350`, `stagger_ms: 18` |
| `spring` | `enabled: true`, `overshoot_px: 4`, `settling_duration_ms: 180` |
| `inactivity` | `expanded_to_compact_ms: 4000`, `compact_to_hidden_ms: 2000` |
| `window_priority` | `normal_windows: "overlay"`, `maximized_windows: "temporary_overlay"`, `fullscreen_auto_reveal: false`, `fullscreen_manual_reveal: true` |
| `performance` | `profile: "auto"`, `idle_rendering: false`, `reduced_motion: "system"`, `blur_quality: "adaptive"` |

`accent_color` accepte `auto`, `#RRGGBB` ou `#RRGGBBAA`. `auto` suit `nova_accent`
du thème, avec rouge discret en repli. Le fond translucide à dégradé léger suit `nova_bg`, le texte
`nova_text`. `reduced_motion` accepte `system`, `always`, `never` ; `system` lit
`gtk-enable-animations` au démarrage. `slime_effect: false` utilise une capsule
simple. La transparence est le verre disponible ici : aucun flou supplémentaire
n'est demandé au compositeur (`adaptive` et `off` aboutissent au rendu sans flou).

Le `enabled` **à la racine**, déjà présent, conserve son sens historique :
`false` sélectionne la barre complète permanente. Les anciennes dimensions
`notch_width` et `notch_depth` sont remplacées par `compact.width_px` et
`compact.height_px`, indépendantes de la barre complète. `band_height` est conservé pour
compatibilité de lecture ; le nouveau bord utilise `activation.edge_size_px`.
Les anciens `collapse_delay_ms`, `hide_delay_ms` et `transition_ms` s'appliquent
quand leur remplacement imbriqué n'est pas explicitement renseigné. Les types,
plages et énumérations sont validés ; une configuration invalide produit un
message explicite sans réécrire le fichier. Après modification, relancer :

```sh
~/.config/hypr/scripts/desktop-shell-mode.sh nova2
```

## Architecture et interactions Wayland

`liquid.h` sépare la cinématique du bureau : sept états explicites, interpolation
Hermite avec vitesse initiale conservée, ressort analytique amorti, extrémités
exactes. `module.c` gère le dessin, les allocations, les événements GTK et les
temporisations ponctuelles. `liquid_config.py` valide les paramètres, choisit le
profil et détermine les écrans contenant un plein écran visible. `compact.h` lie les boutons compacts aux labels, changements de bureau et
gestionnaires GTK des modules originaux, sur la même surface `nova-mini`.
`controller.py` gère processus, IPC, menus externes, raccourci et branchement des écrans.

```text
HIDDEN ↔ SLIME_APPEARING / SLIME_RETRACTING ↔ MINI_BAR
MINI_BAR ↔ NOVA_EXPANDING / NOVA_COLLAPSING ↔ NOVA_FULL
```

Le retour du pointeur et l'ouverture d'un menu peuvent inverser une transition.
Un ressort déjà en mouvement ne subit pas un nouveau délai de départ. Les
positions et vitesses sont conservées lors du changement de cible. Les îlots
utilisent temporairement une capture de leurs widgets pour réduire le coût GTK ;
ces captures sont libérées à la stabilisation et invalidées lors des changements
de style ou d'allocation. Les widgets eux-mêmes ne sont jamais recréés.

Les surfaces utilisent layer-shell en overlay, sans zone exclusive pendant le
cycle. Ni les fenêtres normales ni les fenêtres maximisées ne sont redimensionnées.
Le masque d'entrée compact suit le contour, avec recherche binaire par ligne ;
les intervalles et coins transparents des îlots finaux laissent passer les clics.
La seule région volontairement invisible est la bande d'activation de 6 px ;
elle est supprimée en plein écran bloqué et en mode d'activation manuel.
Aucune interrogation globale permanente de la position du pointeur.

Les pleins écrans sont identifiés sur les espaces visibles de chaque moniteur,
indépendamment des fenêtres maximisées. Le raccourci reste disponible selon
`fullscreen_manual_reveal`. L'overlay reste soumis aux possibilités de Hyprland,
notamment en direct scanout : aucune garantie au-dessus d'un plein écran exclusif.

Les popups GTK et popovers sont suivis directement. Pour les panneaux externes,
`menu_layers` et `menu_classes` restent les listes d'identités reconnues par le
contrôleur. Ajouter l'identité d'un nouveau panneau personnalisé pour qu'il
retienne son parent. Un snapshot différé observe les surfaces qui disparaissent
après leur événement de fermeture. Aucune scrutation au repos.

## Profils et performance

- **ECO** : plafond 30 images/s, tessellation Cairo moins fine, verre sans flou,
  captures réutilisées pendant les transitions.
- **BALANCED** : plafond 60 images/s, transparence et géométrie plus fine.
- **QUALITY** : plafond 144 images/s, limité aussi par l'horloge réelle de l'écran,
  tolérance Cairo plus fine.
- **AUTO** : ECO pour GPU Intel seul (dont UHD 620), GPU non identifié,
  au plus deux processeurs logiques ou au plus 4 Gio de RAM ; BALANCED sinon.

Ces heuristiques sont locales, inspectables dans `hardware()` et `choose_profile()`.
Hors QUALITY, huit échantillons coûteux du calcul d'animation/masque entraînent
un passage à 30 images/s et un fond opaque. Ce mécanisme mesure ce travail CPU,
pas le temps GPU du compositeur. Aucune animation périodique n'est conservée
après stabilisation. Les modules Waybar continuent leurs propres mises à jour,
y compris l'horloge : leur activité n'est pas attribuable au moteur Liquid Flow.

Les résultats mesurés et leur périmètre figurent dans
[nova-liquid-flow-validation.md](nova-liquid-flow-validation.md).

## Validation et limites

```sh
# Sans serveur graphique : compilation stricte, Python, cinématique et géométrie
bash tests/nova-mini/run.sh

# Tests GTK, Waybar et superviseur dans un compositeur IMBRIQUÉ distinct
NOVA_TEST_RUNTIME=/tmp/nlf NOVA_TEST_DISPLAY=wayland-1 bash tests/nova-mini/run.sh
```

Les tests d'intégration refusent le runtime du bureau courant. Ils démarrent
leurs propres Waybar, déplacent le pointeur du compositeur de test et créent puis
suppriment un moniteur virtuel. `integration.py` accepte `--result fichier.json`,
`--fps 30` et `--cycles 20` pour répéter les mesures. Le script historique
`check-live.py --output eDP-1` reste un test **volontaire** sur la barre installée
et déplace le pointeur de cette session.

Points à valider sur le bureau réel : les actions de chaque module Nova,
les menus externes spécifiques à votre installation, la fluidité avec une charge
GPU de jeu/vidéo, le branchement physique, les changements de thème durant les
animations et les très hautes fréquences. Les tests automatisés de Waybar utilisent
un ensemble réduit de vrais modules ; la conservation des configurations Nova
complètes est vérifiée séparément par les tests Python.

Limites explicites : pendant le morphing, les actions individuelles des îlots
attendent la stabilisation pour garder le routage GTK natif exact ; la mini-barre
et le raccourci restent utilisables pour interrompre le mouvement. Leur contenu
capturé peut avoir un retard inférieur à une transition. Les commandes compactes sont actives dès `MINI_BAR`. Le moteur anime les
îlots/groupes Waybar, pas chaque icône interne séparément. Un changement brutal
de résolution recalcule les allocations et invalide les captures ; il ne peut
maintenir la même position absolue sur un écran dont le repère change. Une forme
Bézier n'est pas une simulation physique de fluide à volume conservé. Les profils
ne garantissent pas un nombre d'images/s sur un matériel donné.


### Vérification du profil Nova complet

```sh
python3 tests/nova-mini/real_profile.py --runtime /tmp/nlf \
  --module /tmp/nova-liquid.so --artifacts /tmp/nova-visuals
```

Ce test volontaire charge les configurations, styles et scripts Nova réels sur
une sortie virtuelle du compositeur de test. Les includes/scripts doivent être
installés dans `~/.config/waybar`. Il capture les phases du cycle, vérifie les
trois commandes compactes et vérifie que le survol avec infobulle reste en `MINI_BAR`.
Une fenêtre claire maximisée expose les titres sous-jacents ; sa géométrie et
les marges réservées sont contrôlées avant et après le cycle.
Les tests GTK sont désormais lancés sur une sortie virtuelle dédiée pour que
l'horloge graphique continue même si la fenêtre du compositeur imbriqué est
recouverte par l'éditeur. Aucune seconde barre compacte n'est créée.

### Priorité en plein écran

Nova peut apparaître au-dessus d'une application ordinaire en plein écran.
Les sorties avec une vidéo ou un jeu plein écran reconnu restent masquées.
La détection utilise `contentType` quand le client le fournit, les classes des
lecteurs vidéo, Steam/gamescope, les exécutables Windows et les titres des
principaux sites vidéo. Ce sont des heuristiques : un navigateur ne signale
pas systématiquement une vidéo et les jeux natifs peuvent avoir une classe
inconnue. Une application Windows non ludique peut aussi être exclue.

### Panneau Liquid Flow et dock

Le contrôleur lance `nova-mini/panel.py` par sortie. Le module natif envoie la
progression via un socket Unix local ; le panneau n’effectue aucun polling quand
il est masqué. Pendant l’ouverture, l’état complet et la fusion, il affiche des
cartes GTK à trois colonnes. Le dock inférieur est une surface layer-shell
distincte, non exclusive, avec lanceur, terminal, fichiers et navigateur. Les
zones d’entrée sont limitées aux surfaces visibles.

Les préférences afficher/masquer sont enregistrées dans
`~/.config/waybar/nova-panel.json`. Focus et notes réutilisent leurs scripts
locaux. Le presse-papiers conserve l’activation explicite. La carte météo
signale qu’aucune ville/source n’est configurée et n’invente aucune donnée.
Python doit fournir PyGObject, Pycairo et le typelib `GtkLayerShell-0.1`.
