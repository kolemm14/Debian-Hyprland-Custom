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
- détection des préfixes Proton `compatdata/<appid>/pfx` ;
- catalogue des jeux Steam documentés par UnhobbleX 0.0.2 ;
- recherche ciblée des DLL `PhysXCore`, `PhysXLoader`, `PhysXCooking` et
  `PhysXExtensions` dans les répertoires de runtime habituels ;
- calcul des empreintes SHA-256 sans charger ni exécuter les DLL ;
- profils locaux par jeu dans `$XDG_CONFIG_HOME/periphx/gameperf/profiles.json` ;
- onglet **Jeux PhysX** dans le centre de contrôle GTK4 (analyse à la demande, aucun polling en arrière-plan) ;
- tests avec des bibliothèques Steam et préfixes Proton synthétiques (`tests/test_gameperf.py`).

## Commandes

```bash
periphx-cli gameperf scan
periphx-cli gameperf scan --json
periphx-cli gameperf profile list
periphx-cli gameperf profile set 49520 --mode exact --threads 8
periphx-cli gameperf profile set 49520 --threads 0
periphx-cli gameperf profile remove 49520
```

Les modes `original`, `exact`, `enhanced` et `max` sont des préférences enregistrées.
Le nombre de threads accepte `0` pour automatique, ou `1` à `32` pour une préférence explicite.
**Ils ne sont pas encore appliqués aux jeux.** Chaque profil porte l'état
`not_applied_no_linux_adapter` et le rapport indique que l'accélération PhysX est
inactive.

## Sécurité et limites actuelles

- aucune DLL de jeu ou PhysX n'est chargée ;
- aucun fichier de jeu ni préfixe Proton n'est modifié ;
- aucun processus de jeu n'est injecté ;
- aucune affinité CPU ou variable d'environnement de jeu n'est changée ;
- les profils sont écrits atomiquement avec répertoire privé (`0700`), refus des liens symboliques et fichier privé (`0600`) ;
- chaque DLL trouvée est seulement lue pour calculer taille, date et SHA-256.

## Référence fonctionnelle

Projet de référence : https://github.com/villevu/UnhobbleX (licence MIT).
Ce module est une implémentation nouvelle de la couche d'inventaire et de profils ;
il n'intègre pas le code natif du chargeur UnhobbleX.
