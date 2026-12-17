"""Single per-screen authority, durable intentions and independent runtime failures."""
import logging
from pathlib import Path
import shutil
import threading

from ..config import validate_output_name, save_config, load_config
from ..models import OutputMode, PlaybackStatus
from ..systemd import SystemdManager, runtime_description
from .project_detector import detect_project
from .lwe_runtime import LweRuntime
from .mpv_runtime import MpvRuntime
from .walpe_runtime import WalpeRuntime

LOGGER = logging.getLogger(__name__)


class RuntimeManager:
    def __init__(self, *, mpv=None, lwe=None, systemd=None, config=None, paths=None,
                 monitor_detector=None, persist=False, walpe=None):
        self.systemd = systemd or SystemdManager()
        self.mpv = mpv or MpvRuntime()
        self.lwe = lwe or LweRuntime(systemd=self.systemd)
        self.walpe = walpe or WalpeRuntime(systemd=self.systemd)
        self.config, self.paths, self.persist = config, paths, persist
        self.monitor_detector = monitor_detector
        self.records = {}
        self._connected = set()
        self._lock = threading.RLock()

    def connected(self):
        if self.monitor_detector is None:
            from ..monitors import detect_all_monitors
            return {m.name for m in detect_all_monitors()}
        return {m.name for m in self.monitor_detector()}

    def _media_backend(self):
        from ..system_integration import detect_environment
        env = detect_environment(which=shutil.which)
        backend = env.video_backend
        if not env.supports_video_wallpaper or backend == 'unsupported':
            return 'unsupported', False, [f'Aucun moteur de fond compatible détecté pour {env.desktop}.']
        if backend == 'walpe':
            caps = self.walpe.capabilities()
            return backend, caps['available'], ([] if caps['available'] else [
                f"Dépendances WalPE manquantes : {', '.join(caps['missing'])}"])
        if backend == 'mpvpaper':
            available = shutil.which('mpvpaper') is not None
            return backend, available, ([] if available else ['mpvpaper is not installed'])
        if backend == 'plasma_plugin':
            return backend, True, []
        if backend in {'gnome_wayland', 'x11_mpv'}:
            return backend, True, []
        return 'unsupported', False, [f'Moteur inconnu : {backend}']

    @staticmethod
    def validate_output(output):
        if not validate_output_name(output) or output == '*':
            raise ValueError('A concrete monitor name is required')

    def diagnose(self, path, *, options=None):
        try:
            project = detect_project(path)
        except (ValueError, OSError) as error:
            return {'type': 'unknown', 'runtime': None, 'engine_available': False,
                    'runtime_available': False, 'runtime_ready': False,
                    'wallpaper_compatible': False, 'compatibility': 'incompatible',
                    'reason': str(error), 'missing_requirements': [str(error)], 'web_enabled': False}
        if project.kind in {'video', 'image'}:
            runtime_name, available, missing = self._media_backend()
            return {'type': project.kind, 'runtime': runtime_name,
                    'engine_available': available, 'runtime_available': available,
                    'runtime_ready': available, 'wallpaper_compatible': None,
                    'compatibility': 'unknown', 'web_enabled': False,
                    'missing_requirements': missing,
                    'reason': 'Media rendering not yet verified' if available else (missing[0] if missing else 'runtime missing')}
        runtime_name, available, missing = self._media_backend()
        from ..system_integration import detect_environment
        environment = detect_environment(which=shutil.which)
        if project.kind == 'scene' and environment.video_backend == 'gnome_wayland':
            return {'type': project.kind, 'runtime': 'unsupported',
                    'engine_available': False, 'runtime_available': False,
                    'runtime_ready': False, 'wallpaper_compatible': False,
                    'compatibility': 'incompatible',
                    'reason': 'L’intégration GNOME Engine gère les images et vidéos; les scènes Steam ne sont pas encore intégrées à son renderer.',
                    'missing_requirements': [], 'web_enabled': False}
        if runtime_name == 'walpe' and available and project.kind == 'scene':
            return {'type': project.kind, 'runtime': 'walpe', 'engine_available': True,
                    'runtime_available': True, 'runtime_ready': True,
                    'wallpaper_compatible': None, 'compatibility': 'unknown',
                    'reason': 'WalPE will confirm loading on the selected output',
                    'missing_requirements': [], 'web_enabled': False}
        if runtime_name == 'unsupported' or not available:
            reason = missing[0] if missing else 'mpvpaper is not installed'
            return {'type': project.kind, 'runtime': runtime_name,
                    'engine_available': False, 'runtime_available': False,
                    'runtime_ready': False, 'wallpaper_compatible': False,
                    'compatibility': 'incompatible', 'reason': reason,
                    'missing_requirements': missing, 'web_enabled': False}
        caps = self._lwe(options).capabilities().to_dict()
        reason = 'Web blocked: CEF security policy not validated' if project.kind == 'web' else caps['error']
        return {**caps, 'type': project.kind, 'runtime': 'linux-wallpaperengine',
                'wallpaper_compatible': None, 'compatibility': 'unknown',
                'runtime_ready': caps['runtime_ready'] and project.kind != 'web',
                'reason': reason, 'blocked_reason': reason}

    def _lwe(self, options):
        if options and options.get('assets_dir'):
            return LweRuntime(executable=self.lwe.executable, assets_dir=options['assets_dir'],
                              runner=self.lwe.runner, systemd=self.systemd)
        return self.lwe

    def _intent(self, output):
        if self.config is None:
            return {}
        return self.config.outputs.get(output, {})

    def _save(self):
        if self.persist and self.config is not None:
            # GUI may have saved HUD/theme settings since this service started.
            current = load_config(self.paths)
            for section in ('ui', 'theme_sync', 'cache', 'automation'):
                setattr(self.config, section, getattr(current, section))
            save_config(self.config, self.paths)

    def apply(self, output, path=None, *, fps=30, options=None, remember=True):
        if output == '*':
            return self.apply_all(path, options=options, remember=remember)
        self.validate_output(output)
        with self._lock:
            media_runtime, media_ready, media_missing = self._media_backend()
            if media_runtime == 'unsupported':
                raise RuntimeError(media_missing[0])
            if not media_ready:
                raise RuntimeError(media_missing[0] if media_missing else 'mpvpaper is not installed')
            if output not in self.connected():
                raise ValueError(f'Monitor disconnected: {output}')
            project = detect_project(path)
            if project.kind == 'web':
                raise ValueError('Web execution is disabled pending CEF security validation')
            if project.kind == 'scene' and media_runtime == 'gnome_wayland':
                raise RuntimeError('Les scènes Steam ne sont pas encore prises en charge par le renderer GNOME Engine; choisissez une vidéo ou une image.')
            runtime = ('walpe' if project.kind == 'scene' and media_runtime == 'walpe'
                       else 'linux-wallpaperengine' if project.kind == 'scene' else media_runtime)
            options = dict(options or {})
            options = {'fps': options.get('fps', fps), **({'assets_dir': options['assets_dir']} if options.get('assets_dir') else {})}
            lwe = self._lwe(options)
            if runtime == 'walpe':
                command = None
            else:
                command = lwe.command(output, project, fps=options['fps']) if project.kind == 'scene' else None
            if command is None and not media_ready:
                raise RuntimeError(media_missing[0] if media_missing else 'mpvpaper is not installed')
            if self.systemd.unit_status('*') in {'active', 'activating', 'deactivating'}:
                raise RuntimeError('Un ancien fond partagé (wildcard) occupe les écrans. Appliquez d’abord le fond à « Tous les écrans » pour migrer, puis personnalisez chaque écran.')
            before = self.status(output)
            same = before['state'] == 'active' and before.get('description') == runtime_description(runtime, project.path)
            if same:
                same = before.get('runtime_options', {'fps': 30}) == options
            strategy = 'unchanged'
            if not same:
                self.systemd.stop_checked(output)
                try:
                    if runtime == 'walpe':
                        self.walpe.apply(output, project.path)
                        strategy = 'walpe'
                    elif command:
                        lwe.start_command(output, command)
                        strategy = runtime
                    else:
                        strategy = self.mpv.start(output, project)
                except (RuntimeError, ValueError, OSError) as error:
                    self.records[output] = {'screen': output, 'wallpaper': str(project.path),
                        'runtime': runtime, 'project_type': project.kind, 'state': 'failed', 'reason': str(error)}
                    raise
            self.records[output] = {'screen': output, 'wallpaper': str(project.path),
                'runtime': runtime, 'project_type': project.kind, 'runtime_options': options}
            if remember and self.config is not None:
                self.config.mode = OutputMode.INDEPENDENT
                self.config.outputs.pop('*', None)
                self.config.outputs[output] = {**self._intent(output),
                    'wallpaper': str(project.path), 'project_type': project.kind,
                    'runtime': runtime, 'runtime_options': options, 'enabled': True, 'autostart': True}
                self._save()
            return strategy

    def apply_all(self, path=None, *, options=None, remember=True):
        with self._lock:
            media_runtime, media_ready, media_missing = self._media_backend()
            if path is not None:
                media_runtime, media_ready, media_missing = self._media_backend()
                if media_runtime == 'unsupported':
                    raise RuntimeError(media_missing[0])
                if not media_ready:
                    raise RuntimeError(media_missing[0] if media_missing else 'mpvpaper is not installed')
                project = detect_project(path)
                if project.kind == 'web':
                    raise ValueError('Web execution is disabled pending CEF security validation')
                if project.kind == 'scene' and media_runtime == 'gnome_wayland':
                    raise RuntimeError('Les scènes Steam ne sont pas encore prises en charge par le renderer GNOME Engine; choisissez une vidéo ou une image.')
            results = {}
            targets = sorted(self.connected())
            # A deliberate all-screen replacement owns the legacy shared surface.
            # Validate the new media/runtime BEFORE stopping that surface. A single
            # screen request still refuses to blank the other monitors implicitly.
            if path is not None and targets and self.systemd.unit_status('*') in {'active', 'activating', 'deactivating'}:
                project = detect_project(path)
                if project.kind == 'web':
                    raise ValueError('Web execution is disabled pending CEF security validation')
                if project.kind == 'scene':
                    if media_runtime != 'walpe':
                        self._lwe(options).command(targets[0], project, fps=(options or {}).get('fps', 30))
                else:
                    _, media_ready, media_missing = self._media_backend()
                    if not media_ready:
                        raise RuntimeError(media_missing[0] if media_missing else 'mpvpaper is not installed')
                self.systemd.stop_checked('*')
            for output in targets:
                intent = self._intent(output)
                wallpaper = path or intent.get('wallpaper')
                if not wallpaper or (path is None and not intent.get('enabled', intent.get('autostart', True))):
                    results[output] = {'ok': True, 'state': 'skipped'}
                    continue
                try:
                    strategy = self.apply(output, wallpaper, options=options if path else intent.get('runtime_options'), remember=remember)
                    results[output] = {'ok': True, 'strategy': strategy}
                except (RuntimeError, ValueError, OSError) as error:
                    LOGGER.warning('Runtime apply failed for %s: %s', output, error)
                    results[output] = {'ok': False, 'error': str(error)}
            return results

    def stop(self, output, *, remember=True):
        if output == '*':
            return self.stop_all(remember=remember)
        self.validate_output(output)
        with self._lock:
            record = self.records.get(output, self._intent(output))
            if record.get('runtime') == 'walpe':
                return {'ok': False, 'error': 'WalPE ne fournit pas d’arrêt individuel par écran; aucun autre écran ne sera modifié.'}
            if record.get('runtime') == 'plasma_plugin' or self._media_backend()[0] == 'plasma_plugin':
                from ..plasma_wallpaper import PlasmaWallpaperController
                PlasmaWallpaperController().stop(output)
            self.systemd.stop_checked(output)
            self.records.pop(output, None)
            if remember and self.config is not None and output in self.config.outputs:
                self.config.outputs[output]['enabled'] = False
                self.config.outputs[output]['autostart'] = False
                self._save()
        return {'ok': True}

    def stop_all(self, *, remember=True):
        outputs = set(self.records) | (set(self.config.outputs) if self.config else set()) | self.connected()
        results = {}
        for output in outputs:
            if output == '*':
                continue
            try:
                results[output] = self.stop(output, remember=remember)
            except (RuntimeError, OSError) as error:
                results[output] = {'ok': False, 'error': str(error)}
        if any(record.get('runtime') == 'walpe' for record in self.records.values()):
            try:
                stopped = self.walpe.stop_owned_daemon()
                if stopped:
                    for output, record in list(self.records.items()):
                        if record.get('runtime') == 'walpe':
                            self.records.pop(output, None)
                            results[output] = {'ok': True, 'stopped': True}
                else:
                    results['walpe'] = {'ok': False, 'error': 'Le démon WalPE est externe à Engine; il reste actif.'}
            except (RuntimeError, OSError) as error:
                results['walpe'] = {'ok': False, 'error': str(error)}
        # Also clean up pre-multi-runtime wildcard unit, explicitly requested here.
        try:
            self.systemd.stop_checked('*')
        except (RuntimeError, OSError) as error:
            results['*'] = {'ok': False, 'error': str(error)}
        if remember and self.config is not None and '*' in self.config.outputs:
            self.config.outputs['*'].update(enabled=False, autostart=False)
            self._save()
        return results

    def status(self, output):
        self.validate_output(output)
        details = self.systemd.details(output)
        record = self.records.get(output, self._intent(output))
        merged = {**record, **details, 'screen': output}
        if record.get('runtime') == 'walpe':
            try:
                monitor = self.walpe._monitor(self.walpe.status(), output)
                merged.update(state=('loading' if monitor.get('loading') else 'active'),
                              wallpaper=monitor.get('current') or record.get('wallpaper'),
                              runtime='walpe', walpe_error=monitor.get('load_error'))
                if monitor.get('load_error'):
                    merged['state'] = 'failed'
            except RuntimeError as error:
                merged.update(state='failed', walpe_error=str(error))
        if (
            record.get('runtime') == 'plasma_plugin'
            and record.get('state') != 'failed'
            and record.get('wallpaper')
            and details.get('state') == 'inactive'
        ):
            merged['state'] = 'active'
        return merged

    def restore(self):
        with self._lock:
            if self.config is None or self.config.mode == OutputMode.DISABLED:
                return {}
            self._connected = self.connected()
            wildcard = self.config.outputs.get('*', {})
            if self.config.mode == OutputMode.SAME and wildcard:
                if not wildcard.get('enabled', wildcard.get('autostart', True)):
                    return {}
                return self.apply_all(wildcard.get('wallpaper'), options=wildcard.get('runtime_options'), remember=False)
            return self.apply_all(remember=False)

    def reconcile(self):
        """Called on Hyprland monitor events, never a continuous process scan."""
        with self._lock:
            current = self.connected()
            results = {}
            for output in self._connected - current:
                try:
                    results[output] = self.stop(output, remember=False)
                except (RuntimeError, OSError) as error:
                    results[output] = {'ok': False, 'error': str(error)}
            for output in current - self._connected:
                intent = self._intent(output)
                if self.config and self.config.mode == OutputMode.SAME:
                    intent = self.config.outputs.get('*', {})
                if intent.get('wallpaper') and intent.get('enabled', intent.get('autostart', True)):
                    try:
                        results[output] = {'ok': True, 'strategy': self.apply(output, intent['wallpaper'],
                            options=intent.get('runtime_options'), remember=False)}
                    except (RuntimeError, ValueError, OSError) as error:
                        results[output] = {'ok': False, 'error': str(error)}
            self._connected = current
            return results
