// MPVpaper Engine GNOME Shell Extension
// Uses Hanabi-style BackgroundManager._createBackgroundActor + Clutter.Clone
// injection and keep-minimized window management for Wayland & X11 compatibility.

import Clutter from 'gi://Clutter';
import GLib from 'gi://GLib';
import GObject from 'gi://GObject';
import Graphene from 'gi://Graphene';
import Meta from 'gi://Meta';
import Shell from 'gi://Shell';
import St from 'gi://St';

import * as Background from 'resource:///org/gnome/shell/ui/background.js';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as Workspace from 'resource:///org/gnome/shell/ui/workspace.js';
import * as WorkspaceThumbnail from 'resource:///org/gnome/shell/ui/workspaceThumbnail.js';
import {Extension, InjectionManager} from 'resource:///org/gnome/shell/extensions/extension.js';

const TITLE_PREFIX = 'mpvpaper-engine-bg:';
const TITLE_RE = /^mpvpaper-engine-bg:([^@]+)(?:@(-?\d+),(-?\d+),(\d+)x(\d+))?$/;
const RENDERER_POLL_INTERVAL_MS = 500;
const BACKGROUND_FADE_MS = 600;
const BACKGROUND_RELOAD_REFRESH_DELAY_MS = 500;

function isRendererWindow(metaWindow) {
    return Boolean(metaWindow?._mpvpaperBg || metaWindow?.get_title?.()?.startsWith(TITLE_PREFIX));
}

function parseTitleGeometry(title) {
    if (!title || !title.startsWith(TITLE_PREFIX))
        return null;
    const match = TITLE_RE.exec(title);
    if (!match)
        return {output: title.slice(TITLE_PREFIX.length), geometry: null};
    const [, output, x, y, w, h] = match;
    if (x === undefined || y === undefined || w === undefined || h === undefined)
        return {output, geometry: null};
    return {
        output,
        geometry: {
            x: Number.parseInt(x, 10),
            y: Number.parseInt(y, 10),
            width: Number.parseInt(w, 10),
            height: Number.parseInt(h, 10),
        },
    };
}

const LiveWallpaperWidget = GObject.registerClass(
class LiveWallpaperWidget extends St.Widget {
    _init(backgroundActor, getAllWindowActors) {
        super._init({
            layout_manager: new Clutter.BinLayout(),
            width: backgroundActor.width,
            height: backgroundActor.height,
            x_expand: true,
            y_expand: true,
            opacity: 0,
        });

        this._backgroundActor = backgroundActor;
        this._monitorIndex = backgroundActor.monitor;
        this._getAllWindowActors = getAllWindowActors;
        this._isDisposed = false;
        this._pollId = 0;
        this._clone = null;
        this._sourceDestroyId = 0;

        this.connect('destroy', () => {
            this._isDisposed = true;
            if (this._pollId) {
                GLib.source_remove(this._pollId);
                this._pollId = 0;
            }
            this._clearClone();
        });

        backgroundActor.layout_manager = new Clutter.BinLayout();
        backgroundActor.add_child(this);

        this._applyWallpaper();
    }

    _clearClone() {
        if (this._clone) {
            if (this._sourceDestroyId && this._clone.source) {
                try {
                    this._clone.source.disconnect(this._sourceDestroyId);
                } catch (_e) {
                    // Source already finalized.
                }
            }
            this._sourceDestroyId = 0;
            this._clone.set_source(null);
            this._clone.destroy();
            this._clone = null;
        }
    }

    _findRendererActor() {
        const actors = this._getAllWindowActors().filter(
            actor => isRendererWindow(actor.meta_window ?? actor.get_meta_window?.())
        );
        if (actors.length === 0)
            return null;

        const exactMonitor = actors.find(actor => {
            const win = actor.meta_window ?? actor.get_meta_window?.();
            return win?.get_monitor?.() === this._monitorIndex;
        });
        if (exactMonitor)
            return exactMonitor;

        // Single-renderer fallback when monitor index hasn't settled yet.
        if (actors.length === 1)
            return actors[0];

        return null;
    }

    _applyWallpaper() {
        if (this._isDisposed)
            return;

        const tryAttach = () => {
            if (this._isDisposed) {
                this._pollId = 0;
                return GLib.SOURCE_REMOVE;
            }

            const renderer = this._findRendererActor();
            if (!renderer)
                return GLib.SOURCE_CONTINUE;

            this._clearClone();
            this._clone = new Clutter.Clone({
                source: renderer,
                pivot_point: new Graphene.Point({x: 0.5, y: 0.5}),
                x_expand: true,
                y_expand: true,
            });
            this._sourceDestroyId = renderer.connect('destroy', () => {
                this._clearClone();
                if (!this._isDisposed)
                    this._applyWallpaper();
            });
            this.add_child(this._clone);
            this.ease({
                opacity: 255,
                duration: BACKGROUND_FADE_MS,
                mode: Clutter.AnimationMode.EASE_OUT_QUAD,
            });
            this._pollId = 0;
            return GLib.SOURCE_REMOVE;
        };

        if (tryAttach() === GLib.SOURCE_CONTINUE && !this._pollId) {
            this._pollId = GLib.timeout_add(
                GLib.PRIORITY_DEFAULT,
                RENDERER_POLL_INTERVAL_MS,
                tryAttach
            );
        }
    }
});

class ManagedRendererWindow {
    constructor(metaWindow) {
        this._window = metaWindow;
        this._isDisposed = false;
        this._actor = null;
        this._originalParent = null;
        this._geometry = null;
        this._signals = [];

        metaWindow._mpvpaperBg = true;

        this._signals.push(
            metaWindow.connect('notify::title', () => {
                if (!this._isDisposed)
                    this._syncFromTitle();
            })
        );
        this._signals.push(
            metaWindow.connect_after('shown', () => {
                if (!this._isDisposed)
                    this._attachToBackground();
            })
        );
        this._signals.push(
            metaWindow.connect('position-changed', () => {
                if (!this._isDisposed)
                    this._applyGeometry();
            })
        );
        this._signals.push(
            metaWindow.connect('size-changed', () => {
                if (!this._isDisposed)
                    this._applyGeometry();
            })
        );
        if (Main.layoutManager?.connect) {
            this._signals.push(
                Main.layoutManager.connect('monitors-changed', () => {
                    if (!this._isDisposed)
                        this._applyGeometry();
                })
            );
        }

        this._syncFromTitle();
    }

    _attachToBackground() {
        if (this._window.minimized) {
            log(`MPVpaper Engine: restoring minimized renderer ${this._window.get_title()}`);
            this._window.unminimize();
            return;
        }

        const actor = this._window.get_compositor_private?.();
        const backgroundGroup = Main.layoutManager?._backgroundGroup;
        if (!actor || !backgroundGroup) {
            log(`MPVpaper Engine: renderer attach deferred (actor=${Boolean(actor)}, background=${Boolean(backgroundGroup)})`);
            return;
        }

        if (this._actor !== actor) {
            this._actor = actor;
            this._originalParent = actor.get_parent();
        }

        const parent = actor.get_parent();
        if (parent !== backgroundGroup) {
            if (parent)
                parent.remove_child(actor);
            backgroundGroup.add_child(actor);
            log(`MPVpaper Engine: renderer attached to background group (${actor.width}x${actor.height})`);
        }
        actor.set_reactive(false);
        this._applyGeometry();
    }

    _syncFromTitle() {
        const parsed = parseTitleGeometry(this._window.get_title?.() ?? '');
        if (!parsed)
            return;
        try {
            this._window.stick();
        } catch (_e) {
            // Ignore transient window state errors.
        }
        if (parsed.geometry && parsed.geometry.width > 0 && parsed.geometry.height > 0) {
            this._geometry = parsed.geometry;
        }
        this._attachToBackground();
    }

    _applyGeometry() {
        if (!this._actor)
            return;
        const monitorIndex = this._window.get_monitor?.();
        const monitor = Number.isInteger(monitorIndex)
            ? Main.layoutManager?.monitors?.[monitorIndex]
            : null;
        const geometry = monitor && monitor.width > 0 && monitor.height > 0
            ? {x: monitor.x, y: monitor.y, width: monitor.width, height: monitor.height}
            : this._geometry;
        if (!geometry)
            return;
        const {x, y, width, height} = geometry;
        this._actor.set_position(x, y);
        this._actor.set_size(width, height);
    }

    dispose() {
        this._isDisposed = true;
        for (const id of this._signals) {
            try {
                this._window.disconnect(id);
            } catch (_e) {
                // Window already finalized.
            }
        }
        this._signals = [];
        if (this._actor) {
            try {
                const parent = this._actor.get_parent();
                const originalParent = this._originalParent ?? global.window_group;
                if (parent && parent !== originalParent) {
                    parent.remove_child(this._actor);
                    originalParent?.add_child(this._actor);
                }
                this._actor.set_reactive(true);
            } catch (_e) {
                // Actor may already be destroyed.
            }
        }
        try {
            delete this._window._mpvpaperBg;
        } catch (_e) {
            // Ignore.
        }
    }
}

export default class MpvpaperEngineBackgroundExtension extends Extension {
    enable() {
        log('MPVpaper Engine: background extension enabled');
        this._injectionManager = new InjectionManager();
        this._getAllWindowActors = () => global.get_window_actors();
        this._wallpaperActors = new Set();
        this._managedWindows = new Map();
        this._pendingWindows = new Map();
        this._reloadTimeoutId = 0;

        const self = this;

        this._injectionManager.overrideMethod(
            Background.BackgroundManager.prototype,
            '_createBackgroundActor',
            originalMethod => {
                return function () {
                    const backgroundActor = originalMethod.call(this);
                    const isLockScreen = this._container?.style_class?.includes?.('screen-shield-background') ?? false;
                    if (isLockScreen)
                        return backgroundActor;

                    const widget = new LiveWallpaperWidget(
                        backgroundActor,
                        () => self._getAllWindowActors()
                    );
                    this.wallpaperActor = widget;
                    self._wallpaperActors.add(widget);
                    widget.connect('destroy', actor => {
                        self._wallpaperActors.delete(actor);
                        if (this.wallpaperActor === actor)
                            this.wallpaperActor = undefined;
                    });
                    return backgroundActor;
                };
            }
        );

        this._injectionManager.overrideMethod(
            Shell.Global.prototype,
            'get_window_actors',
            originalMethod => {
                self._getAllWindowActors = () => originalMethod.call(global);
                return function () {
                    return originalMethod.call(this).filter(
                        actor => !isRendererWindow(actor.meta_window ?? actor.get_meta_window?.())
                    );
                };
            }
        );

        this._injectionManager.overrideMethod(
            Workspace.Workspace.prototype,
            '_isOverviewWindow',
            originalMethod => {
                return function (window) {
                    return isRendererWindow(window) ? false : originalMethod.call(this, window);
                };
            }
        );

        if (WorkspaceThumbnail.WorkspaceThumbnail?.prototype?._isOverviewWindow) {
            this._injectionManager.overrideMethod(
                WorkspaceThumbnail.WorkspaceThumbnail.prototype,
                '_isOverviewWindow',
                originalMethod => {
                    return function (window) {
                        return isRendererWindow(window) ? false : originalMethod.call(this, window);
                    };
                }
            );
        }

        this._injectionManager.overrideMethod(
            Meta.Display.prototype,
            'get_tab_list',
            originalMethod => {
                return function (type, workspace) {
                    return originalMethod
                        .call(this, type, workspace)
                        .filter(metaWindow => !isRendererWindow(metaWindow));
                };
            }
        );

        this._injectionManager.overrideMethod(
            Shell.App.prototype,
            'get_windows',
            originalMethod => {
                return function () {
                    return originalMethod
                        .call(this)
                        .filter(metaWindow => !isRendererWindow(metaWindow));
                };
            }
        );

        this._injectionManager.overrideMethod(
            Shell.App.prototype,
            'get_n_windows',
            _originalMethod => {
                return function () {
                    return this.get_windows().length;
                };
            }
        );

        this._injectionManager.overrideMethod(
            Shell.AppSystem.prototype,
            'get_running',
            originalMethod => {
                return function () {
                    return originalMethod
                        .call(this)
                        .filter(app => app && app.get_n_windows() > 0);
                };
            }
        );

        this._mapId = global.window_manager.connect_after('map', (_wm, windowActor) => {
            const win = windowActor?.get_meta_window?.();
            if (win)
                this._inspectWindow(win);
        });

        this._displayCreatedId = global.display.connect('window-created', (_display, metaWindow) => {
            this._inspectWindow(metaWindow);
        });

        for (const actor of this._getAllWindowActors()) {
            const win = actor.meta_window ?? actor.get_meta_window?.();
            if (win)
                this._inspectWindow(win);
        }

        this._reloadBackgrounds();
    }

    disable() {
        if (this._reloadTimeoutId) {
            GLib.source_remove(this._reloadTimeoutId);
            this._reloadTimeoutId = 0;
        }

        if (this._mapId) {
            global.window_manager.disconnect(this._mapId);
            this._mapId = 0;
        }
        if (this._displayCreatedId) {
            global.display.disconnect(this._displayCreatedId);
            this._displayCreatedId = 0;
        }

        for (const [metaWindow, sigIds] of this._pendingWindows.entries()) {
            for (const id of sigIds) {
                try {
                    metaWindow.disconnect(id);
                } catch (_e) {
                    // Ignore.
                }
            }
        }
        this._pendingWindows.clear();

        for (const [metaWindow, managed] of this._managedWindows.entries()) {
            managed.dispose();
            this._managedWindows.delete(metaWindow);
        }

        for (const actor of [...this._wallpaperActors])
            actor.destroy();
        this._wallpaperActors.clear();

        this._injectionManager.clear();
        this._reloadBackgrounds();
    }

    _reloadBackgrounds() {
        for (const actor of [...this._wallpaperActors])
            actor.destroy();
        this._wallpaperActors.clear();

        global.compositor?.get_laters?.().add(Meta.LaterType.BEFORE_REDRAW, () => {
            Main.layoutManager?._updateBackgrounds?.();
            try {
                Main.overview?._overview?._controls?._workspacesDisplay?._updateWorkspacesViews?.();
            } catch (_e) {
                // Ignore extension conflicts (e.g. DING).
            }
            return GLib.SOURCE_REMOVE;
        });

        if (this._reloadTimeoutId) {
            GLib.source_remove(this._reloadTimeoutId);
            this._reloadTimeoutId = 0;
        }
        this._reloadTimeoutId = GLib.timeout_add(
            GLib.PRIORITY_DEFAULT,
            BACKGROUND_RELOAD_REFRESH_DELAY_MS,
            () => {
                this._reloadTimeoutId = 0;
                const enabledExtensions = Main.extensionManager?._enabledExtensions;
                if (Array.isArray(enabledExtensions) && enabledExtensions.includes('blur-my-shell@aunetx'))
                    Main.layoutManager?.emit('monitors-changed');
                global.display?.emit('workareas-changed');
                return GLib.SOURCE_REMOVE;
            }
        );
    }

    _inspectWindow(metaWindow) {
        if (!metaWindow || this._managedWindows.has(metaWindow))
            return;

        if (isRendererWindow(metaWindow)) {
            log(`MPVpaper Engine: renderer window detected (${metaWindow.get_title()})`);
            this._attachManagedWindow(metaWindow);
            return;
        }

        if (this._pendingWindows.has(metaWindow))
            return;

        const titleId = metaWindow.connect('notify::title', () => {
            if (isRendererWindow(metaWindow)) {
                log(`MPVpaper Engine: renderer title detected (${metaWindow.get_title()})`);
                this._clearPending(metaWindow);
                this._attachManagedWindow(metaWindow);
            }
        });
        const unmanagedId = metaWindow.connect('unmanaging', () => {
            this._clearPending(metaWindow);
        });
        this._pendingWindows.set(metaWindow, [titleId, unmanagedId]);
    }

    _clearPending(metaWindow) {
        const sigIds = this._pendingWindows.get(metaWindow);
        if (!sigIds)
            return;
        for (const id of sigIds) {
            try {
                metaWindow.disconnect(id);
            } catch (_e) {
                // Ignore.
            }
        }
        this._pendingWindows.delete(metaWindow);
    }

    _attachManagedWindow(metaWindow) {
        if (this._managedWindows.has(metaWindow))
            return;
        log(`MPVpaper Engine: managing renderer (${metaWindow.get_title()})`);
        const managed = new ManagedRendererWindow(metaWindow);
        const unmanagedId = metaWindow.connect('unmanaging', () => {
            try {
                metaWindow.disconnect(unmanagedId);
            } catch (_e) {
                // Ignore.
            }
            managed.dispose();
            this._managedWindows.delete(metaWindow);
        });
        this._managedWindows.set(metaWindow, managed);
    }
}
