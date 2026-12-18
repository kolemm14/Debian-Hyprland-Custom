# HyprScape

HyprScape est une île flottante native pour Debian + Hyprland, basée sur Quickshell/QML. La capsule reprend les dimensions 327 × 36 px, l’aperçu 447 × 207 px et le panneau 526 px. Le survol suit deux étapes (180 ms puis 550 ms) comme le preset Daily Notch. Un dock translucide inspiré de macOS reste centré en bas de l’écran et donne accès au menu d’applications, aux fichiers, au navigateur, au terminal et au panneau HyprScape. L’application reste indépendante de Waybar. La migration vers Quickshell est en cours : capsule, aperçu média, panneau, minuteur et tâches sont maintenant en QML ; les autres outils encore disponibles dans l’ancienne interface GTK seront portés par étapes.

HyprScape apparaît aussi comme composant optionnel dans le panneau Debian Custom Manager de Deblestia. Son bouton **Installer** installe les paquets Debian manquants et ajoute le lanceur d’application ; **Désinstaller** retire le programme sans supprimer sa configuration personnelle. Le gestionnaire repère l’installation par `~/.local/lib/hyprscape/shell.qml`.

Après installation, le menu **Desktop Shell** propose « HyprScape · Dynamic Island ». Ce choix arrête les autres Desktop Shells gérés et Waybar avant de lancer HyprScape, puis mémorise le choix dans `active_desktop`. Waybar garde son propre gestionnaire et sa configuration; elle est arrêtée pendant qu’un Desktop Shell est actif pour éviter que les deux interfaces se chevauchent. L’intégration exige le `deblestia-ui.conf` partagé ; son installateur n’écrit pas automatiquement les dépendances manquantes dans tous les cas.

## Choix technique

**Quickshell + QML** fournit la fenêtre layer-shell, les animations et les contrôles. `playerctl` conserve l’accès aux lecteurs MPRIS et la configuration existante `~/.config/hyprscape/config.json` est lue pour les dimensions et les délais. L’ancien `hyprscape.py` reste dans le dépôt comme référence pendant le portage des outils. Les références NabyScape servent de spécification fonctionnelle ; aucun code ni média de l’application Windows n’est importé.

## Installation Debian

```sh
sudo apt update
sudo apt install python3 playerctl pipewire-bin
```

Installez Quickshell (`qs`) selon les instructions officielles de votre distribution et vérifiez `qs --version`.

`playerctl` fournit l’accès aux lecteurs MPRIS. `wpctl` (paquet `pipewire-bin`) gère le volume de la sortie PipeWire. Avec une session PulseAudio, installer `pulseaudio-utils` pour le fallback `pactl`.

Depuis le dépôt, lancez la version de travail avec :

```sh
./hyprscape/launch.sh
```

Pour installer la version utilisateur depuis la racine du dépôt, utilisez `./install-hyprscape.sh`. Ensuite, lancez **HyprScape** depuis le menu d’applications ou avec `~/.local/bin/hyprscape`. L’installateur copie les fichiers QML et le service de stockage sous `~/.local/lib/hyprscape`; il ne dépend donc pas du chemin du dépôt.

Au premier lancement, Quickshell conserve `~/.config/hyprscape/config.json` pour les préférences visuelles. Le service sans interface graphique crée la base SQLite sous `${XDG_DATA_HOME:-~/.local/share}/hyprscape/hyprscape.db`, applique les migrations de schéma et importe `~/.config/hyprscape/tasks.json` une seule fois. Le fichier JSON original est conservé comme source de reprise; les opérations suivantes passent par SQLite. Le service peut aussi créer une sauvegarde de la base.

## Lancement Hyprland

Pour sélectionner HyprScape et le restaurer à chaque session, choisissez-le dans le menu **Deblestia UI**. Le contrôleur Deblestia mémorise le mode et l’active au prochain démarrage de la session. Après installation, pour un démarrage indépendant du contrôleur, ajoutez au besoin cette ligne à `~/.config/hypr/hyprland.conf` :

```ini
exec-once = /home/UTILISATEUR/.local/bin/hyprscape
```

Règle facultative de flou, si votre version de Hyprland prend en charge les règles de layer namespace :

```ini
layerrule = match:namespace hyprscape, blur on
```

Le fond translucide est dessiné en QML. Le flou réel derrière la fenêtre dépend du compositeur et de sa configuration ; il n’est pas simulé par un fond d’écran. La couche n’utilise pas le clavier en mode compact. Elle ne crée pas de zone plein écran transparente au-dessus des applications : seules la capsule et la vue ouverte reçoivent les interactions. La vue étendue se replie après inactivité ou avec `Escape`.

## Utilisation

- Cliquez sur la capsule ou sur la flèche, ou survolez-la, pour ouvrir le panneau.
- `Escape` replie le panneau. L’inactivité le replie après le délai configuré.
- L’horloge compacte suit l’heure locale 24 h et se réveille aux changements de minute.
- L’aperçu QML affiche la piste MPRIS et les commandes précédent, lecture/pause et suivant.
- Le dock inférieur lance les applications disponibles (`wofi`/`rofi`, `thunar`/`nautilus`/`dolphin`, terminal) ; son icône HyprScape ouvre ou replie le panneau.
- Le panneau contient les pages Média, Focus, Système et Tâches. Le minuteur Focus et les opérations de tâches sont actifs. La page Système affiche actuellement l’heure et l’environnement Hyprland/Quickshell; les indicateurs matériels et le contrôle du volume restent à porter.
- La liste Tâches lit et écrit SQLite; l’ancien `tasks.json` est importé une seule fois sans être supprimé.
- Les pages météo, notes, presse-papiers, les réglages visuels et les contrôles volume sont encore à porter depuis l’ancienne interface GTK.

## Structure

- `shell.qml` : interface Quickshell native (capsule, aperçu média, panneau et minuteur).
- `services/StorageService.qml` : pont JSON Lines interne à l’unique shell Quickshell vers le service de stockage sans UI.
- `database/` : schéma SQLite versionné, service local et tests du stockage/transport.
- `hyprscape.py` : ancienne interface GTK conservée temporairement comme référence durant le portage.
- `PORTAGE_NABYSCAPE.md` : correspondance entre les classes/fichiers C# examinés et les adaptations Linux, avec les fonctions qui restent à porter.
- `config.example.json` : paramètres documentés par défaut.
- `hyprland.conf.example` : lignes d’intégration à copier manuellement.
- `launch.sh` : lanceur indépendant du répertoire courant.

## Arrêt, mise à jour et dépannage

Pour revenir au Desktop Shell vide sans toucher à Waybar, sélectionnez **Aucun Desktop Shell** dans `Super+Alt+S` ou exécutez `~/.config/hypr/scripts/desktop-shell-mode.sh none`. Waybar s’arrête/redémarre séparément depuis son gestionnaire. Pour installer ou vérifier les fichiers, utilisez `./install-hyprscape.sh check` puis `install`; la désinstallation indépendante est `./uninstall-hyprscape.sh`. Le projet général propose aussi `./update.sh` et `./uninstall.sh`.

Si le lancement échoue, vérifiez `qs`, une session Hyprland/Wayland et `playerctl`. L’installation garde la configuration locale existante. `wpctl` et `pactl` seront reconnectés lors du portage de leurs contrôles QML. Aucun screenshot HyprScape natif n’est actuellement suivi dans ce dépôt ; les captures globales sont dans [`docs/images/`](../../../../docs/images/). Debian 13 + Hyprland est la cible documentée.

Documentation générale : [`README.md`](../README.md).
