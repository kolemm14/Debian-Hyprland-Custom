# Commandes et espaces de fichiers

La navigation sépare **Live · vidéos**, **Images**, **Scènes** et **Projets Web**.
Ce sont des vues de la bibliothèque : aucun fichier existant n’est déplacé ni
renommé. Recherche, favoris, application et corbeille continuent de fonctionner.
Les scènes demandent linux-wallpaperengine et ses ressources ; les projets Web
restent consultables mais leur exécution est bloquée par le moteur actuel.

Le dossier `scenes` est créé au premier lancement (et par l’installateur) dans
`$XDG_DATA_HOME/mpvpaper-engine/scenes`, soit `~/.local/share/mpvpaper-engine/scenes`
par défaut. Déposez-y les projets de scène locaux complets : le scan de la
bibliothèque reconnaît les répertoires contenant `project.json`.

Pause, reprise, arrêt, relance, volume, muet, vitesse, boucle, saturation et profil
concernent le **fond actif sur l’écran choisi**, pas simplement la vignette
sélectionnée. « Tous les écrans » envoie la commande à chaque écran connecté et
présente chaque résultat, y compris les erreurs ou commandes non prises en charge.
Les commandes utilisateur sont exécutées dans l’ordre.

« Enregistrer les réglages de lecture » mémorise volume, muet, vitesse, boucle et
profil de performance pour les prochaines lectures. Ce bouton ne capture pas de
vidéo de l’écran. Les changements de lecture ordinaires sont immédiats mais
l’enregistrement reste explicite. Le profil de performance choisi lors de
l’application d’un fond est transmis au moteur avant son lancement.

Le profil QUALITY concerne le rendu et les ressources ; la qualité 1080p/4K du
téléchargement dépend des formats disponibles chez la source et ne transforme pas
une vidéo basse résolution en haute résolution.

Lorsqu’une page de téléchargement expose des métadonnées publiques, Engine conserve
le créateur et le nombre de « J’aime » avec l’URL source. L’inspecteur affiche aussi
la date d’ajout. Les valeurs absentes sont indiquées « Inconnu » ; le compteur est
un instantané au moment de l’import, pas une preuve de propriété ni d’autorisation.

Le téléchargement direct depuis YouTube est désactivé. Utilisez les options
officielles de la plateforme. Pour un fichier local que vous avez le droit
d’utiliser, choisissez **Importer un fichier** dans Engine.

La page **YouTube** consulte les informations publiques et la miniature via
l’endpoint officiel oEmbed, puis permet d’ouvrir la vidéo sur YouTube. oEmbed ne
fournit ni durée ni licence : ces champs sont indiqués comme indisponibles ou
doivent être renseignés par l’utilisateur. Pour importer, confirmez votre droit
d’utilisation et indiquez la licence ou l’autorisation. Vous pouvez choisir un
fichier vidéo local fourni par le créateur, ou un lien HTTPS direct vers un fichier
vidéo explicitement proposé par une source autorisée. Une URL YouTube ou une page
Web ne sert jamais de fichier source.

Les téléchargements directs autorisés affichent progression, pourcentage, vitesse
et taille, peuvent être annulés et repris si le serveur accepte les requêtes HTTP
Range, et enregistrent dans le dossier choisi. Les fichiers incomplets sont gardés
pour reprise lorsqu’elle est possible ; une reprise rejetée invalide le fragment
pour que le prochain essai reparte proprement. Engine compare la taille reçue à
celle annoncée et vérifie le média lors de son import. Si le serveur ne fournit
aucune somme de contrôle, aucune vérification cryptographique distante ne peut être
garantie. Le titre, la chaîne, l’URL YouTube et la licence saisie sont enregistrés
dans la bibliothèque ; l’importateur génère la miniature vidéo utilisée par Engine.
La vidéo importée est ensuite lue par le moteur MPV existant.

Certains sites protègent leurs pages avec Cloudflare ou une vérification similaire
que le navigateur WebKit intégré ne peut pas terminer. Dans ce cas, Engine désactive
le téléchargement de la page protégée : ouvre-la dans Firefox, termine la
vérification et télécharge le média depuis le site. Reviens ensuite dans Engine et
choisis **Importer un fichier** pour copier l’image ou la vidéo téléchargée dans la
bibliothèque. La session Firefox et ses cookies ne sont pas partagés avec WebKit ;
Engine ne contourne pas les contrôles du site. L’import général accepte les formats
image et vidéo pris en charge par la bibliothèque, et crée un nom distinct si un
fichier du même nom existe déjà.

Vérifications : suite unittest du moteur, matrice des commandes et erreurs
multi-écrans, persistance/rejet des valeurs invalides, cible conservée pendant une
commande asynchrone, construction GTK4 des vues. Ces tests ne valident pas tous les
contenus distants ni un moteur de scènes absent. Les modifications apparaissent
à la prochaine ouverture de l’application déjà lancée.
