# MPVpaper Hub externe et profil de goûts

Le Hub web intégré a été retiré de MPVpaper Engine. Dans **Découvrir**, l’interface utilise uniquement le **Navigateur intégré** WebKit et l’onglet local **Pour vous** sans démarrer de serveur Node/Wrangler local.

La commande `mpvpaper-enginectl hub` et le schéma `mpvp://` restent disponibles pour l’usage éventuel avec le site web externe ([`mpvpaper-hub/`](../../../../mpvpaper-hub/README.md)). Elle lit un résumé local uniquement à son invocation et ouvre le navigateur par défaut.

Le Hub doit autoriser le compte utilisé dans le navigateur ; son propriétaire gère la visibilité. Si une connexion ou redirection perd le profil, utiliser l'import JSON ci-dessous.

```bash
mpvpaper-enginectl hub
mpvpaper-enginectl hub --json > mpvp-profile.json
```

Le deuxième appel n'ouvre pas de navigateur. Sur le Hub, choisir **Connecter Engine → Importer un profil JSON**. L'installation d'Engine doit inclure `mpvpaper_engine/hub_profile.py` ainsi que le contrôleur et l'interface mis à jour. Aucun paquet Python supplémentaire n'est nécessaire.

Le profil version 1 est envoyé dans le fragment `#mpvp_profile=` de l'URL, jamais dans la query string. Le Hub le retire de l'adresse et le garde uniquement pour la visite actuelle. Un rechargement efface le profil ; **Déconnecter le profil Engine** l'efface immédiatement.

## Préférences et confidentialité

- Lecture SQLite en mode `ro` et `query_only`, sans scan, migration ni création de bibliothèque.
- Au plus 1 000 fonds non manquants, favoris puis usages puis identifiant décroissant.
- Titres et tags analysés uniquement localement, par rapprochement de mots-clés publics. Aucun fichier média n'est analysé.
- Poids par fond : `1 + (4 si favori) + min(5, log2(1 + usage_count))`. Les poids cumulés par thème sont normalisés par leur maximum.
- Seuls 16 thèmes fixes et des poids de 0,01 à 1 sont transmis. Aucun chemin, titre local, nom d'utilisateur, identifiant, date, URL personnelle ni historique détaillé ne quitte Engine.
- Bibliothèque absente ou sans thème reconnu : profil vide, sélection générale du Hub. Base incompatible : erreur visible, sans modifier les données.

Le Hub vise une moitié de correspondances locales et une moitié de découvertes parmi son catalogue existant, après application des filtres. Un nombre impair ajoute une découverte. Les correspondances manquantes sont remplacées par des découvertes ; le ratio réel est affiché. Le score communautaire reste indépendant. Le navigateur ne détecte pas seul une application installée ou ouverte.

## Vérification

```bash
cd apps/system-apps/mpvpaper-engine
python3 -m unittest discover -s tests -p test_hub_profile.py -v
python3 -m compileall -q mpvpaper_engine/hub_profile.py mpvpaper_engine/gui.py mpvpaper_engine/gui_backend.py mpvpaper-enginectl.py
```

Les tests utilisent le schéma SQLite de production. Les clics GTK et l'ouverture du navigateur doivent aussi être vérifiés sur une session Linux avec GTK4/libadwaita.
