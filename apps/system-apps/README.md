# System applications

Independent system-facing applications are grouped here. They keep their own language, build system, runtime requirements, and lifecycle; shared repository infrastructure is optional and must not be required for normal app operation.

| Application | Status |
| --- | --- |
| [MirrorBridge](mirrorbridge/README.md) | Pilot migrated; compatibility installer retained |
| [MPVpaper Engine](mpvpaper-engine/README.md) | Migrated; root install/update/restore facades retained |
| [PeriphX](periphx/README.md) | Migrated; compatibility symlink retained at `config/periphx` |
| Custom Manager | Legacy location pending its migration phase |

## Installation et documentation générale

Les applications migrées conservent leurs propres dépendances, contrôles et cycles de vie. Utilisez les installateurs racine `./install-mpvpaper-engine.sh`, `./install-mirrorbridge.sh` et `./install-periphx.sh` avec leurs actions `check`, `install` et `launch` lorsqu'elles sont disponibles. Custom Manager reste à son chemin répertorié dans le [catalogue](../../docs/architecture/applications.md).

La vue d'ensemble des applications est dans [`apps/README.md`](../README.md), et le guide général ainsi que l'update/restore sont dans [`README.md`](../../README.md) et [`docs/UPDATER.md`](../../docs/UPDATER.md).
