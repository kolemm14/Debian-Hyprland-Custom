# HyprScape — audit de migration Unified Shell

**Source d’exigences :** cahier des charges technique 1.1, 17 novembre 2026  
**État :** Phase 0 terminée; fondations SQLite et premier portage QML des tâches en cours; migration globale non terminée.

## Résumé

HyprScape n’est pas encore un Unified Shell. `shell.qml` est un prototype Quickshell monolithique avec îlot, dock simple, média, minuteur et tâches. `hyprscape.py` reste l’application complète : fenêtres layer-shell GTK, réglages, lecteur, minuteries, système, météo et presse-papiers. Le premier stockage SQLite et l’import préservant le JSON sont en place; la migration complète des données et des fonctions reste à faire. Il ne faut ni supprimer le GTK ni remplacer des données existantes avant validation des remplacements.

La migration doit construire une configuration Quickshell unique qui crée plusieurs `PanelWindow`/surfaces coordonnées, avec des services partagés et des modules chargés à la demande. La page QML actuelle ne doit pas être développée en ajoutant toutes les fonctionnalités dans `shell.qml` : il faut d’abord répartir l’application dans l’architecture cible.

## Dépôt, dépendances et références observés

| Élément | État observé | Conséquence |
| --- | --- | --- |
| Entrée Quickshell | `hyprscape/shell.qml`; `hyprscape/launch.sh` lance `qs --path`; Quickshell Debian 0.3.0 installé | Une seule instance HyprScape est possible; garder un seul point d’entrée pour toutes les fenêtres |
| Sources GTK | `hyprscape/hyprscape.py`, 2 660 lignes; UI, stockage JSON, appels système et logique mélangés dans `HyprScape` | Inventaire fonctionnel avant extraction; porter les règles, pas la hiérarchie GTK |
| Sources Quickshell du dépôt | Pas de dossiers `ui/`, `modules/`, `services/` ou `database/` sous `hyprscape/`; `config/caelestia/` contient `shell.json` et son README, pas le code QML de Caelestia | Le code Caelestia n’est pas une dépendance locale actuellement |
| Autre QML local | Un shell Quickshell `deblestia-nova` est installé dans `~/.config/quickshell`; il fournit des exemples de services Hyprland, PipeWire, MPRIS, réseau, notifications et configuration | Référence technique locale uniquement; ne pas l’importer comme shell secondaire ni la recopier en bloc |
| Caelestia amont | Le dépôt officiel est Quickshell + Hyprland, organisé en `components/`, `modules/`, `services/`, `utils/`; licence affichée GPL-3.0 | Examiner les modèles d’architecture et les licences avant toute reprise de code; ne pas fusionner de code sous licence sans analyser l’effet sur la licence distribuée |
| NabyScape | Source C# importée sous `hyprscape/import/nabyscape/`, licence MIT | Spécification fonctionnelle et visuelle disponible localement |
| Qt/SQLite | Debian local : Qt 6.8.2, plugin `libqt6sql6-sqlite` installé, mais pas de module `qml6-module-qtsql` détecté. Qt SQL documente une API C++, pas une API QML directe | Hypothèse de travail : service de stockage non graphique en Python 3/SQLite, piloté par JSON Lines via `Quickshell.Io.Process`; valider le protocole et le cycle de vie avant d’implémenter |
| Intégrations locales | Quickshell 0.3.0; `network-manager`, `pipewire`, `wireplumber`, `bluez`, `playerctl`, `libnotify-bin`, Python 3.13 et modules QtQuick/Controls/Layouts sont installés | Les dépendances système nécessaires à une première intégration sont présentes dans cet environnement; cela ne valide pas encore une installation reproductible Debian 13 |
| Configuration existante | `~/.config/hyprscape/config.json` et `tasks.json`; la QML courante lit la première et persiste les tâches dans la seconde | Importer les préférences/tâches en SQLite de façon idempotente; garder les originaux jusqu’à vérification et sauvegarde |

### Note sur Qt SQL

La bibliothèque/plugin SQLite Qt installé ne rend pas `QSqlDatabase` utilisable directement en QML. La documentation Qt présente Qt SQL comme une API C++ et la liste des imports QML disponibles ne fournit pas un module QML QtSql. La couche Python/SQLite répond au cahier des charges sans créer de deuxième interface graphique. Cette décision reste à valider par un prototype de transport QML ↔ service avant d’implémenter les dépôts métier.

## Matrice fonctionnelle GTK → Unified Shell

| Fonction / comportement observé | État GTK (`hyprscape.py`) | État Quickshell actuel | Cible / exigence manquante |
| --- | --- | --- | --- |
| Îlot compact, aperçu, panneau développé | Trois états, délai de survol, détails progressifs, fermeture automatique, clavier et interactions | Trois dimensions et transitions QML; interaction élémentaire | Extraire `IslandController` et vues QML; conserver délais, retour clavier, auto-close et géométrie bornée |
| Barre supérieure et espaces Hyprland | Absents | Absents | Nouveau `ui/topbar`; espaces, fenêtre active, horloge/calendrier, réseau, Bluetooth, audio, batterie, notifications |
| Dock | Absent | Absent | Nouveau `ui/dock`; favoris, fenêtres ouvertes, indicateurs, menu et animations |
| Lanceur | Absente | Absente | Nouveau module; recherche, catégories, récents, favoris et lancement d’entrées desktop |
| Centre de contrôle | Absent | Absent | Nouveau panneau qui consomme les services réseau/audio/Bluetooth/notification |
| Notifications | Aucune gestion/historique | Aucune intégration | Service Freedesktop/Quickshell et modèle d’historique SQLite |
| MPRIS média | État, métadonnées, lecture/pause, suivant/précédent, seek et pochette locale/HTTP | `playerctl` pour titre/artiste/transport seulement | Service `MprisService.qml`; pochettes, progression, seek et états d’erreur; paroles synchronisées à étudier |
| Volume audio | `wpctl` lecture/réglage/muet; pas de mixer de flux | Absent dans la QML courante | Service PipeWire Quickshell, état réactif, mute et mixer |
| Timer et Focus/Pomodoro | Deux minuteurs volatils, réglages de durées, pause/reprise/reset et progression circulaire | Un compte à rebours Focus basique, volatil | Modèles et états complets; enregistrer sessions et historique SQLite; notifications de fin |
| Tâches | CRUD JSON (`id`, `text`, `done`) | CRUD QML via le service SQLite; import initial idempotent de `tasks.json` | CRUD durable en place; étendre le repository aux autres domaines |
| Notes | Onglet routé sur la même vue de tâches; pas de vrai modèle note séparé observé | Absentes | Implémenter les vraies notes persistantes; ne pas présenter l’alias existant comme fonctionnalité terminée |
| Presse-papiers | Lecture ponctuelle du texte; nettoyage des paramètres de tracking URL avec `wl-paste`/`wl-copy`; aucune histoire | Absent | Capture opt-in, stockage borné, conservation configurable, exclusion prudente des données sensibles, pause/effacement |
| Calendrier | Absent | Absent | Vue calendrier et événements SQLite; source locale/import à définir dans la phase produit |
| CPU/RAM | `/proc/stat`, `/proc/meminfo`, sparkline CPU; prélèvement ponctuel | Page système affiche seulement l’heure | Service à fréquence modérée, graphe/indicateurs CPU/RAM, état indisponible explicite |
| GPU/températures/stockage/réseau/processus | GPU affiché en valeur de démonstration fixe; autres détails absents | Absents | Ne montrer une mesure que si une source fiable est détectée; modules séparés pour stockage/réseau/températures |
| Météo | Appel asynchrone Open-Meteo; température et ville; latitude/longitude dans JSON | Absente | Service météo avec timeout/cache/état indisponible et préférences de localisation conservées |
| Apparence et réglages | Fenêtre GTK distincte, aperçu, forme, dimensions, marge, délais, options et ville | Dimensions/délais/config partiellement lus; pas de fenêtre settings | Panneau QML de réglages, thème adaptatif, modules toggles et validation bornée; conserver les clés JSON existantes à la migration |
| Thème dynamique | Fond noir statique; couleur dominante album récupérée mais peu utilisée | Fond sombre en dégradé | Tokens de thème, clair/sombre/adaptatif et couleurs d’accent; chargement uniquement après état valide |
| Persistance | JSON pour config/tâches; minuteurs et état média non persistés | Config en JSON; tâches dans SQLite via un service JSONL; tables cible déjà définies pour plusieurs domaines | Migrer préférences et domaines restants; ajouter restauration et repositories par domaine |
| Unified Shell / instance unique | Une fenêtre GTK par application; gestionnaire externe arrête les shells gérés | Une seule config QML pour l’îlot | Un processus `qs` avec plusieurs surfaces; les composants ne lancent pas leurs propres instances Quickshell |

## Architecture cible proposée

```text
hyprscape/
├── shell.qml                         # point d’entrée unique / ShellRoot
├── ui/                               # topbar, dock, îlot, lanceur, panneaux, notifications
├── modules/                          # media, lyrics, tasks, notes, clipboard, focus,
│   │                                 # calendar, system, network, audio, settings
├── services/                         # services QML partagés; StorageService déjà présent
├── components/                       # panneaux, popups, boutons, thème
├── database/                         # service Python/SQLite, migrations/, tests
├── config/                           # schéma/préférences QML à porter
└── hyprscape.py                      # UI GTK jusqu’à validation de parité
```

État réel : `services/StorageService.qml` et `database/` existent; les autres répertoires représentent encore la cible et ne doivent pas être décrits comme des composants implémentés.

Règles d’architecture : `shell.qml` est l’unique processus Quickshell lancé; les fenêtres secondaires sont des surfaces QML appartenant à ce processus. Les UI consomment des services partagés et n’appellent pas chaque outil système directement. Les modules invisibles sont chargés à la demande. Le service SQLite est sans fenêtre et n’est pas un deuxième shell graphique. Les domaines de données gardent des repositories dédiés et des migrations de schéma versionnées.

## Plan de migration et critères de sortie

1. **Fondations** : créer l’arborescence de modules/services/composants, le contrôleur de shell unique, thème et prototype stockage SQLite JSONL; tests de démarrage, migration JSON idempotente, rollback et données invalides.
2. **Dynamic Island et média** : déplacer les états existants; employer le service MPRIS Quickshell si disponible dans 0.3.0; vérifier les contrôles sans lecteur, changement de lecteur et pochette distante indisponible.
3. **Productivité** : repositories SQLite tâches/notes/focus; migrer `tasks.json` sans perte; ajouter notes réelles, sessions de focus et historique.
4. **Services système** : notifications, calendrier, CPU/RAM/stockage/réseau/température, PipeWire, NetworkManager et Bluetooth avec détection explicite des capacités indisponibles.
5. **Bureau unifié** : topbar, dock, launcher, centre de contrôle et notifications; coordonnées multi-écran et surfaces gérées par la même instance.
6. **Personnalisation et confidentialité** : thème adaptatif, modules, réglages; presse-papiers opt-in avec durée de conservation et effacement; backup/restore SQLite.
7. **Retrait GTK** : comparer matrice comportement par comportement, tests d’intégration sous Hyprland Debian 13, retirer seulement alors l’ancienne interface et ses dépendances, mettre à jour les installateurs et documenter l’installation reproductible.

Ne pas déclarer la migration terminée tant que la matrice fonctionnelle et les dix conditions du cahier des charges ne sont pas couvertes par des validations reproductibles. La validation QML offscreen ne remplace pas une vérification visuelle et interactive dans Hyprland.
