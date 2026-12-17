#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ENGINE_IPC_DIAGNOSTIC.py
------------------------
* Detecte de façon fiable la racine du dépôt (le répertoire contenant ce script).
* Importe `EnginePaths` depuis le package mpvpaper_engine sans créer
  de répertoires ni toucher le système.
* Calcule le chemin exact du socket IPC utilisé par le Engine (`EnginePaths.from_environment()`).
* Vérifie :
    - existence,
    - type « socket »,
    - permissions (un mode différent de 600 génère seulement un WARN).
* Ouvre le socket avec un timeout configurable (5 s) et envoie une requête JSON‑RPC
  `engine.status` (id = 1, params = {}).
* Analyse la réponse : format JSON‑RPC, champ `ok`, présence du champ `result` contenant notamment `pid` et `engine_version`.
* Affiche la réponse brute (indentée) et un petit résumé.
* Ne démarre jamais le Engine et ne modifie aucun fichier.
"""

import json
import socket
import sys
from pathlib import Path

# ----------------------------------------------------------------------
# 0️⃣ Détermination du répertoire racine du dépôt (où se trouve ce script)
# ----------------------------------------------------------------------
REPO_ROOT = Path(__file__).resolve().parents[0]          # le dossier contenant ce fichier
sys.path.append(str(REPO_ROOT))                         # rendre le package importable

# ----------------------------------------------------------------------
# 1️⃣ Import du helper de chemins du Engine
# ----------------------------------------------------------------------
try:
    from mpvpaper_engine.paths import EnginePaths   # type: ignore
except Exception as exc:
    sys.exit(f"[!] Échec d’import : {exc}")

# ----------------------------------------------------------------------
# 2️⃣ Construction du chemin du socket exactement comme le Engine le fait
# ----------------------------------------------------------------------
def socket_path() -> Path:
    """Retourne le Path complet du socket IPC utilisé par le Engine."""
    return EnginePaths.from_environment().engine_socket

# ----------------------------------------------------------------------
# 3️⃣ Vérifications du socket (existance, type, permissions)
# ----------------------------------------------------------------------
def check_socket(p: Path) -> tuple[bool, str]:
    """Renvoie (socket_ok, message).  Un mode ≠ 600 entraîne un WARN, pas
    un FAIL, afin de ne pas bloquer la validation si le système utilise
    un masque différent mais toujours sécurisé."""
    if not p.exists():
        return False, "socket n’existe pas"
    if not p.is_socket():
        return False, f"le chemin existe mais n’est pas un socket (mode={p.stat().st_mode:o})"
    mode = p.stat().st_mode & 0o777
    if mode != 0o600:
        # Permission différente – on prévient, mais on continue.
        return True, f"socket trouvé, mode={mode:o} (attendu 600) – WARN"
    return True, "socket trouvé, type socket, mode 600"

# ----------------------------------------------------------------------
# 4️⃣ Envoi d’une requête JSON‑RPC minimale (engine.status)
# ----------------------------------------------------------------------
def rpc_call(method: str, params: dict) -> dict:
    """Ouvre le socket, envoie la requête et retourne le dict JSON décodé."""
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": method,
        "params": params,
    }
    payload = json.dumps(request, separators=(",", ":")).encode() + b"\n"

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
        s.settimeout(5.0)                     # timeout de connexion + lecture
        s.connect(str(socket_path()))
        s.sendall(payload)

        # lecture d’une seule ligne (protocole JSON‑Lines)
        data = b""
        while not data.endswith(b"\n"):
            chunk = s.recv(4096)
            if not chunk:
                break
            data += chunk
        if not data:
            raise RuntimeError("Aucune réponse reçue du Engine")
        return json.loads(data.decode())

# ----------------------------------------------------------------------
# 5️⃣ Main – diagnostics & affichage
# ----------------------------------------------------------------------
def main() -> int:
    sp = socket_path()
    print(f"[+] Chemin du socket Engine  : {sp}")

    ok, msg = check_socket(sp)
    print(f"[+] Vérif. socket           : {msg}")
    if not ok:
        return 1

    try:
        response = rpc_call("engine.status", {})
    except (socket.timeout, ConnectionError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"[!] RPC échoué : {exc}")
        return 1

    # Validation basique du format JSON‑RPC
    if not isinstance(response, dict) or "id" not in response:
        print("[!] Réponse invalide (pas un objet JSON‑RPC)")
        return 1
    if not response.get("ok"):
        print("[!] Réponse indique une erreur côté Engine:")
        print(json.dumps(response, indent=2, sort_keys=True))
        return 1

    print("[+] Réponse brute (engine.status) :")
    print(json.dumps(response, indent=2, sort_keys=True))
    # petit résumé
    result = response.get("result", {})
    print("\n[+] Résumé")
    for key in ("pid", "engine_version", "service_status", "active_tasks_count"):
        if key in result:
            print(f"    {key}: {result[key]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
