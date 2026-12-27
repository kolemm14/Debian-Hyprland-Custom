# PeriphX Game Performance

## Objectif

Ce module étend PeriphX avec une couche de découverte et de profils pour les jeux
Windows installés via Steam et exécutés, éventuellement, avec Proton. Il reprend
l'approche fonctionnelle d'UnhobbleX (inventaire de jeux, identification de DLL
PhysX, profils et modes) sans réutiliser son chargeur Windows dans le processus
Linux.

## Première tranche

- découverte des bibliothèques Steam principales et secondaires ;
- lecture des manifestes Steam au format ACF/VDF ;
- détection des préfixes Proton compatdata/<appid>/pfx ;
- catalogue des jeux Steam documentés par UnhobbleX 0.0.2 ;
- recherche ciblée des DLL PhysXCore, PhysXLoader, PhysXCooking et
  PhysXExtensions dans les répertoires de runtime habituels ;
- calcul des empreintes SHA-256 sans charger ni exécuter les DLL ;
- profils locaux par jeu dans XDG_CONFIG_HOME/periphx/gameperf/profiles.json ;
- tests avec des bibliothèques Steam et préfixes Proton synthétiques.

## Commandes

    periphx-cli gameperf scan
    periphx-cli gameperf scan --json
    periphx-cli gameperf profile list
    periphx-cli gameperf profile set 49520 --mode exact --threads 8
    periphx-cli gameperf profile set 49520 --threads 0
    periphx-cli gameperf profile remove 49520

Les modes original, exact, enhanced et max sont des préférences enregistrées.
Le nombre de threads accepte 0 pour automatique, ou 1 à 32 pour une préférence explicite.
**Ils ne sont pas encore appliqués aux jeux.** Chaque profil porte l'état
not_applied_no_linux_adapter et le rapport indique que l'accélération PhysX est
inactive.

## Architecture cible pour l'accélération

Le moteur PhysX des jeux Windows reste du code Windows exécuté dans Wine/Proton.
Un processus ELF Linux ne peut pas remplacer directement une DLL PE chargée dans
ce processus. Il faut donc séparer :

1. Gestionnaire Linux PeriphX : découverte, inventaire, profils, diagnostics,
   sauvegardes, vérification d'empreintes et contrôle utilisateur.
2. Adaptateur PE compatible Wine/Proton : composant compilé pour la même
   architecture que le jeu, chargé dans le processus Windows par les mécanismes
   normaux de Wine/Proton. Il communique avec le gestionnaire Linux par un
   protocole local borné et protégé par les permissions du runtime utilisateur.
3. Moteur de calcul : portage indépendant des algorithmes de parallélisation,
   avec adaptateurs propres aux versions PhysX reconnues. Les versions inconnues
   restent intactes. L'équivalence bit à bit doit être démontrée pour le mode
   exact ; les optimisations qui changent la simulation restent expérimentales.

Le chargeur UnhobbleX ne doit pas être copié tel quel dans le daemon PeriphX.
Une bibliothèque ELF seule ne peut pas intercepter les appels PhysX à l'intérieur
d'un processus Windows exécuté sous Proton.

## Sécurité et limites actuelles

- aucune DLL de jeu ou PhysX n'est chargée ;
- aucun fichier de jeu ni préfixe Proton n'est modifié ;
- aucun processus de jeu n'est injecté ;
- aucune affinité CPU ou variable d'environnement de jeu n'est changée ;
- les profils sont écrits atomiquement avec répertoire privé (0700) et fichier
  privé (0600) ;
- chaque DLL trouvée est seulement lue pour calculer taille, date et SHA-256.

Avant toute activation future : valider les chemins et liens symboliques, faire
des sauvegardes vérifiées, prendre en charge l'annulation et les mises à jour
Steam, documenter la provenance des DLL, et tester dans des préfixes Proton de
test. Le support d'un titre doit dépendre de l'empreinte exacte de son runtime
et de sa version, pas seulement du nom du jeu.

## Référence fonctionnelle

Projet de référence : https://github.com/villevu/UnhobbleX (licence MIT).
Ce module est une implémentation nouvelle de la couche d'inventaire et de profils ;
il n'intègre pas le code natif du chargeur UnhobbleX.

L'onglet **Jeux PhysX** du centre de contrôle GTK4 présente les jeux trouvés, les
bibliothèques PhysX et permet d'enregistrer le mode et la préférence de threads.
Le bouton d'enregistrement ne modifie pas le jeu : le profil reste explicitement
marqué comme non appliqué.
