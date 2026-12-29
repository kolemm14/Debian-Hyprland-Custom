//! Input Studio runtime session manager.
//!
//! Connects validated `remapping_engine` rules and `macro_engine` definitions
//! to explicit per-device remapping sessions backed by `VirtualDevice` (uinput).
//! Refuses to run if `/dev/uinput` is not writable or if the target device is
//! itself a PeriphX virtual device (prevents feedback/re-injection loops).

use crate::macro_engine::{MacroAction, MacroDefinition, MacroTrigger};
use crate::remapping_engine::{validate_rules, RemapRule, RemapTarget};
use crate::virtual_device::{
    is_virtual_device_name, probe_uinput, EmittedEvent, VirtualDevice, EV_ABS, EV_KEY, EV_REL,
};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};
use std::fs::OpenOptions;
use std::io;
use std::mem::size_of;
use std::os::fd::AsRawFd;
use std::os::unix::fs::OpenOptionsExt;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{self, Receiver, SyncSender};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, Instant};

pub const MAX_ACTIVE_MACROS: usize = 16;
// Linux input-event-codes.h defines KEY_MAX as 0x2ff. A grabbed source device
// must be mirrored with the complete key capability set so unremapped keys pass through.
const KEY_MAX: u16 = 0x2ff;

#[derive(Debug, Clone, Serialize)]
pub struct ActiveRemappingInfo {
    pub device_id: String,
    pub device_name: String,
    pub rule_count: usize,
    pub active: bool,
    pub state: String,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

#[derive(Debug, Clone, Serialize)]
pub struct MacroStatusInfo {
    pub device_id: String,
    pub name: String,
    pub device_type: String,
    pub enabled: bool,
    pub action_count: usize,
    pub repeat: u32,
    pub state: String,
    pub trigger_count: u64,
    pub actions_completed: usize,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

struct RemappingSession {
    device_name: String,
    owner_id: String,
    last_heartbeat: Instant,
    rules: Arc<Mutex<Vec<RemapRule>>>,
    stop: Arc<AtomicBool>,
    status: Arc<Mutex<WorkerStatus>>,
    worker: Option<thread::JoinHandle<()>>,
}

#[derive(Debug, Clone)]
struct WorkerStatus {
    state: String,
    error: Option<String>,
}

struct MacroSession {
    device_id: String,
    definition: MacroDefinition,
    owner_id: String,
    last_heartbeat: Instant,
    stop: Arc<AtomicBool>,
    status: Arc<Mutex<MacroRuntimeStatus>>,
    worker: Option<thread::JoinHandle<()>>,
}

#[derive(Debug, Clone)]
struct MacroRuntimeStatus {
    state: String,
    trigger_count: u64,
    actions_completed: usize,
    error: Option<String>,
}

impl Drop for MacroSession {
    fn drop(&mut self) {
        if let Ok(mut status) = self.status.lock() {
            if matches!(status.state.as_str(), "active" | "running") {
                status.state = "stopping".into();
            }
        }
        self.stop.store(true, Ordering::Relaxed);
        if let Some(worker) = self.worker.take() {
            let _ = worker.join();
        }
    }
}

impl Drop for RemappingSession {
    fn drop(&mut self) {
        if let Ok(mut status) = self.status.lock() {
            if matches!(status.state.as_str(), "starting" | "active") {
                status.state = "stopping".to_string();
            }
        }
        self.stop.store(true, Ordering::Relaxed);
        if let Some(handle) = self.worker.take() {
            let _ = handle.join();
        }
    }
}

/// RAII guard guaranteeing `EVIOCGRAB` is released on every exit path,
/// including errors, disconnects, and panics.
struct GrabGuard {
    fd: std::os::fd::RawFd,
    active: bool,
}

impl GrabGuard {
    fn acquire(fd: std::os::fd::RawFd) -> io::Result<Self> {
        // SAFETY: fd is a valid open evdev descriptor owned by the caller.
        if unsafe { libc::ioctl(fd, EVIOCGRAB, 1 as libc::c_int) } < 0 {
            return Err(io::Error::last_os_error());
        }
        Ok(Self { fd, active: true })
    }

    fn release(&mut self) {
        if self.active {
            unsafe {
                let _ = libc::ioctl(self.fd, EVIOCGRAB, 0 as libc::c_int);
            }
            self.active = false;
        }
    }
}

impl Drop for GrabGuard {
    fn drop(&mut self) {
        self.release();
    }
}

#[derive(Default)]
pub struct InputStudioState {
    remappings: BTreeMap<String, RemappingSession>,
    macros: BTreeMap<String, MacroSession>,
}

impl Drop for InputStudioState {
    fn drop(&mut self) {
        // Dropping every RemappingSession signals stop and joins the worker
        // so held keys are released, EVIOCGRAB is dropped, and uinput destroyed.
        self.remappings.clear();
        self.macros.clear();
    }
}

#[repr(C)]
#[derive(Clone, Copy)]
struct RawInputEvent {
    time: libc::timeval,
    event_type: u16,
    code: u16,
    value: i32,
}

const EVIOCGRAB: libc::c_ulong = (1 << 30)
    | ((size_of::<libc::c_int>() as libc::c_ulong) << 16)
    | ((b'E' as libc::c_ulong) << 8)
    | 0x90;

/// Compute the minimal set of key/button codes required by a set of remap rules.
pub fn required_key_codes(rules: &[RemapRule]) -> Vec<u16> {
    let mut codes = BTreeSet::new();
    for rule in rules {
        if let Some(c) = code_from_name(&rule.source) {
            codes.insert(c);
        }
        match &rule.target {
            RemapTarget::Disable => {}
            RemapTarget::Key { code } | RemapTarget::Button { code } => {
                if let Some(c) = code_from_name(code) {
                    codes.insert(c);
                }
            }
            RemapTarget::Combo { keys } => {
                for key in keys {
                    if let Some(c) = code_from_name(key) {
                        codes.insert(c);
                    }
                }
            }
        }
    }
    codes.into_iter().collect()
}

pub fn virtual_key_codes(rules: &[RemapRule]) -> Vec<u16> {
    let mut codes: BTreeSet<u16> = (1..=KEY_MAX).collect();
    codes.extend(required_key_codes(rules));
    codes.into_iter().collect()
}

pub fn validate_remap_runtime(rules: &[RemapRule]) -> Result<(), String> {
    validate_rules(rules)?;
    for rule in rules {
        if code_from_name(&rule.source).is_none() {
            return Err(format!("unsupported remap source: {}", rule.source));
        }
        match &rule.target {
            RemapTarget::Disable => {}
            RemapTarget::Key { code } => {
                if code_from_name(code).is_none_or(|value| value >= 272) {
                    return Err(format!("unsupported keyboard target: {code}"));
                }
            }
            RemapTarget::Button { code } => {
                if code_from_name(code).is_none_or(|value| value < 272) {
                    return Err(format!("unsupported button target: {code}"));
                }
            }
            RemapTarget::Combo { keys } => {
                for key in keys {
                    if code_from_name(key).is_none_or(|value| value >= 272) {
                        return Err(format!("unsupported combo key: {key}"));
                    }
                }
            }
        }
    }
    Ok(())
}

pub fn validate_remap_sources(
    rules: &[RemapRule],
    available: &BTreeSet<u16>,
) -> Result<(), String> {
    for rule in rules.iter().filter(|rule| rule.enabled) {
        let Some(code) = code_from_name(&rule.source) else {
            return Err(format!("unsupported remap source: {}", rule.source));
        };
        if !available.contains(&code) {
            return Err(format!(
                "device does not expose remap source {}",
                rule.source
            ));
        }
    }
    Ok(())
}

/// Opens every relevant node, creates uinput, and grabs all source nodes before
/// acknowledging startup. Any setup error unwinds through RAII before a failure
/// is reported to the IPC caller.
fn run_evdev_uinput_pipeline(
    event_nodes: &[String],
    device_name: &str,
    rules: Arc<Mutex<Vec<RemapRule>>>,
    stop: Arc<AtomicBool>,
    exclusive_grab: bool,
    startup: SyncSender<Result<(), String>>,
    status: Arc<Mutex<WorkerStatus>>,
) -> io::Result<()> {
    if is_virtual_device_name(device_name) {
        let error = "refusing to intercept a PeriphX virtual device".to_string();
        let _ = startup.send(Err(error.clone()));
        return Err(io::Error::new(io::ErrorKind::PermissionDenied, error));
    }
    let setup = (|| -> io::Result<(Vec<std::fs::File>, VirtualDevice, Vec<GrabGuard>)> {
        if event_nodes.is_empty() {
            return Err(io::Error::new(
                io::ErrorKind::NotFound,
                "no relevant evdev nodes",
            ));
        }
        let files = event_nodes
            .iter()
            .map(|node| {
                OpenOptions::new()
                    .read(true)
                    .custom_flags(libc::O_NONBLOCK | libc::O_CLOEXEC)
                    .open(node)
                    .map_err(|error| io::Error::new(error.kind(), format!("open {node}: {error}")))
            })
            .collect::<io::Result<Vec<_>>>()?;
        let initial_rules = rules.lock().map(|r| r.clone()).unwrap_or_default();
        let vdev = VirtualDevice::create(
            device_name,
            &virtual_key_codes(&initial_rules),
            &(0..=0x0f).collect::<Vec<_>>(),
            &[],
        )
        .map_err(|error| {
            io::Error::new(error.kind(), format!("create /dev/uinput device: {error}"))
        })?;
        let grabs = if exclusive_grab {
            let mut acquired = Vec::with_capacity(files.len());
            for (node, file) in event_nodes.iter().zip(&files) {
                acquired.push(GrabGuard::acquire(file.as_raw_fd()).map_err(|error| {
                    io::Error::new(error.kind(), format!("exclusive grab {node}: {error}"))
                })?);
            }
            acquired
        } else {
            Vec::new()
        };
        Ok((files, vdev, grabs))
    })();
    let (files, mut vdev, mut grabs) = match setup {
        Ok(resources) => resources,
        Err(error) => {
            let message = error.to_string();
            if let Ok(mut state) = status.lock() {
                state.state = "failed".into();
                state.error = Some(message.clone());
            }
            let _ = startup.send(Err(message));
            return Err(error);
        }
    };
    if let Err(error) = ensure_no_keys_held(&files, exclusive_grab) {
        let message = error.to_string();
        if let Ok(mut state) = status.lock() {
            state.state = "failed".into();
            state.error = Some(message.clone());
        }
        let _ = startup.send(Err(message));
        return Err(error);
    }
    if let Ok(mut state) = status.lock() {
        state.state = "active".into();
    }
    if startup.send(Ok(())).is_err() {
        if let Ok(mut state) = status.lock() {
            state.state = "stopped".into();
        }
        return Ok(());
    }

    let mut poll_fds = files
        .iter()
        .map(|file| libc::pollfd {
            fd: file.as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        })
        .collect::<Vec<_>>();
    let mut buffer = [0u8; size_of::<RawInputEvent>() * 32];
    let mut source_held = BTreeSet::new();
    let mut output_held = BTreeSet::new();
    while !stop.load(Ordering::Relaxed) {
        // SAFETY: every poll fd is held open by `files` for the loop lifetime.
        let ready =
            unsafe { libc::poll(poll_fds.as_mut_ptr(), poll_fds.len() as libc::nfds_t, 200) };
        if ready < 0 {
            let error = io::Error::last_os_error();
            if error.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            return Err(error);
        }
        if ready == 0 {
            continue;
        }
        let active_rules = rules.lock().map(|r| r.clone()).unwrap_or_default();
        let mut emitted_any = false;
        for poll_fd in &mut poll_fds {
            if poll_fd.revents & (libc::POLLERR | libc::POLLHUP | libc::POLLNVAL) != 0 {
                return Err(io::Error::new(
                    io::ErrorKind::NotConnected,
                    "evdev node disconnected",
                ));
            }
            if poll_fd.revents & libc::POLLIN == 0 {
                continue;
            }
            // SAFETY: buffer is writable and fd is valid until `files` drops.
            let count = unsafe { libc::read(poll_fd.fd, buffer.as_mut_ptr().cast(), buffer.len()) };
            if count < 0 {
                let error = io::Error::last_os_error();
                if matches!(
                    error.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                ) {
                    continue;
                }
                return Err(error);
            }
            for chunk in buffer[..count as usize].chunks_exact(size_of::<RawInputEvent>()) {
                let raw =
                    unsafe { std::ptr::read_unaligned(chunk.as_ptr().cast::<RawInputEvent>()) };
                if !matches!(raw.event_type, EV_KEY | EV_REL)
                    || !deduplicate_event(&mut source_held, raw.event_type, raw.code, raw.value)
                {
                    continue;
                }
                for event in transform_event(
                    &active_rules,
                    EmittedEvent {
                        event_type: raw.event_type,
                        code: raw.code,
                        value: raw.value,
                    },
                ) {
                    if event.event_type == EV_KEY {
                        if event.value == 0 {
                            output_held.remove(&event.code);
                        } else if event.value == 1 {
                            output_held.insert(event.code);
                        }
                    }
                    vdev.emit(event)?;
                    emitted_any = true;
                }
            }
        }
        if emitted_any {
            vdev.sync()?;
        }
    }
    for code in output_held {
        let _ = vdev.emit(EmittedEvent {
            event_type: EV_KEY,
            code,
            value: 0,
        });
    }
    let _ = vdev.sync();
    for guard in &mut grabs {
        guard.release();
    }
    vdev.destroy();
    Ok(())
}

fn ensure_no_keys_held(files: &[std::fs::File], exclusive_grab: bool) -> io::Result<()> {
    if !exclusive_grab {
        return Ok(());
    }
    let mut held = BTreeSet::new();
    for file in files {
        held.extend(pressed_key_codes(file.as_raw_fd())?);
    }
    if held.is_empty() {
        Ok(())
    } else {
        Err(io::Error::new(
            io::ErrorKind::WouldBlock,
            "input controls are already held; release all keys/buttons and retry remapping",
        ))
    }
}

fn pressed_key_codes(fd: std::os::fd::RawFd) -> io::Result<Vec<u16>> {
    let mut bits = [0u8; (KEY_MAX as usize + 8) / 8];
    const IOC_READ: libc::c_ulong = 2;
    let request = (IOC_READ << 30)
        | ((bits.len() as libc::c_ulong) << 16)
        | ((b'E' as libc::c_ulong) << 8)
        | 0x18;
    // SAFETY: `bits` is the writable bitmap buffer described by EVIOCGKEY.
    if unsafe { libc::ioctl(fd, request, bits.as_mut_ptr()) } < 0 {
        return Err(io::Error::last_os_error());
    }
    Ok((0..=KEY_MAX)
        .filter(|code| bits[*code as usize / 8] & (1 << (*code % 8)) != 0)
        .collect())
}

fn deduplicate_event(held: &mut BTreeSet<u16>, event_type: u16, code: u16, value: i32) -> bool {
    if event_type != EV_KEY {
        return true;
    }
    match value {
        0 => held.remove(&code),
        1 => held.insert(code),
        2 => held.contains(&code),
        _ => false,
    }
}

fn spawn_evdev_uinput_worker(
    event_nodes: Vec<String>,
    device_name: String,
    rules: Arc<Mutex<Vec<RemapRule>>>,
    stop: Arc<AtomicBool>,
    exclusive_grab: bool,
) -> (
    thread::JoinHandle<()>,
    Receiver<Result<(), String>>,
    Arc<Mutex<WorkerStatus>>,
) {
    let (startup_tx, startup_rx) = mpsc::sync_channel(1);
    let status = Arc::new(Mutex::new(WorkerStatus {
        state: "starting".into(),
        error: None,
    }));
    let worker_status = Arc::clone(&status);
    let worker = thread::spawn(move || {
        let result = run_evdev_uinput_pipeline(
            &event_nodes,
            &device_name,
            rules,
            stop,
            exclusive_grab,
            startup_tx,
            Arc::clone(&worker_status),
        );
        if let Err(error) = result {
            if let Ok(mut state) = worker_status.lock() {
                state.state = "failed".into();
                state.error = Some(error.to_string());
            }
            eprintln!(
                "pericored input_studio worker failed ({}): {error}",
                event_nodes.join(", ")
            );
        } else if let Ok(mut state) = worker_status.lock() {
            state.state = "stopped".into();
        }
    });
    (worker, startup_rx, status)
}

const MAX_MACRO_TOTAL_DELAY: Duration = Duration::from_secs(60);
const MACRO_TRIGGER_INTERVAL: Duration = Duration::from_millis(250);
const MACRO_KEY_HOLD: Duration = Duration::from_millis(500);

pub fn axis_code_from_name(name: &str) -> Option<u16> {
    match name {
        "ABS_X" => Some(0),
        "ABS_Y" => Some(1),
        "ABS_Z" => Some(2),
        "ABS_RX" => Some(3),
        "ABS_RY" => Some(4),
        "ABS_RZ" => Some(5),
        "ABS_HAT0X" => Some(16),
        "ABS_HAT0Y" => Some(17),
        _ => None,
    }
}

pub fn validate_macro_runtime(definition: &MacroDefinition) -> Result<(), String> {
    definition.validate()?;
    let trigger_is_supported = match &definition.trigger {
        MacroTrigger::Manual => true,
        MacroTrigger::KeyDown { key }
        | MacroTrigger::KeyUp { key }
        | MacroTrigger::KeyHold { key } => code_from_name(key).is_some_and(|code| code < 272),
        MacroTrigger::ButtonDown { button } => {
            code_from_name(button).is_some_and(|code| code >= 272)
        }
        MacroTrigger::AxisThreshold { axis, .. } => axis_code_from_name(axis).is_some(),
    };
    if !trigger_is_supported {
        return Err(
            "macro trigger is syntactically valid but not supported by the evdev allowlist".into(),
        );
    }
    let mut total_delay_ms = 0u64;
    let mut output_action_count = 0u64;
    for action in &definition.actions {
        match action {
            MacroAction::KeyDown { key } | MacroAction::KeyUp { key } => {
                output_action_count += 1;
                if code_from_name(key).is_none_or(|code| code >= 272) {
                    return Err(format!("unsupported macro key: {key}"));
                }
            }
            MacroAction::ButtonDown { button } | MacroAction::ButtonUp { button } => {
                output_action_count += 1;
                if code_from_name(button).is_none_or(|code| code < 272) {
                    return Err(format!("unsupported macro button: {button}"));
                }
            }
            MacroAction::DelayMs { ms } => total_delay_ms = total_delay_ms.saturating_add(*ms),
        }
    }
    if total_delay_ms.saturating_mul(u64::from(definition.repeat))
        > MAX_MACRO_TOTAL_DELAY.as_millis() as u64
    {
        return Err(format!(
            "macro total delay exceeds {} seconds",
            MAX_MACRO_TOTAL_DELAY.as_secs()
        ));
    }
    if output_action_count == 0 {
        return Err("macro must emit at least one key or button action".into());
    }
    if output_action_count.saturating_mul(u64::from(definition.repeat)) > 512 {
        return Err("macro event output exceeds 512 actions per trigger".into());
    }
    Ok(())
}

fn macro_output_codes(definition: &MacroDefinition) -> Vec<u16> {
    definition
        .actions
        .iter()
        .filter_map(|action| match action {
            MacroAction::KeyDown { key } | MacroAction::KeyUp { key } => code_from_name(key),
            MacroAction::ButtonDown { button } | MacroAction::ButtonUp { button } => {
                code_from_name(button)
            }
            MacroAction::DelayMs { .. } => None,
        })
        .collect::<BTreeSet<_>>()
        .into_iter()
        .collect()
}

fn macro_trigger_matches(
    definition: &MacroDefinition,
    event_type: u16,
    code: u16,
    value: i32,
) -> bool {
    match &definition.trigger {
        MacroTrigger::Manual => false,
        MacroTrigger::KeyDown { key } => {
            event_type == EV_KEY && code_from_name(key) == Some(code) && value == 1
        }
        MacroTrigger::KeyUp { key } => {
            event_type == EV_KEY && code_from_name(key) == Some(code) && value == 0
        }
        MacroTrigger::ButtonDown { button } => {
            event_type == EV_KEY && code_from_name(button) == Some(code) && value == 1
        }
        MacroTrigger::KeyHold { .. } | MacroTrigger::AxisThreshold { .. } => false,
    }
}

#[cfg(test)]
fn execute_macro_actions<F>(
    definition: &MacroDefinition,
    stop: &AtomicBool,
    emit: F,
) -> io::Result<()>
where
    F: FnMut(EmittedEvent) -> io::Result<()>,
{
    execute_macro_actions_with_progress(definition, stop, emit, |_| {})
}

fn execute_macro_actions_with_progress<F, P>(
    definition: &MacroDefinition,
    stop: &AtomicBool,
    mut emit: F,
    mut progress: P,
) -> io::Result<()>
where
    F: FnMut(EmittedEvent) -> io::Result<()>,
    P: FnMut(usize),
{
    let mut held = BTreeSet::new();
    let mut failure = None;
    let mut completed = 0usize;
    'repeats: for _ in 0..definition.repeat {
        for action in &definition.actions {
            if stop.load(Ordering::Relaxed) {
                break 'repeats;
            }
            match action {
                MacroAction::KeyDown { key } | MacroAction::ButtonDown { button: key } => {
                    let Some(code) = code_from_name(key) else {
                        failure = Some(io::Error::new(
                            io::ErrorKind::InvalidInput,
                            "unsupported macro key",
                        ));
                        break 'repeats;
                    };
                    if let Err(error) = emit(EmittedEvent {
                        event_type: EV_KEY,
                        code,
                        value: 1,
                    }) {
                        failure = Some(error);
                        break 'repeats;
                    }
                    held.insert(code);
                }
                MacroAction::KeyUp { key } | MacroAction::ButtonUp { button: key } => {
                    let Some(code) = code_from_name(key) else {
                        failure = Some(io::Error::new(
                            io::ErrorKind::InvalidInput,
                            "unsupported macro key",
                        ));
                        break 'repeats;
                    };
                    if let Err(error) = emit(EmittedEvent {
                        event_type: EV_KEY,
                        code,
                        value: 0,
                    }) {
                        failure = Some(error);
                        break 'repeats;
                    }
                    held.remove(&code);
                }
                MacroAction::DelayMs { ms } => {
                    let deadline = Instant::now() + Duration::from_millis(*ms);
                    while Instant::now() < deadline && !stop.load(Ordering::Relaxed) {
                        thread::sleep((deadline - Instant::now()).min(Duration::from_millis(10)));
                    }
                    if stop.load(Ordering::Relaxed) {
                        break 'repeats;
                    }
                }
            }
            completed += 1;
            progress(completed);
        }
    }
    for code in held {
        let _ = emit(EmittedEvent {
            event_type: EV_KEY,
            code,
            value: 0,
        });
    }
    if let Some(error) = failure {
        return Err(error);
    }
    Ok(())
}

fn spawn_macro_worker(
    event_nodes: Vec<String>,
    device_name: String,
    definition: MacroDefinition,
    run_once: bool,
    stop: Arc<AtomicBool>,
) -> (
    thread::JoinHandle<()>,
    Receiver<Result<(), String>>,
    Arc<Mutex<MacroRuntimeStatus>>,
) {
    let (startup_tx, startup_rx) = mpsc::sync_channel(1);
    let status = Arc::new(Mutex::new(MacroRuntimeStatus {
        state: "starting".into(),
        trigger_count: 0,
        actions_completed: 0,
        error: None,
    }));
    let worker_status = Arc::clone(&status);
    let worker = thread::spawn(move || {
        let result = run_macro_pipeline(
            &event_nodes,
            &device_name,
            &definition,
            run_once,
            &stop,
            startup_tx,
            Arc::clone(&worker_status),
        );
        if let Err(error) = result {
            if let Ok(mut current) = worker_status.lock() {
                current.state = "failed".into();
                current.error = Some(error.to_string());
            }
            eprintln!("pericored macro '{}' failed: {error}", definition.name);
        } else if let Ok(mut current) = worker_status.lock() {
            if !matches!(current.state.as_str(), "completed" | "stopped") {
                current.state = "stopped".into();
            }
        }
    });
    (worker, startup_rx, status)
}

fn run_macro_pipeline(
    event_nodes: &[String],
    device_name: &str,
    definition: &MacroDefinition,
    run_once: bool,
    stop: &AtomicBool,
    startup: SyncSender<Result<(), String>>,
    status: Arc<Mutex<MacroRuntimeStatus>>,
) -> io::Result<()> {
    let setup = (|| -> io::Result<(Vec<std::fs::File>, VirtualDevice)> {
        if !run_once && event_nodes.is_empty() {
            return Err(io::Error::new(
                io::ErrorKind::NotFound,
                "no relevant evdev nodes",
            ));
        }
        let files = if run_once {
            Vec::new()
        } else {
            event_nodes
                .iter()
                .map(|node| {
                    OpenOptions::new()
                        .read(true)
                        .custom_flags(libc::O_NONBLOCK | libc::O_CLOEXEC)
                        .open(node)
                        .map_err(|error| {
                            io::Error::new(error.kind(), format!("open {node}: {error}"))
                        })
                })
                .collect::<io::Result<Vec<_>>>()?
        };
        let output = VirtualDevice::create(
            &format!("Macro {} ({device_name})", definition.name),
            &macro_output_codes(definition),
            &[],
            &[],
        )
        .map_err(|error| {
            io::Error::new(
                error.kind(),
                format!("create macro /dev/uinput device: {error}"),
            )
        })?;
        Ok((files, output))
    })();
    let (files, mut output) = match setup {
        Ok(resources) => resources,
        Err(error) => {
            let message = error.to_string();
            let _ = startup.send(Err(message));
            return Err(error);
        }
    };
    if let Ok(mut current) = status.lock() {
        current.state = if run_once { "running" } else { "active" }.into();
        if run_once {
            current.trigger_count = 1;
        }
    }
    if startup.send(Ok(())).is_err() {
        if let Ok(mut current) = status.lock() {
            current.state = "stopped".into();
        }
        return Ok(());
    }
    if run_once {
        let result = execute_macro_actions_with_progress(
            definition,
            stop,
            |event| {
                output.emit(event)?;
                output.sync()
            },
            |completed| {
                if let Ok(mut current) = status.lock() {
                    current.actions_completed = completed;
                }
            },
        );
        if result.is_ok() {
            if let Ok(mut current) = status.lock() {
                current.state = if stop.load(Ordering::Relaxed) {
                    "stopped".into()
                } else {
                    "completed".into()
                };
            }
        }
        output.destroy();
        return result;
    }
    let mut poll_fds = files
        .iter()
        .map(|file| libc::pollfd {
            fd: file.as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        })
        .collect::<Vec<_>>();
    let mut buffer = [0u8; size_of::<RawInputEvent>() * 32];
    let mut source_held = BTreeSet::new();
    let mut hold_since = None;
    let mut hold_fired = false;
    let mut axis_active = false;
    let mut last_trigger: Option<Instant> = None;
    while !stop.load(Ordering::Relaxed) {
        // SAFETY: poll descriptors remain owned by `files` for this loop.
        let ready =
            unsafe { libc::poll(poll_fds.as_mut_ptr(), poll_fds.len() as libc::nfds_t, 50) };
        if ready < 0 {
            let error = io::Error::last_os_error();
            if error.kind() == io::ErrorKind::Interrupted {
                continue;
            }
            return Err(error);
        }
        let mut fired = false;
        for poll_fd in &mut poll_fds {
            if poll_fd.revents & (libc::POLLERR | libc::POLLHUP | libc::POLLNVAL) != 0 {
                return Err(io::Error::new(
                    io::ErrorKind::NotConnected,
                    "macro input device disconnected",
                ));
            }
            if poll_fd.revents & libc::POLLIN == 0 {
                continue;
            }
            // SAFETY: buffer and fd are valid for the read.
            let count = unsafe { libc::read(poll_fd.fd, buffer.as_mut_ptr().cast(), buffer.len()) };
            if count < 0 {
                let error = io::Error::last_os_error();
                if matches!(
                    error.kind(),
                    io::ErrorKind::WouldBlock | io::ErrorKind::Interrupted
                ) {
                    continue;
                }
                return Err(error);
            }
            for chunk in buffer[..count as usize].chunks_exact(size_of::<RawInputEvent>()) {
                let raw =
                    unsafe { std::ptr::read_unaligned(chunk.as_ptr().cast::<RawInputEvent>()) };
                if raw.event_type == EV_KEY {
                    let accepted = deduplicate_event(&mut source_held, EV_KEY, raw.code, raw.value);
                    if !accepted {
                        continue;
                    }
                    fired |= macro_trigger_matches(definition, EV_KEY, raw.code, raw.value);
                    if let MacroTrigger::KeyHold { key } = &definition.trigger {
                        if code_from_name(key) == Some(raw.code) {
                            if raw.value == 1 {
                                hold_since = Some(Instant::now());
                                hold_fired = false;
                            }
                            if raw.value == 0 {
                                hold_since = None;
                                hold_fired = false;
                            }
                        }
                    }
                } else if raw.event_type == EV_ABS {
                    if let MacroTrigger::AxisThreshold { axis, threshold } = &definition.trigger {
                        if axis_code_from_name(axis) == Some(raw.code) {
                            if let Some((minimum, maximum)) = read_abs_range(poll_fd.fd, raw.code) {
                                let normalized = normalize_axis(raw.value, minimum, maximum);
                                let above = normalized >= *threshold;
                                fired |= above && !axis_active;
                                axis_active = above;
                            }
                        }
                    }
                }
            }
        }
        if !hold_fired && hold_since.is_some_and(|started| started.elapsed() >= MACRO_KEY_HOLD) {
            fired = true;
            hold_fired = true;
        }
        if fired && last_trigger.is_none_or(|last| last.elapsed() >= MACRO_TRIGGER_INTERVAL) {
            last_trigger = Some(Instant::now());
            if let Ok(mut current) = status.lock() {
                current.trigger_count += 1;
                current.actions_completed = 0;
            }
            execute_macro_actions_with_progress(
                definition,
                stop,
                |event| {
                    output.emit(event)?;
                    output.sync()
                },
                |completed| {
                    if let Ok(mut current) = status.lock() {
                        current.actions_completed = completed;
                    }
                },
            )?;
        }
    }
    output.destroy();
    Ok(())
}

#[repr(C)]
#[derive(Default)]
struct RawAbsInfo {
    value: i32,
    minimum: i32,
    maximum: i32,
    fuzz: i32,
    flat: i32,
    resolution: i32,
}

fn read_abs_range(fd: std::os::fd::RawFd, code: u16) -> Option<(i32, i32)> {
    const IOC_READ: libc::c_ulong = 2;
    let request = (IOC_READ << 30)
        | ((size_of::<RawAbsInfo>() as libc::c_ulong) << 16)
        | ((b'E' as libc::c_ulong) << 8)
        | (0x40 + code as libc::c_ulong);
    let mut info = RawAbsInfo::default();
    // SAFETY: `info` matches Linux input_absinfo and the event code is allowlisted.
    (unsafe { libc::ioctl(fd, request, &mut info) } >= 0).then_some((info.minimum, info.maximum))
}

fn normalize_axis(value: i32, minimum: i32, maximum: i32) -> f64 {
    if maximum <= minimum {
        return 0.0;
    }
    (((value as f64 - minimum as f64) / (maximum - minimum) as f64) * 2.0 - 1.0).clamp(-1.0, 1.0)
}

/// Map the safe key/button allowlist used by remapping and declarative macros.
pub fn code_from_name(name: &str) -> Option<u16> {
    match name {
        "KEY_ESC" => Some(1),
        "KEY_1" => Some(2),
        "KEY_2" => Some(3),
        "KEY_3" => Some(4),
        "KEY_4" => Some(5),
        "KEY_5" => Some(6),
        "KEY_6" => Some(7),
        "KEY_7" => Some(8),
        "KEY_8" => Some(9),
        "KEY_9" => Some(10),
        "KEY_0" => Some(11),
        "KEY_MINUS" => Some(12),
        "KEY_EQUAL" => Some(13),
        "KEY_BACKSPACE" => Some(14),
        "KEY_TAB" => Some(15),
        "KEY_Q" => Some(16),
        "KEY_W" => Some(17),
        "KEY_E" => Some(18),
        "KEY_R" => Some(19),
        "KEY_T" => Some(20),
        "KEY_Y" => Some(21),
        "KEY_U" => Some(22),
        "KEY_I" => Some(23),
        "KEY_O" => Some(24),
        "KEY_P" => Some(25),
        "KEY_LEFTBRACE" => Some(26),
        "KEY_RIGHTBRACE" => Some(27),
        "KEY_ENTER" => Some(28),
        "KEY_LEFTCTRL" => Some(29),
        "KEY_A" => Some(30),
        "KEY_S" => Some(31),
        "KEY_D" => Some(32),
        "KEY_F" => Some(33),
        "KEY_G" => Some(34),
        "KEY_H" => Some(35),
        "KEY_J" => Some(36),
        "KEY_K" => Some(37),
        "KEY_L" => Some(38),
        "KEY_SEMICOLON" => Some(39),
        "KEY_APOSTROPHE" => Some(40),
        "KEY_GRAVE" => Some(41),
        "KEY_BACKSLASH" => Some(43),
        "KEY_Z" => Some(44),
        "KEY_X" => Some(45),
        "KEY_B" => Some(48),
        "KEY_C" => Some(46),
        "KEY_V" => Some(47),
        "KEY_N" => Some(49),
        "KEY_M" => Some(50),
        "KEY_COMMA" => Some(51),
        "KEY_DOT" => Some(52),
        "KEY_SLASH" => Some(53),
        "KEY_LEFTSHIFT" => Some(42),
        "KEY_RIGHTSHIFT" => Some(54),
        "KEY_LEFTALT" => Some(56),
        "KEY_SPACE" => Some(57),
        "KEY_CAPSLOCK" => Some(58),
        "KEY_RIGHTCTRL" => Some(97),
        "KEY_RIGHTALT" => Some(100),
        "KEY_HOME" => Some(102),
        "KEY_UP" => Some(103),
        "KEY_PAGEUP" => Some(104),
        "KEY_LEFT" => Some(105),
        "KEY_RIGHT" => Some(106),
        "KEY_END" => Some(107),
        "KEY_DOWN" => Some(108),
        "KEY_PAGEDOWN" => Some(109),
        "KEY_INSERT" => Some(110),
        "KEY_DELETE" => Some(111),
        "KEY_LEFTMETA" => Some(125),
        "KEY_RIGHTMETA" => Some(126),
        "KEY_F1" => Some(59),
        "KEY_F2" => Some(60),
        "KEY_F3" => Some(61),
        "KEY_F4" => Some(62),
        "KEY_F5" => Some(63),
        "KEY_F6" => Some(64),
        "KEY_F7" => Some(65),
        "KEY_F8" => Some(66),
        "KEY_F9" => Some(67),
        "KEY_F10" => Some(68),
        "KEY_F11" => Some(87),
        "KEY_F12" => Some(88),
        "BTN_LEFT" => Some(272),
        "BTN_RIGHT" => Some(273),
        "BTN_MIDDLE" => Some(274),
        "BTN_SIDE" => Some(275),
        "BTN_EXTRA" => Some(276),
        "BTN_SOUTH" => Some(304),
        "BTN_EAST" => Some(305),
        "BTN_C" => Some(306),
        "BTN_NORTH" => Some(307),
        "BTN_WEST" => Some(308),
        "BTN_Z" => Some(309),
        "BTN_TL" => Some(310),
        "BTN_TR" => Some(311),
        "BTN_TL2" => Some(312),
        "BTN_TR2" => Some(313),
        "BTN_SELECT" => Some(314),
        "BTN_START" => Some(315),
        "BTN_MODE" => Some(316),
        "BTN_THUMBL" => Some(317),
        "BTN_THUMBR" => Some(318),
        _ => None,
    }
}

pub fn name_from_code(code: u16) -> Option<&'static str> {
    const DIGITS: [&str; 10] = [
        "KEY_1", "KEY_2", "KEY_3", "KEY_4", "KEY_5", "KEY_6", "KEY_7", "KEY_8", "KEY_9", "KEY_0",
    ];
    const TOP: [&str; 10] = [
        "KEY_Q", "KEY_W", "KEY_E", "KEY_R", "KEY_T", "KEY_Y", "KEY_U", "KEY_I", "KEY_O", "KEY_P",
    ];
    const HOME: [&str; 9] = [
        "KEY_A", "KEY_S", "KEY_D", "KEY_F", "KEY_G", "KEY_H", "KEY_J", "KEY_K", "KEY_L",
    ];
    const BOTTOM: [&str; 7] = [
        "KEY_Z", "KEY_X", "KEY_C", "KEY_V", "KEY_B", "KEY_N", "KEY_M",
    ];
    if (2..=11).contains(&code) {
        return Some(DIGITS[(code - 2) as usize]);
    }
    if (16..=25).contains(&code) {
        return Some(TOP[(code - 16) as usize]);
    }
    if (30..=38).contains(&code) {
        return Some(HOME[(code - 30) as usize]);
    }
    if (44..=50).contains(&code) {
        return Some(BOTTOM[(code - 44) as usize]);
    }
    if (59..=68).contains(&code) {
        return Some(
            [
                "KEY_F1", "KEY_F2", "KEY_F3", "KEY_F4", "KEY_F5", "KEY_F6", "KEY_F7", "KEY_F8",
                "KEY_F9", "KEY_F10",
            ][(code - 59) as usize],
        );
    }
    match code {
        1 => Some("KEY_ESC"),
        12 => Some("KEY_MINUS"),
        13 => Some("KEY_EQUAL"),
        14 => Some("KEY_BACKSPACE"),
        15 => Some("KEY_TAB"),
        26 => Some("KEY_LEFTBRACE"),
        27 => Some("KEY_RIGHTBRACE"),
        28 => Some("KEY_ENTER"),
        29 => Some("KEY_LEFTCTRL"),
        39 => Some("KEY_SEMICOLON"),
        40 => Some("KEY_APOSTROPHE"),
        41 => Some("KEY_GRAVE"),
        42 => Some("KEY_LEFTSHIFT"),
        43 => Some("KEY_BACKSLASH"),
        51 => Some("KEY_COMMA"),
        52 => Some("KEY_DOT"),
        53 => Some("KEY_SLASH"),
        54 => Some("KEY_RIGHTSHIFT"),
        56 => Some("KEY_LEFTALT"),
        57 => Some("KEY_SPACE"),
        58 => Some("KEY_CAPSLOCK"),
        87 => Some("KEY_F11"),
        88 => Some("KEY_F12"),
        97 => Some("KEY_RIGHTCTRL"),
        100 => Some("KEY_RIGHTALT"),
        102 => Some("KEY_HOME"),
        103 => Some("KEY_UP"),
        104 => Some("KEY_PAGEUP"),
        105 => Some("KEY_LEFT"),
        106 => Some("KEY_RIGHT"),
        107 => Some("KEY_END"),
        108 => Some("KEY_DOWN"),
        109 => Some("KEY_PAGEDOWN"),
        110 => Some("KEY_INSERT"),
        111 => Some("KEY_DELETE"),
        125 => Some("KEY_LEFTMETA"),
        126 => Some("KEY_RIGHTMETA"),
        272 => Some("BTN_LEFT"),
        273 => Some("BTN_RIGHT"),
        274 => Some("BTN_MIDDLE"),
        275 => Some("BTN_SIDE"),
        276 => Some("BTN_EXTRA"),
        304 => Some("BTN_SOUTH"),
        305 => Some("BTN_EAST"),
        306 => Some("BTN_C"),
        307 => Some("BTN_NORTH"),
        308 => Some("BTN_WEST"),
        309 => Some("BTN_Z"),
        310 => Some("BTN_TL"),
        311 => Some("BTN_TR"),
        312 => Some("BTN_TL2"),
        313 => Some("BTN_TR2"),
        314 => Some("BTN_SELECT"),
        315 => Some("BTN_START"),
        316 => Some("BTN_MODE"),
        317 => Some("BTN_THUMBL"),
        318 => Some("BTN_THUMBR"),
        _ => None,
    }
}

/// Transform a single incoming event through active remap rules.
/// Unmatched events pass through untouched (preserving normal device behavior).
pub fn transform_event(rules: &[RemapRule], event: EmittedEvent) -> Vec<EmittedEvent> {
    if event.event_type != EV_KEY {
        return vec![event];
    }
    let Some(source_name) = name_from_code(event.code) else {
        return vec![event];
    };
    let Some(rule) = rules.iter().find(|r| r.enabled && r.source == source_name) else {
        return vec![event];
    };
    match &rule.target {
        RemapTarget::Disable => Vec::new(),
        RemapTarget::Key { code } | RemapTarget::Button { code } => {
            if let Some(target_code) = code_from_name(code) {
                vec![EmittedEvent {
                    event_type: EV_KEY,
                    code: target_code,
                    value: event.value,
                }]
            } else {
                vec![event]
            }
        }
        RemapTarget::Combo { keys } => {
            let codes: Vec<u16> = keys.iter().filter_map(|k| code_from_name(k)).collect();
            if codes.is_empty() {
                return vec![event];
            }
            let iter: Box<dyn Iterator<Item = &u16>> = if event.value == 0 {
                Box::new(codes.iter().rev())
            } else {
                Box::new(codes.iter())
            };
            iter.map(|&code| EmittedEvent {
                event_type: EV_KEY,
                code,
                value: event.value,
            })
            .collect()
        }
    }
}

impl InputStudioState {
    pub fn start_remapping(
        &mut self,
        device_id: &str,
        device_name: &str,
        event_nodes: &[String],
        rules: Vec<RemapRule>,
        exclusive_grab: bool,
        owner_id: &str,
    ) -> Result<ActiveRemappingInfo, (&'static str, String)> {
        if is_virtual_device_name(device_name) {
            return Err((
                "virtual_device_refused",
                "refusing to intercept a PeriphX virtual device".to_string(),
            ));
        }
        validate_remap_runtime(&rules).map_err(|msg| ("invalid_remap", msg))?;
        let uinput = probe_uinput();
        if !uinput.present || !uinput.writable {
            return Err((
                "uinput_permission_denied",
                uinput
                    .hint
                    .unwrap_or_else(|| "/dev/uinput is not writable".to_string()),
            ));
        }
        if event_nodes.is_empty() {
            return Err((
                "no_event_node",
                "device has no keyboard-capable /dev/input/event* node for remapping".to_string(),
            ));
        }
        if let Some(existing) = self.remappings.get(device_id) {
            if existing.owner_id != owner_id {
                return Err((
                    "session_owned_by_other_client",
                    "this device already has a remapping session owned by another client".into(),
                ));
            }
            let state = existing
                .status
                .lock()
                .map(|status| status.state.clone())
                .unwrap_or_else(|_| "failed".into());
            if matches!(state.as_str(), "starting" | "active" | "stopping") {
                return Err((
                    "already_active",
                    format!("remapping session is already {state}; stop it before starting again"),
                ));
            }
            self.remappings.remove(device_id);
        }
        let rule_count = rules.len();
        let shared_rules = Arc::new(Mutex::new(rules));
        let stop = Arc::new(AtomicBool::new(false));
        let (worker, startup, status) = spawn_evdev_uinput_worker(
            event_nodes.to_vec(),
            device_name.to_string(),
            Arc::clone(&shared_rules),
            Arc::clone(&stop),
            exclusive_grab,
        );
        match startup.recv_timeout(Duration::from_secs(4)) {
            Ok(Ok(())) => {}
            Ok(Err(error)) => {
                stop.store(true, Ordering::Relaxed);
                let _ = worker.join();
                return Err(("remap_start_failed", error));
            }
            Err(error) => {
                stop.store(true, Ordering::Relaxed);
                let _ = worker.join();
                return Err((
                    "remap_start_timeout",
                    format!("worker did not confirm startup: {error}"),
                ));
            }
        }
        self.remappings.insert(
            device_id.to_string(),
            RemappingSession {
                device_name: device_name.to_string(),
                owner_id: owner_id.to_string(),
                last_heartbeat: Instant::now(),
                rules: shared_rules,
                stop,
                status,
                worker: Some(worker),
            },
        );
        Ok(ActiveRemappingInfo {
            device_id: device_id.to_string(),
            device_name: device_name.to_string(),
            rule_count,
            active: true,
            state: "active".to_string(),
            error: None,
        })
    }

    pub fn apply_remapping(
        &mut self,
        device_id: &str,
        rules: Vec<RemapRule>,
        owner_id: &str,
    ) -> Result<ActiveRemappingInfo, (&'static str, String)> {
        validate_remap_runtime(&rules).map_err(|msg| ("invalid_remap", msg))?;
        let Some(session) = self.remappings.get_mut(device_id) else {
            return Err((
                "not_active",
                "no active remapping session for this device".to_string(),
            ));
        };
        if session.owner_id != owner_id {
            return Err((
                "session_owned_by_other_client",
                "this remapping session belongs to another client".into(),
            ));
        }
        let current_state = session
            .status
            .lock()
            .map(|status| status.state.clone())
            .unwrap_or_else(|_| "failed".into());
        if current_state != "active" {
            return Err(("not_active", format!("remapping worker is {current_state}")));
        }
        let rule_count = rules.len();
        if let Ok(mut guard) = session.rules.lock() {
            *guard = rules;
        }
        Ok(ActiveRemappingInfo {
            device_id: device_id.to_string(),
            device_name: session.device_name.clone(),
            rule_count,
            active: true,
            state: "active".to_string(),
            error: None,
        })
    }

    pub fn stop_remapping(&mut self, device_id: &str) -> bool {
        // Removing drops RemappingSession -> signals stop & joins worker cleanly.
        self.remappings.remove(device_id).is_some()
    }

    pub fn stop_remapping_owned(
        &mut self,
        device_id: &str,
        owner_id: &str,
    ) -> Result<bool, (&'static str, String)> {
        if let Some(session) = self.remappings.get(device_id) {
            if session.owner_id != owner_id {
                return Err((
                    "session_owned_by_other_client",
                    "this remapping session belongs to another client".into(),
                ));
            }
        }
        Ok(self.stop_remapping(device_id))
    }

    pub fn heartbeat_remappings(&mut self, owner_id: &str) -> usize {
        let now = Instant::now();
        let mut count = 0;
        for session in self.remappings.values_mut() {
            if session.owner_id == owner_id {
                session.last_heartbeat = now;
                count += 1;
            }
        }
        count
    }

    pub fn expire_orphan_remappings(&mut self, lease: Duration) -> Vec<String> {
        let now = Instant::now();
        let expired = self
            .remappings
            .iter()
            .filter(|(_, session)| now.duration_since(session.last_heartbeat) >= lease)
            .map(|(id, _)| id.clone())
            .collect::<Vec<_>>();
        for id in &expired {
            self.remappings.remove(id);
        }
        expired
    }

    pub fn active_remappings(&self) -> Vec<ActiveRemappingInfo> {
        self.remappings
            .iter()
            .map(|(id, session)| {
                let rule_count = session.rules.lock().map(|r| r.len()).unwrap_or(0);
                let status = session
                    .status
                    .lock()
                    .map(|s| s.clone())
                    .unwrap_or(WorkerStatus {
                        state: "failed".into(),
                        error: Some("worker status unavailable".into()),
                    });
                ActiveRemappingInfo {
                    device_id: id.clone(),
                    device_name: session.device_name.clone(),
                    rule_count,
                    active: status.state == "active",
                    state: status.state,
                    error: status.error,
                }
            })
            .collect()
    }

    pub fn start_macro(
        &mut self,
        owner_id: &str,
        device_id: &str,
        device_name: &str,
        event_nodes: &[String],
        def: MacroDefinition,
    ) -> Result<MacroStatusInfo, (&'static str, String)> {
        validate_macro_runtime(&def).map_err(|msg| ("invalid_macro", msg))?;
        if matches!(&def.trigger, MacroTrigger::Manual) {
            return Err((
                "manual_trigger_requires_run_macro",
                "use run_macro for a manual execution".into(),
            ));
        }
        if !def.unclosed_holds().is_empty() {
            return Err((
                "unclosed_hold",
                format!(
                    "macro leaves held keys: {}",
                    def.unclosed_holds().join(", ")
                ),
            ));
        }
        if !def.enabled {
            return Err(("macro_disabled", "disabled macro cannot be started".into()));
        }
        if is_virtual_device_name(device_name) {
            return Err((
                "virtual_device_refused",
                "macro cannot monitor a PeriphX virtual device".into(),
            ));
        }
        if event_nodes.is_empty() {
            return Err((
                "no_event_node",
                "device has no relevant evdev nodes for macro trigger monitoring".into(),
            ));
        }
        self.start_macro_worker(owner_id, device_id, device_name, event_nodes, def, false)
    }

    pub fn run_macro_once(
        &mut self,
        owner_id: &str,
        def: MacroDefinition,
    ) -> Result<MacroStatusInfo, (&'static str, String)> {
        validate_macro_runtime(&def).map_err(|msg| ("invalid_macro", msg))?;
        if !matches!(&def.trigger, MacroTrigger::Manual) {
            return Err((
                "manual_trigger_required",
                "run_macro requires trigger.type=manual".into(),
            ));
        }
        if !def.unclosed_holds().is_empty() {
            return Err((
                "unclosed_hold",
                format!(
                    "macro leaves held keys: {}",
                    def.unclosed_holds().join(", ")
                ),
            ));
        }
        self.start_macro_worker(owner_id, "", "Macro Studio", &[], def, true)
    }

    fn start_macro_worker(
        &mut self,
        owner_id: &str,
        device_id: &str,
        device_name: &str,
        event_nodes: &[String],
        def: MacroDefinition,
        run_once: bool,
    ) -> Result<MacroStatusInfo, (&'static str, String)> {
        if owner_id.is_empty() {
            return Err((
                "invalid_owner",
                "macro owner identity is unavailable".into(),
            ));
        }
        if !def.enabled {
            return Err(("macro_disabled", "disabled macro cannot be started".into()));
        }
        let active_count = self
            .macros
            .values()
            .filter(|session| {
                session.status.lock().is_ok_and(|status| {
                    matches!(status.state.as_str(), "starting" | "running" | "active")
                })
            })
            .count();
        if active_count >= MAX_ACTIVE_MACROS && !self.macros.contains_key(&def.name) {
            return Err((
                "too_many_macros",
                format!("maximum concurrent macros reached ({MAX_ACTIVE_MACROS})"),
            ));
        }
        if self.macros.contains_key(&def.name) {
            return Err((
                "macro_already_active",
                format!("macro '{}' is already running", def.name),
            ));
        }
        let stop = Arc::new(AtomicBool::new(false));
        let (worker, startup, status) = spawn_macro_worker(
            event_nodes.to_vec(),
            device_name.to_string(),
            def.clone(),
            run_once,
            Arc::clone(&stop),
        );
        match startup.recv_timeout(Duration::from_secs(4)) {
            Ok(Ok(())) => {}
            Ok(Err(error)) => {
                stop.store(true, Ordering::Relaxed);
                let _ = worker.join();
                return Err(("macro_start_failed", error));
            }
            Err(error) => {
                stop.store(true, Ordering::Relaxed);
                let _ = worker.join();
                return Err((
                    "macro_start_timeout",
                    format!("macro worker did not confirm startup: {error}"),
                ));
            }
        }
        let runtime = status
            .lock()
            .map(|current| current.clone())
            .unwrap_or(MacroRuntimeStatus {
                state: "failed".into(),
                trigger_count: 0,
                actions_completed: 0,
                error: Some("macro worker status unavailable".into()),
            });
        let info = MacroStatusInfo {
            device_id: device_id.to_string(),
            name: def.name.clone(),
            device_type: def.device_type.clone(),
            enabled: def.enabled,
            action_count: def.actions.len(),
            repeat: def.repeat,
            state: runtime.state,
            trigger_count: runtime.trigger_count,
            actions_completed: runtime.actions_completed,
            error: runtime.error,
        };
        self.macros.insert(
            def.name.clone(),
            MacroSession {
                device_id: device_id.to_string(),
                definition: def,
                owner_id: owner_id.to_string(),
                last_heartbeat: Instant::now(),
                stop,
                status,
                worker: Some(worker),
            },
        );
        Ok(info)
    }

    pub fn stop_macro_owned(
        &mut self,
        name: &str,
        owner_id: &str,
    ) -> Result<bool, (&'static str, String)> {
        let Some(session) = self.macros.get(name) else {
            return Ok(false);
        };
        if session.owner_id != owner_id {
            return Err((
                "not_owner",
                "only the client that started the macro may stop it".into(),
            ));
        }
        self.macros.remove(name);
        Ok(true)
    }

    pub fn heartbeat_macros(&mut self, owner_id: &str) -> usize {
        let now = Instant::now();
        let mut renewed = 0;
        for session in self
            .macros
            .values_mut()
            .filter(|session| session.owner_id == owner_id)
        {
            session.last_heartbeat = now;
            renewed += 1;
        }
        renewed
    }

    pub fn expire_orphan_macros(&mut self, lease: Duration) -> Vec<String> {
        let now = Instant::now();
        let expired = self
            .macros
            .iter()
            .filter(|(_, session)| now.duration_since(session.last_heartbeat) >= lease)
            .map(|(name, _)| name.clone())
            .collect::<Vec<_>>();
        for name in &expired {
            self.macros.remove(name);
        }
        expired
    }

    pub fn macro_status(&self) -> Vec<MacroStatusInfo> {
        self.macros
            .values()
            .map(|session| {
                let runtime = session
                    .status
                    .lock()
                    .map(|status| status.clone())
                    .unwrap_or(MacroRuntimeStatus {
                        state: "failed".into(),
                        trigger_count: 0,
                        actions_completed: 0,
                        error: Some("macro worker status unavailable".into()),
                    });
                MacroStatusInfo {
                    device_id: session.device_id.clone(),
                    name: session.definition.name.clone(),
                    device_type: session.definition.device_type.clone(),
                    enabled: session.definition.enabled,
                    action_count: session.definition.actions.len(),
                    repeat: session.definition.repeat,
                    state: runtime.state,
                    trigger_count: runtime.trigger_count,
                    actions_completed: runtime.actions_completed,
                    error: runtime.error,
                }
            })
            .collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::macro_engine::{MacroAction, MacroTrigger};

    #[test]
    fn remaps_key_combo_disable_and_passes_through_unmatched() {
        let rules = vec![
            RemapRule {
                source: "KEY_CAPSLOCK".into(),
                target: RemapTarget::Key {
                    code: "KEY_ESC".into(),
                },
                enabled: true,
            },
            RemapRule {
                source: "KEY_F6".into(),
                target: RemapTarget::Combo {
                    keys: vec!["KEY_LEFTCTRL".into(), "KEY_C".into()],
                },
                enabled: true,
            },
            RemapRule {
                source: "KEY_F7".into(),
                target: RemapTarget::Disable,
                enabled: true,
            },
        ];

        let caps = transform_event(
            &rules,
            EmittedEvent {
                event_type: EV_KEY,
                code: 58,
                value: 1,
            },
        );
        assert_eq!(caps.len(), 1);
        assert_eq!(caps[0].code, 1);

        let combo_down = transform_event(
            &rules,
            EmittedEvent {
                event_type: EV_KEY,
                code: 64,
                value: 1,
            },
        );
        assert_eq!(
            combo_down.iter().map(|e| e.code).collect::<Vec<_>>(),
            vec![29, 46]
        );

        let combo_up = transform_event(
            &rules,
            EmittedEvent {
                event_type: EV_KEY,
                code: 64,
                value: 0,
            },
        );
        assert_eq!(
            combo_up.iter().map(|e| e.code).collect::<Vec<_>>(),
            vec![46, 29]
        );

        assert!(transform_event(
            &rules,
            EmittedEvent {
                event_type: EV_KEY,
                code: 65,
                value: 1
            }
        )
        .is_empty());

        let pass = transform_event(
            &rules,
            EmittedEvent {
                event_type: EV_KEY,
                code: 30,
                value: 1,
            },
        );
        assert_eq!(pass.len(), 1);
        assert_eq!(pass[0].code, 30);
    }

    #[test]
    fn refuses_virtual_device_interception() {
        let mut studio = InputStudioState::default();
        let err = studio
            .start_remapping(
                "v1",
                "PeriphX Virtual Keyboard",
                &["/dev/input/event0".to_string()],
                vec![],
                false,
                "test-owner",
            )
            .unwrap_err();
        assert_eq!(err.0, "virtual_device_refused");
    }

    #[test]
    fn rejects_macro_with_unclosed_hold() {
        let mut studio = InputStudioState::default();
        let bad = MacroDefinition {
            schema_version: 1,
            name: "Bad".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::KeyDown {
                key: "KEY_F6".into(),
            },
            actions: vec![MacroAction::KeyDown {
                key: "KEY_LEFTCTRL".into(),
            }],
            repeat: 1,
            enabled: true,
        };
        assert_eq!(
            studio
                .start_macro(
                    "test-owner",
                    "kbd",
                    "Keyboard",
                    &["/dev/input/event1".into()],
                    bad,
                )
                .unwrap_err()
                .0,
            "unclosed_hold"
        );
    }

    #[test]
    fn remaps_gamepad_buttons_and_passes_through_unmapped() {
        let rules = vec![
            RemapRule {
                source: "BTN_SOUTH".into(),
                target: RemapTarget::Button {
                    code: "BTN_EAST".into(),
                },
                enabled: true,
            },
            RemapRule {
                source: "BTN_START".into(),
                target: RemapTarget::Key {
                    code: "KEY_ESC".into(),
                },
                enabled: true,
            },
        ];
        let a = transform_event(
            &rules,
            EmittedEvent {
                event_type: EV_KEY,
                code: 304,
                value: 1,
            },
        );
        assert_eq!(a.len(), 1);
        assert_eq!(a[0].code, 305);

        let start = transform_event(
            &rules,
            EmittedEvent {
                event_type: EV_KEY,
                code: 315,
                value: 1,
            },
        );
        assert_eq!(start.len(), 1);
        assert_eq!(start[0].code, 1);

        let tl = transform_event(
            &rules,
            EmittedEvent {
                event_type: EV_KEY,
                code: 310,
                value: 1,
            },
        );
        assert_eq!(tl.len(), 1);
        assert_eq!(tl[0].code, 310);
    }

    #[test]
    fn required_key_codes_collects_sources_targets_and_combos() {
        let rules = vec![
            RemapRule {
                source: "KEY_CAPSLOCK".into(),
                target: RemapTarget::Key {
                    code: "KEY_ESC".into(),
                },
                enabled: true,
            },
            RemapRule {
                source: "KEY_F6".into(),
                target: RemapTarget::Combo {
                    keys: vec!["KEY_LEFTCTRL".into(), "KEY_C".into()],
                },
                enabled: true,
            },
        ];
        assert_eq!(required_key_codes(&rules), vec![1, 29, 46, 58, 64]);
    }

    #[test]
    fn virtual_keyboard_declares_unmapped_keys_for_passthrough() {
        let rules = vec![RemapRule {
            source: "KEY_CAPSLOCK".into(),
            target: RemapTarget::Key {
                code: "KEY_ESC".into(),
            },
            enabled: true,
        }];
        let codes = virtual_key_codes(&rules);
        assert!(codes.contains(&1));
        assert!(codes.contains(&30)); // KEY_A: not part of this remap rule
        assert!(codes.contains(&58));
        assert_eq!(codes.len(), KEY_MAX as usize);
    }

    #[test]
    fn duplicate_composite_node_transitions_are_collapsed() {
        let mut held = BTreeSet::new();
        assert!(deduplicate_event(&mut held, EV_KEY, 30, 1));
        assert!(!deduplicate_event(&mut held, EV_KEY, 30, 1));
        assert!(deduplicate_event(&mut held, EV_KEY, 30, 2));
        assert!(deduplicate_event(&mut held, EV_KEY, 30, 0));
        assert!(!deduplicate_event(&mut held, EV_KEY, 30, 0));
    }

    #[test]
    fn runtime_remap_validation_rejects_codes_the_worker_cannot_translate() {
        let unsupported = vec![RemapRule {
            source: "KEY_VOLUMEUP".into(),
            target: RemapTarget::Key {
                code: "KEY_ESC".into(),
            },
            enabled: true,
        }];
        assert!(validate_rules(&unsupported).is_ok());
        assert!(validate_remap_runtime(&unsupported)
            .unwrap_err()
            .contains("unsupported remap source"));
        assert_eq!(code_from_name("KEY_F1"), Some(59));
        assert_eq!(name_from_code(16), Some("KEY_Q"));
        let available = [30u16].into_iter().collect::<BTreeSet<_>>();
        let supported = vec![RemapRule {
            source: "KEY_A".into(),
            target: RemapTarget::Key {
                code: "KEY_ESC".into(),
            },
            enabled: true,
        }];
        assert!(validate_remap_sources(&supported, &available).is_ok());
        let absent = vec![RemapRule {
            source: "KEY_B".into(),
            target: RemapTarget::Key {
                code: "KEY_ESC".into(),
            },
            enabled: true,
        }];
        assert!(validate_remap_sources(&absent, &available)
            .unwrap_err()
            .contains("does not expose"));
    }

    #[test]
    fn startup_reports_real_evdev_open_failure_and_marks_failed() {
        let rules = Arc::new(Mutex::new(Vec::new()));
        let stop = Arc::new(AtomicBool::new(false));
        let (worker, startup, status) = spawn_evdev_uinput_worker(
            vec!["/dev/input/periphx-test-missing-node".into()],
            "Test Keyboard".into(),
            rules,
            stop,
            false,
        );
        let error = startup
            .recv_timeout(Duration::from_secs(2))
            .unwrap()
            .unwrap_err();
        assert!(error.contains("/dev/input/periphx-test-missing-node"));
        worker.join().unwrap();
        let state = status.lock().unwrap();
        assert_eq!(state.state, "failed");
        assert_eq!(state.error.as_deref(), Some(error.as_str()));
    }

    #[test]
    fn only_owner_can_stop_a_session_and_lease_expiry_cleans_it() {
        let mut studio = InputStudioState::default();
        studio.remappings.insert(
            "keyboard-1".into(),
            RemappingSession {
                device_name: "Keyboard".into(),
                owner_id: "uid:1000:pid:12".into(),
                last_heartbeat: Instant::now(),
                rules: Arc::new(Mutex::new(Vec::new())),
                stop: Arc::new(AtomicBool::new(false)),
                status: Arc::new(Mutex::new(WorkerStatus {
                    state: "active".into(),
                    error: None,
                })),
                worker: None,
            },
        );
        assert_eq!(
            studio
                .stop_remapping_owned("keyboard-1", "uid:1000:pid:13")
                .unwrap_err()
                .0,
            "session_owned_by_other_client"
        );
        assert_eq!(studio.heartbeat_remappings("uid:1000:pid:13"), 0);
        assert_eq!(studio.heartbeat_remappings("uid:1000:pid:12"), 1);
        assert!(studio
            .expire_orphan_remappings(Duration::from_secs(60))
            .is_empty());
        studio
            .remappings
            .get_mut("keyboard-1")
            .unwrap()
            .last_heartbeat = Instant::now() - Duration::from_secs(2);
        assert_eq!(
            studio.expire_orphan_remappings(Duration::from_secs(1)),
            vec!["keyboard-1"]
        );
        assert!(studio.active_remappings().is_empty());
    }

    #[test]
    fn executes_valid_macro_actions_through_an_allowlisted_event_sink() {
        let copy = MacroDefinition {
            schema_version: 1,
            name: "Copier".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::KeyDown {
                key: "KEY_F6".into(),
            },
            actions: vec![
                MacroAction::KeyDown {
                    key: "KEY_LEFTCTRL".into(),
                },
                MacroAction::KeyDown {
                    key: "KEY_C".into(),
                },
                MacroAction::KeyUp {
                    key: "KEY_C".into(),
                },
                MacroAction::KeyUp {
                    key: "KEY_LEFTCTRL".into(),
                },
            ],
            repeat: 1,
            enabled: true,
        };
        assert!(validate_macro_runtime(&copy).is_ok());
        let stop = AtomicBool::new(false);
        let mut events = Vec::new();
        execute_macro_actions(&copy, &stop, |event| {
            events.push((event.code, event.value));
            Ok(())
        })
        .unwrap();
        assert_eq!(events, vec![(29, 1), (46, 1), (46, 0), (29, 0)]);
    }

    #[test]
    fn macro_allowlist_enforces_supported_controls_and_total_runtime() {
        let base = MacroDefinition {
            schema_version: 1,
            name: "Bounded".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::KeyDown {
                key: "KEY_F6".into(),
            },
            actions: vec![MacroAction::DelayMs { ms: 10_000 }],
            repeat: 7,
            enabled: true,
        };
        assert!(validate_macro_runtime(&base)
            .unwrap_err()
            .contains("total delay"));
        let unsupported = MacroDefinition {
            trigger: MacroTrigger::KeyDown {
                key: "KEY_UNRECOGNIZED".into(),
            },
            repeat: 1,
            ..base
        };
        assert!(validate_macro_runtime(&unsupported)
            .unwrap_err()
            .contains("allowlist"));
    }

    #[test]
    fn macro_key_hold_and_axis_normalization_are_deterministic() {
        let held = MacroDefinition {
            schema_version: 1,
            name: "Hold".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::KeyHold {
                key: "KEY_SPACE".into(),
            },
            actions: vec![
                MacroAction::KeyDown {
                    key: "KEY_A".into(),
                },
                MacroAction::KeyUp {
                    key: "KEY_A".into(),
                },
            ],
            repeat: 1,
            enabled: true,
        };
        assert!(!macro_trigger_matches(&held, EV_KEY, 57, 1));
        assert_eq!(normalize_axis(-32768, -32768, 32767), -1.0);
        assert!((normalize_axis(0, -32768, 32767)).abs() < 0.0001);
        assert_eq!(normalize_axis(32767, -32768, 32767), 1.0);
    }

    #[test]
    fn stopping_macro_during_a_hold_releases_output_keys() {
        let definition = MacroDefinition {
            schema_version: 1,
            name: "Interruptible".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::KeyDown {
                key: "KEY_F6".into(),
            },
            actions: vec![
                MacroAction::KeyDown {
                    key: "KEY_LEFTCTRL".into(),
                },
                MacroAction::DelayMs { ms: 10_000 },
                MacroAction::KeyUp {
                    key: "KEY_LEFTCTRL".into(),
                },
            ],
            repeat: 1,
            enabled: true,
        };
        let stop = AtomicBool::new(false);
        let mut events = Vec::new();
        execute_macro_actions(&definition, &stop, |event| {
            events.push((event.code, event.value));
            if events.len() == 1 {
                stop.store(true, Ordering::Relaxed);
            }
            Ok(())
        })
        .unwrap();
        assert_eq!(events, vec![(29, 1), (29, 0)]);
    }

    #[test]
    fn macro_start_reports_missing_evdev_node_without_retaining_session() {
        let mut studio = InputStudioState::default();
        let definition = MacroDefinition {
            schema_version: 1,
            name: "MissingNode".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::KeyDown {
                key: "KEY_F6".into(),
            },
            actions: vec![
                MacroAction::KeyDown {
                    key: "KEY_A".into(),
                },
                MacroAction::KeyUp {
                    key: "KEY_A".into(),
                },
            ],
            repeat: 1,
            enabled: true,
        };
        let error = studio
            .start_macro(
                "test-owner",
                "kbd",
                "Keyboard",
                &["/dev/input/periphx-test-missing-macro-node".into()],
                definition,
            )
            .unwrap_err();
        assert_eq!(error.0, "macro_start_failed");
        assert!(studio.macro_status().is_empty());
    }

    #[test]
    fn manual_run_requires_manual_trigger_and_balanced_actions() {
        let mut studio = InputStudioState::default();
        let mut definition = MacroDefinition {
            schema_version: 1,
            name: "ManualRun".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::KeyDown {
                key: "KEY_F6".into(),
            },
            actions: vec![
                MacroAction::KeyDown {
                    key: "KEY_A".into(),
                },
                MacroAction::KeyUp {
                    key: "KEY_A".into(),
                },
            ],
            repeat: 1,
            enabled: true,
        };
        assert_eq!(
            studio
                .run_macro_once("test-owner", definition.clone())
                .unwrap_err()
                .0,
            "manual_trigger_required"
        );
        definition.trigger = MacroTrigger::Manual;
        definition.actions.pop();
        assert_eq!(
            studio
                .run_macro_once("test-owner", definition)
                .unwrap_err()
                .0,
            "unclosed_hold"
        );
    }

    #[test]
    fn macro_sessions_are_owner_limited_and_expire_without_heartbeat() {
        let owner = "uid:1000:pid:41";
        let definition = MacroDefinition {
            schema_version: 1,
            name: "OwnedMacro".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::Manual,
            actions: vec![
                MacroAction::KeyDown {
                    key: "KEY_A".into(),
                },
                MacroAction::KeyUp {
                    key: "KEY_A".into(),
                },
            ],
            repeat: 1,
            enabled: true,
        };
        let mut studio = InputStudioState::default();
        studio.macros.insert(
            definition.name.clone(),
            MacroSession {
                device_id: String::new(),
                definition,
                owner_id: owner.into(),
                last_heartbeat: Instant::now(),
                stop: Arc::new(AtomicBool::new(false)),
                status: Arc::new(Mutex::new(MacroRuntimeStatus {
                    state: "running".into(),
                    trigger_count: 1,
                    actions_completed: 1,
                    error: None,
                })),
                worker: None,
            },
        );

        assert_eq!(
            studio
                .stop_macro_owned("OwnedMacro", "uid:1000:pid:42")
                .unwrap_err()
                .0,
            "not_owner"
        );
        assert_eq!(studio.heartbeat_macros("uid:1000:pid:42"), 0);
        assert_eq!(studio.heartbeat_macros(owner), 1);
        studio.macros.get_mut("OwnedMacro").unwrap().last_heartbeat =
            Instant::now() - Duration::from_secs(2);
        assert_eq!(
            studio.expire_orphan_macros(Duration::from_secs(1)),
            vec!["OwnedMacro"]
        );
        assert!(studio.macro_status().is_empty());
    }
}
