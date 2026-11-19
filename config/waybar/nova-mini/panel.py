#!/usr/bin/env python3
"""Lightweight GTK3/layer-shell Nova panel and application dock."""
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import cairo

import gi
gi.require_version('Gdk', '3.0')
gi.require_version('Gtk', '3.0')
gi.require_version('GtkLayerShell', '0.1')
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell

CONFIG = Path(os.environ.get('XDG_CONFIG_HOME', Path.home()/'.config')) / 'waybar/nova-panel.json'
DATA = Path(os.environ.get('XDG_DATA_HOME', Path.home()/'.local/share')) / 'deblestia'
DEFAULT_MODULES = ['media', 'system', 'clock', 'quick', 'focus', 'notes', 'clipboard', 'weather']
ACCENT = '#df596d'
MUTED = '#a7a0aa'


def run(argv):
    try:
        subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    except OSError:
        pass


def read_prefs():
    try:
        value = json.loads(CONFIG.read_text())
        modules = value.get('modules', DEFAULT_MODULES)
        if isinstance(modules, list): return set(x for x in modules if x in DEFAULT_MODULES)
    except (OSError, ValueError, AttributeError): pass
    return set(DEFAULT_MODULES)


def save_prefs(modules):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix('.tmp')
    tmp.write_text(json.dumps({'modules': sorted(modules)}, indent=2) + '\n')
    os.chmod(tmp, 0o600)
    tmp.replace(CONFIG)


def label(text, name=None):
    w = Gtk.Label(label=text, xalign=0)
    w.set_line_wrap(True)
    w.set_line_wrap_mode(2)
    if name: w.set_name(name)
    return w


class Nova:
    def __init__(self, monitor_name, sock_path):
        self.monitor_name = monitor_name
        self.monitor_height = 1080
        self.monitor_width = 1920
        self.monitor_scale = 1.0
        self.sock_path = sock_path
        self.modules = read_prefs()
        self.widgets = {}
        self.panel_progress = 0.0
        self.panel_visible = False
        self.tick_id = 0
        self.last_wall_minute = -1
        self.cpu_prev = self.cpu_sample()
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        Path(sock_path).parent.mkdir(parents=True, exist_ok=True)
        Path(sock_path).unlink(missing_ok=True)
        self.sock.bind(sock_path)
        self.sock.setblocking(False)
        GLib.io_add_watch(self.sock.fileno(), GLib.IO_IN, self.on_message)
        self.make_panel()
        self.make_dock()

    def layer(self, window, namespace, top=False, bottom=False):
        GtkLayerShell.init_for_window(window)
        GtkLayerShell.set_namespace(window, namespace)
        GtkLayerShell.set_layer(window, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(window, GtkLayerShell.KeyboardMode.NONE)
        display = Gdk.Display.get_default()
        wanted = None
        try:
            outputs=json.loads(subprocess.check_output(['hyprctl','-j','monitors'],text=True,timeout=1))
            index=next(i for i,item in enumerate(outputs) if item.get('name')==self.monitor_name)
            if index < display.get_n_monitors(): wanted=display.get_monitor(index)
        except (OSError,subprocess.SubprocessError,ValueError,StopIteration):
            if display.get_n_monitors(): wanted=display.get_monitor(0)
        if wanted:
            GtkLayerShell.set_monitor(window, wanted)
            geometry=wanted.get_geometry()
            self.monitor_width=geometry.width
            self.monitor_height=geometry.height
            try:
                outputs=json.loads(subprocess.check_output(['hyprctl','-j','monitors'],text=True,timeout=1))
                info=next(item for item in outputs if item.get('name')==self.monitor_name)
                self.monitor_width=int(info.get('width',geometry.width))
                self.monitor_height=int(info.get('height',geometry.height))
                self.monitor_scale=float(info.get('scale',1.0)) or 1.0
            except (OSError,subprocess.SubprocessError,ValueError,StopIteration,TypeError):
                self.monitor_scale=float(wanted.get_scale_factor() or 1)
        GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.TOP, top)
        GtkLayerShell.set_anchor(window, GtkLayerShell.Edge.BOTTOM, bottom)
        GtkLayerShell.set_exclusive_zone(window, -1)

    def make_panel(self):
        self.window = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.window.set_name('nova-panel-layer')
        self.window.set_decorated(False); self.window.set_app_paintable(True)
        logical_width=max(480,round(self.monitor_width/self.monitor_scale))
        logical_height=max(480,round(self.monitor_height/self.monitor_scale))
        side_margin=min(28,max(12,round(logical_width*.035)))
        vertical_margin=min(26,max(12,round(logical_height*.035)))
        panel_width=min(1100,logical_width-2*side_margin)
        bottom_clearance=vertical_margin+84
        panel_height=min(920,logical_height-vertical_margin-bottom_clearance)
        self.panel_width=max(480,panel_width)
        self.panel_height=max(480,panel_height)
        self.window.set_default_size(self.panel_width, self.panel_height)
        self.window.set_visual(self.window.get_screen().get_rgba_visual())
        self.layer(self.window, 'nova-panel', top=True, bottom=True)
        self.panel_margin_top=vertical_margin
        # Keep the dock's own bottom hit area clear while the panel is open.
        self.panel_margin_bottom=vertical_margin+84
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.TOP, self.panel_margin_top)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.BOTTOM, self.panel_margin_bottom)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.LEFT, True)
        GtkLayerShell.set_anchor(self.window, GtkLayerShell.Edge.RIGHT, True)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.LEFT, side_margin)
        GtkLayerShell.set_margin(self.window, GtkLayerShell.Edge.RIGHT, side_margin)
        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=max(7,min(14,round(self.panel_height*.014))))
        root.set_name('panel'); root.get_style_context().add_class('nova-panel')
        root.set_halign(Gtk.Align.CENTER); root.set_valign(Gtk.Align.START)
        root.set_hexpand(False); root.set_vexpand(False)
        root.set_size_request(self.panel_width, self.panel_height)
        self.window.add(root)
        self.panel_root = root
        self.window.connect('size-allocate', self.panel_input_shape)
        header = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title = label('NOVA 2   /   LIQUID FLOW', 'title'); title.set_hexpand(True)
        header.pack_start(title, True, True, 0)
        close = Gtk.Button(label='×'); close.set_tooltip_text('Réduire Nova')
        close.connect('clicked', lambda *_: self.send_native('collapse'))
        header.pack_end(close, False, False, 0); root.pack_start(header, False, False, 0)
        grid_gap=max(6,min(12,round(self.panel_height*.012)))
        self.grid = Gtk.Grid(column_spacing=grid_gap, row_spacing=grid_gap)
        self.grid.set_column_homogeneous(True)
        # Equal-height rows made the calendar/control row's natural height
        # repeat three times and pushed the bottom cards below the monitor.
        # Let each row use its own content height; expandable content (calendar
        # and module list) consumes spare vertical space naturally.
        self.grid.set_row_homogeneous(False)
        self.grid.set_hexpand(True); self.grid.set_vexpand(True)
        self.grid_view=Gtk.ScrolledWindow()
        self.grid_view.set_name('panel-grid-viewport')
        self.grid_view.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        self.grid_view.set_min_content_width(self.panel_width)
        self.grid_view.set_max_content_width(self.panel_width)
        self.grid_view.set_min_content_height(0)
        self.grid_view.set_max_content_height(max(300,self.panel_height-68))
        self.grid_view.set_propagate_natural_width(False)
        self.grid_view.set_hexpand(True); self.grid_view.set_vexpand(True)
        self.grid_view.add(self.grid)
        root.pack_start(self.grid_view, True, True, 0)
        self.make_cards()
        GtkLayerShell.set_keyboard_mode(self.window, GtkLayerShell.KeyboardMode.ON_DEMAND)
        self.window.connect('key-press-event', self.key_press)
        self.window.add_events(Gdk.EventMask.BUTTON_PRESS_MASK | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.window.connect('button-press-event', self.panel_press)
        self.window.connect('button-release-event', self.panel_release)
        self.window.connect('destroy', lambda *_: Gtk.main_quit())
        self.window.show_all(); self.window.hide()

    def card(self, key, heading, col, row, width=1, height=1):
        frame = Gtk.Frame(); frame.set_name('card'); frame.get_style_context().add_class('nova-card')
        frame.set_shadow_type(Gtk.ShadowType.NONE)
        frame.set_vexpand(True)
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.set_border_width(max(7,min(16,round(self.panel_height*.014))))
        heading_label=label(heading.upper(), 'card-title'); heading_label.get_style_context().add_class('nova-card-title')
        box.pack_start(heading_label, False, False, 0)
        frame.add(box); self.grid.attach(frame, col, row, width, height)
        self.widgets[key] = frame
        return box

    def button(self, text, callback, parent, tooltip=None):
        b = Gtk.Button(label=text)
        child=b.get_child()
        if isinstance(child,Gtk.Label):
            child.set_line_wrap(True)
            child.set_width_chars(8)
            child.set_max_width_chars(22)
            child.set_justify(Gtk.Justification.CENTER)
        b.set_hexpand(True)
        if tooltip: b.set_tooltip_text(tooltip)
        b.connect('clicked', lambda *_: callback())
        parent.pack_start(b, False, False, 0)
        return b

    def make_cards(self):
        media = self.card('media', 'Multimédia', 0, 0)
        self.media_label = label('Aucun lecteur actif', 'value')
        media.pack_start(self.media_label, False, False, 0)
        controls = Gtk.Box(spacing=6)
        for text, action in [('⏮', 'previous'), ('▶ / ❚❚', 'play-pause'), ('⏭', 'next')]:
            self.button(text, lambda a=action: run(['playerctl', a]), controls)
        media.pack_start(controls, False, False, 0)
        self.progress_label = label('État du lecteur indisponible', 'muted')
        media.pack_start(self.progress_label, False, False, 0)

        system = self.card('system', 'Système', 0, 1)
        self.system_label = label('CPU —\nRAM —\nBatterie —', 'value')
        system.pack_start(self.system_label, False, False, 0)
        quick_stats = Gtk.Box(spacing=6)
        self.button('btop', lambda: run(['kitty', '-e', 'btop']), quick_stats)
        system.pack_start(quick_stats, False, False, 0)

        clock = self.card('clock', 'Heure et calendrier', 1, 0)
        self.clock_label = label('', 'clock-value')
        self.date_label = label('', 'muted')
        clock.pack_start(self.clock_label, False, False, 0)
        clock.pack_start(self.date_label, False, False, 0)
        cal = Gtk.Calendar(); cal.set_name('calendar')
        clock.pack_start(cal, True, True, 0)

        quick = self.card('quick', 'Commandes rapides', 1, 1)
        self.button('Audio · paramètres', lambda: run(['pavucontrol']), quick)
        self.button('Réseau · nmtui', lambda: run(['kitty', '-e', 'nmtui']), quick)
        self.button('Bluetooth', lambda: run(['blueman-manager']), quick)
        self.button('Mode nuit', lambda: run([str(Path.home()/'.config/hypr/scripts/Hyprsunset.sh'), 'toggle']), quick)
        self.button('Notifications / Ne pas déranger', lambda: run(['swaync-client', '-t', '-sw']), quick)
        bright = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 5)
        bright.set_name('brightness'); bright.set_value(50); bright.set_digits(0)
        bright.set_tooltip_text('Luminosité · appliquer')
        bright.connect('button-release-event', self.set_brightness)
        quick.pack_start(bright, False, False, 0)

        focus = self.card('focus', 'Focus', 2, 0)
        self.focus_label = label('Minuteur prêt', 'value')
        focus.pack_start(self.focus_label, False, False, 0)
        row = Gtk.Box(spacing=6)
        self.button('Démarrer / Pause', lambda: self.focus_action('toggle'), row)
        self.button('Étape suivante', lambda: self.focus_action('skip'), row)
        focus.pack_start(row, False, False, 0)

        notes = self.card('notes', 'Notes rapides', 2, 1)
        self.notes_label = label('', 'value')
        notes.pack_start(self.notes_label, False, False, 0)
        self.button('Ouvrir les notes', lambda: run([str(Path.home()/'.config/waybar/deblestia-notes.sh')]), notes)

        clipboard = self.card('clipboard', 'Presse-papiers', 1, 2)
        clipboard.pack_start(label('Suivi désactivé par défaut.\nLes éléments restent locaux.', 'muted'), False, False, 0)
        self.button('Ouvrir / activer', lambda: run([str(Path.home()/'.config/waybar/deblestia-clipboard.sh'), 'menu']), clipboard)

        weather = self.card('weather', 'Météo', 0, 2)
        weather.pack_start(label('Aucune ville ou source météo configurée.', 'muted'), False, False, 0)
        self.button('Configurer depuis les préférences météo Waybar', lambda: run(['xdg-open', str(Path.home()/'.config/waybar/ModulesCustom')]), weather)

        modules = self.card('modules', 'Modules · afficher / masquer', 2, 2)
        scroller=Gtk.ScrolledWindow(); scroller.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
        scroller.set_min_content_height(105); modules.pack_start(scroller,True,True,0)
        toggles=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=1); scroller.add(toggles)
        for key, name in [('media','Multimédia'),('system','Système'),('clock','Horloge'),('quick','Commandes'),('focus','Focus'),('notes','Notes'),('clipboard','Presse-papiers'),('weather','Météo')]:
            toggle = Gtk.CheckButton(label=name); toggle.set_active(key in self.modules)
            toggle.connect('toggled', self.toggle_module, key)
            toggles.pack_start(toggle, False, False, 0)
        css = (f'''.nova-panel {{ background-color: rgba(12,12,17,0.98); border: 1px solid rgba(223,89,109,0.62); border-radius: 24px; color:#f7f1f2; padding:{max(10,min(14,round(self.panel_height*.014)))}px; }}
        .nova-card {{ background-color: rgba(24,18,22,0.98); border:1px solid rgba(223,89,109,0.42); border-radius:17px; }}
        .nova-card-title {{ color:#ff8c9e; font-size:12px; font-weight:700; }}
        #title {{ color:#ff9aaa; font-size:15px; font-weight:700; padding:4px 8px; }}
        #value {{ color:#f8f1f2; font-size:15px; }}
        #clock-value {{ color:#fff5f6; font-size:32px; font-weight:600; }}
        #muted {{ color:#b4aab0; font-size:12px; }}
        #calendar {{ background:transparent; color:#f5edef; }}
        button {{ background:rgba(223,89,109,.14); color:#fff4f5; border:1px solid rgba(223,89,109,.24); border-radius:10px; padding:4px 8px; font-size:14px; }}
        button:hover {{ background:rgba(223,89,109,.30); }}
        checkbutton {{ color:#e9dfe2; }}''').encode()
        provider = Gtk.CssProvider(); provider.load_from_data(css)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.window.show_all(); self.apply_module_visibility()

    def make_dock(self):
        self.dock = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
        self.dock.set_name('nova-dock-layer'); self.dock.set_decorated(False); self.dock.set_app_paintable(True)
        self.dock.set_visual(self.dock.get_screen().get_rgba_visual()); self.dock.set_default_size(290,68)
        self.layer(self.dock, 'nova-dock', bottom=True)
        GtkLayerShell.set_margin(self.dock, GtkLayerShell.Edge.BOTTOM, 12)
        box = Gtk.Box(spacing=7); box.set_name('dock'); box.get_style_context().add_class('nova-dock'); box.set_border_width(8)
        self.dock.add(box)
        box.set_halign(Gtk.Align.CENTER)
        self.dock_box=box
        self.dock.connect('size-allocate',self.dock_input_shape)
        for icon, title, argv in [('','Applications',['rofi','-show','drun']),('','Terminal',['kitty']),('','Fichiers',['thunar']),('','Navigateur',['firefox'])]:
            b=Gtk.Button(label=icon); b.set_tooltip_text(title); b.connect('clicked',lambda _,a=argv:run(a)); box.pack_start(b,False,False,0)
        css=Gtk.CssProvider(); css.load_from_data(b'.nova-dock { background-color:rgba(12,12,17,0.96); border:1px solid rgba(223,89,109,0.55); border-radius:20px; } button { background:transparent; color:#f8eef0; border:0; border-radius:12px; font-size:20px; min-width:38px; min-height:38px; } button:hover { background:rgba(223,89,109,0.30); }')
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(),css,Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self.dock.show_all()

    @staticmethod
    def combine_input_shape(window, child, visible):
        if not window.get_realized(): return
        region=cairo.Region()
        if visible:
            a=child.get_allocation()
            region.union(cairo.Region(cairo.RectangleInt(a.x,a.y,a.width,a.height)))
        window.input_shape_combine_region(region)

    def panel_input_shape(self,*_): self.combine_input_shape(self.window,self.panel_root,self.panel_visible)
    def dock_input_shape(self,*_): self.combine_input_shape(self.dock,self.dock_box,True)

    def cpu_sample(self):
        try:
            values=list(map(int,Path('/proc/stat').read_text().splitlines()[0].split()[1:]))
            return sum(values), values[3]+values[4]
        except (OSError,ValueError,IndexError): return (0,0)

    def update(self):
        now=time.localtime(); self.clock_label.set_text(time.strftime('%H:%M',now)); self.date_label.set_text(time.strftime('%A %d %B %Y',now))
        if now.tm_min != self.last_wall_minute:
            self.last_wall_minute=now.tm_min
        try:
            out=subprocess.check_output(['playerctl','metadata','--format','{{artist}} — {{title}}'],stderr=subprocess.DEVNULL,text=True,timeout=.5).strip()
            self.media_label.set_text(out or 'Aucun lecteur actif')
            self.progress_label.set_text(subprocess.check_output(['playerctl','status'],stderr=subprocess.DEVNULL,text=True,timeout=.5).strip())
        except (OSError,subprocess.SubprocessError): self.media_label.set_text('Aucun lecteur actif'); self.progress_label.set_text('Lecteur indisponible')
        current=self.cpu_sample(); total=max(1,current[0]-self.cpu_prev[0]); idle=current[1]-self.cpu_prev[1]
        cpu=max(0,min(100,round(100*(total-idle)/total))); self.cpu_prev=current
        mem='—'
        try:
            m={line.split(':')[0]:int(line.split()[1]) for line in Path('/proc/meminfo').read_text().splitlines() if ':' in line}
            mem=f'{round(100*(m["MemTotal"]-m["MemAvailable"])/m["MemTotal"])}%'
        except (OSError,ValueError,KeyError): pass
        batt='—'
        for path in Path('/sys/class/power_supply').glob('*/capacity'):
            try: batt=path.read_text().strip()+'%'; break
            except OSError: pass
        self.system_label.set_text(f'CPU  {cpu}%\nRAM  {mem}\nBatterie  {batt}')
        try:
            status=json.loads(subprocess.check_output([sys.executable,str(Path.home()/'.config/waybar/deblestia-focus.py'),'status'],text=True,timeout=.5))
            self.focus_label.set_text(status.get('tooltip',status.get('text','Focus')))
        except (OSError,subprocess.SubprocessError,ValueError): self.focus_label.set_text('Minuteur indisponible')
        note=Path(os.environ.get('XDG_DATA_HOME',Path.home()/'.local/share'))/'deblestia/notes.md'
        try:
            lines=[x.strip() for x in note.read_text().splitlines() if x.strip() and not x.startswith('#')]
            self.notes_label.set_text('\n'.join(lines[:3]) or 'Aucune note')
        except OSError: self.notes_label.set_text('Aucune note')
        return True

    def focus_action(self, action): run([str(Path.home()/'.config/waybar/deblestia-focus.py'),action]); GLib.timeout_add(200,self.update)
    def set_brightness(self, scale, event): run(['brightnessctl','set',f'{int(scale.get_value())}%']); return False
    def toggle_module(self, button, key):
        if button.get_active(): self.modules.add(key)
        else: self.modules.discard(key)
        save_prefs(self.modules); self.apply_module_visibility()
    def apply_module_visibility(self):
        for key, widget in self.widgets.items(): widget.set_visible(key == 'modules' or key in self.modules)
    def key_press(self, _, event):
        if event.keyval == Gdk.KEY_Escape: self.send_native('collapse'); return True
        self.send_native('hold panel-key'); GLib.timeout_add(700,self.release_panel_hold)
        return False
    def panel_press(self,*_): self.send_native('hold panel-pointer'); return False
    def panel_release(self,*_): GLib.timeout_add(500,self.release_panel_hold); return False
    def release_panel_hold(self): self.send_native('release panel-pointer'); self.send_native('release panel-key'); return GLib.SOURCE_REMOVE
    def send_native(self, command):
        try: self.sock.sendto(command.encode(), self.native_socket)
        except (OSError,AttributeError): pass
    def on_message(self, fd, condition):
        try: data=self.sock.recv(256).decode().split()
        except (BlockingIOError,OSError): return GLib.SOURCE_CONTINUE
        if len(data)>=3 and data[0]=='state':
            state=data[1]
            try: progress=max(0.,min(1.,float(data[2])))
            except ValueError: progress=float(state=='NOVA_FULL')
            self.panel_progress=progress
            if progress>0:
                if not self.panel_visible: self.window.show_all(); self.apply_module_visibility(); self.panel_visible=True
                self.window.set_opacity(progress)
                self.panel_input_shape()
                if not self.tick_id:
                    self.update()
                    self.tick_id=GLib.timeout_add(1000,self.update)
            else:
                self.window.set_opacity(0); self.window.hide(); self.panel_visible=False
                self.panel_input_shape()
                if self.tick_id: GLib.source_remove(self.tick_id); self.tick_id=0
        elif data and data[0]=='dock':
            self.dock.set_visible(not self.dock.get_visible())
        return GLib.SOURCE_CONTINUE

    def run(self):
        self.native_socket=os.environ.get('NOVA_MINI_SOCKET','')
        Gtk.main()


if __name__=='__main__':
    if len(sys.argv)!=3: raise SystemExit('usage: panel.py MONITOR PANEL_SOCKET')
    app=Nova(sys.argv[1],sys.argv[2]); app.run()
