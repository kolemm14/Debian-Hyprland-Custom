# PeriphX input sessions and macros

## Remapping sessions

`start_input_remapping` validates the rules, opens every relevant evdev node,
creates the virtual uinput device and acquires each requested exclusive grab
before it returns success. Its result has `state: "active"`. Setup failures
return `remap_start_failed` with the operating system error; the worker drops
all opened files, any acquired grabs and the virtual device on every failure
path. Runtime disconnects change the reported state to `failed` and include an
error. Stopping changes the worker state through `stopping` to `stopped` and
releases held output keys.

Sessions belong to the IPC process identified by Linux `SO_PEERCRED` (UID and
PID). A different process cannot apply rules to or stop an owned session. The
GTK client renews its lease every three seconds. If the client exits or stops
renewing, `pericored` removes the session after 15 seconds by default. Set
`PERIPHX_REMAP_LEASE_SECONDS` in the daemon environment to a value from 5 to
120 seconds to change this timeout.

For composite devices, remapping opens every event node that exposes controls
for the selected device class. Keyboard interfaces include standard and
consumer-control key nodes; mouse and gamepad nodes are selected from their
advertised key, relative, and absolute capabilities. Duplicate key transitions
across nodes are collapsed, while unmatched key events are forwarded through
the virtual keyboard. The GTK remapper requests exclusive grabs so applications
receive one virtual event stream. A lost source node marks the session failed
and releases its grabs and virtual device. An exclusive session refuses to
start while a key or button is already held; release it and start again so the
grab cannot swallow the matching release.

`heartbeat_input_remappings`, `get_active_remappings`, `apply_remapping`,
`stop_input_remapping` and `start_input_remapping` are supported IPC methods.
`set_property` and `apply_profile` are deliberately absent from the advertised
capability list and return a structured `unsupported_capability` error.
These contract changes are exposed as IPC API version `0.3`. Hardware-triggered
macro start requires a connected `device_id` and a definition; callers targeting API `0.2`
must check `version` or `get_capabilities` before using it.

## Declarative macros

Macros monitor the selected physical device's evdev nodes without grabbing
them, then emit explicit actions through a separate PeriphX uinput device.
They never execute shell commands, scripts, or arbitrary code. Manual macros
use `run_macro` without an input device. Hardware-triggered macros use
`start_macro`, a connected external `device_id`, and a `definition` object:

```json
{
  "schema_version": 1,
  "name": "Copy selection",
  "device_type": "keyboard",
  "trigger": {"type": "key_down", "key": "KEY_F6"},
  "actions": [
    {"type": "key_down", "key": "KEY_LEFTCTRL"},
    {"type": "key_down", "key": "KEY_C"},
    {"type": "key_up", "key": "KEY_C"},
    {"type": "key_up", "key": "KEY_LEFTCTRL"}
  ],
  "repeat": 1,
  "enabled": true
}
```

Supported triggers are key down/up, a key held for 500 ms, a mouse/gamepad
button down, and an absolute-axis threshold crossing normalized from the
device's advertised minimum/maximum. Actions are allowlisted key/button
presses/releases and delays. A definition has at most 128 actions, at most 50
repetitions, at most 10 seconds per delay and at most 60 seconds of total
declared delay. A trigger can emit at most 512 key/button actions. Triggers are
rate-limited to one execution every 250 ms per macro. Actions run in order;
while an action sequence is running, new triggers for that macro are ignored.
Held virtual keys are released when a macro stops or fails. Disabling `enabled`
prevents starting the macro.

Use the CLI to validate definitions, run manual macros once, arm hardware
triggers, and inspect status:

```bash
periphx-cli macros validate ./macro.json
periphx-cli macros start 'usb:1234:5678:serial' ./macro.json
periphx-cli macros status
periphx-cli macros run ./manual-macro.json
```

The CLI `start` command stays in the foreground and renews its owner lease;
press Ctrl+C in that terminal to stop the session. A separate CLI process
cannot stop it because IPC sessions are owned by the Linux UID/PID that started
them. GTK Macro Studio can start and stop sessions from its owning window. All
clients renew a 15 second macro lease by default; after a client disappears,
`pericored` removes its sessions and drops the virtual device. Set
`PERIPHX_MACRO_LEASE_SECONDS` in the daemon environment to a value from 5 to
120 seconds to change this timeout.

Macro Studio stores definitions as individual JSON files in
`$XDG_CONFIG_HOME/periphx/macros/` (or `~/.config/periphx/macros/`). The
directory is mode `0700`, files are mode `0600`, and saves use atomic rename.
Import validates and assigns a new ID. The GTK sequence builder exposes the
allowlisted key/button down/up actions and bounded delays; tap/hold helpers
expand to balanced presses, delay, and release. The Rust daemon validates the
final definition again before it creates a uinput device. The GUI shows daemon
state, completed action count, trigger count, and recent in-session results.

## Hardware verification limits

Automated tests cover the remap event state machine, owner/lease behavior,
startup failure reporting, macro validation, trigger normalization, action
ordering and interruption cleanup. They do not synthesize physical evdev
hardware or exercise a real uinput-created keyboard. Physical key pass-through,
multi-interface duplication behavior and real-device disconnect cleanup still
need verification with the target keyboard/mouse/gamepad and active desktop.
