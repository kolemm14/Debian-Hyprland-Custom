# Aurora Workspace — intégration

> **Statut architectural (2026-12-17) :** ce document décrit l'import
> natif C++/Meson conservé pour compatibilité, pas l'architecture cible de
> Deblestia Aurora. La direction produit demandée est une évolution de Nova
> principalement en Quickshell/QML. Ne pas étendre cet import comme
> remplacement de cette direction sans décision explicite.

Aurora reprend la coquille de bureau native C++ du dépôt `pctrade/end4pC` et
l’adapte progressivement à ce monorepo. Le nom amont `end4pC++` et les chemins
internes historiques restent préservés pendant la migration afin de ne pas casser
les mises à jour ni les données utilisateur. Le code importé correspond au commit
`48a23b16b78ea95ec51f500e35285ad50b04aef6` du 7 décembre 2026; la copie clonée
`end4pC/` à la racine demeure intacte comme référence amont.

## Direction visuelle Aurora

La capture de référence fournie par l’utilisateur guide l’apparence : fond sombre,
accents rouge/cramoisi lumineux, surfaces translucides, barre supérieure en forme
d’île, widgets latéraux, dock arrondi en bas et fond d’écran vidéo ou illustré.
La palette `schemes/aurora-crimson.json` et `assets/default-config.json` posent
les accents rouges, le thème sombre, la barre îlot en haut, les widgets latéraux et
le dock bas arrondi. La capture sert de référence de composition et ne devient pas le
fond d’écran lui-même.

HyprScape est un composant Aurora et sa source applicative est maintenant dans
`hyprscape/`. Son installateur racine `install-hyprscape.sh` reste une façade de
compatibilité. Le dépôt NabyScape imbriqué reste à son emplacement historique et
hors du code migré.

## Construire sur Debian

Le code source et les interfaces de protocoles Wayland ont été importés. Le protocole
`wlr-layer-shell` et le protocole récent `ext-background-effect` sont livrés dans
`protocols/` avec leurs avis de licence (`THIRD_PARTY.md`), car ils ne sont pas tous
disponibles dans les paquets installés sur Debian 13.

```bash
meson setup build -Dapps=
ninja -C build
```

La compilation doit être validée séparément des essais en session graphique. Le
projet amont cible actuellement Hyprland 0.55 ou plus récent; la machine de migration
est en Hyprland 0.53.3. Le GUI ne doit donc pas être activé sur cette session avant
mise à niveau et vérification. L’installateur amont cible Arch Linux et Fedora; il
n’est pas lancé sur Debian et aucune dépendance système n’est installée par cette
migration.

## Origine et licence

Le shell et ses applications viennent du projet GPL-3.0 `pctrade/end4pC`. Les avis
amont et notices des composants tiers sont conservés. Les ajustements Aurora sont
documentés dans le diff de ce monorepo.
