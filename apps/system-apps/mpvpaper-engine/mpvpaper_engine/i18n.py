"""Small, dependency-free UI translation layer for MPVpaper Engine."""

from __future__ import annotations

import locale
import os
import re


LANGUAGES = {
    "system": "System language",
    "fr": "Français",
    "en": "English",
}

_EN = {
    "Bibliothèque": "Library", "Live · vidéos": "Live · Videos",
    "Images": "Images", "Scènes · moteur externe": "Scenes · External Engine",
    "Découvrir": "Discover", "Favoris": "Favorites", "Playlists": "Playlists",
    "Récents": "Recent", "Corbeille": "Trash", "Écrans": "Displays",
    "Réglages": "Settings", "Rechercher": "Search", "Tous les médias": "All media",
    "Live · fonds vidéo": "Live · Video Wallpapers",
    "Scènes · linux-wallpaperengine requis": "Scenes · linux-wallpaperengine required",
    "Projets Web": "Web Projects", "Votre bibliothèque": "Your library",
    "Vos favoris": "Your favorites", "Afficher ou masquer la navigation": "Show or hide navigation",
    "Afficher ou masquer l’inspecteur": "Show or hide inspector", "Actualiser": "Refresh",
    "Filtrer les types de fonds et projets": "Filter wallpaper and project types",
    "Actif : aucun fond détecté": "Active: no wallpaper detected",
    "Réglages": "Settings", "Cache, téléchargement, thème, automatisation et options avancées.": "Cache, downloads, theme, automation, and advanced options.",
    "Langue": "Language", "Redémarrez l’application pour appliquer la langue choisie.": "Restart the application to apply the selected language.",
    "Intégration GNOME Wayland d’Engine": "Engine GNOME Wayland integration",
    "Dépendances système": "System dependencies",
    "Vérifier les dépendances manquantes": "Check for missing dependencies",
    "Cache : calcul à la demande": "Cache: calculated on demand",
    "Mesurer le cache": "Measure cache", "Téléchargeur YouTube": "YouTube downloader",
    "Diagnostic à la demande": "On-demand diagnostics",
    "Diagnostiquer le téléchargeur": "Diagnose downloader",
    "Installer et activer l’intégration Engine": "Install and enable Engine integration",
    "Désactivé": "Disabled", "À l’application": "On apply", "Toujours": "Always",
    "Tous les écrans (*)": "All displays (*)", "Appliquer": "Apply", "Annuler": "Cancel",
    "Arrêter": "Stop", "Pause": "Pause", "Reprendre": "Resume",
    "Restaurer": "Restore", "Importer": "Import", "Télécharger": "Download",
    "Ajouter": "Add", "Créer": "Create", "Supprimer ce fond d’écran ?": "Delete this wallpaper?",
    "Volume": "Volume", "Vitesse": "Speed", "Boucle": "Loop", "Muet": "Muted",
    "Image": "Image", "Vidéo": "Video", "Web": "Web", "Auto": "Auto",
    "Qualité": "Quality", "Écran": "Display", "Modèle visuel": "Visual model",
    "Opacité": "Opacity", "Format de date": "Date format", "Heure sur 24 h": "24-hour clock",
    "Position X": "Position X", "Position Y": "Position Y", "Échelle": "Scale",
    "Username": "Username", "Couleurs fixes personnalisées": "Custom fixed colors",
    "Palette du bureau": "Desktop palette", "Synchronisation du thème": "Theme sync",
    "Desktop HUD Editor": "Desktop HUD editor", "Ouvrir l’éditeur HUD": "Open HUD editor",
    "Écran de veille": "Screensaver", "Écran de verrouillage": "Lock screen",
    "Bureau": "Desktop", "Sélectionnez au moins une destination : Bureau, Veille ou Verrouillage.": "Select at least one destination: Desktop, Screensaver, or Lock screen.",
    "Bibliothèque": "Library", "Ajouter à la bibliothèque": "Add to library",
    "Mettre à la corbeille": "Move to trash", "Actualiser les écrans": "Refresh displays",
    "Aucun moniteur détecté.": "No displays detected.", "Ouvrir dans Firefox": "Open in Firefox",
    "Ouvrir sur YouTube": "Open on YouTube", "Ouvrir dans Steam": "Open in Steam",
    "Pour vous": "For you", "Sources utilisées": "Sources used",
    "Rechercher de nouveaux fonds…": "Searching for new wallpapers…",
    "Aucune élévation Polkit utilisable n’a été détectée. Commande suggérée (à exécuter vous-même) : ": "No usable Polkit elevation was detected. Suggested command (run manually): ",
    "Environnement privé": "Private environment", "Installation indisponible : ": "Installation unavailable: ",
    "Erreur : ": "Error: ", "Impossible d’ouvrir Steam : ": "Could not open Steam: ",
    "Impossible d’ouvrir YouTube : ": "Could not open YouTube: ",
    "Téléchargement impossible : ": "Download failed: ", "Import impossible : ": "Import failed: ",
    "Détection impossible : ": "Detection failed: ", "Enregistrement impossible : ": "Could not save: ",
    "Dépendances système": "System dependencies", "Pour vous": "For you",
    "Langue du système": "System language",
    "Redémarrez l’application pour appliquer le changement.": "Restart the application to apply the change.",
    "Langue enregistrée. Redémarrez l’application pour appliquer le changement.": "Language saved. Restart the application to apply the change.",
    "AUTO · Détection matérielle": "AUTO · Hardware detection",
    "Activer l’intégration Engine dans GNOME ?": "Enable Engine integration in GNOME?",
    "Adresse de source refusée": "Source address was rejected",
    "Affichez d’abord les informations de la vidéo YouTube.": "Load the YouTube video information first.",
    "Aimé ♥ · les suggestions ont été adaptées": "Liked ♥ · suggestions updated",
    "Aimé ♥ · suggestions adaptées": "Liked ♥ · suggestions updated",
    "Ajouter cette page à Pour vous": "Add this page to For you",
    "Ajouter à la première playlist": "Add to the first playlist",
    "Annulation du téléchargement…": "Cancelling download…",
    "Aperçu annulé.": "Preview cancelled.",
    "Aperçu temporaire — Appliquer pour enregistrer.": "Temporary preview — Apply to save.",
    "Attente annulée. Le téléchargement dans Steam continue.": "Wait cancelled. The download continues in Steam.",
    "Aucun téléchargement YouTube direct n’est proposé.": "Direct YouTube downloads are unavailable.",
    "Blocage des publicités actif": "Ad blocking is on",
    "Blocage des publicités désactivé": "Ad blocking is off",
    "Cette intégration s’installe depuis une session GNOME Wayland active.": "Install this integration from an active GNOME Wayland session.",
    "Chaîne : Inconnue": "Channel: Unknown",
    "Classe les fonds selon vos préférences locales et les sources activées.": "Rank wallpapers using your local preferences and enabled sources.",
    "Collez une URL complète avant de télécharger": "Paste a complete URL before downloading",
    "Compléter les dépendances de MPVpaper Engine ?": "Install missing MPVpaper Engine dependencies?",
    "Créez d’abord une playlist": "Create a playlist first",
    "Date numérique": "Numeric date", "Durée : indisponible via les métadonnées officielles": "Duration: unavailable from official metadata",
    "Décodage : en attente": "Decoding: pending",
    "Dépendances installées — actualisation des écrans et runtimes…": "Dependencies installed — refreshing displays and runtimes…",
    "Dépendances requises disponibles.": "Required dependencies are available.",
    "Détection des écrans…": "Detecting displays…",
    "Enregistrer les réglages de lecture": "Save playback settings",
    "Fichier autorisé (facultatif)": "Authorized file (optional)",
    "Filtrer les domaines publicitaires dans le navigateur intégré": "Filter ad domains in the built-in browser",
    "Firefox absent : navigateur par défaut utilisé": "Firefox not found: using the default browser",
    "Historique local par date et écran.": "Local history by date and display.",
    "Import du média dans la bibliothèque…": "Importing media into the library…",
    "Impossible d’accéder au dossier sélectionné.": "Could not access the selected folder.",
    "Impossible d’accéder au fichier sélectionné localement.": "Could not access the selected local file.",
    "Informations publiques chargées. La durée et la licence ne sont pas fournies par oEmbed.": "Public information loaded. oEmbed does not provide duration or license details.",
    "Je confirme être autorisé à importer ce fichier et à l’utiliser.": "I confirm that I am authorized to import and use this file.",
    "La corbeille est vide pour vos dossiers de bibliothèque.": "The trash is empty for your library folders.",
    "Le HUD dépasse l’écran : réduire l’échelle pour le voir entièrement.": "The HUD extends beyond the display. Reduce its scale to see it all.",
    "Le lien du fichier vidéo est invalide.": "The video file link is invalid.",
    "Le navigateur démarre uniquement à la demande.": "The browser starts only when requested.",
    "Le téléchargement YouTube est désactivé ; utilisez les options officielles de la plateforme.": "YouTube downloads are disabled; use the platform's official options.",
    "Lecture des métadonnées publiques YouTube…": "Reading public YouTube metadata…",
    "Lecture du fond actif sur l’écran choisi": "Play the active wallpaper on the selected display",
    "Licence ou autorisation (ex. accord du créateur)": "License or permission (for example, creator approval)",
    "Lien HTTPS direct du fichier vidéo fourni par le créateur": "Direct HTTPS link to a video file provided by its creator",
    "Mes goûts locaux": "My local preferences",
    "Mémoriser volume, muet, vitesse, boucle et performance pour les prochaines lectures": "Remember volume, mute, speed, loop, and performance for future playback",
    "Navigateur intégré prêt à explorer les sources compatibles.": "Built-in browser is ready to explore supported sources.",
    "Ouvrir le navigateur intégré": "Open built-in browser",
    "Ouvrir une source dans le navigateur intégré": "Open a source in the built-in browser",
    "Page envoyée à Firefox": "Page sent to Firefox",
    "Position alignée par snap.": "Position snapped to the grid.",
    "Profil de téléchargement : résolution maximale et codecs préférés": "Download profile: maximum resolution and preferred codecs",
    "Préférence enregistrée…": "Preference saved…",
    "Préparation de la source…": "Preparing source…",
    "Préparation du navigateur intégré…": "Preparing built-in browser…",
    "Publicités et fenêtres intrusives bloquées": "Ads and intrusive pop-ups blocked",
    "Qualité utilisée par les boutons Télécharger": "Quality used by Download buttons",
    "Réessayer avec Firefox": "Try again with Firefox",
    "Seules les adresses HTTP(S) sont autorisées": "Only HTTP(S) addresses are allowed",
    "Sites à explorer · téléchargement depuis leur page": "Sites to explore · download from their pages",
    "Steam n’a pas terminé ce projet. Vérifiez sa file de téléchargements, puis relancez l’import.": "Steam has not finished this project. Check its download queue, then try importing again.",
    "Téléchargement annulé. Le fichier partiel a été supprimé.": "Download cancelled. The partial file was removed.",
    "Téléchargement annulé. Relancez-le pour reprendre si la source autorise la reprise HTTP.": "Download cancelled. Restart it to resume if the source supports HTTP range requests.",
    "Téléchargement en cours…": "Downloading…", "Télécharger / Importer": "Download / Import",
    "Télécharger dans la bibliothèque": "Download to library",
    "Un seul téléchargement à la fois ; attendez la tâche en cours.": "Only one download can run at a time. Wait for the current task.",
    "Valeurs par défaut": "Defaults", "Vérification du téléchargeur…": "Checking downloader…",
    "Widgets indépendants du fond d’écran. Aperçu temporaire ; Appliquer pour enregistrer.": "Widgets independent of the wallpaper. Temporary preview; apply to save.",
    "Écrans du bureau actif, sans polling continu.": "Displays on the active desktop, without continuous polling.",
    "Éviter les panneaux (peut ajuster la position)": "Avoid panels (may adjust position)",
    "Actualiser la corbeille": "Refresh trash",
    "Adresse du site ou recherche Web…": "Website address or web search…",
    "Afficher les informations": "Show information",
    "Aimer et adapter les suggestions": "Like and tune suggestions",
    "Ajouter un projet local…": "Add a local project…",
    "Alignement automatique": "Automatic alignment",
    "Analyse locale des suggestions…": "Analyzing local suggestions…",
    "Anchor": "Anchor", "Annulation…": "Cancelling…",
    "Aperçu local uniquement : vérifier le service et le support HUD Wayland.": "Local preview only: check the service and Wayland HUD support.",
    "Appliquer le fond": "Apply wallpaper",
    "Auto choisit une limite selon RAM, GPU, écrans et capacités de décodage. AV1/HEVC dépend du fichier et du décodeur matériel disponible.": "Auto selects a limit based on RAM, GPU, displays, and decoding capabilities. AV1/HEVC depends on the file and available hardware decoder.",
    "BALANCED · 4–8 Gio · 720p": "BALANCED · 4–8 GiB · 720p",
    "Bloquer les pubs": "Block ads", "Chargement de la corbeille…": "Loading trash…",
    "Choisir le dossier de destination": "Choose destination folder",
    "Choisir le dossier…": "Choose folder…", "Choisir une source…": "Choose a source…",
    "Choisissez une source ou saisissez une adresse pour charger une page.": "Choose a source or enter an address to load a page.",
    "Cloudflare bloque cette page. Télécharge le média dans Firefox, puis importe-le ici.": "Cloudflare blocks this page. Download the media in Firefox, then import it here.",
    "Cloudflare bloque le navigateur intégré. Termine la vérification dans Firefox, télécharge le média, puis importe-le ici ; les cookies ne sont pas partagés.": "Cloudflare blocks the built-in browser. Complete verification in Firefox, download the media, then import it here; cookies are not shared.",
    "Collez une URL YouTube.": "Paste a YouTube URL.", "Colors": "Colors",
    "Confirmez votre autorisation avant d’importer un fichier.": "Confirm that you are authorized before importing a file.",
    "Consultez les informations publiques, puis importez un fichier fourni par le créateur ou par une source autorisée. Engine ne télécharge pas les flux YouTube.": "Review public information, then import a file provided by its creator or an authorized source. Engine does not download YouTube streams.",
    "Convertir une vidéo lourde (ex. 4K AV1) en 1080p H.264 décodée matériellement (VA-API) sans supprimer l’original": "Convert a large video (for example, 4K AV1) to 1080p H.264 with hardware decoding (VA-API), without deleting the original",
    "Créez une liste puis ajoutez-y le wallpaper sélectionné.": "Create a playlist, then add the selected wallpaper.",
    "Dans Firefox, termine la vérification, télécharge le média, puis importe le fichier ici ; les cookies ne sont pas partagés.": "Complete verification in Firefox, download the media, then import it here; cookies are not shared.",
    "Dans le navigateur ouvert, termine la vérification, télécharge le média, puis importe le fichier ici.": "In the open browser, complete verification, download the media, then import it here.",
    "Date textuelle": "Text date", "Desktop HUD": "Desktop HUD",
    "Diagnostic runtime…": "Runtime diagnostics…", "Dossier du projet Wallpaper Engine": "Wallpaper Engine project folder",
    "Dédicace : Rain Clock GNOME — Hugo Santos (@hugo-sants)": "Credit: Rain Clock GNOME — Hugo Santos (@hugo-sants)",
    "Dépendances requises manquantes — choisissez l’installation pour activer les fonctions concernées.": "Required dependencies are missing — choose installation to enable the related features.",
    "ECO · 2–4 Gio · 480p–720p": "ECO · 2–4 GiB · 480p–720p",
    "Engine installera son extension utilisateur dans ~/.local/share/gnome-shell/extensions et demandera à GNOME de l’activer. Elle place le lecteur MPV Engine dans le fond du Shell. Aucun fichier d’extension existant ne sera remplacé. Cette intégration utilise des API internes de GNOME Shell et peut nécessiter une reconnexion après mise à jour de GNOME.": "Engine will install its user extension in ~/.local/share/gnome-shell/extensions and ask GNOME to enable it. The extension places the Engine MPV player behind the Shell. Existing extension files will not be replaced. This integration uses internal GNOME Shell APIs and may require signing in again after a GNOME update.",
    "Extension Engine activée. Actualisez les écrans; une reconnexion GNOME peut être requise.": "Engine extension enabled. Refresh displays; signing in to GNOME again may be required.",
    "Fichier reçu, mais il n’a pas pu être retrouvé dans la bibliothèque.": "File received, but it could not be found in the library.",
    "Fonds supprimés de la bibliothèque. Restaurez-les pour les récupérer.": "Wallpapers removed from the library. Restore them to recover the files.",
    "Français": "French", "Horloge et textes indépendants de la lecture du fond d’écran. Les réglages sont réunis dans un seul éditeur.": "Clock and text widgets independent of wallpaper playback. Configure them in one editor.",
    "Import du fichier vidéo autorisé dans la bibliothèque…": "Importing authorized video file into the library…",
    "Importer dans la bibliothèque un média téléchargé dans Firefox.": "Import media downloaded in Firefox into the library.",
    "Importer le fichier vidéo autorisé": "Import authorized video file",
    "Importer un fichier": "Import a file", "Importer un média téléchargé dans Firefox": "Import media downloaded in Firefox",
    "Indiquez la licence ou l’autorisation du créateur.": "Enter the license or permission from the creator.",
    "Inspecteur": "Inspector", "Installation de l’extension Engine en cours…": "Installing Engine extension…",
    "Installation des dépendances en cours… Confirmez la demande Polkit.": "Installing dependencies… Confirm the Polkit prompt.",
    "Le lien doit être HTTPS, pointer directement vers un fichier vidéo fourni par le créateur et ne pas être une URL YouTube.": "The link must use HTTPS and point directly to a video file provided by its creator. YouTube URLs are not accepted.",
    "Licence / autorisation": "License / permission", "Marge (pixels logiques)": "Margin (logical pixels)",
    "Mettre à jour": "Update", "Mettre à la corbeille…": "Move to trash…",
    "Moins": "Dislike", "Moins de fonds comme celui-ci": "Fewer wallpapers like this",
    "Navigation": "Navigation", "Nom de la playlist": "Playlist name", "Nombre": "Count",
    "Nouvel essai avec la session Firefox…": "Retrying with the Firefox session…",
    "Optimiser en 1080p H.264": "Optimize to 1080p H.264",
    "Ouvrez la fiche d’un fond Steam Workshop.": "Open a Steam Workshop wallpaper details page.",
    "PERFORMANCE · 8–16 Gio · 1080p–1440p": "PERFORMANCE · 8–16 GiB · 1080p–1440p",
    "Presets": "Presets", "Préparation du navigateur et du bloqueur…": "Preparing browser and ad blocker…",
    "Recherche de nouveaux fonds…": "Searching for new wallpapers…", "Réglages globaux (*)": "Global settings (*)",
    "Scènes": "Scenes",
    "Sous GNOME, la veille utilise le délai d’inactivité et l’image fixe de l’écran de verrouillage; GNOME ne propose pas de fond animé distinct pour la veille.": "On GNOME, the screensaver uses the idle timeout and the lock screen's static image; GNOME does not provide a separate animated screensaver wallpaper.",
    "Sélectionnez un wallpaper": "Select a wallpaper", "Titre : Inconnu": "Title: Unknown",
    "Tous les fonds de ces sources ont déjà été affichés. Active d’autres sources ou modifie les filtres.": "All wallpapers from these sources have already been shown. Enable more sources or change the filters.",
    "Télécharge le média dans Firefox, puis importe le fichier ici.": "Download the media in Firefox, then import the file here.",
    "Téléchargement du fichier direct fourni par le créateur…": "Downloading the direct file provided by its creator…",
    "ULTRA · 16 Gio+ · 4K si décodage matériel disponible": "ULTRA · 16 GiB+ · 4K when hardware decoding is available",
    "URL YouTube": "YouTube URL", "Un seul téléchargement à la fois ; attends la fin de la tâche en cours.": "Only one download can run at a time. Wait for the current task to finish.",
    "Un seul téléchargement à la fois ; attends la fin du téléchargement en cours.": "Only one download can run at a time. Wait for the current download to finish.",
    "Un seul téléchargement à la fois ; attends la tâche en cours.": "Only one download can run at a time. Wait for the current task.",
    "Utiliser Firefox si le site bloque le navigateur intégré (Cloudflare, connexion, vérification).": "Use Firefox if the site blocks the built-in browser (Cloudflare, sign-in, verification).",
    "Utiliser temporairement la session Firefox": "Use Firefox session temporarily", "Voir": "View",
    "Votre préférence améliore les prochains résultats…": "Your preference improves future results…",
    "WalPE ne permet pas encore de choisir le mode de cadrage depuis Engine.": "Engine cannot yet select the fit mode for WalPE.",
    "YouTube": "YouTube", "https://www.youtube.com/watch?v=…": "https://www.youtube.com/watch?v=…",
    "↓ Télécharger": "↓ Download", "☆ Favori": "☆ Favorite", "♥ Aimer": "♥ Like",
    "ムハメト・ケベ": "Mouhamet Kebe",
    "Engine utilise MPV avec une extension GNOME dédiée pour placer le rendu derrière le bureau.": "Engine uses a dedicated GNOME extension to place MPV rendering behind the desktop.",
}


def normalize_language(value: str | None) -> str:
    value = (value or "system").strip().lower().replace("_", "-")
    if value == "system":
        value = (os.environ.get("LANGUAGE") or os.environ.get("LC_ALL")
                 or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or "")
        if not value:
            try:
                value = locale.getlocale()[0] or ""
            except (ValueError, TypeError):
                value = ""
        value = value.split(":", 1)[0].split(".", 1)[0].split("@", 1)[0].lower().replace("_", "-")
    return "fr" if value.startswith("fr") else "en"


_active_language = normalize_language("system")
_EN_PREFIXES = (
    ("Créateur : ", "Creator: "),
    ("J’aime à l’import : ", "Likes when imported: "),
    ("Licence / autorisation : ", "License / permission: "),
    ("Source : ", "Source: "),
    ("Ajouté : ", "Added: "),
    ("Chaîne : ", "Channel: "),
    ("Type : ", "Type: "),
    ("Moteur : ", "Runtime: "),
    ("Runtime : ", "Runtime: "),
    ("Compatibilité : ", "Compatibility: "),
    ("Prêt : ", "Ready: "),
    ("Auto : ", "Auto: "),
    ("Téléchargement en cours · qualité ", "Downloading · quality "),
    ("Téléchargement en cours → ", "Downloading → "),
    ("Téléchargement → ", "Download → "),
    ("Téléchargement · ", "Download · "),
    ("Téléchargement : ", "Download: "),
    ("Téléchargé et importé dans ", "Downloaded and imported to "),
    ("Aucune élévation Polkit utilisable n’a été détectée. Commande suggérée (à exécuter vous-même) : ", "No usable Polkit elevation was detected. Suggested command (run manually): "),
    ("Informations chargées. ", "Information loaded. "),
    ("Le navigateur intégré n’a pas pu charger la page : ", "The built-in browser could not load the page: "),
    ("Installation de l’intégration GNOME impossible : ", "Could not install GNOME integration: "),
    ("Extension copiée dans ", "Extension copied to "),
    ("Polices absentes (", "Fonts missing ("),
    ("Position ajustée pour les panneaux : ", "Position adjusted for panels: "),
    ("Échec du téléchargement : ", "Download failed: "),
    ("Vérification des dépendances impossible : ", "Could not check dependencies: "),
    ("Dépendances requises disponibles. Options facultatives absentes : ", "Required dependencies are available. Optional dependencies missing: "),
    ("Certaines dépendances requises restent absentes : ", "Some required dependencies are still missing: "),
    ("Téléchargement impossible : ", "Download failed: "),
    ("Échec du téléchargement : ", "Download failed: "),
    ("Téléchargement en cours → ", "Downloading → "),
    ("Téléchargement vers ", "Downloading to "),
    ("Téléchargement de « ", "Downloading ‘"),
    ("Installation de l’intégration GNOME impossible : ", "Could not install GNOME integration: "),
    ("Installation refusée ou échouée : ", "Installation was declined or failed: "),
    ("Impossible d’ouvrir YouTube : ", "Could not open YouTube: "),
    ("Impossible d’ouvrir Steam : ", "Could not open Steam: "),
    ("Impossible d’aimer cette page : ", "Could not like this page: "),
    ("Échec avec Firefox : ", "Firefox failed: "),
    ("Import impossible : ", "Import failed: "),
    ("Enregistrement impossible : ", "Could not save: "),
    ("Détection impossible : ", "Detection failed: "),
    ("Détection matérielle indisponible : ", "Hardware detection unavailable: "),
    ("Nouvelle vérification impossible : ", "Could not check again: "),
    ("Aucun écran compatible détecté sur ", "No compatible display detected on "),
    ("Aucun moteur Engine n’est configuré pour ", "No Engine runtime is configured for "),
    ("Extension copiée dans ", "Extension copied to "),
    ("Bloqueur réseau indisponible : ", "Network blocker unavailable: "),
    ("Dépendances manquantes :\n", "Missing dependencies:\n"),
    ("Ajouté à la bibliothèque : ", "Added to library: "),
    ("Ajouté à la playlist ", "Added to playlist "),
    ("Importé depuis Steam : ", "Imported from Steam: "),
    ("Importé : ", "Imported: "),
    ("Enregistré dans ", "Saved to "),
)


def set_language(language: str | None) -> str:
    """Select a supported language, falling back to the OS language."""
    global _active_language
    if language not in {"system", "fr", "en"}:
        language = "system"
    _active_language = normalize_language(language)
    return _active_language


def get_language() -> str:
    return _active_language


def tr(message: str) -> str:
    """Translate a UI message; unknown strings remain readable in source language."""
    if _active_language == "fr":
        return message
    translated = _EN.get(message)
    if translated is not None:
        return translated
    patterns = (
        (r"^(\d+) résultats · (\d+) source\(s\) active\(s\)$", r"\1 results · \2 active source(s)"),
        (r"^(\d+) élément\(s\) dans la corbeille\.$", r"\1 item(s) in trash."),
        (r"^(\d+) élément\(s\) · (.+)$", r"\1 item(s) · \2"),
        (r"^(\d+) média\(s\)$", r"\1 media item(s)"),
        (r"^(\d+) écran\(s\) détecté\(s\) — (.+)\.$", r"\1 display(s) detected — \2."),
        (r"^Steam #(\d+) : (.+)$", r"Steam #\1: \2"),
    )
    for pattern, replacement in patterns:
        if re.match(pattern, message):
            return re.sub(pattern, replacement, message)
    for prefix, english_prefix in _EN_PREFIXES:
        if message.startswith(prefix):
            return english_prefix + message[len(prefix):]
    return message
