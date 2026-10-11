# Nova 2 : MINI_BAR distincte — validation du 9 octobre 2026

La surface `nova-mini` existante est réutilisée. La capsule mesure désormais
**190 × 32 pixels logiques** (hors bande de déclenchement de 6 px). Ses dimensions
se règlent indépendamment de l’ancienne encoche : `compact.width_px` accepte
160–210, `compact.height_px` accepte 30–36. Les anciens réglages 340 × 24 ne
peuvent plus agrandir cette mini-barre.

MINI_BAR contient le bureau actif, l’heure HH:MM et lecture/pause, plus un
chevron d’ouverture. Elle reprend les valeurs et événements des widgets Nova
existants ; le nom du bureau est débarrassé des icônes de fenêtres ajoutées par
le profil complet. La liste personnalisable `compact.modules` expose au plus
trois modules présents. NOVA_FULL conserve ses neuf îlots, leurs widgets et
leurs actions. Les mises à jour compactes utilisent des signaux, sans polling.

Le fond compact adapte sa teinte au thème, borne sa luminosité et conserve
96–98 % d’opacité. Le texte reste clair et opaque. Les fonds des îlots complets
mélangent également la couleur du thème avec une base sombre presque opaque,
pour éviter que le titre d’une fenêtre claire traverse les informations.
Il n’y a pas de nouveau flou ni de seconde mini-barre.

L’étirement, les ponts liquides, le décalage progressif des îlots et les ressorts
amortis existants sont conservés. La fermeture fusionne les îlots dans MINI_BAR,
puis contracte et remonte le slime après le délai d’inactivité.

## Vérifications exécutées

- 13 tests Python : configuration, dimensions, conservation des modules,
  superviseur et politiques de fenêtres.
- Compilation C stricte ; cinématique et 84 contours/masques d’entrée.
- Tests GTK sur Hyprland : transmission des actions natives, changement des
  valeurs, molette, clic, clavier, menus, survol, interruptions et nettoyage.
- Superviseur : deux sorties indépendantes, changement d’échelle, déconnexion
  et reconnexion virtuelles, arrêt sans sockets résiduels.
- Cycle réel Waybar : apparition, MINI_BAR, expansion, NOVA_FULL, fusion,
  retour MINI_BAR, rétraction et HIDDEN ; absence de ticks masqués.
- Profil Nova réel : trois commandes compactes et neuf îlots, survol prolongé
  sans expansion accidentelle, déclenchement au bord hors du centre.
- Fenêtre GTK claire maximisée par Hyprland, portant un titre de type éditeur :
  captures de chaque phase, position et taille identiques avant/après ouverture,
  marges réservées du moniteur `[0, 0, 0, 0]`. Cette fenêtre est une fixture de
  test ; ce n’est pas une capture d’une vraie fenêtre VS Code.

```sh
NOVA_TEST_RUNTIME=/tmp/nlf bash tests/nova-mini/run.sh
python3 tests/nova-mini/real_profile.py --runtime /tmp/nlf \
  --module /tmp/nova-liquid.so --artifacts /tmp/nova-liquid-test
```

Le compositeur de test est imbriqué ; les animations sont exécutées sur ses
sorties virtuelles pour garder une horloge de rendu même quand l’éditeur
recouvre sa fenêtre. Les clics/actions sont contrôlés dans le banc GTK ; les
captures du profil réel utilisent la commande de contrôle pour l’expansion.
Les applications externes configurées ne sont pas toutes lancées par ces tests.

![États réels sur une fenêtre maximisée claire](images/nova-liquid-compact-validation.png)

La planche assemble les bandes supérieures de captures Hyprland, sans maquette.
La bordure rouge rosée de la session appartient au thème :
`~/.config/hypr/debian-immersive-v2-theme.conf` définit `col.active_border` avec
`b4637a` et `d7827e`, valeurs confirmées par `hyprctl getoption`. Elle est conservée.
Le dessin Nova ne crée pas de trait rouge sur toute la largeur.

## Installation locale

Fichiers installés dans `~/.config/waybar/nova-mini`, module recompilé puis
superviseur relancé. Les fonds du CSS installé sont ajustés sans remplacer les
autres personnalisations. Sauvegarde :
`~/.local/state/deblestia/backups/nova-190-20261009-210649`.
Le fichier utilisateur `settings.json` reste intact ; les nouveaux paramètres
absents sont complétés en mémoire. Le statut local confirme trois commandes,
neuf îlots et HIDDEN au repos.
