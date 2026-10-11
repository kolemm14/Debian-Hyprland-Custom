# Liquid Flow — affinement du 11 octobre 2026

L’expansion existante, les états et les widgets Nova sont conservés. Les retouches
portent sur le dessin des ponts, l’amortissement et la lisibilité :

- Racine large dans la capsule, étranglement central progressif et attache dans
  chaque îlot. Les ponts restent présents jusqu’à 96 % du trajet local ; leur
  géométrie est identique en sens inverse. La capsule reste visible plus longtemps
  pour soutenir la liaison pendant la séparation.
- Le ressort conserve son premier dépassement borné, puis réduit son amortissement
  au point de retour. Position et vitesse restent continues. Le retour et la petite
  oscillation suivante sont perceptibles avant stabilisation. La largeur participe
  au rebond, y compris pour le module central ; l’amplitude est normalisée sur
  l’extrémité du module pour respecter les 4 px par défaut (réglage 0–6).
- Capsule 190 × 32 conservée, rapprochée du bord : sommet à 2 px au lieu de 6,
  bas à 34 px au lieu de 38. Le masque d’entrée suit le contour. L’overlay reste
  sans zone réservée ; un titre central peut encore être partiellement recouvert
  tant que la capsule est visible. Aucun déplacement de fenêtre n’est imposé.
- Fond assombri avec opacité 97,5–99 %, texte clair opaque. Le texte compact
  n’est dessiné qu’en MINI_BAR, après la fusion complète, pour éviter son
  chevauchement avec les dernières captures de modules.

## Validation

`tests/nova-mini/run.sh` vérifie configuration, contours, interruption,
ressorts, événements GTK et cycle Waybar sur Hyprland. Les tests du ressort
vérifient un dépassement de 2–4 px suivi d’un retour d’au moins 0,2 px, à plusieurs
cadences entre 30 et 144 Hz. Les modes sans mouvement gardent la même capsule.

`real_profile.py` capture désormais plusieurs instants de l’expansion et de la
fermeture, avec leurs états horodatés (`real-expand.json`, `real-collapse.json`).
L’option `--dark` répète le scénario sur une fenêtre maximisée sombre. Le profil
Nova réel conserve ses neuf îlots et ses trois commandes compactes. La géométrie
cliente reste identique et les marges réservées restent nulles. Les captures
sont des échantillons de la transition réelle, pas une mesure du débit GPU.

```sh
NOVA_TEST_RUNTIME=/tmp/nlf bash tests/nova-mini/run.sh
python3 tests/nova-mini/real_profile.py --runtime /tmp/nlf \
  --module /tmp/nova-liquid.so --artifacts /tmp/nova-refine-light
python3 tests/nova-mini/real_profile.py --dark --runtime /tmp/nlf \
  --module /tmp/nova-liquid.so --artifacts /tmp/nova-refine-dark
```

![Cycle sur fenêtre maximisée claire](images/nova-liquid-refined.png)

La version a été chargée localement après sauvegarde dans
`~/.local/state/deblestia/backups/nova-flow-refined-20261011-161555`.
Les préférences utilisateur sont conservées. Le statut de session confirme
une seule instance Waybar, trois commandes compactes, neuf îlots et HIDDEN au repos.
