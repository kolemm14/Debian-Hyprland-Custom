"""Cross-desktop background media player with MPV-compatible UNIX IPC.

Supports:
- ``gnome-wayland``: native MPV Wayland window positioned by the bundled GNOME
  Shell extension onto ``Main.layoutManager._backgroundGroup``.
- ``x11``: GTK3 ``Gdk.WindowTypeHint.DESKTOP`` window embedding native ``mpv``
  via ``--wid=<xid>`` and native ``--input-ipc-server``.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import threading
from typing import Any

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".avif", ".bmp"}


def parse_geometry(text: str | None) -> tuple[int, int, int, int] | None:
    if not text:
        return None
    try:
        if "," in text and "x" in text:
            # Expected: x,y,WxH
            parts = text.split(",")
            if len(parts) == 3:
                x = int(parts[0])
                y = int(parts[1])
                w_str, h_str = parts[2].lower().split("x", 1)
                return (x, y, int(w_str), int(h_str))
    except ValueError:
        return None
    return None


def parse_mpv_options_string(options_str: str) -> dict[str, Any]:
    parsed: dict[str, Any] = {
        "speed": 1.0,
        "volume": 0,
        "muted": True,
        "loop": True,
        "brightness": 0,
        "contrast": 0,
        "gamma": 0,
        "saturation": 0,
        "hue": 0,
        "fit_mode": "cover",
        "panscan": 1.0,
        "keepaspect": True,
        "video_unscaled": False,
    }
    if not options_str:
        return parsed
    for token in shlex.split(options_str):
        if token == "no-audio":
            parsed["muted"] = True
        elif token == "audio=yes":
            parsed["muted"] = False
        elif token in {"aid=auto", "aid=yes"}:
            pass
        elif token == "aid=no":
            parsed["muted"] = True
        elif token in {"mute=yes", "mute=true"}:
            parsed["muted"] = True
        elif token in {"mute=no", "mute=false"}:
            parsed["muted"] = False
        elif token.startswith("volume="):
            try:
                parsed["volume"] = int(float(token.split("=", 1)[1]))
                if parsed["volume"] > 0:
                    parsed["muted"] = False
            except ValueError:
                pass
        elif token.startswith("speed="):
            try:
                parsed["speed"] = float(token.split("=", 1)[1])
            except ValueError:
                pass
        elif token.startswith("loop-file="):
            parsed["loop"] = token.split("=", 1)[1] != "no"
        elif token in {"brightness", "contrast", "gamma", "saturation", "hue"} or token.startswith(
            ("brightness=", "contrast=", "gamma=", "saturation=", "hue=")
        ):
            if "=" in token:
                key, val = token.split("=", 1)
                try:
                    parsed[key] = int(float(val))
                except ValueError:
                    pass
        elif token.startswith("panscan="):
            try:
                parsed["panscan"] = float(token.split("=", 1)[1])
            except ValueError:
                pass
        elif token.startswith("keepaspect="):
            parsed["keepaspect"] = token.split("=", 1)[1] == "yes"
        elif token.startswith("video-unscaled="):
            parsed["video_unscaled"] = token.split("=", 1)[1] == "yes"

    if not parsed["keepaspect"]:
        parsed["fit_mode"] = "stretch"
    elif parsed["panscan"] < 0.5:
        parsed["fit_mode"] = "contain"
    else:
        parsed["fit_mode"] = "cover"
    return parsed


class MpvIpcShimServer:
    """Minimal UNIX socket server speaking mpv JSON IPC for GStreamer/GTK4 playback."""

    def __init__(self, socket_path: Path, backend: Any):
        self.socket_path = Path(socket_path)
        self.backend = backend
        self._server: socket.socket | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self.socket_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if self.socket_path.exists() or self.socket_path.is_socket():
            self.socket_path.unlink(missing_ok=True)
        self._server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._server.bind(str(self.socket_path))
        os.chmod(self.socket_path, 0o600)
        self._server.listen(8)
        self._server.settimeout(0.5)
        self._thread = threading.Thread(target=self._serve, name="mpv-ipc-shim", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            try:
                self._server.close()
            except OSError:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2)
        self.socket_path.unlink(missing_ok=True)

    def _serve(self) -> None:
        assert self._server is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._server.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()

    def _handle_client(self, conn: socket.socket) -> None:
        with conn:
            try:
                reader = conn.makefile("rb")
                while not self._stop.is_set():
                    line = reader.readline(1024 * 1024)
                    if not line:
                        break
                    try:
                        payload = json.loads(line.decode("utf-8"))
                    except (UnicodeDecodeError, json.JSONDecodeError):
                        resp = {"error": "invalid json"}
                    else:
                        resp = self._dispatch(payload)
                    conn.sendall((json.dumps(resp, separators=(",", ":")) + "\n").encode("utf-8"))
            except OSError:
                pass

    def _dispatch(self, payload: dict[str, Any]) -> dict[str, Any]:
        req_id = payload.get("request_id")
        cmd = payload.get("command")
        if not isinstance(cmd, list) or not cmd:
            return {"error": "invalid command", "request_id": req_id}
        op = cmd[0]
        try:
            if op == "get_property" and len(cmd) >= 2:
                return {"data": self.backend.get_property(str(cmd[1])), "error": "success", "request_id": req_id}
            if op == "set_property" and len(cmd) >= 3:
                self.backend.set_property(str(cmd[1]), cmd[2])
                return {"error": "success", "request_id": req_id}
            if op == "loadfile" and len(cmd) >= 2:
                self.backend.loadfile(Path(str(cmd[1])))
                return {"error": "success", "request_id": req_id}
            if op == "seek" and len(cmd) >= 2:
                seconds = float(cmd[1])
                mode = str(cmd[2]) if len(cmd) >= 3 else "absolute"
                self.backend.seek(seconds, mode)
                return {"error": "success", "request_id": req_id}
            if op == "sub-remove":
                return {"error": "success", "request_id": req_id}
            if op == "quit":
                self.backend.quit()
                return {"error": "success", "request_id": req_id}
            return {"error": f"unsupported command: {op}", "request_id": req_id}
        except Exception as error:
            return {"error": str(error), "request_id": req_id}


def run_x11_player(
    output: str,
    media_path: Path,
    socket_path: Path,
    mpv_options: str,
    geometry: tuple[int, int, int, int] | None,
) -> int:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("Gdk", "3.0")
    from gi.repository import Gdk, GLib, Gtk

    mpv_bin = shutil.which("mpv")
    if not mpv_bin:
        print("mpv is required for X11 background playback", file=sys.stderr)
        return 1

    window = Gtk.Window()
    window.set_title(f"mpvpaper-engine-bg:{output}")
    window.set_decorated(False)
    window.set_accept_focus(False)
    window.set_skip_taskbar_hint(True)
    window.set_skip_pager_hint(True)
    window.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
    window.set_keep_below(True)
    window.stick()

    if geometry is not None:
        x, y, w, h = geometry
        window.move(x, y)
        window.set_default_size(max(1, w), max(1, h))
        window.resize(max(1, w), max(1, h))
    else:
        display = Gdk.Display.get_default()
        mon = display.get_primary_monitor() if display else None
        if mon is not None:
            rect = mon.get_geometry()
            window.move(rect.x, rect.y)
            window.set_default_size(max(1, rect.width), max(1, rect.height))
            window.resize(max(1, rect.width), max(1, rect.height))
        else:
            window.fullscreen()

    drawing = Gtk.DrawingArea()
    window.add(drawing)
    window.show_all()

    gdk_window = window.get_window()
    if gdk_window is None:
        print("Failed to acquire X11 GdkWindow", file=sys.stderr)
        return 1
    xid = gdk_window.get_xid()

    socket_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    extra_args = [f"--{tok}" if not tok.startswith("--") else tok for tok in shlex.split(mpv_options)]
    if not any(arg.startswith("--input-ipc-server=") for arg in extra_args):
        extra_args.append(f"--input-ipc-server={socket_path}")
    cmd = [mpv_bin, "--no-config", f"--wid={xid}", *extra_args, str(media_path)]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def check_child():
        if proc.poll() is not None:
            Gtk.main_quit()
            return False
        return True

    def handle_sig(*_args):
        if proc.poll() is None:
            proc.terminate()
        GLib.idle_add(Gtk.main_quit)

    signal.signal(signal.SIGTERM, handle_sig)
    signal.signal(signal.SIGINT, handle_sig)
    GLib.timeout_add(500, check_child)
    try:
        Gtk.main()
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
    return 0


class GnomeWaylandPlayerBackend:
    """GTK4 + GStreamer background playback backend controllable via MPV IPC."""

    def __init__(
        self,
        output: str,
        media_path: Path,
        mpv_options: str,
        geometry: tuple[int, int, int, int] | None,
    ):
        self.output = output
        self.media_path = Path(media_path).expanduser().resolve()
        self.geometry = geometry
        self.props = parse_mpv_options_string(mpv_options)
        self.props["path"] = str(self.media_path)
        self.props["pause"] = False
        self.props["track-list"] = []
        self.props["vf"] = []

        self._app = None
        self._window = None
        self._picture = None
        self._playbin = None
        self._videobalance = None
        self._gst = None
        self._media_file = None
        self._lock = threading.RLock()

    def build_and_run(self, socket_path: Path) -> int:
        import gi
        gi.require_version("Gtk", "4.0")
        gi.require_version("Gdk", "4.0")
        from gi.repository import Gio, GLib, Gtk

        gst_available = False
        try:
            gi.require_version("Gst", "1.0")
            from gi.repository import Gst
            Gst.init(None)
            gst_available = Gst.ElementFactory.find("playbin") is not None and Gst.ElementFactory.find("gtk4paintablesink") is not None
            self._gst = Gst if gst_available else None
        except Exception:
            self._gst = None

        ipc_server = MpvIpcShimServer(socket_path, self)
        ipc_server.start()

        app = Gtk.Application(
            application_id="io.github.kebemouhamet08.MPVpaperEngine",
            flags=Gio.ApplicationFlags.NON_UNIQUE,
        )
        self._app = app

        def on_activate(gtk_app):
            win = Gtk.ApplicationWindow(application=gtk_app)
            title = f"mpvpaper-engine-bg:{self.output}"
            if self.geometry is not None:
                x, y, w, h = self.geometry
                title = f"{title}@{x},{y},{w}x{h}"
                win.set_default_size(max(1, w), max(1, h))
            win.set_title(title)
            win.set_decorated(False)
            win.set_can_focus(False)
            win.set_focusable(False)

            picture = Gtk.Picture()
            picture.set_can_shrink(True)
            self._apply_fit_widget(picture)
            win.set_child(picture)
            self._window = win
            self._picture = picture

            self._load_media_on_main(self.media_path)
            win.set_visible(True)

        app.connect("activate", on_activate)
        signal.signal(signal.SIGTERM, lambda *_: GLib.idle_add(self.quit))
        signal.signal(signal.SIGINT, lambda *_: GLib.idle_add(self.quit))
        try:
            return app.run([])
        finally:
            self._teardown_gst()
            ipc_server.stop()

    def _apply_fit_widget(self, picture) -> None:
        from gi.repository import Gtk
        if not self.props.get("keepaspect", True):
            picture.set_content_fit(Gtk.ContentFit.FILL)
        elif float(self.props.get("panscan", 1.0)) < 0.5:
            picture.set_content_fit(Gtk.ContentFit.CONTAIN)
        else:
            picture.set_content_fit(Gtk.ContentFit.COVER)

    def _teardown_gst(self) -> None:
        if self._picture is not None:
            try:
                self._picture.set_paintable(None)
            except Exception:
                pass
        if self._playbin is not None and self._gst is not None:
            try:
                bus = self._playbin.get_bus()
                if bus is not None:
                    bus.remove_signal_watch()
            except Exception:
                pass
            self._playbin.set_state(self._gst.State.NULL)
            self._playbin = None
            self._videobalance = None
        if self._media_file is not None:
            try:
                self._media_file.clear()
            except Exception:
                pass
            self._media_file = None

    def _load_media_on_main(self, path: Path) -> None:
        from gi.repository import Gtk
        self._teardown_gst()
        self.media_path = Path(path).expanduser().resolve()
        self.props["path"] = str(self.media_path)
        self.props["pause"] = False

        if self._picture is None:
            return

        if self.media_path.suffix.casefold() in IMAGE_SUFFIXES:
            self._picture.set_filename(str(self.media_path))
            return

        if self._gst is not None:
            Gst = self._gst
            playbin = Gst.ElementFactory.make("playbin", "player")
            sink = Gst.ElementFactory.make("gtk4paintablesink", "sink")
            videobalance = Gst.ElementFactory.make("videobalance", "balance")
            if playbin is not None and sink is not None:
                if videobalance is not None:
                    playbin.set_property("video-filter", videobalance)
                    self._videobalance = videobalance
                    self._sync_gst_color()
                playbin.set_property("video-sink", sink)
                playbin.set_property("uri", self.media_path.as_uri())
                playbin.set_property("mute", bool(self.props.get("muted", True)))
                playbin.set_property("volume", max(0.0, min(1.0, float(self.props.get("volume", 0)) / 100.0)))
                try:
                    playbin.set_property("buffer-size", 8 * 1024 * 1024)
                except Exception:
                    pass

                def on_about_to_finish(_elem):
                    if self.props.get("loop", True):
                        playbin.set_property("uri", self.media_path.as_uri())

                playbin.connect("about-to-finish", on_about_to_finish)

                bus = playbin.get_bus()
                bus.add_signal_watch()

                def on_message(_bus, msg):
                    if msg.type == Gst.MessageType.ERROR:
                        err, _debug = msg.parse_error()
                        print(f"GStreamer playback error: {err}", file=sys.stderr)
                        self._teardown_gst()
                        self._start_gtk_media_fallback()
                        return
                    if msg.type == Gst.MessageType.EOS and self.props.get("loop", True):
                        playbin.seek(
                            float(self.props.get("speed", 1.0)),
                            Gst.Format.TIME,
                            Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
                            Gst.SeekType.SET,
                            0,
                            Gst.SeekType.NONE,
                            0,
                        )
                        playbin.set_state(Gst.State.PLAYING)

                bus.connect("message", on_message)
                self._playbin = playbin
                self._picture.set_paintable(sink.props.paintable)
                playbin.set_state(Gst.State.PLAYING)
                speed = float(self.props.get("speed", 1.0))
                if speed != 1.0:
                    self._apply_gst_speed(speed)
                return

        self._start_gtk_media_fallback()

    def _start_gtk_media_fallback(self) -> None:
        from gi.repository import Gtk
        if self._picture is None:
            return
        media_file = Gtk.MediaFile.new_for_filename(str(self.media_path))
        media_file.set_loop(bool(self.props.get("loop", True)))
        media_file.set_muted(bool(self.props.get("muted", True)))
        media_file.set_volume(max(0.0, min(1.0, float(self.props.get("volume", 0)) / 100.0)))
        media_file.play()
        self._media_file = media_file
        self._picture.set_paintable(media_file)

    def _sync_gst_color(self) -> None:
        if self._videobalance is None:
            return
        self._videobalance.set_property("brightness", max(-1.0, min(1.0, float(self.props.get("brightness", 0)) / 100.0)))
        self._videobalance.set_property("contrast", max(0.0, min(2.0, 1.0 + float(self.props.get("contrast", 0)) / 100.0)))
        self._videobalance.set_property("saturation", max(0.0, min(2.0, 1.0 + float(self.props.get("saturation", 0)) / 100.0)))
        self._videobalance.set_property("hue", max(-1.0, min(1.0, float(self.props.get("hue", 0)) / 100.0)))

    def _apply_gst_speed(self, speed: float) -> None:
        if self._playbin is None or self._gst is None:
            return
        Gst = self._gst
        ok, pos = self._playbin.query_position(Gst.Format.TIME)
        cur = pos if ok else 0
        self._playbin.seek(
            float(speed),
            Gst.Format.TIME,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
            Gst.SeekType.SET,
            cur,
            Gst.SeekType.NONE,
            0,
        )

    def get_property(self, name: str) -> Any:
        with self._lock:
            if name == "time-pos" and self._playbin is not None and self._gst is not None:
                ok, pos = self._playbin.query_position(self._gst.Format.TIME)
                return round(pos / self._gst.SECOND, 3) if ok else 0.0
            if name == "duration" and self._playbin is not None and self._gst is not None:
                ok, dur = self._playbin.query_duration(self._gst.Format.TIME)
                return round(dur / self._gst.SECOND, 3) if ok else None
            if name == "loop-file":
                return "inf" if self.props.get("loop", True) else "no"
            if name == "mute":
                return bool(self.props.get("muted", True))
            if name == "keepaspect":
                return bool(self.props.get("keepaspect", True))
            if name == "video-unscaled":
                return bool(self.props.get("video_unscaled", False))
            return self.props.get(name)

    def set_property(self, name: str, value: Any) -> None:
        from gi.repository import GLib
        with self._lock:
            if name == "pause":
                paused = bool(value)
                self.props["pause"] = paused
                GLib.idle_add(self._set_paused_main, paused)
            elif name == "volume":
                vol = max(0, min(100, int(round(float(value)))))
                self.props["volume"] = vol
                GLib.idle_add(self._set_volume_main, vol)
            elif name == "mute":
                muted = bool(value)
                self.props["muted"] = muted
                GLib.idle_add(self._set_mute_main, muted)
            elif name == "speed":
                speed = float(value)
                self.props["speed"] = speed
                GLib.idle_add(self._apply_gst_speed, speed)
            elif name == "loop-file":
                loop = str(value) != "no" and bool(value)
                self.props["loop"] = loop
                if self._media_file is not None:
                    GLib.idle_add(self._media_file.set_loop, loop)
            elif name in {"brightness", "contrast", "gamma", "saturation", "hue"}:
                self.props[name] = int(round(float(value)))
                GLib.idle_add(self._sync_gst_color)
            elif name in {"panscan", "keepaspect", "video-unscaled"}:
                key = "video_unscaled" if name == "video-unscaled" else name
                self.props[key] = value
                if self._picture is not None:
                    GLib.idle_add(self._apply_fit_widget, self._picture)
            else:
                self.props[name] = value

    def _set_paused_main(self, paused: bool) -> bool:
        if self._playbin is not None and self._gst is not None:
            self._playbin.set_state(self._gst.State.PAUSED if paused else self._gst.State.PLAYING)
        elif self._media_file is not None:
            if paused:
                self._media_file.pause()
            else:
                self._media_file.play()
        return False


    def _set_volume_main(self, vol: int) -> bool:
        if self._playbin is not None:
            self._playbin.set_property("volume", vol / 100.0)
        elif self._media_file is not None:
            self._media_file.set_volume(vol / 100.0)
        return False

    def _set_mute_main(self, muted: bool) -> bool:
        if self._playbin is not None:
            self._playbin.set_property("mute", muted)
        elif self._media_file is not None:
            self._media_file.set_muted(muted)
        return False

    def loadfile(self, path: Path) -> None:
        from gi.repository import GLib
        GLib.idle_add(self._load_media_on_main, Path(path))

    def seek(self, seconds: float, mode: str = "absolute") -> None:
        from gi.repository import GLib
        GLib.idle_add(self._seek_main, float(seconds), mode)

    def _seek_main(self, seconds: float, mode: str) -> bool:
        if self._playbin is None or self._gst is None:
            return False
        Gst = self._gst
        target_ns = int(max(0.0, seconds) * Gst.SECOND)
        if mode == "relative":
            ok, pos = self._playbin.query_position(Gst.Format.TIME)
            target_ns = max(0, (pos if ok else 0) + int(seconds * Gst.SECOND))
        self._playbin.seek(
            float(self.props.get("speed", 1.0)),
            Gst.Format.TIME,
            Gst.SeekFlags.FLUSH | Gst.SeekFlags.ACCURATE,
            Gst.SeekType.SET,
            target_ns,
            Gst.SeekType.NONE,
            0,
        )
        return False

    def quit(self) -> bool:
        if self._app is not None:
            self._app.quit()
        return False


def run_gnome_wayland_player(
    output: str,
    media_path: Path,
    socket_path: Path,
    mpv_options: str,
    geometry: tuple[int, int, int, int] | None,
) -> int:
    """Run native MPV so GNOME uses the same decoder and IPC as other desktops."""
    mpv_bin = shutil.which("mpv")
    if not mpv_bin:
        print("mpv is required for GNOME Wayland background playback", file=sys.stderr)
        return 1

    title = f"mpvpaper-engine-bg:{output}"
    window_args = []
    if geometry is not None:
        x, y, width, height = geometry
        title += f"@{x},{y},{width}x{height}"
        if width > 0 and height > 0:
            # On Wayland, the compositor may size the top-level window from the
            # media's native dimensions. Request the monitor-sized surface up
            # front; the Shell extension then positions it in the background.
            window_args.append(f"--geometry={width}x{height}")
    socket_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    socket_path.unlink(missing_ok=True)
    extra_args = [f"--{token}" if not token.startswith("--") else token
                  for token in shlex.split(mpv_options)]
    cmd = [
        mpv_bin, "--no-config", "--no-border", "--osc=no", "--force-window=yes",
        *window_args, f"--title={title}", f"--input-ipc-server={socket_path}",
        *extra_args, str(media_path),
    ]
    try:
        proc = subprocess.Popen(cmd)
    except OSError as error:
        print(f"Failed to start MPV: {error}", file=sys.stderr)
        return 1

    def stop_child(*_args):
        if proc.poll() is None:
            proc.terminate()

    signal.signal(signal.SIGTERM, stop_child)
    signal.signal(signal.SIGINT, stop_child)
    try:
        return proc.wait()
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="MPVpaper Engine cross-desktop player")
    parser.add_argument("--backend", choices=["gnome-wayland", "x11"], required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--socket", required=True)
    parser.add_argument("--geometry", default="")
    parser.add_argument("--mpv-options", default="")
    parser.add_argument("media")
    args = parser.parse_args(argv)

    media_path = Path(args.media).expanduser().resolve()
    if not media_path.is_file():
        print(f"Media file not found: {media_path}", file=sys.stderr)
        return 1
    geometry = parse_geometry(args.geometry)
    socket_path = Path(args.socket).expanduser()

    if args.backend == "x11":
        return run_x11_player(args.output, media_path, socket_path, args.mpv_options, geometry)
    return run_gnome_wayland_player(args.output, media_path, socket_path, args.mpv_options, geometry)


if __name__ == "__main__":
    raise SystemExit(main())
