# MPVpaper Engine — conception v1.0.0

État : proposition de conception fondée sur les sources présentes et les références consultées le 17 décembre 2026. Ce document ne déclare pas les bureaux ou matériels compatibles avant validation réelle.

## Objectif produit

Faire de MPVpaper Engine une application de bibliothèque et de contrôle cohérente sur les bureaux explicitement pris en charge. L'application garde une fenêtre complète et autonome : une ouverture depuis le menu, le dock, la barre ou la zone de notification ne doit pas dépendre d'un panneau éphémère ni démarrer un second moteur. Le moteur de session possède la lecture; la fenêtre, le menu rapide et les intégrations système sont des clients de contrôle.

La compatibilité est déterminée par une combinaison explicite **session + backend + type de média + moteur + sortie**. Un succès pour une vidéo ne prouve pas celui d'un projet scène, et X11/Wayland ne sont pas interchangeables. L'application annonce chaque combinaison comme prise en charge, expérimentale ou indisponible et ne promet pas « tous les fonds sur tous les bureaux ».

## Étape 1 — moteurs et sources étudiés

| Projet | Rôle utile | Limite et décision de conception |
|---|---|---|
| [Hanabi](https://github.com/jeffshee/gnome-ext-hanabi) | Référence étudiée pour le rendu GNOME : un renderer et une extension Shell qui place son acteur derrière le bureau. | Engine utilise son lecteur MPV et son extension Shell, sans dépendance à Hanabi. L’installation/activation de l’extension Engine est explicite, sans écrasement, et le rendu reste possédé par le service Engine. |
| [Wallpaper Engine Extractor](https://github.com/uKeps/wallpaper-engine-extractor) | Référence de découverte des bibliothèques Steam, extraction contrôlée de `scene.pkg`/`.tex`, sélection du répertoire de sortie et extraction de médias indépendants. Licence MIT. | Ce n'est pas un lecteur de fonds live. Les projets Web et application ne sont pas extractibles; les scènes deviennent des couches statiques et perdent animation/effets. Conserver un importeur isolé, valider les archives et ne jamais exécuter les scripts extraits à l'import. Le code courant du dépôt possède déjà `pkg_extractor.py` et `tex_parser.py`; leur présence n'est pas à elle seule une preuve de compatibilité complète. |
| [WalPE](https://github.com/zKBTuran/WalPE) | Runtime alternatif concret pour Plasma X11 et d'autres sessions X11; sait aussi dessiner via layer-shell Wayland lorsque le compositeur le permet. Les commandes `walpe-ctl open <path> --monitor <sortie>` et `walpe-ctl status --json` permettent de cibler un écran et d'observer `current`, `loading`, `load_error` et `load_restored`. Il lit scènes, vidéo, Web, GIF et images. Licence BSD-3-Clause. | Projet autonome C/GTK/OpenGL à nombreux prérequis, donc le sélectionner explicitement par environnement et ne jamais lancer en même temps un autre runtime Engine sur la même sortie. WalPE ne fournit que pause/reprise globale dans sa CLI documentée, et pas un arrêt par écran; le contrat UI doit refléter cette limite, sans prétendre qu'un stop ciblé fonctionne. Plusieurs fonctions récentes sont testées surtout avec rendu logiciel/headless; le Wayland réel et les GPU AMD/Intel/ARM restent peu qualifiés. Runtime facultatif, jamais une dépendance obligatoire de l'interface. |

### Architecture cible

- **Application GTK4/Libadwaita** : bibliothèque, détails, téléchargements, réglages et état des sorties. UI indépendante de la durée de vie d'un menu de barre.
- **Service Engine unique par session utilisateur** : propriétaire des tâches, des sessions de lecture, de la récupération après fermeture GUI et du statut appliqué. Clients via IPC local existant.
- **Runtime sélectionné explicitement par capacité** : mpvpaper pour les couples session/média qualifiés; autres runtimes seulement s'ils implémentent le contrat de statut, démarrage, arrêt, reprise et nettoyage. Verrouiller une seule autorité par écran afin d'éviter le recouvrement et les arrêts croisés.
- **Adaptateurs de bureau** : intégration optionnelle pour lancer, afficher l'état et synchroniser le thème. Ils ne possèdent pas une deuxième lecture. Plasma X11 doit être un backend distinct de Plasma Wayland et être validé par type de projet; le code de détection ne constitue pas une preuve de rendu.
- **Importeurs** : téléchargement média, Steam Workshop, extraction de paquets et navigateur sont des sources de fichiers/projets qui alimentent la bibliothèque; ils ne pilotent pas directement le runtime.

Routage alpha implémenté avec qualification limitée : Hyprland Wayland conserve mpvpaper; Plasma utilise son plugin s'il est installé, puis WalPE quand ses binaires sont présents, puis le lecteur MPV sur Plasma X11; GNOME X11 et Wayland utilisent MPV. Sous GNOME Wayland, l’extension Shell Engine intègre la fenêtre MPV au groupe d’arrière-plan GNOME afin d’utiliser les mêmes options de décodage matériel et de performance que les autres lecteurs MPV. L'installation et l'activation sont lancées depuis Réglages, après confirmation, et ne remplacent pas une extension utilisateur existante. L'extension utilise des API Shell internes qui doivent être requalifiées lors des mises à jour GNOME. Le branchement WalPE démarre son daemon sous une unité Engine dédiée seulement si le status ne répond pas, associe les sorties par nom exact, puis attend la confirmation JSON du chemin et l'absence de `load_error` avant d'écrire « appliqué ». La commande stop individuelle n'est pas déclarée prise en charge car elle arrêterait potentiellement d'autres écrans; stop-all ne peut arrêter que l'unité Engine dédiée.

### Téléchargement depuis des sites

« N'importe quel site » ne peut pas être garanti : certains sites exigent une session, bloquent les outils, diffusent par DRM ou interdisent le téléchargement. UX attendue : accepter une URL ou le téléchargement explicite démarré depuis le navigateur intégré; classer le résultat comme média direct, source reconnue, projet Workshop, ou non pris en charge; expliquer clairement l'échec. Ne jamais contourner DRM, authentification, restrictions ou droits d'auteur.

Chaque tâche montre source, nom détecté, format, taille connue/inconnue, destination, débit/progression, phase, annulation et résultat. Les téléchargements navigateur, URL, YouTube et Workshop affichent leur **répertoire effectif** et utilisent le répertoire bibliothèque choisi par l'utilisateur, sauf changement explicite. Écrire dans un fichier temporaire, vérifier le résultat, puis déplacer atomiquement; une annulation/erreur ne laisse pas un faux élément importé. Plusieurs tâches sont visibles dans une file, mais le nombre de téléchargements et de conversions simultanées est borné.

## Étape 2 — interface v1.0.0

### Structure

1. **Bibliothèque** : grille/liste, recherche, filtres par type et état; cartes avec miniature, titre, durée/résolution, source et badge « appliqué », « téléchargement », « erreur » ou « moteur requis ».
2. **Détails** : aperçu, source et propriétés; choix de l'écran; mode d'ajustement; actions Appliquer, Télécharger/Importer, Favori et menu secondaire. Sur petits écrans, détails deviennent une page de navigation, pas une colonne comprimée.
3. **Activité** : panneau persistant accessible depuis toutes les pages, avec tâches actives et récentes, progression réelle ou indéterminée, destination cliquable, annulation, reprise si permise et erreur actionnable.
4. **Écrans et lecture** : une carte par sortie détectée, géométrie, échelle/DPI, fond courant, moteur et santé. Bouton « Tester ce fond » temporaire avec délai de retour et restauration de l'état antérieur en cas d'échec.
5. **Découvrir / Importer** : sources prises en charge, champ URL, sélection de fichiers/dossiers et Steam local; aucune promesse universelle sur les sites.
6. **Réglages** : qualité/ressources, répertoires, thème système, démarrage, comportement par écran, diagnostics et dépendances facultatives.

### États de l'application et protection contre les crashs

États visibles par écran : `idle → preparing → starting → playing`; erreurs et annulations mènent à `failed` ou `idle`. « Appliqué » n'est affiché qu'après confirmation du runtime que le processus/unité fonctionne et que la sortie cible est attachée. Un processus créé n'est pas un succès.

Avant remplacement, garder l'ancien média jusqu'au démarrage confirmé du nouveau lorsque le runtime le permet. Sur timeout, sortie disparue, processus mort ou échec du test, arrêter seulement le processus possédé par Engine, conserver l'ancien choix et proposer Réessayer / Choisir un autre moteur / Ouvrir le diagnostic. Après crash du GUI, le service garde son cycle de vie; après crash du runtime, marquer l'écran en erreur et éviter une boucle de redémarrage sans limite. Les journaux doivent inclure environnement, runtime, version et code de sortie, sans URL contenant de secrets.

Les scènes et vidéos peuvent consommer beaucoup de ressources. Profils `Eco`, `Équilibré`, `Qualité` et `Personnalisé` doivent limiter résolution de rendu, FPS, décodage et parallélisme. Par défaut, utiliser la résolution logique/physique détectée selon le backend, respecter l'échelle, proposer Remplir / Ajuster / Étirer / Taille réelle et recalculer au changement de sortie. Le HUD est une couche séparée, bornée à la géométrie de l'écran et désactivable; aucune mise à l'échelle globale de l'interface ne doit modifier ses coordonnées enregistrées sans conversion.

### Compatibilité visuelle et intégrations

- Répondre aux largeurs étroites et larges, au zoom texte et à plusieurs densités; replier navigation/inspecteur aux seuils adaptatifs plutôt que réduire illisiblement les commandes.
- Respecter les couleurs système GTK/libadwaita. Le thème dynamique issu du fond ne s'applique qu'aux accents et surfaces de l'application; contraste lisible, préférence système et mode réduit restent prioritaires. Les scripts de thème terminal/barre sont facultatifs, réversibles, et ne remplacent jamais les fichiers utilisateur sans sauvegarde/consentement.
- Fournir une icône d'application installée sous son nom desktop, icônes symboliques pour actions, et un menu de barre séparé. Le menu rapide expose état, pause/reprise, prochain fond, ouvrir la fenêtre et quitter; il n'héberge ni navigateur ni bibliothèque complète.
- GNOME Shell, KDE/Plasma et autres bureaux utilisent les intégrations natives possibles sans rendre leur extension obligatoire au fonctionnement de la fenêtre. Aucune extension ne doit tuer ou relancer aveuglément un processus par nom.

### Dépendances manquantes

À l'ouverture, l'application vérifie les commandes du runtime liées à la session et affiche un choix entre dépendances requises, toutes les dépendances proposées, et plus tard. Le réglage permet de relancer le diagnostic. L'installation automatique n'est proposée que pour APT, DNF ou Pacman avec `pkexec`; le système demande alors l'autorisation Polkit. Sinon l'application affiche une commande suggérée, sans l'exécuter. Aucun script distant n'est téléchargé ou exécuté. Après installation, les écrans et dépendances requises sont revérifiés. Cette première vérification ne qualifie pas GNOME, Plasma, les extensions de navigateur, les scènes ou l'accélération GPU comme compatibles.

## Critères de conception et validation avant annonce v1.0

- Lancer depuis menu, dock et barre ouvre/restaure la même fenêtre; fermeture de fenêtre et arrêt du service sont deux actions différentes et explicites.
- Aucun contrôle n'affiche « appliqué » avant l'accusé de démarrage; échec et timeout conservent un état cohérent et récupérable.
- Une tâche annulée, interrompue ou échouée n'est pas importée comme média fini; sa destination est visible et les fichiers temporaires sont nettoyés.
- Test manuel isolé pour chaque combinaison annoncée : distribution, bureau/version, session X11/Wayland, GPU/pilote, type image/vidéo/scène/Web, un et plusieurs écrans, DPI différents, hotplug, veille/réveil, plein écran et plusieurs heures de lecture.
- Mesurer RSS/CPU/GPU au repos, en téléchargement et lecture; établir des limites avant d'activer automatiquement un runtime lourd. La détection matériel propose un profil, l'utilisateur garde la main.
- Échec de dépendance, runtime absent, URI invalide, disque plein, réseau coupé et écran retiré donnent une explication et une action de reprise.

La branche actuelle et les validations alpha documentées ne suffisent pas à déclarer toutes ces cases satisfaites. En particulier Plasma X11 doit rester « non qualifié » jusqu'à un résultat observé par type de fond et matériel.
