# Documentation : [Français](CONNEXION_ENGINE.md) · [English](CONNEXION_ENGINE.en.md)

# Connexion de MPVpaper Hub à Engine

MPVpaper Hub est une application web séparée. MPVpaper Engine ne contient plus le Hub intégré : sa page **Découvrir** propose un navigateur WebKit et des recommandations locales **Pour vous**. Le Hub reste accessible depuis son site web.

## Contrat Engine

Engine n’expose plus les RPC `hub.v1.*`. La commande `mpvpaper-enginectl hub` peut fournir au site un profil local des goûts, et `mpvp://` reste un schéma d’import Engine distinct du Hub intégré.

## Profil web historique

La commande `mpvpaper-enginectl hub` reste disponible pour ouvrir le Hub web dans le navigateur avec un résumé local des goûts. Le profil JSON optionnel reste exportable avec `mpvpaper-enginectl hub --json`.
