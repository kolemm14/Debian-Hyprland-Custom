"""Gyroscope Studio 3D backend: quaternion AHRS fusion, calibration & GLB loader.

Uses only the Python standard library and NumPy. Never invents motion or
fabricates absolute 3D XYZ position (accelerometer double-integration drifts
unboundedly without an external optical/magnetic tracking reference).
"""

from __future__ import annotations

import json
import math
import os
import struct
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np

CALIBRATION_SCHEMA_VERSION = 1
LIBRARY_ROOT = Path(__file__).resolve().parents[1] / "assets" / "3d" / "controllers"
ASSETS_3D_DIR = LIBRARY_ROOT / "low-poly"
LOD_FILES: dict[str, str] = {
    "lod2": "controller-lod2.glb",  # 3,342 tris — ultra-fast (default)
    "lod1": "controller-lod1.glb",  # 8,184 tris — balanced
    "lod0": "controller-lod0.glb",  # 15,704 tris — high detail
}


def extract_vid_pid(device: dict[str, Any] | None) -> tuple[str, str] | None:
    """Extract lowercase ``(vid, pid)`` from USB/HID/Bluetooth identity fields.

    Never infers a manufacturer solely from a generic name like ``Wireless Controller``.
    """
    if not device:
        return None
    vid = device.get("vendor_id")
    pid = device.get("product_id")
    if isinstance(vid, str) and isinstance(pid, str) and vid.strip() and pid.strip():
        v = vid.strip().lower().removeprefix("0x").zfill(4)
        p = pid.strip().lower().removeprefix("0x").zfill(4)
        if v != "0000" and p != "0000":
            return (v, p)
    # Fallback: parse HID/UHID sysfs path or id like `0005:054C:05C4.000C`
    import re
    for key in ("id", "syspath"):
        text = str(device.get(key) or "")
        m = re.search(r"00(?:03|05|06):([0-9a-fA-F]{4}):([0-9a-fA-F]{4})", text)
        if m:
            v, p = m.group(1).lower(), m.group(2).lower()
            if v != "0000" and p != "0000":
                return (v, p)
    return None


def list_library_models(root: Path | None = None) -> list[dict[str, Any]]:
    """Return all cataloged 3D controller entries with live `model_present` status."""
    base = LIBRARY_ROOT if root is None else Path(root)
    if not base.is_dir():
        return []
    models: list[dict[str, Any]] = []
    for meta_path in sorted(base.rglob("metadata.json")):
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict) or "id" not in data:
            continue
        model_file = meta_path.parent / "model.glb"
        preview_file = meta_path.parent / "preview.png"
        entry = dict(data)
        entry["dir"] = str(meta_path.parent)
        entry["model_path"] = str(model_file) if model_file.is_file() else None
        entry["preview_path"] = str(preview_file) if preview_file.is_file() else None
        entry["model_present"] = model_file.is_file()
        entry["status"] = "installed" if model_file.is_file() else "missing_model"
        models.append(entry)
    models.sort(key=lambda m: (0 if m["model_present"] else 1, m.get("id", "")))
    return models


def resolve_model_for_device(device: dict[str, Any] | None, root: Path | None = None) -> dict[str, Any]:
    """Match a device by VID:PID to a cataloged 3D model, falling back to generic CC0."""
    models = list_library_models(root)
    by_id = {m["id"]: m for m in models}
    vp = extract_vid_pid(device)
    matched: dict[str, Any] | None = None
    if vp is not None:
        key = f"{vp[0]}:{vp[1]}"
        for m in models:
            if key in [str(x).lower() for x in (m.get("vid_pids") or [])]:
                matched = m
                break
    generic = by_id.get("generic") or {
        "id": "generic",
        "manufacturer": "Generic",
        "model": "Generic Game Controller (LOD2)",
        "origin": "cc0_library",
        "license": "CC0-1.0",
        "model_path": str(lod_path("lod2")),
        "model_present": lod_path("lod2").is_file(),
        "triangles": 3342,
        "status": "installed",
    }
    if matched is not None and matched.get("model_present"):
        return {**matched, "resolved_by": "vid_pid", "using_fallback": False}
    if matched is not None:
        return {
            **matched,
            "model_path": generic.get("model_path"),
            "resolved_by": "vid_pid_fallback_generic",
            "using_fallback": True,
        }
    return {**generic, "resolved_by": "generic", "using_fallback": True}


def default_calibration_path() -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return config_home / "periphx" / "gyro_calibration.json"


def lod_path(lod: str = "lod2") -> Path:
    filename = LOD_FILES.get(lod, LOD_FILES["lod2"])
    return ASSETS_3D_DIR / filename


# ── Quaternion math (w, x, y, z) ─────────────────────────────────────────────

Quat = tuple[float, float, float, float]


def quat_normalize(q: Quat) -> Quat:
    w, x, y, z = q
    n = math.sqrt(w * w + x * x + y * y + z * z)
    if n < 1e-12:
        return (1.0, 0.0, 0.0, 0.0)
    return (w / n, x / n, y / n, z / n)


def quat_conj(q: Quat) -> Quat:
    return (q[0], -q[1], -q[2], -q[3])


def quat_mul(a: Quat, b: Quat) -> Quat:
    aw, ax, ay, az = a
    bw, bx, by, bz = b
    return (
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    )


def quat_from_axis_angle(ax: float, ay: float, az: float, angle_rad: float) -> Quat:
    n = math.sqrt(ax * ax + ay * ay + az * az)
    if n < 1e-12 or abs(angle_rad) < 1e-12:
        return (1.0, 0.0, 0.0, 0.0)
    half = 0.5 * angle_rad
    s = math.sin(half) / n
    return quat_normalize((math.cos(half), ax * s, ay * s, az * s))


def quat_from_euler_deg(pitch_deg: float, roll_deg: float, yaw_deg: float) -> Quat:
    qp = quat_from_axis_angle(1.0, 0.0, 0.0, math.radians(pitch_deg))
    qr = quat_from_axis_angle(0.0, 0.0, 1.0, math.radians(roll_deg))
    qy = quat_from_axis_angle(0.0, 1.0, 0.0, math.radians(yaw_deg))
    return quat_normalize(quat_mul(qy, quat_mul(qp, qr)))


def quat_to_euler_deg(q: Quat) -> tuple[float, float, float]:
    """Return (pitch_deg, roll_deg, yaw_deg) from quaternion (w, x, y, z)."""
    w, x, y, z = quat_normalize(q)
    # Pitch (X-axis)
    sinp = 2.0 * (w * x - y * z)
    sinp = max(-1.0, min(1.0, sinp))
    pitch = math.degrees(math.asin(sinp))
    # Yaw (Y-axis)
    siny_cosp = 2.0 * (w * y + x * z)
    cosy_cosp = 1.0 - 2.0 * (x * x + y * y)
    yaw = math.degrees(math.atan2(siny_cosp, cosy_cosp))
    # Roll (Z-axis)
    sinr_cosp = 2.0 * (w * z + x * y)
    cosr_cosp = 1.0 - 2.0 * (x * x + z * z)
    roll = math.degrees(math.atan2(sinr_cosp, cosr_cosp))
    return (pitch, roll, yaw)


def quat_to_rotation_matrix(q: Quat) -> np.ndarray:
    w, x, y, z = quat_normalize(q)
    return np.array(
        [
            [1.0 - 2.0 * (y * y + z * z), 2.0 * (x * y - z * w), 2.0 * (x * z + y * w)],
            [2.0 * (x * y + z * w), 1.0 - 2.0 * (x * x + z * z), 2.0 * (y * z - x * w)],
            [2.0 * (x * z - y * w), 2.0 * (y * z + x * w), 1.0 - 2.0 * (x * x + y * y)],
        ],
        dtype=np.float32,
    )


def quat_slerp(a: Quat, b: Quat, t: float) -> Quat:
    t = max(0.0, min(1.0, t))
    dot = a[0] * b[0] + a[1] * b[1] + a[2] * b[2] + a[3] * b[3]
    if dot < 0.0:
        b = (-b[0], -b[1], -b[2], -b[3])
        dot = -dot
    if dot > 0.9995:
        return quat_normalize(
            (
                a[0] + t * (b[0] - a[0]),
                a[1] + t * (b[1] - a[1]),
                a[2] + t * (b[2] - a[2]),
                a[3] + t * (b[3] - a[3]),
            )
        )
    theta_0 = math.acos(max(-1.0, min(1.0, dot)))
    theta = theta_0 * t
    sin_t0 = math.sin(theta_0)
    s0 = math.cos(theta) - dot * math.sin(theta) / sin_t0
    s1 = math.sin(theta) / sin_t0
    return quat_normalize(
        (
            s0 * a[0] + s1 * b[0],
            s0 * a[1] + s1 * b[1],
            s0 * a[2] + s1 * b[2],
            s0 * a[3] + s1 * b[3],
        )
    )


# ── Complementary Quaternion AHRS + Calibration / Recenter ──────────────────

class ComplementaryAHRS:
    """Lightweight quaternion gyroscope + accelerometer fusion.

    Separates:
      - ``calibrate_*``: computes stationary gyro bias (does not reset reference frame).
      - ``recenter()``: sets the current orientation as visual zero (does not alter bias).
    """

    def __init__(self, *, alpha: float = 0.96) -> None:
        self.alpha = max(0.5, min(0.999, float(alpha)))
        self.orientation: Quat = (1.0, 0.0, 0.0, 0.0)
        self.reference: Quat = (1.0, 0.0, 0.0, 0.0)
        self.gyro_bias: list[float] = [0.0, 0.0, 0.0]
        self.calibrated: bool = False
        self._cal_samples: list[tuple[float, float, float]] = []
        self._calibrating: bool = False

    def start_calibration(self) -> None:
        self._cal_samples = []
        self._calibrating = True

    @property
    def calibrating(self) -> bool:
        return self._calibrating

    def feed_calibration_sample(self, gx: float, gy: float, gz: float) -> bool:
        if not self._calibrating:
            return False
        self._cal_samples.append((float(gx), float(gy), float(gz)))
        return True

    def finish_calibration(self, *, max_std_dps: float = 6.0, min_samples: int = 20) -> dict[str, Any]:
        self._calibrating = False
        if len(self._cal_samples) < min_samples:
            return {
                "ok": False,
                "error": f"échantillons insuffisants ({len(self._cal_samples)}/{min_samples})",
            }
        arr = np.array(self._cal_samples, dtype=np.float64)
        mean = arr.mean(axis=0)
        std = arr.std(axis=0)
        if float(np.max(std)) > max_std_dps:
            return {
                "ok": False,
                "error": f"manette instable pendant la calibration (écart-type max {float(np.max(std)):.1f}°/s)",
                "std_dps": [round(float(v), 2) for v in std],
            }
        self.gyro_bias = [float(mean[0]), float(mean[1]), float(mean[2])]
        self.calibrated = True
        return {
            "ok": True,
            "bias_dps": [round(v, 3) for v in self.gyro_bias],
            "std_dps": [round(float(v), 2) for v in std],
            "samples": len(self._cal_samples),
        }

    def recenter(self) -> None:
        """Set current orientation as visual reference without changing gyro bias."""
        self.reference = self.orientation

    def display_quaternion(self) -> Quat:
        return quat_normalize(quat_mul(quat_conj(self.reference), self.orientation))

    def update(
        self,
        gx_dps: float,
        gy_dps: float,
        gz_dps: float,
        ax: float,
        ay: float,
        az: float,
        dt: float,
    ) -> Quat:
        dt = max(0.0, min(0.1, float(dt)))
        wx = math.radians(gx_dps - self.gyro_bias[0])
        wy = math.radians(gy_dps - self.gyro_bias[1])
        wz = math.radians(gz_dps - self.gyro_bias[2])
        if self._calibrating:
            self.feed_calibration_sample(gx_dps, gy_dps, gz_dps)

        # Integrate gyro angular velocity into quaternion
        angle = math.sqrt(wx * wx + wy * wy + wz * wz) * dt
        if angle > 1e-9:
            dq = quat_from_axis_angle(wx, wy, wz, angle)
            q_gyro = quat_normalize(quat_mul(self.orientation, dq))
        else:
            q_gyro = self.orientation

        # Gravity tilt correction from accelerometer (when magnitude is near 1g)
        a_norm = math.sqrt(ax * ax + ay * ay + az * az)
        if a_norm > 1e-5:
            acc_pitch = math.degrees(math.atan2(az, math.sqrt(ax * ax + ay * ay) + 1e-6))
            acc_roll = math.degrees(math.atan2(ax, math.sqrt(ay * ay + az * az) + 1e-6))
            _, _, cur_yaw = quat_to_euler_deg(q_gyro)
            q_acc = quat_from_euler_deg(acc_pitch, acc_roll, cur_yaw)
            self.orientation = quat_slerp(q_acc, q_gyro, self.alpha)
        else:
            self.orientation = q_gyro
        return self.display_quaternion()

    def save_calibration(self, device_key: str, path: Path | None = None) -> Path:
        target = default_calibration_path() if path is None else Path(path)
        if target.parent.is_symlink() or target.is_symlink():
            raise ValueError("refus d'écrire la calibration sur un lien symbolique")
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        target.parent.chmod(0o700)
        data: dict[str, Any] = {"schema_version": CALIBRATION_SCHEMA_VERSION, "devices": {}}
        if target.is_file():
            try:
                loaded = json.loads(target.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and isinstance(loaded.get("devices"), dict):
                    data["devices"] = loaded["devices"]
            except (OSError, json.JSONDecodeError):
                pass
        data["devices"][device_key] = {
            "bias_dps": list(self.gyro_bias),
            "calibrated": self.calibrated,
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        tmp: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                dir=target.parent,
                prefix=".gyro-cal-",
                delete=False,
            ) as stream:
                tmp = Path(stream.name)
                json.dump(data, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
                stream.flush()
                os.fsync(stream.fileno())
            tmp.chmod(0o600)
            os.replace(tmp, target)
        finally:
            if tmp is not None and tmp.exists():
                tmp.unlink()
        return target

    def load_calibration(self, device_key: str, path: Path | None = None) -> bool:
        source = default_calibration_path() if path is None else Path(path)
        if source.parent.is_symlink() or source.is_symlink() or not source.is_file():
            return False
        try:
            data = json.loads(source.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        entry = (data.get("devices") or {}).get(device_key) if isinstance(data, dict) else None
        if not isinstance(entry, dict):
            return False
        bias = entry.get("bias_dps")
        if isinstance(bias, list) and len(bias) == 3 and all(isinstance(v, (int, float)) for v in bias):
            self.gyro_bias = [float(bias[0]), float(bias[1]), float(bias[2])]
            self.calibrated = bool(entry.get("calibrated", True))
            return True
        return False


# ── Pure-Python + NumPy glTF 2.0 (.glb) loader ───────────────────────────────

class GlbMesh:
    """Compact normalized triangle mesh loaded from a local CC0 `.glb` file."""

    def __init__(self, vertices: np.ndarray, triangles: np.ndarray, name: str = "controller") -> None:
        self.name = name
        self.vertices = vertices.astype(np.float32, copy=False)  # (N, 3)
        self.triangles = triangles.astype(np.int32, copy=False)  # (M, 3)
        v0 = self.vertices[self.triangles[:, 0]]
        v1 = self.vertices[self.triangles[:, 1]]
        v2 = self.vertices[self.triangles[:, 2]]
        normals = np.cross(v1 - v0, v2 - v0)
        lengths = np.linalg.norm(normals, axis=1, keepdims=True)
        self.face_normals = (normals / np.maximum(lengths, 1e-8)).astype(np.float32)
        self.triangle_count = int(self.triangles.shape[0])
        self.vertex_count = int(self.vertices.shape[0])


def _read_accessor(gltf: dict[str, Any], bin_data: bytes, accessor_idx: int) -> np.ndarray:
    acc = gltf["accessors"][accessor_idx]
    bv = gltf["bufferViews"][acc["bufferView"]]
    offset = int(bv.get("byteOffset", 0)) + int(acc.get("byteOffset", 0))
    count = int(acc["count"])
    comp_type = int(acc["componentType"])
    dtype_map = {
        5120: np.int8,
        5121: np.uint8,
        5122: np.int16,
        5123: np.uint16,
        5125: np.uint32,
        5126: np.float32,
    }
    ncomp_map = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
    dtype = dtype_map[comp_type]
    ncomp = ncomp_map[acc["type"]]
    item_bytes = np.dtype(dtype).itemsize * ncomp
    stride = int(bv.get("byteStride") or 0)
    if stride and stride != item_bytes:
        elem_size = np.dtype(dtype).itemsize
        raw_view = np.frombuffer(bin_data, dtype=np.uint8, count=stride * (count - 1) + item_bytes, offset=offset)
        out = np.empty((count, ncomp), dtype=dtype)
        for i in range(count):
            start = i * stride
            out[i] = np.frombuffer(raw_view[start : start + item_bytes], dtype=dtype, count=ncomp)
        return out if ncomp > 1 else out.reshape(-1)
    arr = np.frombuffer(bin_data, dtype=dtype, count=count * ncomp, offset=offset)
    return arr.reshape((count, ncomp)) if ncomp > 1 else arr


def _node_local_matrix(node: dict[str, Any]) -> np.ndarray:
    """Return 4x4 float64 local transform matrix for a glTF node."""
    if "matrix" in node:
        # glTF stores 4x4 matrices in column-major order
        return np.array(node["matrix"], dtype=np.float64).reshape((4, 4)).T
    mat = np.eye(4, dtype=np.float64)
    if "scale" in node:
        sx, sy, sz = node["scale"]
        mat[0, 0], mat[1, 1], mat[2, 2] = float(sx), float(sy), float(sz)
    if "rotation" in node:
        # glTF quaternion order is [x, y, z, w]
        qx, qy, qz, qw = [float(v) for v in node["rotation"]]
        r = quat_to_rotation_matrix((qw, qx, qy, qz)).astype(np.float64)
        rot_m = np.eye(4, dtype=np.float64)
        rot_m[:3, :3] = r
        mat = rot_m @ mat
    if "translation" in node:
        tx, ty, tz = node["translation"]
        mat[0, 3], mat[1, 3], mat[2, 3] = float(tx), float(ty), float(tz)
    return mat


def load_glb_mesh(path: str | Path) -> GlbMesh:
    file_path = Path(path)
    raw = file_path.read_bytes()
    if len(raw) < 20:
        raise ValueError("fichier GLB tronqué")
    magic, version, _total_len = struct.unpack_from("<4sII", raw, 0)
    if magic != b"glTF" or version != 2:
        raise ValueError("format GLB non pris en charge (glTF 2.0 requis)")

    pos = 12
    gltf: dict[str, Any] | None = None
    bin_data = b""
    while pos + 8 <= len(raw):
        chunk_len, chunk_type = struct.unpack_from("<II", raw, pos)
        pos += 8
        chunk = raw[pos : pos + chunk_len]
        pos += chunk_len
        if chunk_type == 0x4E4F534A:  # JSON
            gltf = json.loads(chunk.decode("utf-8"))
        elif chunk_type == 0x004E4942:  # BIN
            bin_data = chunk
    if gltf is None or not bin_data:
        raise ValueError("chunks JSON/BIN manquants dans le GLB")

    meshes = gltf.get("meshes", [])
    nodes = gltf.get("nodes", [])
    all_verts: list[np.ndarray] = []
    all_tris: list[np.ndarray] = []
    vert_offset = 0

    def _append_mesh(mesh_idx: int, world_m: np.ndarray) -> None:
        nonlocal vert_offset
        if not (0 <= mesh_idx < len(meshes)):
            return
        lin = world_m[:3, :3].astype(np.float32)
        trans = world_m[:3, 3].astype(np.float32)
        det = float(np.linalg.det(world_m[:3, :3]))
        for prim in meshes[mesh_idx].get("primitives", []):
            attrs = prim.get("attributes") or {}
            if "POSITION" not in attrs:
                continue
            verts = _read_accessor(gltf, bin_data, int(attrs["POSITION"])).astype(np.float32)
            verts = verts @ lin.T + trans
            if "indices" in prim:
                idx = _read_accessor(gltf, bin_data, int(prim["indices"])).astype(np.int32).reshape(-1, 3)
            else:
                idx = np.arange(verts.shape[0], dtype=np.int32).reshape(-1, 3)
            if det < 0.0:
                idx = idx[:, [0, 2, 1]]
            all_verts.append(verts)
            all_tris.append(idx + vert_offset)
            vert_offset += verts.shape[0]

    def _visit_node(node_idx: int, parent_m: np.ndarray) -> None:
        if not (0 <= node_idx < len(nodes)):
            return
        node = nodes[node_idx]
        world_m = parent_m @ _node_local_matrix(node)
        if "mesh" in node:
            _append_mesh(int(node["mesh"]), world_m)
        for child_idx in node.get("children", []):
            _visit_node(int(child_idx), world_m)

    scenes = gltf.get("scenes", [])
    scene_idx = int(gltf.get("scene", 0)) if scenes else -1
    if 0 <= scene_idx < len(scenes) and nodes:
        for root_idx in scenes[scene_idx].get("nodes", []):
            _visit_node(int(root_idx), np.eye(4, dtype=np.float64))
    else:
        for mi in range(len(meshes)):
            _append_mesh(mi, np.eye(4, dtype=np.float64))

    if not all_verts or not all_tris:
        raise ValueError("aucune géométrie trouvée dans le GLB")

    vertices = np.vstack(all_verts)
    triangles = np.vstack(all_tris)
    # Center and normalize bounding radius to 1.0
    center = (vertices.min(axis=0) + vertices.max(axis=0)) * 0.5
    vertices = vertices - center
    extent = float(np.max(np.abs(vertices)))
    if extent > 1e-6:
        vertices = vertices / extent
    return GlbMesh(vertices, triangles, name=file_path.stem)
