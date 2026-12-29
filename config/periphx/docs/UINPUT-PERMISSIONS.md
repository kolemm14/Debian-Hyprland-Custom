# Permissions `/dev/uinput` pour PeriphX (remappage et macros)

Par défaut sous Debian 13, `/dev/uinput` appartient à `root:root` (`0600`).
**PeriphX ne modifie jamais ces permissions automatiquement.**

## Risques à connaître

Accorder l’écriture sur `/dev/uinput` à un utilisateur ou un groupe permet à tout
processus exécuté sous ce compte de créer des périphériques virtuels et d’injecter
des frappes clavier, des clics ou des mouvements de souris dans la session.

**Ne faites jamais `chmod 666 /dev/uinput`.**

## Activation manuelle (si vous souhaitez activer le remappage ou les macros)

1. Créez une règle `udev` ciblée dans `/etc/udev/rules.d/70-periphx-uinput.rules` :

```udev
KERNEL=="uinput", SUBSYSTEM=="misc", TAG+="uaccess", OPTIONS+="static_node=uinput"
```

2. Rechargez `udev` et chargez le module noyau :

```bash
sudo modprobe uinput
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=misc --sysname-match=uinput
```

3. Vérifiez avec :

```bash
periphx-cli diagnostics
periphx-cli capabilities
```

Cette permission n'est utilisée que lorsqu'un utilisateur démarre explicitement
un remappage ou une macro. L'inventaire, l'inspection des événements et la
validation d'une macro restent en lecture seule.

## Retour arrière (désactivation)

```bash
sudo rm -f /etc/udev/rules.d/70-periphx-uinput.rules
sudo udevadm control --reload-rules
sudo udevadm trigger --subsystem-match=misc --sysname-match=uinput
```
