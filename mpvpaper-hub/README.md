# MPVpaper Hub

Catalogue de fonds d’écran pour Linux, construit pour Kolemm14. Les crédits et la provenance sont conservés. Les fichiers ne sont pas réhébergés.

## Ce qui fonctionne

- Catalogue de 12 publications réelles, vérifiées le 7 octobre 2026 : MotionBGS, LivelyWallpaper.app, MyLiveWallpapers, MoeWalls, Wallsflow et Backiee.
- Recherche, catégories, source, résolution, filtres pour PC modeste, téléchargement direct et tris.
- Quatre liens MP4 publics vérifiés : deux MotionBGS, deux LivelyWallpaper.app. Le bouton du Hub redirige vers le fichier officiel. Les autres fiches ouvrent le parcours de téléchargement de leur source.
- Aperçu vidéo à la demande, sans lecture continue dans le catalogue.
- Favoris et notes durables dans D1, associés à l’identité transmise par la plateforme Sites. Connexion ChatGPT pour voter et enregistrer des favoris.
- Compteurs du Hub distincts des statistiques des sources. Un lancement de téléchargement n’est pas présenté comme un téléchargement terminé.
- Une note par compte, modifiable. Un événement par visiteur, fond, type et jour.
- Score commun : notes bayésiennes 50 %, lancements logarithmiques normalisés 25 %, favoris logarithmiques normalisés 15 %, lancements récents sur 7 jours 10 %. Aucune activité = aucun score.
- Export `.mpvp.json` conservant la provenance et `automatic_apply: false`.
- Interface française, responsive, navigation clavier, composants de dialogue accessibles et réduction des animations.

## Utilisation

1. Ouvrir une fiche dans le Hub.
2. Cliquer **Télécharger** lorsqu’un lien direct existe, ou **Télécharger sur la source** pour suivre son parcours original.
3. Importer le fichier MP4 ou l’image dans MPVpaper Engine.
4. Choisir l’écran et appliquer le fond dans le client Linux.
5. Se connecter pour enregistrer un favori ou attribuer une note.

## Limites de cette première version

Le catalogue est une sélection vérifiée ; il ne prétend pas contenir l’ensemble des catalogues sources. Il n’effectue pas encore d’aspiration régulière de leurs publications. Aucun scraper ne contourne les étapes publicitaires, comptes ou restrictions. Les capacités de chaque fiche sont explicites. Les champs inconnus restent inconnus.

L’import automatique du fichier JSON nécessite un adaptateur dans MPVpaper Engine. Aucun gestionnaire du protocole `mpvp://` n’est supposé installé. Steam local et VSThemes apparaissent comme sources à connecter ; aucune intégration fonctionnelle n’est simulée. Pinterest n’est pas indexé. La durée d’utilisation, les installations réelles et les performances CPU/GPU ne sont pas collectées.

Une ressemblance de titre ou de miniature n’est pas une preuve d’auteur original ni de duplication. Les publications gardent leurs identifiants de source ; aucun rapprochement automatique non vérifié n’est appliqué.

Les aperçus sont des liens vers les images publiées par les sources, sans copie locale. Les aperçus MoeWalls sont désactivés conformément aux restrictions relevées. Une attribution n’accorde pas une licence de redistribution. Les conditions et propriétaires indiqués par les sources restent applicables. LivelyWallpaper.app est un catalogue indépendant et n’est pas le projet officiel Lively.

## Organisation du code

| Fichier | Rôle |
| --- | --- |
| `app/page.tsx` | Catalogue, recherche, fiches, favoris et notes |
| `app/globals.css` | Thème sombre et affichage mobile |
| `data/catalog.json` | Métadonnées vérifiées ; aucun fichier vidéo |
| `data/source-review.json` | Vérifications des conditions des sources |
| `lib/hub.ts` | Identité, accès D1, événements et classement |
| `app/api/catalog/route.ts` | Catalogue et statistiques communes |
| `app/api/interactions/route.ts` | Vues, favoris et notes |
| `app/api/download/route.ts` | Redirection vers un fichier public répertorié |
| `app/api/manifest/route.ts` | Export de la fiche de provenance |
| `db/schema.ts`, `drizzle/` | Schéma et migrations D1 |
| `scripts/check-hub.mjs` | Vérifications des routes avec SQLite réel |

## Vérification

```bash
node node_modules/typescript/bin/tsc --noEmit
node scripts/check-hub.mjs
node scripts/run-framework.mjs build
```

Le contrôle vérifie les migrations SQLite, la sauvegarde et l’isolation des favoris, le remplacement d’une note, le refus des notes hors limites, l’authentification des écritures, la protection contre les requêtes d’autres origines, les corps invalides, les IDs inconnus, les quatre redirections, la liste des domaines autorisés, la déduplication quotidienne et la provenance des exports.

Les écritures utilisent des requêtes préparées. Les destinations de téléchargement sont choisies dans le catalogue, jamais à partir d’une URL fournie par le visiteur. Les cookies visiteurs sont HttpOnly, Secure et SameSite=Lax. Les en-têtes d’identité doivent être injectés exclusivement par la plateforme d’hébergement ; ne pas exposer ce serveur directement sur Internet avec des en-têtes d’identité librement fournis par le client.

## Développement et hébergement

Application React/Vinext compatible Cloudflare Workers, avec D1 pour les données communautaires. La plateforme Sites gère les ressources et applique les migrations générées lors de la publication. Ne pas modifier les migrations déjà appliquées en production.

Pour héberger ailleurs, conserver les API et le schéma, remplacer l’accès `cloudflare:workers` par celui de l’hébergeur choisi et ajouter une vraie authentification côté serveur. Aucune clé d’API externe n’est nécessaire à la version actuelle.
