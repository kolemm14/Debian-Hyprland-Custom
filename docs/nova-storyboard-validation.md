# Nova 2 — capsule et horloge du storyboard

Implémentation du 11 octobre 2026, dans le moteur GTK3/Cairo existant.
La configuration Nova conserve les modules et leurs actions ; l’horloge devient
l’îlot central, les commandes média rejoignent le groupe gauche. Aucun fond
 d’écran n’est installé.

## Changements

- Capsule 190 × 32, sommet à 2 px : point rouge, heure locale 24 h et chevron.
  `compact.modules: ["clock"]` est le nouveau défaut. Les anciennes listes
  personnalisées restent supportées ; choisir `["clock"]` pour ce storyboard.
- Apparition géométrique : une goutte étroite descend avant l’élargissement.
  Le repli utilise le même contour en sens inverse. Petite compression au clic.
- Contour central interpolé vers l’allocation réelle de l’horloge étendue.
  Une même horloge est dessinée pendant la transformation, sans instantané figé.
- Verre Cairo translucide (80–88 %), liseré de 0,8 px, reflet rose et rouge.
  Les ponts sont temporaires ; les ressorts indépendants existants conservent
  position et vitesse lors des interruptions.
- Chiffres modifiés seuls : sortie vers le haut, arrivée depuis le bas,
  réponse amortie sur 220 ms. Reduce Motion conserve une mise à jour immédiate.
- `timerfd` temps réel : échéance absolue à la prochaine minute et réarmement
  après correction de l’horloge. Une échéance expirée pendant la veille est
  traitée au retour. Le fuseau local est relu à chaque échéance et ouverture.
  Aucun calcul graphique continu au repos. Repli à 1 Hz uniquement si timerfd
  est indisponible. Aucun changement de l’heure système pendant les tests.

## Validation et portée

`tests/nova-mini/run.sh` couvre configuration, conservation des modules/actions,
ressorts (30–144 Hz), interruptions, 84 contours et masques de clic, goutte plus
haute que large avant élargissement, heure locale, changement de fuseau,
échéance de minute, durée de transition et nettoyage.
Avec `NOVA_TEST_RUNTIME`, les essais GTK/Waybar couvrent également clics,
molette, menus, clavier, inactivité, Reduce Motion, états indépendants des
écrans, changement d’échelle/résolution et retrait/reconnexion d’écran virtuel.

Le profil réel est exécuté dans un Hyprland imbriqué distinct. Ses captures
montrent les états sur une fenêtre maximisée claire puis sombre. La géométrie
de cette fenêtre reste identique ; aucune marge n’est réservée. Les images
sont des captures de rendu, pas une reproduction dessinée du storyboard.
Le passage réel de 17:41 à 17:42 a été capturé sur la version de l’horloge
conservée dans cette révision. Les images espacées d’environ 120 ms montrent
le changement, mais ne constituent pas une mesure précise du débit de rendu.

La démonstration GIF assemble ces échantillons de la session Hyprland ; elle
ne doit pas servir à mesurer la fluidité native ni l’amplitude des micro-rebonds.
Ces derniers sont contrôlés par les tests physiques. La veille matérielle,
les jeux en plein écran exclusif et le branchement d’un écran physique n’ont
pas été exercés pendant cette validation.

Le rendu est une approximation légère du verre par transparence et dégradés
Cairo : il ne réfracte pas le contenu des fenêtres et n’ajoute pas de shader SDF.
Les titres sous-jacents peuvent rester visibles par transparence. Les profils
ECO/BALANCED/QUALITY existants et leur arrêt au repos sont conservés.

## Finition du panneau et validation sur eDP-1 — 21 octobre 2026

La capture précédente révélait deux causes de débordement : les trois rangées
GTK étaient homogènes, donc la hauteur de la rangée calendrier/commandes était
répétée trois fois ; les tailles minimales naturelles des cartes pouvaient aussi
agrandir la surface au-delà de la zone prévue. Le panneau calcule maintenant ses
marges à partir des dimensions et de l’échelle Hyprland, ancre la surface dans
les quatre limites du moniteur, centre une carte à largeur plafonnée, et garde
une bande libre entre le panneau et le dock. Les rangées retrouvent leur hauteur
de contenu. Le viewport vertical ne défile qu’en cas de manque réel de place ;
la liste de préférences de modules conserve son propre défilement.

Contrôle rendu sur la session physique eDP-1 détectée à 1920×1080, échelle 1 :
la carte complète à trois colonnes, sa rangée inférieure et le dock sont visibles
sans chevauchement. Capture de cette session : `/tmp/nova-physical-full.png`.
Le profil isolé avec fenêtre maximisée confirme les bornes des deux surfaces,
sans changer la géométrie de cette fenêtre : `/tmp/nova-visual-final-capture/`.
Son relevé de géométrie place le panneau à l’intérieur de NOVA-REAL et le dock
à 34 px sous la surface du panneau. La session physique n’a pas été utilisée pour tester
le cycle complet de Waybar ; ce cycle reste couvert par le profil Hyprland
isolé. Aucun fichier de configuration actif n’a été remplacé.

La source météo utilisateur existe (WeatherWrap/Open-Meteo avec repli wttr.in),
mais elle n’est pas configurée dans le profil Nova : le lieu manuel est vide et
le cache trouvé est périmé. Le panneau garde donc son état vide et n’effectue
pas de requêtes réseau en arrière-plan.

La ligne rose persistante provient de `general:col.active_border` dans Hyprland,
confirmé par `hyprctl getoption` : `ffb4637a ffd7827e 45deg`. Ce réglage personnel
n’a pas été modifié. Nova ne dessine aucune ligne sur toute la largeur au repos.

## Références et licences

Le dépôt contient une GPL-3.0 dans `LICENSE.md`. Aucun code externe n’a été copié.

- [Caelestia BlobRect](https://github.com/caelestia-dots/shell/blob/main/plugin/src/Caelestia/Blobs/blobrect.cpp)
  et son en-tête : déformation liée à la vitesse, amortissement, arrêt au repos.
  [Licence GPL-3.0](https://github.com/caelestia-dots/shell/blob/main/LICENSE).
  Nova conserve GTK/layer-shell, sans importer le moteur Qt/Quickshell.
- [Liquid Morph Engine](https://github.com/sdegenaar/liquid_glass_widgets/blob/main/docs/LIQUID_MORPH_ENGINE.md) :
  ancre, formes mobiles et liaison temporaire ; adaptation avec les Bézier natifs
  existants plutôt qu’un moteur Flutter ou SDF.
  [Licence MIT](https://github.com/sdegenaar/liquid_glass_widgets/blob/main/LICENSE).
- [GetStream](https://github.com/GetStream/swiftui-spring-animations) : vitesse
  initiale et changement de cible sans rupture.
  [Licence GPL-3.0](https://github.com/GetStream/swiftui-spring-animations/blob/main/LICENSE).
- [Dynamic-Islands](https://github.com/jordibruin/Dynamic-Islands) : organisation
  compacte/étendue. Aucune licence de réutilisation identifiée sur la page
  consultée ; aucun code ni asset repris.

## Reproduire

```sh
bash config/waybar/nova-mini/build.sh /tmp/nova-storyboard.so
NOVA_TEST_RUNTIME=/tmp/ns2 bash tests/nova-mini/run.sh
python3 tests/nova-mini/real_profile.py --runtime /tmp/ns2 \
  --module /tmp/nova-storyboard.so --artifacts /tmp/nova-storyboard --clock-minute
```

Le runtime doit appartenir à un compositeur de test distinct, déjà démarré.
Le test du passage de minute attend la prochaine échéance réelle, au plus 60 s.
Les modifications du dépôt ne remplacent pas automatiquement les fichiers
personnalisés de la barre installée.
