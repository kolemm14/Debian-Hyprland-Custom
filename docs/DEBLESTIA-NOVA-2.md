# Deblestia Nova 2

Nova 2 est le profil Waybar horizontal de Deblestia, avec Nova Mini comme
contrôleur de panneau interactif. Il garde un cycle de vie séparé des Desktop
Shells Custom Debian V2, Nova Shell et HyprScape. La compatibilité de chaque
combinaison dépend de la session réelle et doit être vérifiée.

## Liquid Flow

Le profil conserve les modules Waybar et ajoute une apparition en goutte, une
mini-barre interactive et un déploiement des îlots par géométrie Cairo.
Consultez [installation, réglages et limites](nova-mini-bar.md) et le
[rapport de validation](nova-liquid-flow-validation.md) et la
[correction de la mini-barre interactive](nova-compact-validation.md).

## Workspaces

Le module natif `hyprland/workspaces` de Waybar remplace les dix scripts sondés
chaque seconde. Il suit les événements Hyprland et affiche les états actif,
visible, vide, persistant, urgent et spécial.

- `eDP-1` : workspaces 1 à 10 ;
- `HDMI-A-1` : workspaces 11 à 20 ;
- clic gauche : activer ;
- molette : précédent/suivant dans la plage de la sortie ;
- bouton overview : ouvrir Quickshell Overview ou AGS.

Waybar 0.12 ne fournit pas de clic milieu/droit ciblé ni de tooltip individuel
sur ses boutons workspace. Il affiche aussi une représentation par fenêtre,
sans limite native à trois icônes.

Le diagnostic ponctuel de la molette s'active avec `DEBLESTIA_DEBUG=1` et écrit
dans `~/.cache/deblestia/workspaces.log`.

## Modes d'interface

```bash
~/.config/waybar/deblestia-waybar-switch.sh nova2
~/.config/waybar/deblestia-waybar-switch.sh --stop
~/.config/hypr/scripts/desktop-shell-mode.sh debian-v2
~/.config/hypr/scripts/desktop-shell-mode.sh nova-shell
```

Waybar est mémorisée dans `~/.local/state/deblestia/active_waybar` et le
Desktop Shell dans `~/.local/state/deblestia/active_desktop`. L'ancien
`ui-mode` sert uniquement à migrer les deux valeurs historiques si leur
nouvel état individuel n'existe pas. Un changement Desktop ne stoppe ni ne
sélectionne Waybar ; un changement Waybar ne stoppe ni ne sélectionne le shell.

`Super+Alt+B` (Win+Alt+B) active et mémorise Custom Debian V2 Immersive.

## Validation

```bash
jq empty "$HOME/.config/waybar/configs/[Deblestia] Nova 2"
shellcheck "$HOME/.config/hypr/scripts/deblestia-workspace-action.sh"
waybar -c "$HOME/.config/waybar/configs/[Deblestia] Nova 2" \
  -s "$HOME/.config/waybar/styles/[Deblestia] Nova 2.css"
```

Les règles de résolution et de position restent dans `monitors.conf`. Nova 2
n'écrit jamais ce fichier.
