#!/usr/bin/env python3
"""Nova 2 monitor/menu lifecycle. Idle work is driven only by Hyprland IPC.
Waybar owns the GTK hover events, input mask, animation and one-shot timer.
"""
import argparse
import asyncio
import copy
import fcntl
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import liquid_config
DEFAULTS = {
    'enabled': True, 'band_height': 8, 'notch_width': 340, 'notch_depth': 24,
    'collapse_delay_ms': 3000, 'transition_ms': 220, 'hide_delay_ms': 1200,
    'shortcut': 'SUPER CTRL, F8',
    'menu_layers': ['rofi', 'swaync-control-center', 'wlogout', 'selection', 'slurp'],
    'menu_classes': ['deblestia-bar-media', 'mpvpaper-engine-quick-menu'],
}


def read_settings(path):
    user = json.loads(path.read_text())
    if not isinstance(user, dict): raise ValueError('settings.json: objet attendu')
    settings = {**copy.deepcopy(DEFAULTS), **user}
    settings['nova_liquid_flow'] = liquid_config.validate(user.get('nova_liquid_flow', {}))
    # Legacy values remain effective unless their nested replacements are supplied.
    inactivity = settings['nova_liquid_flow']['inactivity']
    explicit = user.get('nova_liquid_flow', {}).get('inactivity', {})
    for old, new in [('collapse_delay_ms','expanded_to_compact_ms'), ('hide_delay_ms','compact_to_hidden_ms')]:
        if old in user and new not in explicit: inactivity[new] = user[old]
    if 'transition_ms' in user and 'animation' not in user.get('nova_liquid_flow', {}):
        for key in settings['nova_liquid_flow']['animation']:
            if key.endswith('_duration_ms'): settings['nova_liquid_flow']['animation'][key] = user['transition_ms']
    if type(settings['enabled']) is not bool:
        raise ValueError('enabled doit être true ou false')
    limits = {'band_height': (2, 16), 'notch_width': (80, 600),
              'notch_depth': (4, 40), 'collapse_delay_ms': (100, 60000),
              'transition_ms': (0, 1000), 'hide_delay_ms': (100, 60000)}
    for name, (low, high) in limits.items():
        if type(settings[name]) is not int or not low <= settings[name] <= high:
            raise ValueError(f'{name}: entier attendu entre {low} et {high}')
    if not isinstance(settings['shortcut'], str) or len(settings['shortcut'].split(',')) != 2 or '\n' in settings['shortcut']:
        raise ValueError('shortcut: format MODIFIERS, KEY attendu')
    shortcut_identity(settings['shortcut'])
    for name in ('menu_layers', 'menu_classes'):
        if not isinstance(settings[name], list) or not all(isinstance(x, str) for x in settings[name]):
            raise ValueError(f'{name}: liste de noms attendue')
    return settings


def shortcut_identity(shortcut):
    modifiers, key = [part.strip() for part in shortcut.split(',')]
    masks = {'SHIFT': 1, 'CTRL': 4, 'CONTROL': 4, 'ALT': 8, 'SUPER': 64, 'WIN': 64, 'MOD4': 64}
    mask = 0
    for modifier in modifiers.upper().split():
        if modifier not in masks: raise ValueError(f'Modificateur inconnu: {modifier}')
        mask |= masks[modifier]
    if not key or not all(c.isalnum() or c in '_-' for c in key): raise ValueError('Touche invalide')
    return mask, key.upper()


def runtime_dir():
    base = os.environ.get('XDG_RUNTIME_DIR')
    if not base:
        raise RuntimeError('XDG_RUNTIME_DIR est requis dans la session Wayland')
    root = Path(base) / 'nova-mini'
    root.mkdir(mode=0o700, exist_ok=True)
    return root


def output_key(name):
    return hashlib.sha256(name.encode()).hexdigest()[:12]


def config_for_output(templates, name):
    # Retain the exact existing primary/secondary module sets and actions.
    original = next((x for x in templates if x.get('output') == name), templates[-1])
    config = copy.deepcopy(original)
    config['output'] = name
    config['exclusive'] = False  # native module owns a stable exclusive zone
    config['ipc'] = False       # no sway-bar IPC in this Hyprland profile
    return config


def menu_owners(layers, clients, monitors, settings):
    """Stable menu identity -> connector. No polling and no process-name guessing."""
    owners = {}
    names = {m['id']: m['name'] for m in monitors}
    for output, data in layers.items():
        for surfaces in data.get('levels', {}).values():
            for layer in surfaces:
                if layer.get('namespace') in settings['menu_layers']:
                    owners['layer:' + layer['address']] = output
    for client in clients:
        if client.get('class') in settings['menu_classes'] or client.get('initialClass') in settings['menu_classes']:
            if client.get('monitor') in names:
                owners['window:' + client['address']] = names[client['monitor']]
    return owners


async def hypr_json(kind):
    proc = await asyncio.create_subprocess_exec('hyprctl', '-j', kind,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), 3)
    except asyncio.TimeoutError:
        proc.kill(); await proc.wait(); raise RuntimeError('hyprctl a expiré')
    if proc.returncode:
        raise RuntimeError(err.decode(errors='replace'))
    return json.loads(out)


async def module_request(root, output, command, response=False):
    target = root / (output_key(output) + '.sock')
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    sock.setblocking(False)
    temp = None
    try:
        if response:
            fd, temp = tempfile.mkstemp(prefix='reply-', dir=root)
            os.close(fd); os.unlink(temp); sock.bind(temp)
        await asyncio.get_running_loop().sock_sendto(sock, command.encode(), str(target))
        if response:
            data = await asyncio.wait_for(asyncio.get_running_loop().sock_recv(sock, 4096), 1)
            return json.loads(data)
    except (FileNotFoundError, ConnectionRefusedError, asyncio.TimeoutError):
        return None
    finally:
        sock.close()
        if temp:
            Path(temp).unlink(missing_ok=True)


class Controller:
    def __init__(self, settings_path, config_root, module):
        self.settings_path = settings_path
        self.settings = read_settings(settings_path)
        self.config_root = config_root
        self.module = module
        self.root = runtime_dir()
        self.children = {}
        self.panel_children = {}
        self.monitors = []
        self.menus = {}
        self.fullscreen = set()
        self.failed_outputs = set()
        self.restart_counts = {}
        self.stopping = asyncio.Event()
        self.dirty = asyncio.Event()
        self.tasks = set()
        self.ready_tasks = {}
        self.shortcut = None
        self.settle_handle = None

    def task(self, coroutine):
        t = asyncio.create_task(coroutine)
        self.tasks.add(t); t.add_done_callback(self.tasks.discard)
        return t

    async def launch(self, monitor):
        name = monitor['name']
        templates = json.loads((self.config_root / 'configs/[Deblestia] Nova 2').read_text())
        config = config_for_output(templates, name)
        path = self.root / (output_key(name) + '.json')
        path.write_text(json.dumps(config))
        env = dict(os.environ)
        env['GTK_MODULES'] = ':'.join(filter(None, [env.get('GTK_MODULES'), str(self.module)]))
        env['NOVA_MINI_SOCKET'] = str(self.root / (output_key(name) + '.sock'))
        panel_socket = self.root / (output_key(name) + '.panel.sock')
        env['NOVA_PANEL_SOCKET'] = str(panel_socket)
        panel_env = dict(os.environ, NOVA_MINI_SOCKET=env['NOVA_MINI_SOCKET'])
        for key, setting in [('BAND', 'band_height'), ('DEPTH', 'notch_depth'),
                             ('WIDTH', 'notch_width'), ('DELAY', 'collapse_delay_ms'),
                             ('TRANSITION', 'transition_ms'), ('HIDE_DELAY', 'hide_delay_ms')]:
            env['NOVA_MINI_' + key] = str(self.settings[setting])
        env.update(liquid_config.environment(self.settings['nova_liquid_flow']))
        env['NOVA_MINI_ALWAYS'] = '0' if self.settings['enabled'] else '1'
        log = (self.root / (output_key(name) + '.log')).open('a')
        try:
            child = await asyncio.create_subprocess_exec('waybar', '-c', str(path), '-s',
                str(self.config_root / 'styles/[Deblestia] Nova 2.css'), env=env,
                stdout=log, stderr=log, start_new_session=True)
        finally:
            log.close()
        self.children[name] = child
        self.task(self.watch(name, child))
        self.ready_tasks[name] = self.task(self.wait_ready(name, child))
        panel = await asyncio.create_subprocess_exec(sys.executable, str(HERE/'panel.py'), name,
            str(panel_socket), env=panel_env, stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL, start_new_session=True)
        self.panel_children[name] = panel

    async def wait_ready(self, name, child):
        # Bounded startup handshake only; there is no idle polling loop.
        for _ in range(50):
            if child.returncode is not None: return
            status = await module_request(self.root, name, 'status', True)
            if status and status['ready']:
                await module_request(self.root, name, 'fullscreen ' + str(int(name in self.fullscreen)))
                for key, owner in self.menus.items():
                    if owner == name: await module_request(self.root, name, 'hold ' + key)
                return
            await asyncio.sleep(.1)
        print(f'Nova mini: module non prêt sur {name}; consulter {self.root}', file=sys.stderr)

    async def watch(self, name, child):
        started = asyncio.get_running_loop().time()
        code = await child.wait()
        if self.children.get(name) is child:
            self.children.pop(name, None)
            self.failed_outputs.add(name)
            panel = self.panel_children.pop(name, None)
            await self.stop_process_group(panel, 2)
            if self.stopping.is_set(): return
            if asyncio.get_running_loop().time() - started >= 60:
                self.restart_counts[name] = 0
            attempts = self.restart_counts.get(name, 0)
            if attempts >= 3:
                print(f'Waybar {name} arrêté ({code}). Trois relances échouées; consulter {self.root}.', file=sys.stderr)
                return
            self.restart_counts[name] = attempts + 1
            print(f'Waybar {name} arrêté ({code}); relance {attempts + 1}/3.', file=sys.stderr)
            # One bounded retry timer after exit, never an idle polling loop.
            await asyncio.sleep(2 ** attempts)
            if not self.stopping.is_set():
                self.failed_outputs.discard(name)
                self.dirty.set()

    async def stop_process_group(self, child, timeout):
        if child and child.returncode is None:
            try: os.killpg(child.pid, signal.SIGTERM)
            except ProcessLookupError: pass
            try: await asyncio.wait_for(child.wait(), timeout)
            except asyncio.TimeoutError:
                try: os.killpg(child.pid, signal.SIGKILL)
                except ProcessLookupError: pass
                await child.wait()

    async def remove(self, name):
        pending = self.ready_tasks.pop(name, None)
        if pending and not pending.done(): pending.cancel()
        self.failed_outputs.discard(name)
        child = self.children.pop(name, None)
        await self.stop_process_group(child, 3)
        panel = self.panel_children.pop(name, None)
        await self.stop_process_group(panel, 2)
        (self.root / (output_key(name) + '.sock')).unlink(missing_ok=True)
        (self.root / (output_key(name) + '.panel.sock')).unlink(missing_ok=True)

    async def reconcile(self):
        try:
            monitors, layers, clients = await asyncio.gather(
                hypr_json('monitors'), hypr_json('layers'), hypr_json('clients'))
            monitors = [m for m in monitors if not m.get('disabled') and m.get('mirrorOf', 'none') == 'none']
            wanted = {m['name'] for m in monitors}
            self.failed_outputs.intersection_update(wanted)
            for name in list(self.children):
                if name not in wanted: await self.remove(name)
            self.monitors = monitors
            fullscreen = liquid_config.immersive_outputs(monitors, clients)
            for name in self.fullscreen ^ fullscreen:
                await module_request(self.root, name, 'fullscreen ' + str(int(name in fullscreen)))
            self.fullscreen = fullscreen
            owners = menu_owners(layers, clients, monitors, self.settings)
            for key, name in self.menus.items():
                if owners.get(key) != name: await module_request(self.root, name, 'release ' + key)
            for key, name in owners.items():
                if self.menus.get(key) != name: await module_request(self.root, name, 'hold ' + key)
            self.menus = owners
            for monitor in monitors:
                if monitor['name'] not in self.children and monitor['name'] not in self.failed_outputs:
                    await self.launch(monitor)
        except (OSError, ValueError, RuntimeError) as error:
            print(f'Nova mini: {error}', file=sys.stderr)

    async def reconcile_events(self):
        while not self.stopping.is_set():
            await self.dirty.wait()
            # Hyprland emits closelayer before removing the surface from its
            # snapshot. Coalesce the event burst and query after that commit.
            await asyncio.sleep(.1)
            self.dirty.clear()
            await self.reconcile()

    async def events(self):
        signature = os.environ['HYPRLAND_INSTANCE_SIGNATURE']
        path = Path(os.environ['XDG_RUNTIME_DIR']) / 'hypr' / signature / '.socket2.sock'
        reader, writer = await asyncio.open_unix_connection(path)
        await self.reconcile()
        self.task(self.reconcile_events())
        try:
            while not self.stopping.is_set():
                line = await reader.readline()
                if not line: break
                event = line.split(b'>>', 1)[0]
                if event in {b'monitoradded', b'monitorremoved', b'configreloaded',
                             b'openlayer', b'closelayer', b'openwindow', b'closewindow', b'movewindowv2', b'fullscreen', b'activewindowv2', b'windowtitle', b'windowtitlev2', b'workspace',
                             b'focusedmon', b'activespecial', b'monitoraddedv2'}:
                    if event == b'configreloaded': await self.bind_shortcut()
                    self.dirty.set()
                    if event in {b'closelayer', b'closewindow'}:
                        # Fading surfaces remain in Hyprland's JSON after the
                        # close event. One delayed snapshot observes their removal.
                        if self.settle_handle: self.settle_handle.cancel()
                        self.settle_handle = asyncio.get_running_loop().call_later(.5, self.dirty.set)
        finally:
            writer.close(); await writer.wait_closed()
            self.stopping.set()

    async def unbind_shortcut(self):
        if not self.shortcut: return
        mask, key = shortcut_identity(self.shortcut)
        bindings = await hypr_json('binds')
        matches = [b for b in bindings if b['modmask'] == mask and b['key'].upper() == key]
        # Never erase a user's shortcut added while we were running.
        if matches and all(str(HERE / 'controller.py') in b.get('arg', '') for b in matches):
            p = await asyncio.create_subprocess_exec('hyprctl', 'keyword', 'unbind', self.shortcut,
                                                     stdout=asyncio.subprocess.DEVNULL)
            await p.wait()
        self.shortcut = None

    async def bind_shortcut(self):
        await self.unbind_shortcut()
        shortcut = self.settings['shortcut']
        mask, key = shortcut_identity(shortcut)
        bindings = await hypr_json('binds')
        if any(b['modmask'] == mask and b['key'].upper() == key for b in bindings):
            print(f'Nova mini: raccourci {shortcut} déjà occupé, choisissez-en un autre dans settings.json.', file=sys.stderr)
            return
        import shlex
        command = f'{shortcut}, exec, /usr/bin/python3 {shlex.quote(str(HERE / "controller.py"))} open'
        p = await asyncio.create_subprocess_exec('hyprctl', 'keyword', 'bind', command,
                                                 stdout=asyncio.subprocess.DEVNULL)
        await p.wait()
        if not p.returncode: self.shortcut = shortcut

    async def request(self, reader, writer):
        try:
            data = await asyncio.wait_for(reader.readline(), 2)
            request = json.loads(data)
            if not isinstance(request, dict): raise ValueError('Objet JSON attendu')
            action = request['action']
            selected = request.get('output')
            if action == 'stop': self.stopping.set(); answer = {'ok': True}
            elif action == 'status':
                answer = {name: {'pid': child.pid, 'state': await module_request(self.root, name, 'status', True)}
                          for name, child in list(self.children.items())}
            elif action in ('open', 'always', 'mini', 'notify'):
                if selected is not None and not isinstance(selected, str): raise ValueError('Écran invalide')
                if action == 'open' and not selected:
                    monitors = await hypr_json('monitors')
                    selected = next((m['name'] for m in monitors if m.get('focused')), None)
                names = [selected] if selected else list(self.children)
                if any(name not in self.children for name in names): raise ValueError('Écran absent')
                for name in names: await module_request(self.root, name, action)
                if action in ('always', 'mini') and not selected:
                    self.settings['enabled'] = action == 'mini'
                    saved = self.settings_path.with_suffix('.tmp')
                    saved.write_text(json.dumps(self.settings, indent=2) + '\n')
                    saved.replace(self.settings_path)
                answer = {'ok': True}
            else: raise ValueError('Commande inconnue')
        except (ValueError, KeyError, OSError, RuntimeError, asyncio.TimeoutError) as error:
            answer = {'error': str(error)}
        writer.write((json.dumps(answer)+'\n').encode()); await writer.drain()
        writer.close(); await writer.wait_closed()

    async def run(self):
        lock = (self.root / 'controller.lock').open('w')
        try: fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError: return
        endpoint = self.root / 'control.sock'; endpoint.unlink(missing_ok=True)
        server = await asyncio.start_unix_server(self.request, path=endpoint)
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGTERM, signal.SIGINT): loop.add_signal_handler(sig, self.stopping.set)
        event_task = self.task(self.events())
        def event_done(task):
            if not task.cancelled() and task.exception():
                print(f'Nova mini IPC: {task.exception()}', file=sys.stderr)
            self.stopping.set()
        event_task.add_done_callback(event_done)
        try: await self.bind_shortcut()
        except (OSError, ValueError, RuntimeError) as error:
            print(f"Nova mini raccourci: {error}", file=sys.stderr)
        try: await self.stopping.wait()
        finally:
            server.close(); await server.wait_closed()
            if self.settle_handle: self.settle_handle.cancel()
            for name in list(self.children): await self.remove(name)
            for task in list(self.tasks): task.cancel()
            await asyncio.gather(*self.tasks, return_exceptions=True)
            try: await self.unbind_shortcut()
            except (OSError, RuntimeError): pass
            endpoint.unlink(missing_ok=True)
            lock.close()


async def main(args):
    if args.action == 'run':
        await Controller(args.settings, args.config_root, args.module).run()
    else:
        reader, writer = await asyncio.open_unix_connection(runtime_dir() / 'control.sock')
        writer.write((json.dumps({'action': args.action, 'output': args.output})+'\n').encode())
        await writer.drain(); answer = json.loads(await reader.readline())
        writer.close(); await writer.wait_closed()
        if args.action == 'stop':
            for _ in range(60):
                if not (runtime_dir() / 'control.sock').exists(): break
                await asyncio.sleep(.1)
        print(json.dumps(answer, ensure_ascii=False, indent=2))
        if 'error' in answer: raise RuntimeError(answer['error'])
        if args.action == 'status' and not answer:
            raise RuntimeError('contrôleur actif mais aucune barre Waybar en cours')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['run','open','mini','always','status','stop','notify'])
    parser.add_argument('--output')
    parser.add_argument('--settings', type=Path, default=HERE / 'settings.json')
    parser.add_argument('--config-root', type=Path, default=HERE.parent)
    parser.add_argument('--module', type=Path, default=Path(os.environ.get('XDG_CACHE_HOME', str(Path.home()/'.cache'))) / 'deblestia/nova-mini.so')
    try: asyncio.run(main(parser.parse_args()))
    except (OSError, ValueError, RuntimeError) as error:
        print(f'Nova mini: {error}', file=sys.stderr); sys.exit(1)
