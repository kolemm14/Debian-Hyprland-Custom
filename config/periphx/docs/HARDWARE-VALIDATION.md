# PeriphX — validation matérielle

État relevé le 26 décembre 2026 dans une session Wayland. Les commandes
d’inventaire ci-dessous sont en lecture seule. Aucune capture, aucun remappage
et aucune macro n’ont été démarrés sur un périphérique physique.

## Inventaire observé

Commandes exécutées : `lsusb`, `lsusb -t`, `libinput list-devices`,
`python3 config/periphx/periphx.py list` et inspection des permissions des
nœuds `/dev/input/event*` et `/dev/uinput`.

| Identifiant | Périphérique détecté | Interfaces observées | Compatibilité constatée |
|---|---|---|---|
| `usb:258a:013b:0000:00:14.0` | Sino Wealth USB Keyboard | USB `258a:013b`; evdev `event21` à `event25`; clavier principal, contrôles système/consumer et interface pointeur | Inventaire externe `keyboard`, plusieurs nœuds; la transmission et le remappage ne sont pas encore testés physiquement |
| `sys:unknown:unknown:/sys/devices/virtual/misc/uhid/0005:0000:0000.0005` | BT5.4 Mouse | Bluetooth; evdev `event20`; capacité pointeur | Inventaire externe `mouse`; clics, mouvement, molette et déconnexion restent à tester |
| `usb:045e:028e:000000000001` | Microsoft X-Box 360 pad | USB `045e:028e`, pilote `xpad`; evdev `event28`, joystick `js1` | Inventaire externe `gamepad`, axe déclaré; boutons, axes et gâchettes restent à tester |
| `sys:unknown:unknown:/sys/devices/platform/i8042/serio0/input/input0` | AT Translated Set 2 keyboard | Clavier intégré; evdev `event0` | Moyen de récupération indépendant possible pour le clavier USB, à confirmer par l’utilisateur avant tout remappage |

`/dev/uinput` existe en `root:root`, mode `0660`, avec ACL. Pour la session
inspectée, `test -r` et `test -w` ont tous deux répondu oui; l’utilisateur
appartient aussi au groupe `input`. Cela confirme l’accès au nœud, pas le bon
fonctionnement d’un périphérique virtuel créé par PeriphX.

## Campagne physique

| ID | Périphérique / interface | Action | Résultat attendu | Résultat observé | État |
|---|---|---|---|---|---|
| INV-01 | Clavier USB composite, `event21`–`event25` | Comparer USB, libinput et inventaire PeriphX | Identification des interfaces sans les confondre avec un clavier unique | Sino Wealth USB Keyboard détecté; plusieurs interfaces clavier, consumer et pointeur | OBSERVÉ — inventaire seulement |
| KEY-01 | Clavier USB, nœuds clavier retenus par le daemon | Démarrer un test de touches en lecture seule puis presser des touches de test | Événements cohérents sans capture en arrière-plan | Aucun essai interactif effectué | NON TESTÉ |
| KEY-02 | Clavier USB, touche non critique | Remapper temporairement une touche puis vérifier le passage des autres touches et arrêter | Une seule transformation, aucune touche voisine bloquée, arrêt avec libération | Aucun remappage réel effectué | NON TESTÉ — participation et clavier de récupération à confirmer |
| KEY-03 | Clavier USB | Débrancher pendant le remappage; fermer GUI; laisser expirer le bail | État d’échec visible, arrêt du worker et libération uinput | Aucun essai de déconnexion effectué | NON TESTÉ |
| MOUSE-01 | BT5.4 Mouse, `event20` | Tester clics, mouvement et molette depuis l’écoute explicite | Événements lisibles une fois, arrêt propre de l’écoute | Détectée par USB/BlueZ/pericored et libinput; aucun mouvement ni clic n’a été exercé par le test | NON TESTÉ — interactions |
| MOUSE-02 | BT5.4 Mouse | Déconnecter pendant l’écoute | Fin de session sans ressource retenue | Aucun essai effectué | NON TESTÉ |
| PAD-01 | Xbox 360, `event28` / `js1` | Vérifier boutons, sticks, gâchettes et valeurs d’axes | Événements correspondants aux contrôles manipulés | Détection et interfaces observées; contrôles non manipulés pendant la validation | NON TESTÉ — interactions |
| PAD-02 | Xbox 360 | Déconnecter pendant l’écoute | Fin de session sans ressource retenue | Aucun essai effectué | NON TESTÉ |
| MACRO-01 | GTK Macro Studio + bibliothèque temporaire | Construire une macro locale touche bas/délai/touche haut, enregistrer et relire | JSON persistant, séquence équilibrée, aucune sortie matérielle pendant l’édition | Smoke GTK exécuté avec `XDG_CONFIG_HOME` temporaire; création, édition et enregistrement confirmés; pas d’appel `run_macro` | RÉUSSI — stockage/UI uniquement |
| MACRO-02 | `pericored` | Validation, limites et nettoyage d’une séquence au sink simulé | Refus des données invalides; touches relâchées à l’arrêt simulé | Suite Rust : 65 tests réussis, dont allowlist, actions simulées, bail propriétaire et libération sur arrêt | RÉUSSI — tests logiciels |
| MACRO-03 | Périphérique de récupération à choisir | Émettre une touche sans effet destructif et vérifier l’événement virtuel | Événement reçu une seule fois et session arrêtée | Pas de macro exécutée sur matériel | NON TESTÉ — participation utilisateur requise |

## Conditions avant la suite

Avant le remappage ou l’exécution d’une macro physique, l’utilisateur doit
confirmer le clavier d’essai et le moyen de récupération indépendant. Les
premiers essais doivent utiliser une touche non critique et une sortie sans
action système, dans une fenêtre de test dédiée. Les résultats seront ajoutés
à ce tableau après observation réelle; les lignes NON TESTÉ ne sont pas des
réussites.

## Validation logicielle et déploiement

- `cargo fmt --check`, `cargo check`, `cargo test` et `cargo build --release`
  ont réussi; la suite Rust contient 65 tests. `cargo check` signale neuf
  avertissements `dead_code` préexistants hors du chemin Macro Studio.
- La suite Python PeriphX a réussi avec 23 tests; `py_compile` a réussi.
- Une fenêtre GTK a été construite sans affichage, avec les vues existantes et
  Macro Studio. Le smoke GTK temporaire a créé, modifié, enregistré et relu une
  macro locale sans appeler `run_macro`.
- `./install-periphx.sh check` et `./install-periphx.sh install --dry-run` ont
  réussi. Après validation du build, l’installation a été mise à jour; une
  archive de retour arrière est conservée dans
  `/home/mouhamet/.local/state/periphx/pre-macro-studio-20261226T001855Z.tar.gz`.
- Le service systemd utilisateur est actif. `version` renvoie API `0.3`; les
  capacités annoncent `run_macro` et `heartbeat_macros`. L’IPC a accepté une
  macro manuelle équilibrée et rejeté une répétition de 51 ainsi qu’un code
  `KEY_NEVER` inconnu. Aucun démarrage de macro n’a été demandé.
- Un cycle systemd stop/start a arrêté puis relancé le service. Le ping lancé
  immédiatement après `start` a rencontré la fenêtre de création de socket;
  le ping suivant a répondu `pong: true`. Aucun remappage ni aucune macro
  n’étaient actifs pendant ce cycle.

## Campagne Batterie (29 décembre 2026 — lecture seule)

Relevés effectués via `lsusb`, `lsusb -t`, `/sys/bus/hid/devices/*/report_descriptor`,
`/sys/class/power_supply/`, `upower -d`, `bluetoothctl` et
`backends.battery.scan_hid_descriptor_battery_fields()`. Aucune commande
propriétaire HID n’a été envoyée.

| Périphérique | Identifiant | Interface / pilote | Descripteur HID | Entrée `power_supply` / UPower / BlueZ Battery | Résultat Battery Manager |
|---|---|---|---|---|---|
| `BT5.4 Mouse` (mode BLE) | `E8:B5:27:DC:D4:E9` (UUID `00001812`) | `0005:0000:0000.0002`, `hid-generic` | 46 octets, `Report ID 1` (8 boutons, X, Y, Wheel) | Aucune (pas de service GATT `0x180F`) | `unavailable` — aucun champ batterie standard |
| `EAGEAT` (récepteur USB 2,4 GHz) | `367b:1919` (`USB Receiver`) | `0003:367B:1919.0003`, `If 0` unique, `/dev/hidraw2`, `hid-generic` | 62 octets, rapport souris 4 octets sans `Report ID` ni page vendeur | Aucune | `unavailable` — aucun champ batterie standard |
| `ShanWan` (USB) | `2563:0575` (`ZD-V+` / `Nintendo Co., Ltd. USB Gamepad`) | `0003:2563:0575.0005`, `If 0`, `/dev/hidraw1`, `hid-generic` | 137 octets, rapport d’entrée 27 octets (`13` boutons, hat, `4` axes 8 bits, bloc vendeur `0xFF00` de `12` octets + `4` axes 16 bits, Feature/Output `0x2621` de `8` octets) | Aucune | `unavailable` — aucun champ standard (`0x85`/`0x84`/`0x06:0x20`). Capture passive `/dev/hidraw1` confirmée : `[0..6]` boutons/hat/sticks, `[7..18]` à `0x00` × 12 (pressions analogiques DS3), `[19..26]` à `0x0200`/`0x0180` (4 capteurs 10 bits centrés à 512, type Sixaxis). **0 octet de batterie** dans le rapport d’entrée. |
