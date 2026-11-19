# MPVpaper Hub dans MPVpaper Engine 2

MPVpaper Hub est accessible depuis la navigation native **Découvrir**. Il s’affiche dans la WebView de MPVpaper Engine, sans ouvrir une application ou un navigateur séparé et sans ajouter une deuxième barre latérale. **Pour vous** conserve le classement local des recommandations Engine.

## Développement et installation

Le module intégré est maintenu dans `apps/system-apps/mpvpaper-engine/hub`. Engine démarre ce serveur uniquement à l’ouverture de **Découvrir → MPVpaper Hub**. Il choisit un port local éphémère et lie Vite à `127.0.0.1`; le service s’arrête à la fermeture de la fenêtre Engine. Les autres pages Engine restent disponibles si le module Hub ou ses dépendances Node sont absents.

Installer les dépendances dans le dossier Hub avec le gestionnaire du dépôt, puis lancer Engine depuis l’installation habituelle. Pour exécuter les vérifications :

```bash
cd apps/system-apps/mpvpaper-engine/hub
node_modules/typescript/bin/tsc --noEmit
npm test
npm run build
cd ..
python3 -m unittest tests.test_hub_runtime tests.test_hub_download tests.test_hub_service_rpc -v
```

## Contrat Engine

Les échanges passent par l’IPC local Unix/loopback déjà utilisé par Engine. `hub.v1.download` n’accepte que les images Wallhaven et les aperçus NASA depuis leurs hôtes enregistrés ; il utilise le téléchargeur Engine, indexe le fichier dans la bibliothèque, puis renvoie la fiche locale. `hub.v1.apply` ne reçoit qu’un identifiant déjà présent dans cette bibliothèque et délègue l’application au moteur Engine. Les favoris sont stockés sur la fiche de bibliothèque Engine après téléchargement.

Les fiches externes gardent leur lien d’origine et leurs crédits. La recherche live utilise Wallhaven SFW et NASA Images. Elle n’affiche pas de statistiques communautaires fictives. Les sources dont le contrat de média n’est pas pris en charge ouvrent leur fiche originale pour le téléchargement.

## Profil web historique

La commande `mpvpaper-enginectl hub` reste disponible pour ouvrir le Hub web dans le navigateur avec un résumé local des goûts. Elle n’est pas nécessaire pour l’intégration native. Le profil JSON optionnel reste exportable avec `mpvpaper-enginectl hub --json`.
