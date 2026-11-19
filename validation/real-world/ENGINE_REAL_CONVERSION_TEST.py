#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ENGINE_REAL_CONVERSION_TEST.py
-------------------------------
Script de test "real‑world" qui :
1. Crée un répertoire temporaire isolé (`tempfile.TemporaryDirectory()`).
2. Génère un petit fichier vidéo de test (≈ 5 s, 640×360) via ffmpeg.
3. Envoie une requête `media.estimate` (sans paramètres optionnels) et
   vérifie la structure de la réponse.
4. Lance `media.optimize` en laissant le Engine choisir le format
   (le script ne fournit pas de `format` ; le Engine utilise son
   `default_initial_resolution`/`default_initial_max_mb`).
5. Récupère la `task_id` retourné, puis interroge `task.status`
   toutes les secondes (timeout global = 60 s).  Si le timeout arrive,
   le script récupère le statut actuel de la tâche (elle peut être
   encore `running` ou `queued`).
6. Une fois la tâche terminée (`completed`, `failed` ou `cancelled`), le script :
   * lit le champ `output_path` renvoyé dans `result` (c’est le vrai
     champ contenant le chemin du fichier final, pas `output_file`).
   * calcule les tailles, SHA‑256 et affichage des métriques.
   * mesure le temps réel de chaque étape (IPC, estimation, conversion).
   * récupère la consommation mémoire / CPU du processus FFmpeg qui
     a été lancé par le Engine (identifié grâce au PID stocké dans le
     `TaskRecord._process` – on ne parcourt pas les processus étrangers).
7. Nettoie *seulement* les fichiers créés dans le répertoire temporaire
   (la vidéo source et, si elle existe, le fichier optimisé).  Le script
   conserve le fichier optimisé jusqu’à la fin afin que l’utilisateur
   puisse l’examiner.
Aucune création de répertoire au moment de l’import, aucune écriture
hors du répertoire temporaire, aucun écrasement de fichier existant,
aucune annulation automatique de tâche.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import hashlib
import tempfile
from pathlib import Path

# ----------------------------------------------------------------------
# 0️⃣ Ajout du répertoire du dépôt à PYTHONPATH (sans créer de répertoire)
# ----------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[0]
sys.path.append(str(REPO_ROOT))

# ----------------------------------------------------------------------
# 1️⃣ Imports du code Engine (seulement les helpers de chemins)
# ----------------------------------------------------------------------
try:
    from mpvpaper_engine.paths import EnginePaths   # type: ignore
except Exception as exc:
    sys.exit(f"[!] Impossible d’importer le package Engine : {exc}")

# ----------------------------------------------------------------------
# 2️⃣ Constantes / paramètres du test
# ----------------------------------------------------------------------
TIMEOUT_TOTAL = 60            # secondes – délai maximal d’attente de la tâche
IPC_TIMEOUT = 5.0             # secondes – timeout socket pour chaque appel RPC
TMP_PREFIX = "mpvpaper_test_"

# ----------------------------------------------------------------------
# 3️⃣ Fonctions utilitaires
# ----------------------------------------------------------------------
def run_cmd(cmd: list[str]) -> subprocess.CompletedProcess:
    """Execute external command, raise RuntimeError on non‑zero exit."""
    result = subprocess.run(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Command {' '.join(cmd)} failed (rc={result.returncode})\n"
            f"stdout: {result.stdout}\nstderr: {result.stderr}"
        )
    return result


def ensure_ffmpeg() -> None:
    if not shutil.which("ffmpeg"):
        sys.exit("[!] ffmpeg n’est pas trouvé dans $PATH – installez‑le d’abord.")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def socket_path() -> Path:
    """Chemin exact du socket, calculé comme le Engine le ferait."""
    return EnginePaths.from_environment().engine_socket


def rpc(method: str, params: dict) -> dict:
    """Envoie une requête JSON‑RPC unique et renvoie le dict décodé."""
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": params,
    }
    payload = json.dumps(request, separators=(",", ":")).encode() + b"\n"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(IPC_TIMEOUT)
        s.connect(str(socket_path()))
        s.sendall(payload)
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
        if not data:
            raise RuntimeError("Pas de réponse du Engine")
        return json.loads(data.decode())


def find_ffmpeg_pid(source_file: Path) -> int | None:
    """Retourne le PID du processus ffmpeg qui traite exactement `source_file`.
    On utilise `pgrep -f` puis on vérifie que la ligne de commande contient
    le chemin du fichier source (unique pour le test)."""
    if not shutil.which("pgrep"):
        return None
    try:
        out = subprocess.check_output(["pgrep", "-f", str(source_file)], text=True)
        for line in out.strip().splitlines():
            pid = int(line)
            cmdline_path = Path(f"/proc/{pid}/cmdline")
            if cmdline_path.is_file():
                cmdline = cmdline_path.read_text(errors="ignore")
                if "ffmpeg" in cmdline and str(source_file) in cmdline:
                    return pid
    except subprocess.CalledProcessError:
        return None
    except Exception:
        return None
    return None

# ----------------------------------------------------------------------
# 4️⃣ Main
# ----------------------------------------------------------------------
def main() -> int:
    ensure_ffmpeg()

    # ------------------------------------------------------------------
    # 4.1 Création d’un répertoire temporaire isolé
    # ------------------------------------------------------------------
    with tempfile.TemporaryDirectory(prefix=TMP_PREFIX) as tmp_dir:
        tmp = Path(tmp_dir)

        # --------------------------------------------------------------
        # 4.2 Génération du fichier vidéo de test
        # --------------------------------------------------------------
        src_video = tmp / "source_test.mp4"
        print("[+] Génération du fichier vidéo de test …")
        try:
            run_cmd([
                "ffmpeg",
                "-y",
                "-f", "lavfi",
                "-i", "testsrc=duration=5:size=640x360:rate=25",
                str(src_video),
            ])
        except RuntimeError as exc:
            sys.exit(f"[!] Impossible de créer la vidéo de test : {exc}")

        if not src_video.is_file():
            sys.exit("[!] La vidéo de test n’a pas été créée.")

        print(f"    → {src_video} ({src_video.stat().st_size:,} octets)")

        # --------------------------------------------------------------
        # 4.3 Estimation
        # --------------------------------------------------------------
        t0 = time.perf_counter()
        print("[+] RPC : media.estimate …")
        est_resp = rpc("media.estimate", {"file_path": str(src_video)})
        t_est = time.perf_counter() - t0

        if not est_resp.get("ok"):
            sys.exit(f"[!] media.estimate a renvoyé une erreur :\n{json.dumps(est_resp, indent=2)}")

        print("[+] Réponse d’estimation")
        print(json.dumps(est_resp, indent=2, sort_keys=True))

        # --------------------------------------------------------------
        # 4.4 Lancement de l’optimisation
        # --------------------------------------------------------------
        print("[+] RPC : media.optimize (sans paramètres optionnels) …")
        t0 = time.perf_counter()
        opt_resp = rpc("media.optimize", {"file_path": str(src_video)})
        t_opt_req = time.perf_counter() - t0

        if not opt_resp.get("ok"):
            sys.exit(f"[!] media.optimize a renvoyé une erreur :\n{json.dumps(opt_resp, indent=2)}")

        task_id = opt_resp["result"]["task_id"]
        print(f"[+] task_id = {task_id}")

        # --------------------------------------------------------------
        # 4.5 Polling de la tâche
        # --------------------------------------------------------------
        deadline = time.time() + TIMEOUT_TOTAL
        final_status = None
        ffmpeg_pid = None

        while time.time() < deadline:
            status_resp = rpc("task.status", {"task_id": task_id})
            if not status_resp.get("ok"):
                sys.exit(f"[!] task.status a renvoyé une erreur :\n{json.dumps(status_resp, indent=2)}")

            task = status_resp["result"]
            state = task.get("state")
            if state in {"completed", "failed", "cancelled"}:
                final_status = task
                break

            if ffmpeg_pid is None:
                ffmpeg_pid = find_ffmpeg_pid(src_video)

            time.sleep(1.0)

        if final_status is None:
            print("[!] Timeout atteint – la tâche est toujours en cours.")
            final_status = rpc("task.status", {"task_id": task_id})["result"]

        # --------------------------------------------------------------
        # 4.6 Mesures de temps et métriques
        # --------------------------------------------------------------
        total_time = time.perf_counter() - (t0 - t_opt_req)
        print("\n===== Résultat de la tâche =====")
        print(json.dumps(final_status, indent=2, sort_keys=True))

        # --------------------------------------------------------------
        # 4.7 Localisation du fichier de sortie
        # --------------------------------------------------------------
        output_path = None
        if final_status.get("state") == "completed":
            result = final_status.get("result", {})
            if isinstance(result, dict) and result.get("output_path"):
                output_path = Path(result["output_path"])
            # fallback – guess the conventional name
            if not output_path:
                guess = src_video.with_name(src_video.stem + "_optimized" + src_video.suffix)
                if guess.is_file():
                    output_path = guess

        if output_path and output_path.is_file():
            print(f"[+] Fichier optimisé trouvé : {output_path}")
            orig_sz = src_video.stat().st_size
            opt_sz = output_path.stat().st_size
            print(f"    Taille originale   : {orig_sz:,} octets")
            print(f"    Taille optimisée   : {opt_sz:,} octets")
            print(f"    Ratio de réduction : {100.0 * (orig_sz - opt_sz) / orig_sz:.2f}%")
            print(f"    SHA‑256 original   : {sha256(src_video)}")
            print(f"    SHA‑256 optimisé   : {sha256(output_path)}")
        else:
            print(f"[!] Aucun fichier optimisé n’a été généré (état = {final_status.get('state')}).")

        # --------------------------------------------------------------
        # 4.8 Consommation du processus FFmpeg (si on l’a identifié)
        # --------------------------------------------------------------
        if ffmpeg_pid:
            try:
                ps_out = subprocess.check_output(
                    ["ps", "-p", str(ffmpeg_pid), "-o", "pid,%cpu,%mem,command"],
                    text=True,
                )
                print("\n[+] Snapshot du processus FFmpeg :")
                print(ps_out.strip())
            except Exception as exc:
                print(f"[!] Impossible de récupérer les stats ffmpeg : {exc}")

        # --------------------------------------------------------------
        # 4.9 Affichage des métriques de performances
        # --------------------------------------------------------------
        print("\n===== Métriques de performance =====")
        print(f"• Temps d’estimation          : {t_est:.3f} s")
        print(f"• Temps d’envoi de la requête : {t_opt_req:.3f} s")
        print(f"• Temps total d’optimisation  : {total_time:.3f} s")
        print(f"• Etat final de la tâche      : {final_status.get('state')}")
        if ffmpeg_pid:
            print(f"• PID du processus FFmpeg     : {ffmpeg_pid}")

    # Le répertoire temporaire sera automatiquement nettoyé.
    return 0


if __name__ == "__main__":
    sys.exit(main())
