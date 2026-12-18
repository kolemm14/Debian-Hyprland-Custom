# Audit de stabilité historique — MPVpaper Engine 2 + Hub

> **Note de statut (2026-12-18, version 1.2.0)** : le corps détaillé ci-dessous décrit un audit antérieur et n’est pas un inventaire vérifié de l’état actuel. Depuis cet audit, plusieurs composants ont changé. Sur le code de la release 1.2.0, `python3 -m unittest discover -s tests -v` a réussi (595 tests), ainsi que `compileall`, les contrôles ciblés i18n/service/KDE et le test du catalogue racine. Cette vérification automatisée ne garantit pas l’absence de bugs; l’interface n’a pas été visuellement validée sur chaque bureau, distribution, GPU et écran. Réexaminer chaque constat historique avant de le traiter comme un défaut encore présent.

> **Portée** : Audit en lecture seule de `apps/system-apps/mpvpaper-engine/` exécuté sur l'état local réel du dépôt (`feature/mpvpaper-wallpaper-site`, commit `b541fec9`).
> **Aucune modification de code ni d'installation effectuée. Aucun moteur réel ni `systemctl --user` réel lancé.**

---

## 1. État du dépôt local

- **Branche active** : `feature/mpvpaper-wallpaper-site` (`b541fec9`, `"la mise a jours"`).
- **Écart avec `main` (`7d5f8cba`)** :
  - La branche `main` contient `7d5f8cba` (`fix(mpvpaper): extraire les images WallpaperCave`) et `626f66ae` (`feat(mpvpaper): intégrer le Hub et fiabiliser les téléchargements`).
  - `feature/mpvpaper-wallpaper-site` ajoute/modifie ~227 fichiers (`+5552 / -21422`), incluant `hub/`, `scripts/{build,dev,start,stop}.sh`, `task_manager.py`, `media_optimizer.py`, `hub_import.py`, `system_integration.py`, des ajouts dans `service.py` (pont HTTP loopback, RPC `hub.v1.*`, `media.*`, `task.*`, `library.*`), ainsi que `mpvpaper-hub/`.
- **Changements non committés / index** :
  - Nombreux renommages indexés (`R config/mpvpaper-engine/... -> apps/system-apps/mpvpaper-engine/...`) et fichiers modifiés dans d'autres composants du dépôt (`config/hypr/`, `config/waybar/`, `install-*.sh`, `core/update/`).
  - Dans `apps/system-apps/mpvpaper-engine/` : l'état index/copie de travail est propre par rapport à `HEAD`, mais `config/mpvpaper-engine/` contient encore des sous-dossiers non suivis (`docs/`, `icons/`, `mpvpaper_engine/`, `__pycache__/`, `tests/`, `tools/`) et `README.md`.

---

## 2. Problèmes CONFIRMÉS (avec `fichier:ligne`)

### P0 — Critique

1. **TaskManager entièrement en mémoire, sans journal durable ni réconciliation au redémarrage**
   - `mpvpaper_engine/task_manager.py:85` : `self.tasks: dict[str, TaskRecord] = {}` stocké uniquement en RAM. Aucun fichier d'état sur disque, aucune détection de tâches interrompues ou de fichiers `.part`/`.tmp` orphelins au redémarrage de `EngineService`.

2. **File de tâches non bornée par thread bloquant sur sémaphore + threads `daemon=True`**
   - `mpvpaper_engine/task_manager.py:161-172` (`start_background`) et `349-368` (`start_optimize`) : chaque nouvelle tâche crée un `threading.Thread(..., daemon=True)` immédiat qui reste bloqué sur `with self._semaphore:` (`max_workers = 2`). En cas d'accumulation, les threads s'empilent en mémoire.

3. **`yt-dlp` bloquant, non annulable et sans progression**
   - `mpvpaper_engine/discovery_download.py:318-324` : `_yt_dlp()` appelle encore `subprocess.run(command, capture_output=True, text=True, timeout=1800, check=False)`. Aucun `Popen`, aucun `start_new_session=True`, aucun enregistrement dans `TaskManager`, aucune progression ni annulation possible, ni nettoyage garanti des `.part`.
   - `mpvpaper_download.py:350-357` : `adapt_video_to_height()` utilise aussi `subprocess.run(..., timeout=1800)` sans groupe de processus ni annulation.

4. **`EngineService.shutdown()` n'arrête pas `TaskManager` ni les processus enfants actifs**
   - `mpvpaper_engine/service.py:941-964` : `shutdown()` stoppe `_monitor_thread`, `_hud_thread`, `_http_server`, HUD et `EngineServer`, mais n'annule aucune tâche active dans `self.task_manager`, n'attend pas les workers en cours et ne tue aucun groupe de processus (`ffmpeg` / `yt-dlp`). `_theme_thread` (`service.py:840`, `daemon=True`) n'est pas non plus joint.

5. **Processus enfants sans `start_new_session=True` et arrêt sans `os.killpg`**
   - `mpvpaper_engine/task_manager.py:477-483` : `Popen(cmd, ...)` pour FFmpeg vidéo n'utilise pas `start_new_session=True`.
   - `mpvpaper_engine/task_manager.py:122-131` : `cancel_task()` appelle `process.terminate()` / `process.kill()` sur le PID seul, pas `os.killpg()`.
   - `mpvpaper_engine/task_manager.py:441` : `_execute_image_optimization()` utilise `subprocess.run(cmd, ...)` bloquant sans annulation ni groupe.
   - `mpvpaper_engine/hud_overlay.py:66, 80-85` : `self._popen(...)` lance `hud_window` sans `start_new_session=True` ; `close()` utilise `terminate()`/`kill()` simples.
   - `mpvpaper_engine/preview.py:129-130` : lance avec `start_new_session=True` (ligne 81), mais `close()` appelle uniquement `process.terminate()` sans `wait()` ni `os.killpg` ni `kill()` de secours.

### P1 — Important

6. **Pont HTTP loopback (`127.0.0.1:48199`) non authentifié et fuite de socket TCP à l'arrêt**
   - `mpvpaper_engine/service.py:131-156` (`_LoopbackHTTPHandler.do_POST` sur `/rpc`) : **aucun jeton d'authentification**, **aucune vérification `Host` ou `Origin`**. Tout script exécuté dans un navigateur local peut invoquer n'importe quelle méthode RPC mutatrice exposée (`play`, `stop`, `library.delete`, `media.optimize`, `hub.v1.download`, `hub.v1.download.start`, `hub.v1.apply`, `configure_hud`, `save_playback_settings`).
   - `mpvpaper_engine/hub/scripts/local-hub-server.mjs:100-104` : le proxy Node transmet directement `POST /api/engine` vers `127.0.0.1:48199/rpc` sans vérifier `Origin`/`Host` (seule la route Vinext `hub/app/api/engine/route.ts:5-11` vérifie `Origin`).
   - `mpvpaper_engine/service.py:136` : `int(self.headers.get("Content-Length", 0))` ne gère ni les valeurs non numériques ni les valeurs négatives.
   - `mpvpaper_engine/service.py:98-99, 115-123` (`GET /media`) : lit tout le fichier en mémoire via `f.read()` sans limite de taille ni streaming, et inclut `/tmp` et `XDG_RUNTIME_DIR` dans `allowed_roots`.
   - `mpvpaper_engine/service.py:951-957` : `shutdown()` appelle `self._http_server.shutdown()` **sans `server_close()`** ni `join()` de `_http_thread`. Résultat observé lors de `unittest discover` : les tests successifs de `test_service.py` échouent à binder 48199 (`Could not start loopback HTTP bridge on port 48199: [Errno 98] Address already in use`).
   - `mpvpaper_engine/service.py:184, 816-819` : port fixe `48199` sans repli ni fichier de découverte si déjà occupé.

7. **Démarrages concurrents et fermeture GUI incohérents**
   - `mpvpaper_engine/gui.py:663-671` : le repli pour lancer `mpvpaper-engine-service.py` teste `not socket_path.exists() or not socket_path.is_socket()` (existence de fichier, **pas connexion réelle au socket**). Un socket obsolète bloque ce démarrage ; inversement `gui_backend.py:338-341` lance `systemctl --user start mpvpaper-engine.service`, créant deux propriétaires possibles du service.
   - `mpvpaper_engine/gui.py:2525-2538` : `_close()` tue `self._engine_service_process` par `killpg`, même si le service exécute encore des tâches en arrière-plan.
   - `mpvpaper_engine/gui.py:2502-2504, 2549` : `_close()` passe `download_in_progress = False` et ferme `download_tasks` sans déclencher `self._download_cancel_event.set()` ni `self._download_cancel_callback()`.

8. **Erreurs `systemd` et pannes d'unités peu reflétées**
   - `mpvpaper_engine/systemd.py:85-86` : `stop_output` utilise `check=False` (erreurs silencieuses).
   - `mpvpaper_engine/systemd.py:91-98` : `unit_status` renvoie `"unknown"` sans diagnostic si la sortie diffère des 5 états attendus.
   - `mpvpaper_engine/runtimes/runtime_manager.py:192-196` & `service.py:858-863` : si une unité systemd passe à `failed` après démarrage, `details()` (`systemd.py:100-109`) ne remplit pas `reason`, laissant `last_error=None`.

9. **Test cassé dans le dépôt local**
   - `tests/test_library.py:37-45` : `test_scan_discovers_scene_projects_in_managed_scenes_folder` référence `self.paths` et `self.library` qui ne sont jamais initialisés dans `LibraryTests` → `AttributeError`.

10. **Usage résiduel de `pkill` par nom**
    - `mpvpaper_engine/wallpaper_providers.py:10-11` (`pkill -f WallpaperAutoChange.sh`, `pkill -x swww-daemon`).
    - `mpvpaper-enginectl.py:224-225, 451` (`pkill -f WallpaperAutoChange.sh`, `pkill -x swww-daemon`, `pkill -x mpvpaper`).

---

## 3. Hypothèses INFIRMÉES

- **Détection d'instance dans `EngineServer.start()` (`ipc.py:150-157`)** : contrairement au soupçon initial, `EngineServer.start()` vérifie déjà `_socket_is_live(socket_path)` par `connect()` Unix réel et supprime un socket obsolète avant de binder. (Le défaut reste dans `gui.py:663` uniquement.)
- **Téléchargement direct sans annulation (`discovery_download.py:220-302`)** : `_direct()` supporte déjà `cancel_event`, `progress_callback`, `phase_callback`, `cancel_callback`, l'écriture dans `.part` et `os.replace()`. Seul `_yt_dlp()` (`304-343`) n'est pas migré.
- **Processus Hub/Service GUI sans groupe (`gui.py:666-705, 2509-2538`)** : `gui.py` lance déjà `_engine_service_process` et `_hub_process` avec `start_new_session=True` et les arrête via `os.killpg` dans `_close()`. `scripts/stop.sh:21-25` vérifie également `/proc/$hub_pid/cmdline` avant `kill -TERM`.
- **Presence de `shell=True`** : 0 occurrence dans `mpvpaper_engine/`, `*.py`, `mpvpaper-engine-*` et `scripts/`.
- **Corruption concurrente de la base de préchargement (`mpvpaper-engine.py:836-885`)** : `prefetch_suggestions()` utilise déjà `fcntl.flock(..., fcntl.LOCK_EX)` sur `SOURCE_FRONTIER_LOCK`. Un appel parallèle (timer 5 min + `do_shutdown()` ligne 2716) ne corrompt donc pas le fichier, mais peut bloquer en file d'attente si le réseau est lent.
- **Vérification Origin dans Vinext et non-retry HTTP après timeout Unix** : `hub/app/api/engine/route.ts:5-11` rejette déjà les origines étrangères (`403`), et `hub/lib/engine-ipc-client.ts:127-130` empêche bien le repli HTTP après un `timeout` ou une erreur applicative Unix.

---

## 4. Hypothèses NON VÉRIFIABLES sans exécution réelle

- Comportement réel sur **Debian 13 + Hyprland + Wayland** : `mpvpaper`, `linux-wallpaperengine`, `systemd-run --user` (unités transitoires), reconnexion d'écrans (hotplug `.socket2.sock`), `hyprlock` / `hypridle`, consommation RAM/CPU sur plusieurs heures.
- Comportement réel d'un téléchargement `yt-dlp` ou d'une conversion `ffmpeg` annulés en cours de flux (`ps`, descripteurs ouverts, nettoyage réel).
- Démarrage complet de `scripts/start.sh` / `local-hub-server.mjs` + Wrangler contre le vrai `mpvpaper-engine.service`.

---

## 5. Tests et vérifications exécutés (lecture seule)

| Vérification | Commande | Type | Résultat | Détail |
|---|---|---|---|---|
| Compilation Python | `python3 -m compileall -q mpvpaper_engine` | Statique | **PASS** (code 0) | Aucune erreur de syntaxe. |
| Suite `unittest` Python | `python3 -m unittest discover -s tests` | **Simulé** | **FAIL** (code 1) | **498 tests exécutés en 47,701 s, 1 erreur** (`tests/test_library.py:38`, `AttributeError: 'LibraryTests' object has no attribute 'paths'`). Note : `test_validation_audit.py` n'hérite pas de `unittest.TestCase` (réservé à `pytest`, touche le vrai runtime si exécuté hors sandbox) et n'a donc pas été exécuté par `unittest`. |
| Tests Hub Node | `cd hub && npm test` | **Simulé** | **PASS** (code 0) | `node_modules` déjà présents (`Node v24.21.0`). Les 4 scripts (`check-recommendations.mjs`, `check-hub.mjs`, `check-local-hub.mjs`, `check-ipc.mjs`) passent sur D1 en mémoire / mocks / socket temporaire. |
| TypeScript Hub | `cd hub && ./node_modules/.bin/tsc --noEmit` | Statique | **PASS** (code 0) | Aucune erreur TS. |

### Audit des fichiers de tests (`52` fichiers `test_*.py`)
- `test_library.py`, `test_service.py`, `test_ipc.py`, `test_ipc_tasks.py`, `test_task_manager.py`, `test_media_optimizer.py`, `test_discovery_download.py`, `test_downloads.py`, `test_hub_download.py`, `test_hub_service_rpc.py`, `test_hub_runtime.py`, `test_runtime_session.py`, `test_runtimes.py`, `test_systemd.py`, `test_gui_backend.py`, `test_preview.py`, etc. : **unitaires / simulés** (environnements temporaires, mocks de `systemd`/`urlopen`/`subprocess`).
- **Alerte sécurité test** : `tests/test_validation_audit.py` (pytest) et `tests/benchmark_live_stack.py` (script) ciblent `EnginePaths.from_environment()` et le port réel `48199` / `/tmp/` sans isolation systématique — à ne pas lancer sans précaution sur une session active.

---

## 6. Points d'entrée : canonique / compatibilité / historique

| Élément | Fichier | Rôle actuel | Observations |
|---|---|---|---|
| **Canonique GUI v2** | `mpvpaper-engine-v2.py` → `mpvpaper_engine/gui.py` | Interface GTK4 v2 | Cible par défaut de `mpvpaper-engine-launcher`. |
| **Canonique Service** | `mpvpaper-engine-service.py` → `mpvpaper_engine/service.py` | Service de session + IPC Unix + pont HTTP | Lancé par `mpvpaper-engine.service` (`systemd --user`). |
| **Routeur CLI / launcher** | `mpvpaper-engine-launcher` | Aiguillage compatibilité / v2 | `--colors`, `--prefetch*`, `--legacy` → `mpvpaper-engine.py` ; sinon → `-v2.py`. |
| **CLI contrôle** | `mpvpaper-enginectl.py` | Contrôle IPC / CLI / `mpvp://` | `hub-download` appelle `hub_import.import_hub_wallpaper` (synchrone, hors `TaskManager`). |
| **Compatibilité / Legacy** | `mpvpaper-engine.py` | Ancienne UI GTK + `--prefetch*` + `--colors` | Référencé comme `app_entry` dans `manifest.yaml:8` et pour `--colors` dans `MPVpaperEngine.desktop:16` ainsi que par `mpvpaper-engine-prefetch.service:7`. |
| **Raccourcis bureau** | `io.github.kebemouhamet08.MPVpaperEngine.desktop`, `...Hub.desktop` | Lanceurs bureau & URI `mpvp://` | `.desktop` principal indique `StartupWMClass=...V2` mais `manifest.yaml` pointe encore `app_entry` vers `mpvpaper-engine.py`. |
| **Scripts Hub** | `scripts/{dev,build,start,stop}.sh` | Pilotage local du Hub | `dev.sh` et `start.sh` exigent `systemctl --user is-active mpvpaper-engine.service`. |
| **Copie historique** | `config/mpvpaper-engine/` | Ancien emplacement | `README.md` redirige vers `apps/system-apps/mpvpaper-engine/`. Contient encore des fichiers/caches locaux non suivis ; aucune référence active détectée hors tests/docs de migration. **Ne rien supprimer sans accord.** |

---

## 7. Sécurité et hygiène

- **Méthodes RPC mutatrices exposées** (`service.py:188-257`) : `play`, `stop`, `pause`, `resume`, `toggle_pause`, `restart`, `seek`, `seek_relative`, `set_volume`, `set_mute`, `set_speed`, `set_loop`, `set_fit`, `set_color`, `set_performance_profile`, `configure_hud`, `refresh_hud`, `preview_hud`, `clear_hud_preview`, `save_playback_settings`, `media.optimize`, `task.cancel`, `library.scan`, `library.set_favorite`, `library.import`, `library.delete`, `hub.import`, `hub.v1.download`, `hub.v1.download.start`, `hub.v1.apply`, `playlists.create`, `playlists.delete`, `apply_all`, `runtime_restore`.
- **Protection actuelle** :
  - Unix socket : dossier `0700`, socket `0600` (`ipc.py:147-163`), taille max 64 KiB (`ipc.py:18`).
  - Pont HTTP (`service.py:131-156`) : **aucune authentification**, **aucune validation `Origin`/`Host`** sur `/rpc` ni sur `/media`.
  - `hub.v1.download` (`hub_import.py:98-146`) : valide HTTPS, domaines autorisés, motifs de chemin, Content-Type et taille ; `hub.v1.apply` (`service.py:534-545`) limite à un `wallpaper_id` déjà indexé dans `Library`.
  - `library.import` (`service.py:444-456`) accepte tout chemin local lisible.
- **Hygiène Git (`git ls-files` & `.gitignore`)** :
  - `apps/system-apps/mpvpaper-engine/hub/.wrangler/deploy/config.json` et 7 fichiers SQLite dans `hub/.wrangler/state/...` sont actuellement **versionnés dans Git**.
  - `.gitignore` racine n'exclut pas `**/.wrangler/` ni `.pytest_cache/`.
  - `apps/system-apps/mpvpaper-engine/hub/.openai/hosting.json` contient un identifiant `project_id`.

---

## 8. Plan de correction proposé (petits lots, P0 → P1)

> Note préliminaire : avant d'ouvrir des branches `stab-*`, décider du sort des changements non committés / indexés sur `feature/mpvpaper-wallpaper-site` (notamment les renommages `config/mpvpaper-engine/`).

1. **Lot 0 — Prérequis & hygiène tests** : corriger `tests/test_library.py:37-45` (`self.paths`/`self.library` manquants) et exécuter la baseline d'outils (`A2`: ruff, bandit, semgrep, shellcheck).
2. **Lot 1 (`stab-1-tasks`) — TaskManager & arrêt service** :
   - Journal durable atomique dans `paths.data_home` + réconciliation au démarrage (tâches interrompues → `failed`, nettoyage `.part`/`.tmp` orphelins).
   - File/pool borné (remplacer thread par tâche bloqué sur sémaphore).
   - `EngineService.shutdown()` annule/termine les tâches actives avec délai + `killpg`, puis ferme IPC/HTTP/HUD.
3. **Lot 2 (`stab-2-download-processes`) — Processus enfants (`yt-dlp` & `ffmpeg`)** :
   - `discovery_download._yt_dlp()` avec `Popen(..., start_new_session=True)`, progression, annulation par `os.killpg` + `wait()`, conservation de toutes les options couvertes par `test_downloads.py`, nettoyage `.part`.
   - Même durcissement pour FFmpeg vidéo/image dans `task_manager.py`, `hud_overlay.py`, `preview.py` et `mpvpaper_download.adapt_video_to_height`.
4. **Lot 3 (`stab-3-launch`) — Instance unique & cohérence** :
   - `gui.py:663` : vérifier la disponibilité du service par connexion réelle au socket (ou `EngineClient.ping`), éviter double propriétaire avec systemd, et annuler proprement les téléchargements GUI dans `_close()`.
   - Signaler les incohérences `manifest.yaml` / `.desktop` / `install-mpvpaper-engine.sh` sans modifier hors dossier sans accord.
5. **Lot 4 (`stab-4-ipc`) — Sécurité pont HTTP & libération port** :
   - Jeton (`0600` dans `runtime_home`) et validation stricte `Host`/`Origin` sur `/rpc` et `/media` + côté `local-hub-server.mjs`.
   - Streaming borné pour `/media` (suppression de `/tmp` si non requis, vérification stricte des racines) ; `server_close()` + join `_http_thread` dans `shutdown()` ; gestion propre de port occupé.
6. **Lot 5 (`stab-5-engines`) — Moteurs & écrans** :
   - Refléter `ExecMainStatus`/erreurs `systemd.py` dans `RuntimeManager.status()` / `EngineService`, tests simulés de pannes/hotplug et protocole de test réel.
7. **Lot 6 (`stab-6-ui-hub`) & Lot 7 (`stab-7-endurance`)** :
   - Synchronisation d'états GUI/Hub et script de mesure longue durée.

---

## 9. Corrections à apporter à `AGENTS.md`

Dans `apps/system-apps/mpvpaper-engine/AGENTS.md` (lorsqu'il sera installé) :
1. Mettre à jour le décompte réel des tests : **52 fichiers `test_*.py`**, **498 tests `unittest`** découverts localement (1 erreur pré-existante dans `test_library.py:38`), plus `test_validation_audit.py` (pytest) et `benchmark_live_stack.py` à isoler.
2. Préciser que `EngineServer.start()` (`ipc.py:153`) vérifie déjà la connexion socket réelle, et que le défaut d'existence de fichier se situe uniquement dans `gui.py:663`.
3. Préciser que `discovery_download._direct()` implémente déjà progression, `.part` et `cancel_event`, tandis que seul `_yt_dlp()` (`318-324`) reste sur `subprocess.run`.
4. Mentionner les fichiers `.wrangler/state/...` actuellement suivis dans Git et l'absence de `**/.wrangler/` et `.pytest_cache/` dans `.gitignore`.
5. Mentionner que `hub/node_modules` est déjà présent localement (`Node v24.21.0`) et que `hub` passe `npm test` et `tsc --noEmit`.

---

Audit terminé, j'attends votre validation.
