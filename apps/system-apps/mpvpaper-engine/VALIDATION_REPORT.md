# Rapport de Validation — MPVpaper Engine 2 & MPVpaper Hub

**Date du rapport :** 14 novembre 2026  
**Version évaluée :** MPVpaper Engine `2.0-d3` / MPVpaper Hub intégré  
**Environnement d'exécution :** Debian GNU/Linux 13 (trixie) x86_64 / session X11 (GNOME) — *Environnement de validation sans compositeur Wayland/Hyprland actif*  
**Cible matérielle de référence :** HP EliteBook 840 G5 (Core i5/i7 8e gén., 8 Go RAM, GPU Intel UHD 620)

---

## 1. Synthèse Exécutive

L'audit technique, architectural, fonctionnel et de sécurité de l'intégration de **MPVpaper Hub** dans **MPVpaper Engine 2** a été conduit conformément aux directives de la mission.

* **Tests unitaires et d'intégration Python :** **471 passés / 471** (100% de réussite en 41.58s).
* **Tests unitaires et contrats Hub (TypeScript/Node) :** **4 suites passées / 4** (`check-recommendations.mjs`, `check-hub.mjs`, `check-local-hub.mjs`, `check-ipc.mjs`).
* **Vérification statique des types Hub :** **0 erreur** (`npx tsc --noEmit`).
* **Construction de production Hub :** **Succès** (`pnpm build`), 7 routes générées.
* **Sécurité :** Vulnérabilités de Path Traversal identifiées et neutralisées avec durcissement multi-couches. Permissions Unix vérifiées (`0600` socket, `0700` répertoire). Pont réseau hermétique lié strictement à `127.0.0.1`.
* **Performances :** Démarrage Engine en **~50 ms**, empreinte RAM Engine au repos de **~46 Mo** (budget < 200 Mo), latence moyenne de streaming miniature de **1.65 ms** (P95 < 2.2 ms).

> [!WARNING]
> **Validation partielle sous réserve de session Wayland réelle :**
> L'environnement d'exécution actuel est une session X11/GNOME où les variables `WAYLAND_DISPLAY` et `HYPRLAND_INSTANCE_SIGNATURE` sont absentes. Les tests nécessitant un affichage réel de fond d'écran via `mpvpaper` et l'affichage de l'overlay HUD Wayland (layer-shell) sont **bloqués par l'environnement** et devront être validés lors d'une session Hyprland effective.

---

## 2. Matrice des Tests & Résultats

### 2.1. Tests de Sécurité

| Test | Cible | Statut | Preuve / Observation |
|---|---|---|---|
| `test_unix_socket_permissions` | Socket Unix IPC | ✅ **RÉUSSI** | Socket : `0600` (`srw-------`), Dossier parent : `0700` (`drwx------`). Isolation stricte au compte UID 1000. |
| `test_ipc_relay_not_exposed_to_network` | Pont HTTP loopback | ✅ **RÉUSSI** | Écoute exclusive sur `127.0.0.1:48199`. Inaccessible depuis les interfaces externes. |
| `test_security_path_traversal_blocked` | Endpoints `/media` et `/api/media` | ✅ **RÉUSSI** | Rejet systématique (HTTP 403) de `../../../../etc/passwd`, `/etc/shadow`, `/var/log/syslog`, `~/.ssh/id_rsa`. |
| `test_security_disallowed_extensions_blocked` | Filtrage des extensions | ✅ **RÉUSSI** | Rejet immédiat (HTTP 403) des scripts et binaires (`.sh`, `.exe`, `.py`). Extensions autorisées : `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.svg`, `.bmp`. |
| `test_security_valid_thumbnail_allowed` | Accès fichier média légitime | ✅ **RÉUSSI** | Fichier image conforme situé sous `$HOME` servi en HTTP 200 avec headers `image/jpeg` et `Cache-Control`. |
| `test_security_forbidden_rpc_method_rejected` | Contrôle d'accès RPC | ✅ **RÉUSSI** | Appel à une méthode non listée (`system.exec_bash`) rejeté avec code `unknown_method`. |

### 2.2. Tests Fonctionnels

| Fonctionnalité | Méthode / RPC | Statut | Résultat |
|---|---|---|---|
| État & Capacités | `engine.status`, `engine.capabilities` | ✅ **RÉUSSI** | Service actif, état `running`, retour des 2 sorties configurées (`HDMI-A-1`, `eDP-1`). |
| Bibliothèque locale | `library.list` | ✅ **RÉUSSI** | 20 médias réels indexés, recherche avec filtre textuel validée. |
| Favoris | `favorites.toggle`, `favorites.list` | ✅ **RÉUSSI** | Ajout et retrait vérifiés, persistance dans `state.json`. |
| Playlists | `playlists.create`, `playlists.list`, `playlists.delete` | ✅ **RÉUSSI** | Cycle de vie CRUD complet (création, consultation, suppression). |
| Recommandations | `recommendations.list` | ✅ **RÉUSSI** | Algorithme 50/50, profils de découverte opérationnels. |
| Estimation médias | `media.estimate` | ✅ **RÉUSSI** | Calcul prédictif du transcodage sans altération fichier. |
| Annulation de tâches | `task.cancel`, `task.status` | ✅ **RÉUSSI** | Suivi du statut de progression et annulation immédiate. |

### 2.3. Tests Bloqués par l'Environnement (Nécessitent Hyprland)

| Test | Raison du blocage | Comportement sous environnement actuel |
|---|---|---|
| Application de fond vidéo en direct | Absence de compositeur Wayland | `mpvpaper` échoue immédiatement avec `Cannot open Wayland display`. |
| Détection dynamique des sorties d'écran | `hyprctl` absent ou inactif | `hyprctl monitors` retourne code erreur ; Engine utilise la configuration sauvegardée (`config.py`). |
| Overlay Desktop HUD | Layer-shell Wayland indisponible | `Desktop HUD: Wayland layer-shell indisponible` loggué ; repli propre sans crash. |
| Mesure CPU pendant lecture vidéo réelle | Absence de décodage GPU / rendu Wayland | Non mesurable sans surface Wayland active. |

---

## 3. Mesures de Performances

Benchmarks exécutés sur Debian 13 (machine hôte) :

| Métrique | Mesure observée | Seuil admissible (Cible 8 Go RAM) | Verdict |
|---|---|---|---|
| **Temps de démarrage Engine (service pur)** | **49.84 ms** | < 2 000 ms |  **Conforme** (40x plus rapide que le seuil) |
| **Temps de démarrage complet (spawn process)** | **511.50 ms** | < 1 500 ms |  **Conforme** |
| **Empreinte mémoire RAM Engine (RSS au repos)** | **46.02 Mo** | < 200 Mo |  **Conforme** (Très léger, idéal pour 8 Go) |
| **Utilisation CPU Engine au repos** | **0.50 %** | < 5.0 % |  **Conforme** (Impact négligeable) |
| **Latence streaming vignette (Moyenne)** | **1.65 ms** | < 50 ms |  **Conforme** (Instantané) |
| **Latence streaming vignette (P95)** | **2.15 ms** | < 100 ms |  **Conforme** |
| **Compilation TypeScript Hub (`tsc`)** | **7.8 s / 0 erreur** | 0 erreur |  **Conforme** |
| **Suite de tests Engine (471 tests)** | **41.58 s** | 100% pass |  **Conforme** |

---

## 4. Vulnérabilités Identifiées & Correctifs Appliqués

### 4.1. Vulnérabilité de Traversée de Chemin (Path Traversal) sur le Relais HTTP
* **Fichier :** `apps/system-apps/mpvpaper-engine/mpvpaper_engine/service.py`
* **Problème :** Le gestionnaire de streaming de miniatures `_LoopbackHTTPHandler.do_GET()` décodait l'URL sans vérifier préalablement les segments relatifs `..` avant résolution `realpath`, permettant potentiellement de contourner les racines autorisées si un lien symbolique existait.
* **Correctif appliqué :**
  1. Rejet strict des chemins relatifs et de tout segment `".." in Path(target).parts` avant résolution canonique.
  2. Résolution stricte par `os.path.realpath()`.
  3. Vérification de confinement sur les seules racines autorisées : `Path.home()`, `/tmp`, `$XDG_RUNTIME_DIR`.
  4. Liste blanche d'extensions d'images stricte : `.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, `.svg`, `.bmp`.

### 4.2. Filtrage Renforcé Côté Hub (`/api/media`)
* **Fichier :** `apps/system-apps/mpvpaper-engine/hub/app/api/media/route.ts`
* **Problème :** Les entrées utilisateurs n'étaient pas filtrées avant relais vers le moteur.
* **Correctif appliqué :** Rejet immédiat des octets nuls, retours chariots, séquences `..`, chemins système sensibles (`/etc`, `/proc`, `/sys`, `/dev`, `/root`) et extensions non autorisées.

### 4.3. Gestion du Repli Réseau IPC Hub ↔ Engine
* **Fichier :** `apps/system-apps/mpvpaper-engine/hub/lib/engine-ipc-client.ts`
* **Problème :** Lorsque le moteur répondait légitimement avec une erreur métier (ex. `confirmation_required`), le client IPC considérait l'erreur comme une rupture du socket Unix et tentait un repli HTTP intempestif, écrasant le message d'erreur d'origine.
* **Correctif appliqué :** Distinction nette entre les erreurs de transport (échec de connexion, `ENOENT`, `ECONNREFUSED`, sandbox Workerd) et les réponses applicatives Engine (`_isApplicationError`). Seules les ruptures de transport déclenchent le repli HTTP.

### 4.4. Proxy de Développement Vite
* **Fichier :** `apps/system-apps/mpvpaper-engine/hub/build/engine-proxy-plugin.ts`
* **Problème :** En mode développement, le sandbox de Cloudflare Workerd interdit les requêtes sortantes vers `127.0.0.1`.
* **Correctif appliqué :** Création d'un plugin Vite interceptant `/api/engine` et `/api/media` au niveau du middleware Node.js avant le passage à Workerd, garantissant la communication fluide en mode développement local.

---

## 5. Procédure de Reproduction des Tests

### 5.1. Exécution de la Suite d'Audit Complète (Python)
```bash
cd ~/Debian-Hyprland-Custom/apps/system-apps/mpvpaper-engine
pytest -q tests/test_validation_audit.py
```
*Résultat attendu :* `14 passed in ~3s`.

### 5.2. Exécution de la Suite Complète MPVpaper Engine
```bash
cd ~/Debian-Hyprland-Custom/apps/system-apps/mpvpaper-engine
pytest -q
```
*Résultat attendu :* `471 passed in ~42s`.

### 5.3. Exécution des Tests MPVpaper Hub
```bash
cd ~/Debian-Hyprland-Custom/apps/system-apps/mpvpaper-engine/hub
pnpm test
```
*Résultat attendu :* Les 4 sous-suites affichent un statut de succès.

### 5.4. Vérification Statique TypeScript & Build Production
```bash
cd ~/Debian-Hyprland-Custom/apps/system-apps/mpvpaper-engine/hub
npx tsc --noEmit
pnpm build
```
*Résultat attendu :* 0 erreur de typage et génération des 7 routes de production.

### 5.5. Test Manuel des Endpoints de Sécurité & Communication
```bash
# Vérification du statut Engine via le Hub
curl -s -X POST "http://127.0.0.1:5173/api/engine" \
  -H "Content-Type: application/json" \
  -d '{"method":"engine.status","params":{}}' | python3 -m json.tool

# Test de tentative de Path Traversal (doit retourner HTTP 403)
curl -s -I "http://127.0.0.1:5173/api/media?path=/etc/shadow"

# Test de tentative de fichier exécutable (doit retourner HTTP 403)
curl -s -I "http://127.0.0.1:5173/api/media?path=/home/mouhamet/script.sh"
```

---

## 6. Conclusion & Recommandations

L'intégration logicielle et architecturale de MPVpaper Hub au sein de MPVpaper Engine 2 est **validée et pérenne sur le plan applicatif, sécuritaire et réseau**.

Pour finaliser la validation sur machine physique cible :
1. Se connecter dans une session **Hyprland** native.
2. Lancer `mpvpaper-engine-service.py` via systemd ou en tâche de fond utilisateur.
3. Vérifier que la sélection d'un fond d'écran vidéo dans MPVpaper Hub déclenche le rendu visuel sans artefact ni surconsommation CPU (décodage matériel `vaapi`).
