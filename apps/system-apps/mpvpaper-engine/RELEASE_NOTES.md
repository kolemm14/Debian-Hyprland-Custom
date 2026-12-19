# MPVpaper Engine 1.3.2

Cette version ajoute une page **Télécharger par URL** basée sur l’environnement yt-dlp privé d’Engine.

## Modifications

- Analyse les métadonnées disponibles (titre, créateur, miniature et durée) pour YouTube et les autres URL prises en charge par yt-dlp. Les liens HTTPS directs vers des fichiers vidéo sont également acceptés.
- Télécharge une seule vidéo par défaut avec sélection de qualité, progression, vitesse/taille disponibles et annulation. Les téléchargements vérifient la résolution obtenue et nettoient les fichiers temporaires à l’annulation ou à l’échec.
- Enregistre dans la bibliothèque l’URL d’origine, le fournisseur, le titre et le créateur lorsqu’ils sont disponibles.
- L’environnement Python privé installe yt-dlp stable et yt-dlp-ejs. Les diagnostics contrôlent également la présence de Deno 2.3+ ou Node.js 22+; aucun yt-dlp Python système n’est requis.
- Corrige la sélection de piste audio lors de la réactivation du son et ajoute une entrée desktop compatible avec la classe de fenêtre Waybar.
- Les confirmations répétées de licence et le champ de licence du parcours de téléchargement ont été supprimés. Les anciennes données de licence restent préservées dans la bibliothèque.

## Compatibilité et limites

- yt-dlp ne contourne pas les contenus privés, payants, protégés par DRM ou nécessitant une authentification. Les restrictions du fournisseur peuvent aussi empêcher l’accès normal à une vidéo.
- La compatibilité des fournisseurs dépend de yt-dlp et peut évoluer en amont.
- Cette release fournit les sources du dépôt, pas de binaire autonome.

## Validation

- La suite complète MPVpaper Engine est exécutée avant publication; les résultats sont consignés dans le bilan de release.
- Installation et restauration testées depuis un checkout GitHub propre.
