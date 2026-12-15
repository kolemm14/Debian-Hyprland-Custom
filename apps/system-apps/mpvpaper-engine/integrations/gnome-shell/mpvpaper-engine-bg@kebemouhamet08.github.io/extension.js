import GLib from 'gi://GLib';
import Meta from 'gi://Meta';
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
import {Workspace} from 'resource:///org/gnome/shell/ui/workspace.js';
import * as AltTab from 'resource:///org/gnome/shell/ui/altTab.js';

const TITLE_PREFIX = 'mpvpaper-engine-bg:';
const TITLE_RE = /^mpvpaper-engine-bg:([^@]+)(?:@(-?\d+),(-?\d+),(\d+)x(\d+))?$/;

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

export default class MpvpaperEngineBackgroundExtension extends Extension {
    enable() {
        this._tracked = new Map();
        this._windowSignals = new Map();
        this._origIsOverviewWindow = Workspace.prototype._isOverviewWindow;
        this._origAltTabGetWindowList = AltTab.WindowSwitcherPopup?.prototype?._getWindowList ?? null;

        const origOverview = this._origIsOverviewWindow;
        Workspace.prototype._isOverviewWindow = function (win) {
            if (win?._mpvpaperBg || win?.get_title?.()?.startsWith(TITLE_PREFIX))
                return false;
            return origOverview
                ? origOverview.call(this, win)
                : true;
        };

        if (this._origAltTabGetWindowList) {
            const origGetWindowList = this._origAltTabGetWindowList;
            AltTab.WindowSwitcherPopup.prototype._getWindowList = function () {
                const windows = origGetWindowList.call(this);
                return Array.isArray(windows)
                    ? windows.filter(win => !win?._mpvpaperBg && !win?.get_title?.()?.startsWith(TITLE_PREFIX))
                    : windows;
            };
        }

        this._displayCreatedId = global.display.connect('window-created', (_display, metaWindow) => {
            this._inspectWindow(metaWindow);
        });

        for (const actor of global.get_window_actors()) {
            const metaWindow = actor.get_meta_window?.();
            if (metaWindow)
                this._inspectWindow(metaWindow);
        }
    }

    disable() {
        if (this._displayCreatedId) {
            global.display.disconnect(this._displayCreatedId);
            this._displayCreatedId = 0;
        }

        for (const [metaWindow, sigIds] of this._windowSignals.entries()) {
            for (const id of sigIds) {
                try {
                    metaWindow.disconnect(id);
                } catch (_e) {
                    // Window may already be finalized.
                }
            }
        }
        this._windowSignals.clear();

        for (const [metaWindow, info] of this._tracked.entries()) {
            this._releaseWindow(metaWindow, info);
        }
        this._tracked.clear();

        if (this._origIsOverviewWindow) {
            Workspace.prototype._isOverviewWindow = this._origIsOverviewWindow;
            this._origIsOverviewWindow = null;
        }
        if (this._origAltTabGetWindowList && AltTab.WindowSwitcherPopup?.prototype) {
            AltTab.WindowSwitcherPopup.prototype._getWindowList = this._origAltTabGetWindowList;
            this._origAltTabGetWindowList = null;
        }
    }

    _inspectWindow(metaWindow) {
        if (!metaWindow || this._tracked.has(metaWindow))
            return;

        const checkAndAttach = () => {
            const parsed = parseTitleGeometry(metaWindow.get_title?.() ?? '');
            if (!parsed)
                return false;
            this._attachWindow(metaWindow, parsed);
            return true;
        };

        if (checkAndAttach())
            return;

        if (!this._windowSignals.has(metaWindow)) {
            const titleId = metaWindow.connect('notify::title', () => {
                if (checkAndAttach()) {
                    try {
                        metaWindow.disconnect(titleId);
                    } catch (_e) {
                        // Ignore.
                    }
                }
            });
            const unmanagingId = metaWindow.connect('unmanaging', () => {
                this._cleanupWindow(metaWindow);
            });
            this._windowSignals.set(metaWindow, [titleId, unmanagingId]);
        }
    }

    _attachWindow(metaWindow, parsed) {
        if (this._tracked.has(metaWindow))
            return;

        metaWindow._mpvpaperBg = true;
        try {
            metaWindow.stick();
            metaWindow.lower();
        } catch (_e) {
            // Ignore transient window state errors.
        }

        const placeGeometry = () => {
            try {
                let geom = parsed.geometry;
                if (!geom || geom.width <= 0 || geom.height <= 0) {
                    const monitorIdx = metaWindow.get_monitor?.() ?? 0;
                    const mon = Main.layoutManager.monitors?.[monitorIdx] ?? Main.layoutManager.primaryMonitor;
                    if (mon)
                        geom = {x: mon.x, y: mon.y, width: mon.width, height: mon.height};
                }
                if (geom && geom.width > 0 && geom.height > 0)
                    metaWindow.move_resize_frame(false, geom.x, geom.y, geom.width, geom.height);
            } catch (_e) {
                // Ignore if window cannot be resized yet.
            }
        };

        const reparentActor = () => {
            const actor = metaWindow.get_compositor_private?.();
            const bgGroup = Main.layoutManager?._backgroundGroup;
            if (!actor || !bgGroup)
                return false;

            const info = this._tracked.get(metaWindow);
            if (!info || info.reparented)
                return true;

            const parent = actor.get_parent();
            if (parent && parent !== bgGroup) {
                info.originalParent = parent;
                parent.remove_child(actor);
                bgGroup.add_child(actor);
            }
            actor.set_reactive(false);
            info.actor = actor;
            info.reparented = true;
            placeGeometry();
            return true;
        };

        const info = {
            actor: null,
            originalParent: null,
            reparented: false,
            idleId: 0,
            firstFrameId: 0,
        };
        this._tracked.set(metaWindow, info);

        const existingActor = metaWindow.get_compositor_private?.();
        if (existingActor) {
            info.actor = existingActor;
            info.firstFrameId = existingActor.connect('first-frame', () => {
                reparentActor();
            });
        }

        info.idleId = GLib.idle_add(GLib.PRIORITY_DEFAULT_IDLE, () => {
            info.idleId = 0;
            if (!this._tracked.has(metaWindow))
                return GLib.SOURCE_REMOVE;
            placeGeometry();
            if (!reparentActor()) {
                const actor = metaWindow.get_compositor_private?.();
                if (actor && !info.firstFrameId) {
                    info.actor = actor;
                    info.firstFrameId = actor.connect('first-frame', () => reparentActor());
                }
            }
            return GLib.SOURCE_REMOVE;
        });

        if (!this._windowSignals.has(metaWindow)) {
            const unmanagingId = metaWindow.connect('unmanaging', () => {
                this._cleanupWindow(metaWindow);
            });
            this._windowSignals.set(metaWindow, [unmanagingId]);
        }
    }

    _releaseWindow(metaWindow, info) {
        if (info.idleId) {
            GLib.source_remove(info.idleId);
            info.idleId = 0;
        }
        if (info.actor && info.firstFrameId) {
            try {
                info.actor.disconnect(info.firstFrameId);
            } catch (_e) {
                // Ignore.
            }
            info.firstFrameId = 0;
        }
        if (info.actor && info.reparented) {
            try {
                const currentParent = info.actor.get_parent();
                const targetParent = info.originalParent || global.window_group;
                if (currentParent && targetParent && currentParent !== targetParent) {
                    currentParent.remove_child(info.actor);
                    targetParent.add_child(info.actor);
                }
                info.actor.set_reactive(true);
            } catch (_e) {
                // Actor may already be destroyed.
            }
        }
        if (metaWindow)
            delete metaWindow._mpvpaperBg;
    }

    _cleanupWindow(metaWindow) {
        const sigIds = this._windowSignals.get(metaWindow);
        if (sigIds) {
            for (const id of sigIds) {
                try {
                    metaWindow.disconnect(id);
                } catch (_e) {
                    // Ignore.
                }
            }
            this._windowSignals.delete(metaWindow);
        }
        const info = this._tracked.get(metaWindow);
        if (info) {
            this._releaseWindow(metaWindow, info);
            this._tracked.delete(metaWindow);
        }
    }
}
