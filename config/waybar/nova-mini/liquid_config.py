"""Validated JSON schema and conservative, inspectable performance heuristics."""
import copy
import os
from pathlib import Path
import re

DEFAULTS = {
    'enabled': True,
    'compact': {'width_px': 190, 'height_px': 32, 'modules': ['clock']},
    'activation': {'mode': 'top_edge', 'edge_size_px': 6, 'trigger_delay_ms': 100},
    'appearance': {'slime_effect': True, 'glass_effect': True, 'dynamic_colors': True, 'accent_color': 'auto'},
    'animation': {'appearance_duration_ms': 380, 'expansion_duration_ms': 450,
                  'collapse_duration_ms': 400, 'retraction_duration_ms': 350, 'stagger_ms': 18},
    'spring': {'enabled': True, 'overshoot_px': 4, 'settling_duration_ms': 180},
    'inactivity': {'expanded_to_compact_ms': 4000, 'compact_to_hidden_ms': 2000},
    'window_priority': {'normal_windows': 'overlay', 'maximized_windows': 'temporary_overlay',
                        'fullscreen_auto_reveal': False, 'fullscreen_manual_reveal': True},
    'performance': {'profile': 'auto', 'idle_rendering': False, 'reduced_motion': 'system', 'blur_quality': 'adaptive'},
}


def validate(user):
    if not isinstance(user, dict): raise ValueError('nova_liquid_flow: objet attendu')
    def merge(defaults, values, prefix='nova_liquid_flow'):
        unknown = values.keys() - defaults.keys()
        if unknown: raise ValueError(f'{prefix}: clés inconnues: {sorted(unknown)}')
        result = copy.deepcopy(defaults)
        for key, value in values.items():
            expected = defaults[key]
            if type(value) is not type(expected):
                raise ValueError(f'{prefix}.{key}: type invalide')
            result[key] = merge(expected, value, prefix+'.'+key) if isinstance(expected, dict) else value
        return result
    result = merge(DEFAULTS, user)
    modules = result['compact']['modules']
    allowed = {'custom-debian-menu','workspaces','custom-media-play-pause','clock','pulseaudio','battery','network'}
    if not modules or any(not isinstance(name,str) or name not in allowed for name in modules) or len(modules)!=len(set(modules)):
        raise ValueError('compact.modules: modules connus, uniques et non vides attendus')
    limits = {'compact': {'width_px': (160,210), 'height_px': (30,36)}, 'activation': {'edge_size_px': (1, 16), 'trigger_delay_ms': (0, 2000)},
              'animation': {k: (0, 50 if k=='stagger_ms' else 2000) for k in DEFAULTS['animation']},
              'spring': {'overshoot_px': (0, 6), 'settling_duration_ms': (0, 500)},
              'inactivity': {k: (100, 60000) for k in DEFAULTS['inactivity']}}
    for section, fields in limits.items():
        for key, (low, high) in fields.items():
            if not low <= result[section][key] <= high: raise ValueError(f'{section}.{key}: {low}..{high} attendu')
    choices = {'activation': {'mode': ('top_edge', 'manual')},
               'performance': {'profile': ('auto','eco','balanced','quality'),
                               'reduced_motion': ('system','always','never'),
                               'blur_quality': ('adaptive','off')},
               'window_priority': {'normal_windows': ('overlay',), 'maximized_windows': ('temporary_overlay',)}}
    for section, fields in choices.items():
        for key, allowed in fields.items():
            if result[section][key] not in allowed: raise ValueError(f'{section}.{key}: {allowed} attendu')
    if result['performance']['idle_rendering']: raise ValueError('idle_rendering doit rester false')
    color = result['appearance']['accent_color']
    if color != 'auto' and not re.fullmatch(r'#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?', color):
        raise ValueError('accent_color: auto ou #RRGGBB[AA] attendu')
    return result


def hardware():
    memory = 0
    try:
        memory = int(next(line.split()[1] for line in Path('/proc/meminfo').read_text().splitlines()
                          if line.startswith('MemTotal:'))) // 1024
    except (OSError, StopIteration, ValueError): pass
    vendors = []
    for path in Path('/sys/class/drm').glob('card[0-9]*/device/vendor'):
        try: vendors.append(path.read_text().strip())
        except OSError: pass
    return {'cpu_count': os.cpu_count() or 1, 'memory_mb': memory, 'gpu_vendors': vendors}


def choose_profile(requested, facts):
    if requested != 'auto': return requested
    # Intel iGPUs (including UHD 620), <=2 logical CPUs, <=4 GiB or unknown GPU.
    if (facts['cpu_count'] <= 2 or facts['memory_mb'] <= 4096 or
            not facts['gpu_vendors'] or set(facts['gpu_vendors']) == {'0x8086'}): return 'eco'
    return 'balanced'


def environment(config, facts=None):
    facts = hardware() if facts is None else facts
    profile = choose_profile(config['performance']['profile'], facts)
    env = {'NOVA_LIQUID_COMPACT_WIDTH': str(config['compact']['width_px']), 'NOVA_LIQUID_COMPACT_HEIGHT': str(config['compact']['height_px']), 'NOVA_LIQUID_COMPACT_MODULES': ','.join(config['compact']['modules'])}
    mapping = {'activation': {'mode': 'EDGE_ENABLED','edge_size_px': 'EDGE', 'trigger_delay_ms': 'TRIGGER'},
               'appearance': {'slime_effect': 'SLIME','glass_effect': 'GLASS','dynamic_colors': 'DYNAMIC','accent_color': 'ACCENT'},
               'animation': {'appearance_duration_ms': 'APPEARANCE','expansion_duration_ms': 'EXPANSION',
                             'collapse_duration_ms': 'COLLAPSE','retraction_duration_ms': 'RETRACTION','stagger_ms': 'STAGGER'},
               'spring': {'enabled': 'SPRING','overshoot_px': 'OVERSHOOT','settling_duration_ms': 'SETTLING'},
               'window_priority': {'fullscreen_auto_reveal': 'AUTO_FULLSCREEN','fullscreen_manual_reveal': 'MANUAL_FULLSCREEN'}}
    for section, fields in mapping.items():
        for key, suffix in fields.items():
            value = config[section][key]
            if key == 'mode': value = value == 'top_edge'
            if key == 'accent_color' and value.startswith('#') and len(value) == 9:
                red, green, blue, alpha = (int(value[i:i+2], 16) for i in (1,3,5,7))
                value = f'rgba({red},{green},{blue},{alpha/255:.6f})'
            env['NOVA_LIQUID_'+suffix] = str(int(value)) if type(value) is bool else str(value)
    env['NOVA_LIQUID_ENABLED'] = str(int(config['enabled']))
    env['NOVA_LIQUID_FPS'] = '30' if profile=='eco' else '60' if profile=='balanced' else '144'
    env['NOVA_LIQUID_PROFILE'] = profile
    motion = config['performance']['reduced_motion']
    if motion != 'system': env['NOVA_LIQUID_REDUCED'] = str(int(motion=='always'))
    env['NOVA_MINI_DELAY'] = str(config['inactivity']['expanded_to_compact_ms'])
    env['NOVA_MINI_HIDE_DELAY'] = str(config['inactivity']['compact_to_hidden_ms'])
    return env


def fullscreen_outputs(monitors, clients):
    result = set()
    for monitor in monitors:
        visible = {monitor.get('activeWorkspace',{}).get('id'), monitor.get('specialWorkspace',{}).get('id')}
        if any(c.get('monitor') == monitor['id'] and c.get('fullscreen',0) in (2,3) and
               c.get('workspace',{}).get('id') in visible and not c.get('hidden',False) for c in clients):
            result.add(monitor['name'])
    return result


def immersive_client(client):
    """Best-effort local window metadata; never classify every browser as video."""
    app = (client.get('class', '') + ' ' + client.get('initialClass', '')).lower()
    title = client.get('title', '').lower()
    return bool(client.get('contentType') in ('video', 'game')
                or re.search(r'steam_app_|gamescope|\b(mpv|vlc|celluloid|totem|haruna|dragonplayer|kodi)\b', app)
                or re.search(r'\.(exe)\b', app)
                or any(site in title for site in ('youtube', 'netflix', 'twitch', 'vimeo', 'prime video', 'disney+')))


def immersive_outputs(monitors, clients):
    return fullscreen_outputs(monitors, [c for c in clients if immersive_client(c)])
