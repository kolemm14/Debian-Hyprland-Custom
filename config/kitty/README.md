# Visualiseur audio Kitty

Installer avec `bash scripts/install-terminal-audio.sh`, recharger Waybar puis
ouvrir une nouvelle fenêtre Kitty. La configuration précédente est sauvegardée
sous `~/.config/kitty/audio-backup-*`.

Huit barres accompagnent le titre de l’onglet actif. Le signal provient du CAVA
de Waybar : aucun second analyseur audio n’est lancé. Waybar doit utiliser
`WaybarCava.sh`. Le relais partage au plus huit trames par seconde dans le
répertoire runtime ; Kitty vérifie une fois par seconde au silence et huit fois
par seconde pendant l’activité. Les barres disparaissent sur une trame minimale
ou après deux secondes sans données. Les sons trop faibles pour dépasser le
premier niveau CAVA sont également masqués.

Une ligne d’onglets reste réservée pour éviter tout déplacement du contenu lors
des pauses. Les petits onglets (moins de 24 colonnes) masquent le visualiseur.
Les commandes et applications plein écran gardent leur propre zone de terminal.
Le coût réel dépend du nombre de fenêtres Kitty ; aucun benchmark CPU n’est fourni.

Pour désactiver, retirer `include audio-meter.conf` de `kitty.conf`, puis ouvrir
une nouvelle fenêtre. Restaurer le `tab_bar.py` sauvegardé si nécessaire.

## Session Studio à quatre panneaux

`Ctrl+Shift+F8` (dans une nouvelle fenêtre Kitty) ouvre la session Studio.
Lancement direct : `~/.config/kitty/open-audio-dashboard.sh [fichier]`.
Le shell, Vim en lecture seule et `man kitty` occupent trois colonnes en haut ;
le spectre occupe 23 % de la hauteur sur toute la largeur en bas. La session
utilise un fond anthracite et un dégradé violet-rose. Cliquer sur un panneau
pour y travailler. `q` ferme le panneau du spectre ou le manuel.

CAVA fournit désormais 40 bandes réelles au relais, qui les regroupe en huit
barres pour Waybar et le petit indicateur Kitty. Le panneau inférieur lit les
40 valeurs partagées, sans deuxième analyseur audio. Au silence, il reste vide
et vérifie les données une fois par seconde. Il ne se replie pas, pour conserver
les dimensions du shell et de l’éditeur. La consommation CPU n’a pas été mesurée.

## Panneaux optionnels et accueil compact

Studio démarre désormais avec seulement le shell et le spectre. Cliquer sur
`[+] Ajouter un panneau` en haut à droite du spectre, puis Code, Manuel ou Shell.
On peut aussi utiliser `+`, puis `c`, `m` ou `s` lorsque le spectre a le focus.
Fermer un panneau avec le raccourci Kitty habituel `Ctrl+Maj+W`.
Le contrôle distant est accordé uniquement au processus du spectre par un
descripteur privé, sans serveur de contrôle global.

L’accueil Zsh utilise `terminal-welcome.sh` : grand logo Debian et informations
complètes. Sous 110 colonnes, le logo passe au-dessus des informations. Ce choix est fait au
lancement du shell ; un texte déjà imprimé n’est pas recalculé au redimensionnement.
Le fond reprend le thème Kitty existant et le spectre les couleurs ANSI de ce
thème, mises à jour par la synchronisation du fond d’écran.

Pour retirer un panneau, cliquer sur `[-] Retirer` dans le spectre (ou appuyer
sur `-` avec le spectre actif), puis choisir la lettre affichée par Kitty sur
le panneau à fermer. Échap annule. La fermeture utilise l’action normale de
Kitty. `Ctrl+Maj+W` ferme également le panneau actif, y compris le spectre.
Le nouveau bouton est disponible après réouverture de la session Studio.

Le menu Ajouter propose aussi `[h] HyprDebian CLI`, qui ouvre
`debian-custom-manager --cli` dans un panneau. Utiliser `+` puis `h` dans le
spectre, ou cliquer sur ce choix. Le panneau peut ensuite être retiré normalement.

## Navigation au clavier (session Studio)

- `Ctrl+Alt+Flèche` : passer au panneau voisin.
- `Ctrl+Tab` / `Ctrl+Maj+Tab` : panneau suivant / précédent.
- `Ctrl+Maj+Espace` : choisir un panneau avec sa lettre affichée par Kitty.
- `Ctrl+Maj+A` : rejoindre le spectre et ouvrir/fermer le menu Ajouter ;
  `c` = Code, `m` = Manuel, `s` = Shell, `h` = HyprDebian CLI, `Échap` = annuler.
- `Ctrl+Maj+R` : rejoindre le spectre et choisir le panneau à retirer.
- `Ctrl+Maj+W` : fermer le panneau actif.

Les raccourcis du menu nécessitent que le panneau du spectre soit encore ouvert.
Ces raccourcis sont limités à Studio et prennent effet à sa prochaine ouverture.
