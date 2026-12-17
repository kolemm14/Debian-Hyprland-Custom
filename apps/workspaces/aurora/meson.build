# buildtype debugoptimized (-O2 -g): the plain debug build (-O0) made every redraw several times slower
project('end4pC', ['c', 'cpp'], default_options: ['cpp_std=c++20', 'warning_level=2', 'buildtype=debugoptimized'])

fs = import('fs')
add_project_arguments('-DEND4PC_VERSION="' + fs.read('VERSION').strip() + '"', language: ['c', 'cpp'])  # shown by `end4pC --version`; the label of the installed version
cc = meson.get_compiler('c')
wayland_client = dependency('wayland-client')
pangocairo = dependency('pangocairo')
pangoft2 = dependency('pangoft2')
fontconfig = dependency('fontconfig')  # the shell font is chosen by an alias for "Sans" (src/shellfont.h)
gdkpixbuf = dependency('gdk-pixbuf-2.0')
rsvg = dependency('librsvg-2.0')
threads = dependency('threads')  # wallpaper decoding for transitions runs in worker threads
udev = dependency('libudev', required: false)
sdbus = dependency('libsystemd')  # sd-bus: the notification service talks D-Bus
pam = cc.find_library('pam')
xkb = dependency('xkbcommon')  # turns key codes into text for the launcher's search box

scanner = find_program('wayland-scanner')
xdg_xml = '/usr/share/wayland-protocols/stable/xdg-shell/xdg-shell.xml'
layer_xml = meson.project_source_root() / 'protocols/wlr-layer-shell-unstable-v1.xml'
cursor_xml = '/usr/share/wayland-protocols/staging/cursor-shape/cursor-shape-v1.xml'
tablet_xml = '/usr/share/wayland-protocols/stable/tablet/tablet-v2.xml'
lock_xml = '/usr/share/wayland-protocols/staging/ext-session-lock/ext-session-lock-v1.xml'  # cursor-shape refers to its types
idle_xml = '/usr/share/wayland-protocols/unstable/idle-inhibit/idle-inhibit-unstable-v1.xml'
ftl_xml = '/usr/share/wayland-protocols/staging/ext-foreign-toplevel-list/ext-foreign-toplevel-list-v1.xml'  # the overview: live windows
capsrc_xml = '/usr/share/wayland-protocols/staging/ext-image-capture-source/ext-image-capture-source-v1.xml'
copycap_xml = '/usr/share/wayland-protocols/staging/ext-image-copy-capture/ext-image-copy-capture-v1.xml'
blur_xml = meson.project_source_root() / 'protocols/ext-background-effect-v1.xml'  # staged after Debian 13's packaged wayland-protocols
fscale_xml = '/usr/share/wayland-protocols/staging/fractional-scale/fractional-scale-v1.xml'  # sharp drawing at fractional scales (src/hidpi.h)
viewporter_xml = '/usr/share/wayland-protocols/stable/viewporter/viewporter.xml'

generated = []
foreach xml : [xdg_xml, layer_xml, cursor_xml, tablet_xml, lock_xml, idle_xml, blur_xml, ftl_xml, capsrc_xml, copycap_xml, fscale_xml, viewporter_xml]
  name = fs.stem(xml)
  generated += custom_target(name + '-header',
    input: xml,
    output: name + '-client-protocol.h',
    command: [scanner, 'client-header', '@INPUT@', '@OUTPUT@'])
  generated += custom_target(name + '-code',
    input: xml,
    output: name + '-protocol.c',
    command: [scanner, 'private-code', '@INPUT@', '@OUTPUT@'])
endforeach

wallpaper_egl_deps = [dependency('egl', version: '>=1.5', required: false), dependency('glesv2', required: false),
                      dependency('wayland-egl', required: false)]
wallpaper_egl_sources = []
wallpaper_egl_args = []
if wallpaper_egl_deps[0].found() and wallpaper_egl_deps[1].found() and wallpaper_egl_deps[2].found()
  wallpaper_egl_sources = files('src/wallpaper_egl.cpp')
  wallpaper_egl_args = ['-DEND4PC_HAVE_WALLPAPER_EGL']
else
  wallpaper_egl_deps = []
endif

executable('end4pC', 'src/main.cpp', 'src/notify_dbus.c', 'src/tray_dbus.c', 'src/polkit_dbus.c', generated, wallpaper_egl_sources,
  cpp_args: wallpaper_egl_args + (udev.found() ? ['-DEND4PC_HAVE_UDEV'] : []),
  dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, sdbus, threads, udev] + wallpaper_egl_deps,
  install: false)

executable('end4pC-settings', 'src/settings.cpp', generated,
  cpp_args: wallpaper_egl_args,
  dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb],
  install: false)

text_input_xml = '/usr/share/wayland-protocols/unstable/text-input/text-input-unstable-v3.xml'
text_input = [
  custom_target('text-input-v3-header', input: text_input_xml, output: 'text-input-unstable-v3-client-protocol.h',
    command: [scanner, 'client-header', '@INPUT@', '@OUTPUT@']),
  custom_target('text-input-v3-code', input: text_input_xml, output: 'text-input-unstable-v3-protocol.c',
    command: [scanner, 'private-code', '@INPUT@', '@OUTPUT@']),
]
gio = dependency('gio-2.0')
executable('end4pC-tools', 'src/tools.cpp', generated, text_input,
  dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads, gio],
  install: false)

executable('end4pC-lock', 'src/lock.cpp', generated,
  dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, pam, threads],
  install: false)

# Test build: unlocks itself after 16 seconds. Never installed or bound to a key.
executable('end4pC-lock-debug', 'src/lock.cpp', generated,
  cpp_args: ['-DLOCK_DEBUG=16'],
  dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, pam, threads],
  install: false)

# Where the desktop widgets are placed on screens of many sizes (src/deskplace.h): `meson test -C build`, or tests/desk/run.sh
test('deskplace', executable('deskplace-test', 'tests/desk/test_deskplace.cpp', install: false))

# The Markdown formatting of the Notes editor (src/mdedit.h): `meson test -C build`, or tests/md/run.sh
test('mdedit', executable('mdedit-test', 'tests/md/test_mdedit.cpp', install: false))

# The single-line text selection of the text fields (src/textsel.h): `meson test -C build`, or tests/text/run.sh
test('textsel', executable('textsel-test', 'tests/text/test_textsel.cpp', install: false))

# The geometry of the display arrangement editor (src/displaymap.h): `meson test -C build`, or tests/display/run.sh
test('displaymap', executable('displaymap-test', 'tests/display/test_displaymap.cpp', install: false))

# The Freeform board of the Tools window: shapes, concept links, undo and the file form (src/freeform.h): `meson test -C build`, or tests/freeform/run.sh
test('freeform', executable('freeform-test', 'tests/freeform/test_freeform.cpp', install: false))

# The per-monitor hot corner rules (src/hotcorners.h): `meson test -C build`, or tests/hotcorners/run.sh
test('hotcorners', executable('hotcorners-test', 'tests/hotcorners/test_hotcorners.cpp', install: false))

# What the graphics card is doing, from sysfs and nvidia-smi (src/gpuinfo.h): `meson test -C build`, or tests/gpu/run.sh
test('gpuinfo', executable('gpuinfo-test', 'tests/gpu/test_gpuinfo.cpp', install: false))

# The order and visibility of the Tools tabs (src/tools_tabs.h): `meson test -C build`, or tests/tools_tabs/run.sh
test('tools_tabs', executable('tools_tabs-test', 'tests/tools_tabs/test_tools_tabs.cpp', install: false))

# The workspaces a bar shows with several screens (src/wsmonitors.h): `meson test -C build`, or tests/wsmonitors/run.sh
test('wsmonitors', executable('wsmonitors-test', 'tests/wsmonitors/test_wsmonitors.cpp', install: false))

# The display name and the host name (src/identity.h): `meson test -C build`, or tests/identity/run.sh
test('identity', executable('identity-test', 'tests/identity/test_identity.cpp', install: false))

# Headless media integration: real shell code with a temporary fake playerctl.
test('media', executable('media-test', 'tests/media/test_media.cpp',
  'src/notify_dbus.c', 'src/tray_dbus.c', 'src/polkit_dbus.c', generated,
  cpp_args: ['-O0', '-g0'],
  dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, sdbus, threads],
  install: false))

# The separate programs of the shell are optional (meson_options.txt): `apps` says which ones are built.
apps = get_option('apps')

# Play3r: the music player. ffmpeg decodes, PipeWire plays, TagLib reads the tags (src/player/). It is built only when the three libraries are there:
# a machine without them gets the rest of the shell (and no Play3r) instead of a failed build.
pipewire = dependency('libpipewire-0.3', required: false)
avformat = dependency('libavformat', required: false)
avcodec = dependency('libavcodec', required: false)
avutil = dependency('libavutil', required: false)
swresample = dependency('libswresample', required: false)
taglib = dependency('taglib', required: false)
if 'play3r' in apps and pipewire.found() and avformat.found() and avcodec.found() and avutil.found() and swresample.found() and taglib.found()
  player_audio = [pipewire, avformat, avcodec, avutil, swresample, taglib, threads]

  executable('end4pC-play3r', 'src/player/player.cpp', 'src/player/engine.cpp', 'src/player/mpris.cpp', generated,
    dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, sdbus, player_audio],
    install: false)

  # The audio engine of Play3r without a sound card: `meson test -C build` (it plays a file of ~/Music through a fake output and skips without one)
  test('player_engine', executable('player-engine-test', 'tests/player/test_engine.cpp', 'src/player/engine.cpp', dependencies: player_audio, install: false), timeout: 60)
  # The editing of the queue of Play3r (moving, removing, favorites): plain C++, no libraries.
  test('player_queue', executable('player-queue-test', 'tests/player/test_queue.cpp', install: false))
  test('player_download', executable('player-download-test', 'tests/player/test_download.cpp', install: false))
elif 'play3r' in apps
  message('Play3r (the music player) is not built: it needs libpipewire, ffmpeg (libavformat, libavcodec, libswresample) and taglib')
endif

if 'fil3s' in apps
  # Fil3s: the file manager (src/files/). Light on purpose: no libraries beyond the ones every window of the shell already uses.
  executable('end4pC-fil3s', 'src/files/fil3s.cpp', generated,
    dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads, gio],
    install: false)
  test('files-git', executable('files-git-test', 'tests/files/test_git.cpp', cpp_args: ['-O1'], install: false), timeout: 30)

  # The file chooser of the system (src/portal_chooser.c): xdg-desktop-portal asks it for the dialogs of other programs and it opens Fil3s in --pick mode.
  executable('end4pC-portal-filechooser', 'src/portal_chooser.c', dependencies: [sdbus], install: false)
endif

if 't3xt' in apps
  # T3xt: the text editor (src/editor/). Its own libraries are only the ones every window of the shell uses; the highlighter and the document are tested alone.
  executable('end4pC-t3xt', 'src/editor/editor.cpp', generated,
    dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads],
    install: false)
  test('editor', executable('editor-test', 'tests/editor/test_editor.cpp', cpp_args: ['-O1'], install: false), timeout: 30)
endif

if 'imag3s' in apps
  # Imag3s: the image viewer with annotations (src/images/). The model of the edits (marks, undo, turn and mirror) is tested alone.
  executable('end4pC-imag3s', 'src/images/images.cpp', generated,
    dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads, gio],
    install: false)
  test('images', executable('images-test', 'tests/images/test_images.cpp', cpp_args: ['-O1'], install: false), timeout: 30)
endif

if 'calculat3' in apps
  # Calculat3: the calculator (src/calc/). The maths (parser, functions, bases, number format) is in engine.h and is tested alone.
  executable('end4pC-calculat3', 'src/calc/calculat3.cpp', generated,
    dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads],
    install: false)
  test('calc', executable('calc-test', 'tests/calc/test_calc.cpp', cpp_args: ['-O1'], install: false), timeout: 30)
endif

if 'part3d' in apps
  # Disk Manag3r: the disk manager (src/disks/). `lsblk` is read in a thread of its own; the reading and the rules of what may be written to are tested alone.
  executable('end4pC-part3d', 'src/disks/part3d.cpp', generated,
    dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads],
    install: false)
  # The program that runs as root to write an image to a drive (started with pkexec by Disk Manag3r); it checks the drive again by itself.
  executable('end4pC-part3d-write', 'src/disks/bootwrite.cpp', install: false)
  test('disks', executable('disks-test', 'tests/disks/test_disks.cpp', cpp_args: ['-O1'], install: false), timeout: 30)
endif

# View3r: the document viewer (src/pdf/). poppler reads and draws the pages in a thread of its own; where the pages go (zoom, turn, fit) is tested alone.
poppler_glib = dependency('poppler-glib', required: false)
if 'view3r' in apps and poppler_glib.found()
  executable('end4pC-view3r', 'src/pdf/view3r.cpp', generated,
    dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads, poppler_glib],
    install: false)
  test('pdf', executable('pdf-test', 'tests/pdf/test_pdf.cpp', cpp_args: ['-O1'], install: false), timeout: 30)
endif

# Vid3os: the video player (src/video/). libmpv decodes and renders in software into the shared-memory buffers; the controls are drawn over it.
mpv_lib = dependency('mpv', required: false)
if 'vid3os' in apps and mpv_lib.found()
  executable('end4pC-vid3os', 'src/video/vid3os.cpp', generated,
    dependencies: [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads, mpv_lib],
    install: false)
  test('video', executable('video-test', 'tests/video/test_video.cpp', cpp_args: ['-O1'], install: false), timeout: 30)
endif

if 'softwar3' in apps
  # Softwar3: the software store (src/software/). It asks flatpak, pacman and (when switched on) the AUR helper; the parsers of what they print are tested alone.
  software_jxl = dependency('libjxl', required: false)
  software_args = []
  software_deps = [wayland_client, pangocairo, pangoft2, fontconfig, gdkpixbuf, rsvg, xkb, threads]
  if software_jxl.found()
    software_args += ['-DSOFTWAR3_HAVE_JXL']
    software_deps += [software_jxl]
  endif
  executable('end4pC-softwar3', 'src/software/softwar3.cpp', generated,
    cpp_args: software_args, dependencies: software_deps, install: false)
  test('software', executable('software-test', 'tests/software/test_software.cpp', cpp_args: ['-O1'], install: false), timeout: 30)
endif
