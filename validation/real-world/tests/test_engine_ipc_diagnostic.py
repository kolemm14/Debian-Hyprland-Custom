import sys
import os
import subprocess
import pytest
from pathlib import Path

# Ensure the repository root and the Engine package are in sys.path for imports
REPO_ROOT = Path(__file__).resolve().parents[3]
ENGINE_PKG_ROOT = REPO_ROOT / "apps" / "system-apps" / "mpvpaper-engine"
sys.path.append(str(REPO_ROOT))
sys.path.append(str(ENGINE_PKG_ROOT))

def test_engine_paths_calculation(monkeypatch, tmp_path):
    # Set XDG_RUNTIME_DIR to a temporary directory
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir()
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime_dir))
    # Import EnginePaths from the package we added to sys.path
    from mpvpaper_engine.paths import EnginePaths
    p = EnginePaths.from_environment()
    # Expected socket location
    expected_socket = runtime_dir / "mpvpaper-engine" / "engine.sock"
    assert p.engine_socket == expected_socket
    # Ensure parent directories are correctly derived
    assert p.runtime_home == runtime_dir / "mpvpaper-engine"

def test_engine_ipc_diagnostic_execution(monkeypatch, tmp_path):
    # Prepare a dummy socket file (no server listening)
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir()
    socket_dir = runtime_dir / "mpvpaper-engine"
    socket_dir.mkdir()
    socket_path = socket_dir / "engine.sock"
    # Create a UNIX socket file (bound but no accept loop)
    import socket
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.bind(str(socket_path))
    s.close()
    # Set env var so script computes same path
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(runtime_dir))
    # Script is located in validation/real-world directory
    script_path = REPO_ROOT / "validation" / "real-world" / "ENGINE_IPC_DIAGNOSTIC.py"
    result = subprocess.run([sys.executable, str(script_path)], capture_output=True, text=True)
    # Since no server, script should exit with code 1 and mention RPC error or socket check
    assert result.returncode == 1
    assert ("RPC échoué" in result.stdout) or ("RPC échoué" in result.stderr) or ("Erreur" in result.stdout) or ("Erreur" in result.stderr)
