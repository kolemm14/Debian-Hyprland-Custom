#!/usr/bin/env python3
"""Watch PipeWire capture links and publish only changes to the privacy indicators."""

import codecs
import json
import os
import signal
import subprocess
import sys
from collections import defaultdict

PREFIX = "PipeWire:Interface:"
AUDIO_SOURCES = {"Audio/Source", "Audio/Source/Virtual", "Audio/Duplex"}


def messages(stream):
    """Read the initial pw-dump array and each subsequent array of changes."""
    decoder = json.JSONDecoder()
    utf8 = codecs.getincrementaldecoder("utf-8")()
    pending = ""
    while chunk := os.read(stream.fileno(), 65536):
        pending += utf8.decode(chunk)
        while pending := pending.lstrip():
            try:
                frame, end = decoder.raw_decode(pending)
            except json.JSONDecodeError:
                break
            yield frame
            pending = pending[end:]


def update_graph(graph, changes):
    for entry in changes:
        ident = entry["id"]
        if entry.get("info", False) is None or entry.get("type", False) is None:
            graph.pop(ident, None)
            continue
        previous = graph.get(ident, {})
        kind = entry.get("type", previous.get("type"))
        if kind not in (PREFIX + "Node", PREFIX + "Link"):
            graph.pop(ident, None)
            continue
        info = {**previous.get("info", {}), **entry.get("info", {})}
        graph[ident] = {"type": kind, "info": info}


def capture_apps(graph):
    nodes = {ident: obj["info"].get("props", {}) for ident, obj in graph.items()
             if obj["type"] == PREFIX + "Node"}
    peers = defaultdict(list)
    for obj in graph.values():
        link = obj["info"]
        if obj["type"] != PREFIX + "Link" or link.get("state") != "active":
            continue
        source, target = link.get("output-node-id"), link.get("input-node-id")
        peers[source].append(nodes.get(target, {}))
        peers[target].append(nodes.get(source, {}))
    apps = [set(), set(), set()]
    for ident, node in nodes.items():
        if node.get("stream.capture.sink") in (True, "true") or node.get("node.name") == "end4pC":
            continue
        kind = node.get("media.class")
        links = peers[ident]
        name = str(node.get("application.name") or node.get("node.name") or "?")
        name = name.replace("\t", " ").replace("\r", " ").replace("\n", " ")
        if kind == "Stream/Input/Audio":
            if any(peer.get("media.class") in AUDIO_SOURCES for peer in links) and all(
                peer.get("device.class") != "monitor" for peer in links
            ):
                apps[0].add(name)
        elif kind == "Stream/Input/Video":
            sources = [peer for peer in links if peer.get("media.class") == "Video/Source"]
            if sources:
                camera = any(
                    peer.get("device.api") in ("v4l2", "libcamera")
                    or str(peer.get("node.name", "")).startswith(("v4l2_input", "libcamera_input"))
                    for peer in sources
                )
                apps[1 if camera else 2].add(name)
        elif kind == "Stream/Output/Video":
            apps[2].add(name)
    return "\t".join(", ".join(sorted(names)) for names in apps)


def watch(stream):
    previous = None
    graph = {}
    for changes in messages(stream):
        update_graph(graph, changes)
        current = capture_apps(graph)
        if current != previous:
            print(current, flush=True)
            previous = current


def stop(_signum, _frame):
    raise SystemExit(0)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, stop)
    if sys.argv[1:] == ["--stdin"]:
        watch(sys.stdin.buffer)
    else:
        with subprocess.Popen(["pw-dump", "--monitor", "--no-colors"], stdout=subprocess.PIPE) as monitor:
            try:
                watch(monitor.stdout)
            finally:
                if monitor.poll() is None:
                    monitor.terminate()
