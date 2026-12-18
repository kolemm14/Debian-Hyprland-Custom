# Deblestia — Debian × Caelestia

**Français** · [English](README.en.md)

Deblestia est un ensemble modulaire de configurations de bureau et d’applications
pour Debian, principalement autour de Hyprland. Le dépôt réunit des barres
Waybar, des Desktop Shells, des applications indépendantes et des outils de
gestion. Il s’adresse aux personnes qui souhaitent composer leur environnement,
examiner les changements proposés et garder la maîtrise de leur installation.

Le monorepo évolue progressivement : les chemins et statuts ci-dessous décrivent
le dépôt actuel. Une migration prévue n’implique pas que le composant ait déjà
été déplacé.

## Démonstration

[![Voir la démonstration Deblestia sur YouTube](https://img.youtube.com/vi/tgntfMrhgew/maxresdefault.jpg)](https://youtu.be/tgntfMrhgew)

## Captures d’écran

| Deblestia Bar | Deblestia Nova 2 |
| --- | --- |
| ![Bureau Deblestia Bar](docs/images/deblestia-bar-desktop.png) | ![Bureau Nova 2 multi-écran](docs/images/deblestia-nova2-desktop.png) |
| ![Lanceur Deblestia Bar](docs/images/deblestia-bar-launcher.png) | ![Menu de session Nova 2](docs/images/deblestia-nova2-session.png) |

| Deblestia Nova Lite — tableau de bord | Deblestia Nova Lite — centre de contrôle |
| --- | --- |
| ![Tableau de bord Nova Lite](docs/images/deblestia-nova-lite-dashboard.png) | ![Centre de contrôle Nova Lite](docs/images/deblestia-nova-lite-control-center.png) |

La démonstration de MPVpaper Engine est disponible dans son
[guide dédié](apps/system-apps/mpvpaper-engine/README.md#démonstration).

## Fonctionnalités

- **Waybars** : profils verticaux, compacts et multi-écrans configurés pour Hyprland.
- **Desktop Shells et Workspaces** : intégrations Caelestia et Nova Shell, ainsi
  qu’un prototype Aurora clairement séparé de l’architecture cible.
- **Applications système** : fonds d’écran avec MPVpaper Engine et recopie
  d’écran Android/iOS avec MirrorBridge.
- **Outils et gestionnaires** : Custom Manager facultatif, PeriphX prototype et
  outils de sélection des interfaces.
- **Infrastructure** : installateur à profils, manifestes, mise à jour
  transactionnelle et guides de migration.

## Catalogue des composants

| Composant | Catégorie | Répertoire actuel | Documentation |
| --- | --- | --- | --- |
| Deblestia Bar, Nova, Nova Lite, Nova 2 / Nova Mini | Waybar | [`config/waybar/`](config/waybar/) | [Guide Waybar](config/waybar/README.md) |
| Custom Debian V2 Immersive | Desktop Shell | [`config/v2/`](config/v2/) | [Guide V2](config/v2/README.md) |
| Caelestia | Shell du profil V2 | [`config/caelestia/`](config/caelestia/) | [Guide Caelestia](config/caelestia/README.md) |
| Nova Shell Custom Debian | Desktop Shell | [`config/nova-shell/`](config/nova-shell/) | [Guide Nova Shell](config/nova-shell/README.md) |
| Aurora / HyprScape | Workspace prototype importé | [`apps/workspaces/aurora/`](apps/workspaces/aurora/) | [Guide d’intégration](apps/workspaces/aurora/AURORA.md) |
| MPVpaper Engine | Application système | [`apps/system-apps/mpvpaper-engine/`](apps/system-apps/mpvpaper-engine/) | [Guide Engine](apps/system-apps/mpvpaper-engine/README.md) |
| MirrorBridge | Application système | [`apps/system-apps/mirrorbridge/`](apps/system-apps/mirrorbridge/) | [Guide MirrorBridge](apps/system-apps/mirrorbridge/README.md) |
| MPVpaper Hub | Application web | [`mpvpaper-hub/`](mpvpaper-hub/) | [Guide Hub](mpvpaper-hub/README.md) |
| PeriphX | Outil matériel, prototype | [`config/v3/`](config/v3/) | [Guide PeriphX](config/v3/README.md) |
| Custom Manager | Gestionnaire optionnel | [`manager/`](manager/) | [Guide Manager](manager/README.md) |
| Configuration Aurora historique | Configuration | [`config/aurora/`](config/aurora/) | [Guide de configuration](config/aurora/README.md) |

La migration vers `apps/` est progressive. MPVpaper Engine et MirrorBridge y
sont installés ; PeriphX, Hub et Manager restent à leurs chemins actuels.
`apps/workspaces/aurora/` contient un prototype natif importé, et ne représente
pas l’architecture cible Aurora basée principalement sur Quickshell/QML.
Voir aussi le [catalogue des applications](apps/README.md) et le
[catalogue central des statuts](docs/architecture/COMPONENT-CATALOG.md).

## Architecture du dépôt

Les **Waybars** fournissent des panneaux ; les **Workspaces / Desktop Shells**
regroupent une expérience de bureau complète. Ils ont des sélecteurs et états
distincts, même si le gestionnaire évite de les démarrer simultanément. Les
applications système gardent leur cycle de vie indépendant. Les manifestes et
outils partagés facilitent l’installation sans rendre Custom Manager obligatoire.

- [Architecture des applications](docs/architecture/applications.md)
- [Structure du monorepo](docs/architecture/monorepo.md)
- [Guide de migration](docs/development/migration-guide.md)
- [Architecture Deblestia](docs/architecture/DEBLESTIA-ARCHITECTURE.md) ·
  [Plan de migration](docs/architecture/MIGRATION-PLAN.md)
- [Contribution et conventions](CONTRIBUTING.md)

Les métadonnées centrales sont dans `manifests/components.json` et les profils
d’installation dans `manifests/profiles.json`. Des manifestes historiques
restent pris en charge pendant la transition.

## Installation rapide

L’installateur diagnostique le matériel et la compatibilité, recommande un
profil, puis affiche le plan avant de demander confirmation. Il ne remplace pas
GNOME ni le gestionnaire de connexion existant.

```bash
git clone --depth 1 https://github.com/kolemm14/Debian-Hyprland-Custom.git
cd Debian-Hyprland-Custom
./install.sh
```

Pour examiner le diagnostic sans installer, lancez `./install.sh diagnostic`.
La langue suit la locale, ou peut être fixée avec `./install.sh --lang fr` ou
`./install.sh --lang en`. Consultez le [démarrage rapide](docs/installation/QUICKSTART.md)
et le [guide VirtualBox](docs/installation/VIRTUALBOX.md).

## Mettre à jour le dépôt

```bash
./update.sh --check
./update.sh --dry-run
./update.sh
```

Le premier contrôle vérifie le checkout, le mode simulation montre les opérations
prévues, puis la dernière commande applique la mise à jour. Les configurations
personnalisées et les sauvegardes sont gérées par l’updater ; les détails,
conditions et options de restauration sont dans le [guide de mise à jour](docs/UPDATER.md).

## Contribution, crédits et licence

Les procédures de contribution et les contrôles de dépôt sont décrits dans
[CONTRIBUTING.md](CONTRIBUTING.md). Les projets amont comprennent notamment
[JaKooLit](https://github.com/JaKooLit) pour les dotfiles d’origine,
[Caelestia](https://github.com/caelestia-dots/shell),
[Quickshell / end4-pC](https://github.com/pctrade/end4-pC),
[Waybar](https://github.com/Alexays/Waybar) et
[ydots](https://github.com/hugthebox/ydots) pour des références de galerie.
La personnalisation Debian est maintenue par
[@kolemm14](https://github.com/kolemm14) ; les autres inspirations et auteurs
sont crédités dans les guides de composants. Les approches de thèmes modulaires
de [Lyne Dots](https://github.com/caioax/lyne-dots) et
[Minflair](https://github.com/t4lentles5/minflair) sont des références de
conception. Les conditions de redistribution
sont précisées dans [LICENSE.md](LICENSE.md) et dans les fichiers
`THIRD_PARTY.md` lorsqu’ils existent.
