"""Bright application title behind Nova, to expose bleed-through and reserved space."""
import os
import gi
gi.require_version('Gtk', '3.0')
from gi.repository import Gtk
window = Gtk.Window(title='Nova overlay validation — maximized editor')
window.set_wmclass('nova-overlay-fixture', 'nova-overlay-fixture')
box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
label = Gtk.Label(label='main.c — Debian-Hyprland-Custom — Visual Studio Code     ' * 5)
label.set_size_request(-1, 24)
box.pack_start(label, False, False, 0)
window.add(box)
css = Gtk.CssProvider()
style=b'window { background: #fafafa; } label { color: #111111; font: 15px sans; background: #eeeeee; }'
if os.environ.get('NOVA_TEST_DARK')=='1':
    style=style.replace(b'#fafafa',b'#15151e').replace(b'#111111',b'#eeeeee').replace(b'background: #eeeeee',b'background: #242430')
css.load_from_data(style)
Gtk.StyleContext.add_provider_for_screen(window.get_screen(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
window.connect('destroy', Gtk.main_quit)
window.maximize()
window.show_all()
Gtk.main()
