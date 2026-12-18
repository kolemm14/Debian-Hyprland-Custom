# Performances et consommation des ressources

MPVpaper Engine applique des limites de lecture MPV selon le profil choisi. Les profils sont des politiques de rendu; ils ne garantissent ni un décodage matériel ni un coût CPU donné pour chaque codec.

## Profils

| Profil | Limite d’images | Hauteur de rendu | Aperçu animé | Politique plein écran |
|---|---:|---:|---|---|
| ECO | 24 FPS | 720 px | désactivé | oui |
| BALANCED | 30 FPS | 720 px | à la sélection | oui |
| PERFORMANCE | 60 FPS | 1440 px | à la sélection | oui |
| ULTRA | aucune limite Engine | aucune limite Engine | à la sélection | non |
| QUALITY | aucune limite Engine | aucune limite Engine | à la sélection | non |
| AUTO | reprend les limites du profil retenu | reprend les limites du profil retenu | selon le profil retenu | selon le profil retenu |

ECO, BALANCED, PERFORMANCE, ULTRA et QUALITY sont des choix explicites. Engine ne les remplace pas par un autre profil. AUTO sélectionne ECO en économie d’énergie, sur batterie, avec rendu logiciel, en VM, sur système LITE/LEGACY, avec au plus deux cœurs disponibles ou moins de 4 Gio de mémoire effective. Il sélectionne BALANCED sur une machine limitée à 8 Gio ou moins, et PERFORMANCE lorsque les ressources mesurées le permettent. Un GPU dédié ne suffit pas à faire choisir ULTRA.

AUTO lit une fois les informations système au démarrage d’une lecture, puis les met en cache une minute. Les informations prises en compte incluent les cœurs visibles dans le conteneur (quota/cpuset), la mémoire hôte disponible et la limite cgroup, le nombre et la résolution totale des écrans, leur fréquence maximale, la classe GPU lorsqu’elle est identifiable, la batterie, le profil d’alimentation ACPI et le rendu logiciel explicitement demandé. Si les écrans ne peuvent pas être détectés, AUTO choisit BALANCED. La détection des écrans dépend du bureau et de ses outils; une valeur de repli ne décrit pas la disposition réelle.

`mpv --hwdec=help` énumère les décodeurs compilés dans MPV. Cette liste n’atteste pas que le pilote, le codec, le profil vidéo ou le fichier sélectionné fonctionnent avec le GPU; AUTO ne l’utilise pas pour choisir ULTRA. Le lecteur demande `auto-safe`; MPV peut revenir au décodage logiciel. Engine ne lance pas de lecture d’essai ni de FFprobe synchrone au démarrage pour affirmer le support d’un média. Les codecs et paramètres complets d’un fichier ne sont pas encore transmis au sélecteur AUTO. La VRAM disponible n’est pas détectée de façon portable.

La pause plein écran des profils ECO, BALANCED et PERFORMANCE est transmise au backend MPVpaper lorsque ce backend prend en charge `--auto-pause`; ULTRA et QUALITY la désactivent. GNOME Wayland/X11 et Plasma ne reçoivent pas cette politique automatique. La mise en pause liée au verrouillage ou à DPMS n’est pas raccordée à un événement système et n’est donc pas annoncée comme une capacité active.

La limite de hauteur est un filtre de rendu. Elle ne réduit pas nécessairement le coût de décodage de la source : une vidéo 4K peut toujours nécessiter le décodage de ses images 4K. Le bouton d’optimisation constitue un accord explicite; aucun transcodage automatique n’est lancé. Le TaskManager limite à une conversion vidéo simultanée, écrit dans `media-optimized`, conserve l’original, vérifie le flux FFprobe avant publication et enregistre une identité de source/configuration. La sortie MP4/H.264 est avec perte; la préservation HDR/alpha n’est pas encore prise en charge et doit être testée/prudente pour ces sources. Le manque d’espace est vérifié sur le volume cache.

## Backends et capacités observées dans le code

| Backend | Options de lecture actuellement contrôlées par Engine | Limites |
|---|---|---|
| Hyprland / MPVpaper | options MPV, `auto-safe`, filtres FPS/rendu, boucle, volume et cadrage | Le support matériel réel reste propre au média et au pilote. |
| GNOME Wayland / MPV | mêmes options MPV; pause plein écran via `mpvpaper --auto-pause` n’est pas disponible pour ce lecteur dédié | Placement et capacité dépendent de l’extension Shell Engine. |
| GNOME X11 / MPV | mêmes options MPV; fenêtre dédiée et contrôle IPC | Nécessite une session X11 et MPV. |
| X11 générique / MPV | mêmes options MPV via le lecteur de bureau | La géométrie dépend des informations d’écran disponibles. |
| Plasma / plugin Qt Multimedia | boucle, pause explicite, volume, vitesse et mode de cadrage | Le plugin ne reçoit pas les limites FPS/rendu ou un réglage `hwdec` MPV. Qt Multimedia choisit son backend et son décodage. |
| Plasma fallback WalPE | contrôles fournis par WalPE | Sa CLI ne permet pas l’arrêt d’une seule sortie. |

Un profil Engine ne doit pas être interprété comme la preuve que toutes les options existent dans chaque moteur. Plasma utilise Qt Multimedia et n’annonce pas les options propres à MPV. Les autres environnements Wayland ne sont pas déclarés compatibles sans runtime reconnu.

## Bibliothèque, cache et interface

La bibliothèque garde son schéma SQLite actuel. L’analyse FFprobe enrichie (conteneur, codec/tag/profil/niveau, pixel format/profondeur, ratio, couleur/HDR, audio et flux) est mise en cache dans `media-analysis` avec chemin, taille et mtime ns. Une modification de taille ou mtime invalide l’entrée. Si FFprobe est absent ou échoue, la bibliothèque conserve le média avec les champs inconnus et journalise l’échec; elle ne fabrique pas des dimensions ou codecs par défaut.

`adaptive_media.assess_media()` sépare cinq états: compatible, exigeant, incertain, incompatible et invalide. Invalide est utilisé lorsqu’une absence de flux ou des dimensions invalides sont observées; incompatible est réservé à une limitation concrète du backend, qui n’est pas actuellement affirmée sans preuve. Un codec inhabituel, HDR, une capacité GPU inconnue ou un backend Qt ne sont pas déclarés incompatibles. En AUTO, la charge média peut abaisser le profil calculé; un profil explicitement choisi reste intact. La décision ne valide pas le décodage du pilote et ne détecte pas visuellement un écran noir. Les backends Qt ne reçoivent pas d’options MPV. Les chemins qui réutilisent un lecteur MPV déjà actif n’appliquent pas encore tous les réglages adaptatifs par média.

La sélection yt-dlp AUTO n’applique pas de filtre `height<=0`; une hauteur positive comme 720p reste plafonnée. La résolution demandée ne garantit pas le codec réellement reçu. L’import/analyse se fait après que le téléchargeur a achevé fusion/remux et fourni le chemin final.

Le fichier de référence Makima présent lors de l’inspection est WebM/Matroska, AV1 Main, 1280×720 à 30000/1001 FPS, yuv420p 8 bits (inféré), SDR BT.709, sans audio, 15,015 s. La version convertie n’était pas dans les emplacements configurés. Ce constat ne prouve pas que AV1 est la cause de l’écran noir; sortie vidéo, pilote, conteneur et paramètres d’encodage restent à comparer lors d’une reproduction réelle.

La fenêtre GTK effectue le scan et les requêtes dans son pool de travail, limité à un worker sur les petites machines, deux sur les machines intermédiaires et trois au maximum sur les machines plus capables. Elle insère les cartes par lots de 24 pour rendre la main à la boucle graphique, mais les cartes du résultat restent toutes créées en mémoire. Chaque requête GUI est actuellement plafonnée à 1 000 entrées; cette version ne virtualise pas une bibliothèque de cette taille.

Le cache dispose de quotas configurables et les nettoyages explicites n’incluent que ses catégories gérées. Aucun VACUUM ni nettoyage global n’est lancé au démarrage. Les opérations de statistiques et de nettoyage reparcourent le cache; l’index JSON existant n’est pas encore la source de vérité pour ces opérations.

## Veille et limites

MPVpaper peut utiliser sa pause automatique en plein écran lorsqu’elle est activée. Le service et l’IPC exposent pause/reprise; les événements batterie/écran/verrouillage ne sont pas tous reliés à une surveillance native unifiée. Engine ne lance pas de démon de polling des ressources. Les images fixes restent affichées avec une durée infinie et ne nécessitent pas de boucle de décodage vidéo.

Les résultats réels dépendent du GPU, du pilote, de l’API vidéo, du codec, du nombre et de la fréquence des écrans, ainsi que de l’implémentation de chaque bureau. Cette documentation décrit le comportement du code et ne revendique aucun gain chiffré ni validation sur du matériel non essayé.
