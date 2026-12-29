use crate::{DeviceClass, DeviceRecord};
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};
use std::fs::{self, File, OpenOptions};
use std::io::{self, Write};
use std::mem::size_of;
use std::os::fd::{AsRawFd, RawFd};
use std::os::unix::fs::OpenOptionsExt;
use std::os::unix::net::UnixStream;
use std::path::Path;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

const EV_KEY: u16 = 0x01;
const EV_REL: u16 = 0x02;
const EV_ABS: u16 = 0x03;
const EV_FF: u16 = 0x15;
const FF_RUMBLE: u16 = 0x50;
const EVIOCSFF: libc::c_ulong = 0x4030_4580;
const EVIOCRMFF: libc::c_ulong = 0x4004_4581;

#[repr(C)]
#[derive(Clone, Copy)]
struct RawInputEvent {
    time: libc::timeval,
    event_type: u16,
    code: u16,
    value: i32,
}

#[repr(C)]
#[derive(Default)]
struct InputAbsInfo {
    value: i32,
    minimum: i32,
    maximum: i32,
    fuzz: i32,
    flat: i32,
    resolution: i32,
}

#[derive(Debug, Serialize)]
pub struct InputControl {
    control: String,
    kind: &'static str,
    code: u16,
    #[serde(skip_serializing_if = "Option::is_none")]
    minimum: Option<i32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    maximum: Option<i32>,
}

fn event_nodes(device: &DeviceRecord) -> Vec<String> {
    device
        .nodes
        .iter()
        .filter(|node| node.starts_with("/dev/input/event"))
        .cloned()
        .collect()
}

fn key_name(code: u16) -> String {
    match code {
        1 => "escape".into(),
        12 => "minus".into(),
        13 => "equal".into(),
        14 => "backspace".into(),
        15 => "tab".into(),
        26 => "left_bracket".into(),
        27 => "right_bracket".into(),
        28 => "enter".into(),
        29 => "left_ctrl".into(),
        39 => "semicolon".into(),
        40 => "apostrophe".into(),
        41 => "grave".into(),
        42 => "left_shift".into(),
        43 => "backslash".into(),
        54 => "right_shift".into(),
        56 => "left_alt".into(),
        57 => "space".into(),
        58 => "caps_lock".into(),
        51 => "comma".into(),
        52 => "dot".into(),
        53 => "slash".into(),
        86 => "non_us_backslash".into(),
        97 => "right_ctrl".into(),
        100 => "right_alt".into(),
        103 => "up".into(),
        105 => "left".into(),
        106 => "right".into(),
        108 => "down".into(),
        125 => "left_meta".into(),
        126 => "right_meta".into(),
        139 => "menu".into(),
        2..=11 => ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"][(code - 2) as usize].into(),
        16..=25 => ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"][(code - 16) as usize].into(),
        30..=38 => ["a", "s", "d", "f", "g", "h", "j", "k", "l"][(code - 30) as usize].into(),
        44..=50 => ["z", "x", "c", "v", "b", "n", "m"][(code - 44) as usize].into(),
        59..=68 => format!("f{}", code - 58),
        87 => "f11".into(),
        88 => "f12".into(),
        _ => format!("code_{code}"),
    }
}

fn button_name(code: u16) -> String {
    match code {
        272 => "mouse.button.left".into(),
        273 => "mouse.button.right".into(),
        274 => "mouse.button.middle".into(),
        275 => "mouse.button.side".into(),
        276 => "mouse.button.extra".into(),
        304 => "gamepad.button.south".into(),
        305 => "gamepad.button.east".into(),
        306 => "gamepad.button.c".into(),
        307 => "gamepad.button.north".into(),
        308 => "gamepad.button.west".into(),
        309 => "gamepad.button.z".into(),
        310 => "gamepad.button.left_shoulder".into(),
        311 => "gamepad.button.right_shoulder".into(),
        312 => "gamepad.button.left_trigger".into(),
        313 => "gamepad.button.right_trigger".into(),
        314 => "gamepad.button.select".into(),
        315 => "gamepad.button.start".into(),
        316 => "gamepad.button.mode".into(),
        317 => "gamepad.button.left_stick".into(),
        318 => "gamepad.button.right_stick".into(),
        _ => format!("button.{code}"),
    }
}

/// DirectInput/PS3-style pads (e.g. ShanWan ZD-V+) expose ABS_Z/ABS_RZ without ABS_RX/ABS_RY.
fn uses_z_rz_as_right_stick(abs_codes: &[u16]) -> bool {
    abs_codes.contains(&2)
        && abs_codes.contains(&5)
        && !abs_codes.contains(&3)
        && !abs_codes.contains(&4)
}

fn control_name(class: &DeviceClass, event_type: u16, code: u16) -> String {
    control_name_with_layout(class, event_type, code, false)
}

fn control_name_with_layout(
    class: &DeviceClass,
    event_type: u16,
    code: u16,
    z_rz_right_stick: bool,
) -> String {
    match event_type {
        EV_KEY if matches!(class, DeviceClass::Keyboard) && code < 272 => {
            format!("keyboard.key.{}", key_name(code))
        }
        EV_KEY => button_name(code),
        EV_REL => match code {
            0 => "mouse.relative.x".into(),
            1 => "mouse.relative.y".into(),
            6 => "mouse.wheel.horizontal".into(),
            8 => "mouse.wheel.vertical".into(),
            _ => format!("relative.{code}"),
        },
        EV_ABS if matches!(class, DeviceClass::Touchpad) => match code {
            0 => "touchpad.x".into(),
            1 => "touchpad.y".into(),
            24 => "touchpad.pressure".into(),
            47 => "touch.slot".into(),
            53 => "touch.x".into(),
            54 => "touch.y".into(),
            57 => "touch.tracking_id".into(),
            58 => "touch.pressure".into(),
            _ => format!("axis.{code}"),
        },
        EV_ABS if matches!(class, DeviceClass::Mouse) => match code {
            0 => "mouse.absolute.x".into(),
            1 => "mouse.absolute.y".into(),
            _ => format!("axis.{code}"),
        },
        EV_ABS => match code {
            0 => "gamepad.stick.left.x".into(),
            1 => "gamepad.stick.left.y".into(),
            2 if z_rz_right_stick => "gamepad.stick.right.x".into(),
            2 => "gamepad.trigger.left".into(),
            3 => "gamepad.stick.right.x".into(),
            4 => "gamepad.stick.right.y".into(),
            5 if z_rz_right_stick => "gamepad.stick.right.y".into(),
            5 => "gamepad.trigger.right".into(),
            16 => "gamepad.dpad.x".into(),
            17 => "gamepad.dpad.y".into(),
            47 => "touch.slot".into(),
            53 => "touch.x".into(),
            54 => "touch.y".into(),
            57 => "touch.tracking_id".into(),
            _ => format!("axis.{code}"),
        },
        _ => format!("event.{event_type}.{code}"),
    }
}

fn kind(class: &DeviceClass, event_type: u16, code: u16) -> &'static str {
    match event_type {
        EV_KEY if matches!(class, DeviceClass::Keyboard) && code < 272 => "key",
        EV_KEY => "button",
        EV_REL => "relative",
        EV_ABS if code == 16 || code == 17 => "hat",
        EV_ABS if matches!(class, DeviceClass::Touchpad) => "touch",
        EV_ABS => "axis",
        _ => "raw",
    }
}

fn parse_bitmap(value: &str) -> Vec<u16> {
    let bits = usize::BITS as usize;
    let mut result = Vec::new();
    for (word_index, word) in value.split_whitespace().rev().enumerate() {
        if let Ok(parsed) = usize::from_str_radix(word, 16) {
            for bit in 0..bits {
                if parsed & (1usize << bit) != 0 {
                    if let Ok(code) = u16::try_from(word_index * bits + bit) {
                        result.push(code);
                    }
                }
            }
        }
    }
    result
}

fn bitmap_for(node: &str, name: &str) -> Vec<u16> {
    let Some(event) = Path::new(node).file_name() else {
        return Vec::new();
    };
    fs::read_to_string(
        Path::new("/sys/class/input")
            .join(event)
            .join("device/capabilities")
            .join(name),
    )
    .map(|value| parse_bitmap(&value))
    .unwrap_or_default()
}

/// Return the evdev nodes that carry controls for the selected physical
/// peripheral. Composite USB keyboards often expose one node per interface;
/// only nodes with keyboard keys are selected for keyboard remapping so their
/// consumer-control and standard-keyboard interfaces are both preserved.
pub fn remap_event_nodes(device: &DeviceRecord) -> Vec<String> {
    event_nodes(device)
        .into_iter()
        .filter(|node| {
            let keys = event_key_codes(node);
            remap_node_supports(
                &device.class,
                &keys,
                !bitmap_for(node, "rel").is_empty(),
                !bitmap_for(node, "abs").is_empty(),
            )
        })
        .collect()
}

fn remap_node_supports(class: &DeviceClass, keys: &[u16], has_rel: bool, has_abs: bool) -> bool {
    match class {
        DeviceClass::Keyboard => keys.iter().any(|code| *code < 256),
        DeviceClass::Mouse => keys.iter().any(|code| *code >= 272) || has_rel,
        DeviceClass::Gamepad => keys.iter().any(|code| *code >= 256) || has_abs,
        _ => !keys.is_empty(),
    }
}

/// Keyboard-like key codes advertised by one event node, used by the remap
/// worker to report the actual composite input coverage.
pub fn event_key_codes(node: &str) -> Vec<u16> {
    bitmap_for(node, "key")
}

pub fn event_abs_codes(node: &str) -> Vec<u16> {
    bitmap_for(node, "abs")
}

pub fn remap_key_codes(device: &DeviceRecord) -> BTreeSet<u16> {
    remap_event_nodes(device)
        .iter()
        .flat_map(|node| event_key_codes(node))
        .collect()
}

const ABS_MAX: u16 = 0x3f;

fn eviocgabs(code: u16) -> Option<libc::c_ulong> {
    if code > ABS_MAX {
        return None;
    }
    const IOC_READ: libc::c_ulong = 2;
    Some(
        (IOC_READ << 30)
            | ((size_of::<InputAbsInfo>() as libc::c_ulong) << 16)
            | ((b'E' as libc::c_ulong) << 8)
            | (0x40 + code as libc::c_ulong),
    )
}

fn axis_info(fd: RawFd, code: u16) -> Option<InputAbsInfo> {
    let request = eviocgabs(code)?;
    let mut info = InputAbsInfo::default();
    // SAFETY: request is validated against ABS_MAX and info matches input_absinfo layout.
    let result = unsafe { libc::ioctl(fd, request, &mut info) };
    (result >= 0).then_some(info)
}

pub fn capabilities(device: &DeviceRecord) -> serde_json::Value {
    let mut controls = BTreeMap::<String, InputControl>::new();
    for node in event_nodes(device) {
        let file = File::open(&node).ok();
        let abs_codes = bitmap_for(&node, "abs");
        let z_rz_right_stick =
            matches!(device.class, DeviceClass::Gamepad) && uses_z_rz_as_right_stick(&abs_codes);
        for (event_type, capability) in [(EV_KEY, "key"), (EV_REL, "rel"), (EV_ABS, "abs")] {
            let codes = if event_type == EV_ABS {
                abs_codes.clone()
            } else {
                bitmap_for(&node, capability)
            };
            for code in codes {
                let info = file
                    .as_ref()
                    .filter(|_| event_type == EV_ABS)
                    .and_then(|file| axis_info(file.as_raw_fd(), code));
                let control =
                    control_name_with_layout(&device.class, event_type, code, z_rz_right_stick);
                controls.entry(control.clone()).or_insert(InputControl {
                    control,
                    kind: kind(&device.class, event_type, code),
                    code,
                    minimum: info.as_ref().map(|item| item.minimum),
                    maximum: info.as_ref().map(|item| item.maximum),
                });
            }
        }
    }
    serde_json::json!({
        "device_id": device.id,
        "device_class": device.class,
        "controls": controls.into_values().collect::<Vec<_>>(),
        "nodes": event_nodes(device),
        "rumble_supported": supports_rumble(device),
        "safety": "read-only",
    })
}

#[repr(C)]
#[derive(Clone, Copy)]
struct FfTrigger {
    button: u16,
    interval: u16,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct FfReplay {
    length: u16,
    delay: u16,
}

#[repr(C)]
#[derive(Clone, Copy)]
struct FfEffect {
    effect_type: u16,
    id: i16,
    direction: u16,
    trigger: FfTrigger,
    replay: FfReplay,
    _pad: u16,
    // Union payload (32 bytes on 64-bit Linux, 8-byte aligned at offset 16).
    payload: [u8; 32],
}

fn build_rumble_effect(strong: u16, weak: u16, duration_ms: u16) -> FfEffect {
    let mut payload = [0u8; 32];
    payload[0..2].copy_from_slice(&strong.to_ne_bytes());
    payload[2..4].copy_from_slice(&weak.to_ne_bytes());
    FfEffect {
        effect_type: FF_RUMBLE,
        id: -1,
        direction: 0,
        trigger: FfTrigger {
            button: 0,
            interval: 0,
        },
        replay: FfReplay {
            length: duration_ms,
            delay: 0,
        },
        _pad: 0,
        payload,
    }
}

pub fn supports_rumble(device: &DeviceRecord) -> bool {
    event_nodes(device)
        .iter()
        .any(|node| bitmap_for(node, "ff").contains(&FF_RUMBLE))
}

pub fn test_rumble(
    device: &DeviceRecord,
    strong: u16,
    weak: u16,
    duration_ms: u16,
) -> io::Result<serde_json::Value> {
    if device.class != DeviceClass::Gamepad && !device.classes.contains(&DeviceClass::Gamepad) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "rumble test is restricted to gamepads",
        ));
    }
    let duration_ms = duration_ms.clamp(100, 2000);
    let node = event_nodes(device)
        .into_iter()
        .find(|n| bitmap_for(n, "ff").contains(&FF_RUMBLE))
        .ok_or_else(|| {
            io::Error::new(
                io::ErrorKind::Unsupported,
                "this gamepad does not expose FF_RUMBLE force feedback",
            )
        })?;
    let mut file = OpenOptions::new().read(true).write(true).open(&node)?;
    let mut effect = build_rumble_effect(strong, weak, duration_ms);
    let rc = unsafe {
        libc::ioctl(
            file.as_raw_fd(),
            EVIOCSFF as _,
            &mut effect as *mut FfEffect,
        )
    };
    if rc < 0 {
        return Err(io::Error::last_os_error());
    }
    let effect_id = effect.id as libc::c_int;
    let play = RawInputEvent {
        time: libc::timeval {
            tv_sec: 0,
            tv_usec: 0,
        },
        event_type: EV_FF,
        code: effect.id as u16,
        value: 1,
    };
    let bytes = unsafe {
        std::slice::from_raw_parts(
            (&play as *const RawInputEvent).cast::<u8>(),
            size_of::<RawInputEvent>(),
        )
    };
    let write_res = file.write_all(bytes);
    if write_res.is_ok() {
        std::thread::sleep(std::time::Duration::from_millis(u64::from(duration_ms)));
    }
    unsafe {
        libc::ioctl(file.as_raw_fd(), EVIOCRMFF as _, effect_id);
    }
    write_res?;
    Ok(serde_json::json!({
        "device_id": device.id,
        "node": node,
        "strong": strong,
        "weak": weak,
        "duration_ms": duration_ms,
        "ok": true,
    }))
}

fn event_node_name(node: &str) -> Option<String> {
    let event = Path::new(node).file_name()?.to_str()?;
    fs::read_to_string(format!("/sys/class/input/{event}/device/name"))
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
}

fn is_auxiliary_gamepad_node_name(name: &str) -> bool {
    let lower = name.to_ascii_lowercase();
    lower.contains("motion sensor")
        || lower.contains("touchpad")
        || lower.contains("accelerometer")
        || lower.contains("gyroscope")
}

fn is_auxiliary_gamepad_node(node: &str) -> bool {
    event_node_name(node)
        .as_deref()
        .is_some_and(is_auxiliary_gamepad_node_name)
}

fn open_nodes(device: &DeviceRecord) -> io::Result<Vec<(String, File)>> {
    let mut files = Vec::new();
    let mut last_error = None;
    let is_gamepad =
        device.class == DeviceClass::Gamepad || device.classes.contains(&DeviceClass::Gamepad);
    let candidates: Vec<String> = event_nodes(device)
        .into_iter()
        .filter(|node| !is_gamepad || !is_auxiliary_gamepad_node(node))
        .collect();
    let nodes = if candidates.is_empty() {
        event_nodes(device)
    } else {
        candidates
    };
    for node in nodes {
        match OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NONBLOCK)
            .open(&node)
        {
            Ok(file) => files.push((node, file)),
            Err(error) => last_error = Some(error),
        }
    }
    if files.is_empty() {
        return Err(last_error.unwrap_or_else(|| {
            io::Error::new(io::ErrorKind::NotFound, "no evdev node for this device")
        }));
    }
    Ok(files)
}

pub fn stream_events(
    device: &DeviceRecord,
    stream: &mut UnixStream,
    stop: &Arc<AtomicBool>,
) -> io::Result<()> {
    let files = open_nodes(device)?;
    let mut ranges = BTreeMap::new();
    let mut z_rz_nodes = Vec::with_capacity(files.len());
    for (index, (_node, file)) in files.iter().enumerate() {
        let abs_codes = bitmap_for(&files[index].0, "abs");
        z_rz_nodes.push(
            matches!(device.class, DeviceClass::Gamepad) && uses_z_rz_as_right_stick(&abs_codes),
        );
        for code in abs_codes {
            if let Some(info) = axis_info(file.as_raw_fd(), code) {
                ranges.insert((index, code), (info.minimum, info.maximum));
            }
        }
    }
    let mut poll_fds = files
        .iter()
        .map(|(_node, file)| libc::pollfd {
            fd: file.as_raw_fd(),
            events: libc::POLLIN,
            revents: 0,
        })
        .collect::<Vec<_>>();
    let mut buffer = [0u8; size_of::<RawInputEvent>() * 64];
    while !stop.load(Ordering::Relaxed) {
        let ready = unsafe { libc::poll(poll_fds.as_mut_ptr(), poll_fds.len() as _, 250) };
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
        for (index, descriptor) in poll_fds.iter_mut().enumerate() {
            if descriptor.revents & (libc::POLLERR | libc::POLLHUP | libc::POLLNVAL) != 0
                && descriptor.revents & libc::POLLIN == 0
            {
                let payload = serde_json::json!({
                    "event": "input_disconnected",
                    "device_id": device.id,
                    "node": files[index].0,
                });
                let _ = writeln!(stream, "{}", payload);
                let _ = stream.flush();
                return Err(io::Error::new(
                    io::ErrorKind::BrokenPipe,
                    format!("input node disconnected: {}", files[index].0),
                ));
            }
            if descriptor.revents & libc::POLLIN == 0 {
                continue;
            }
            let count =
                unsafe { libc::read(descriptor.fd, buffer.as_mut_ptr().cast(), buffer.len()) };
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
            if count == 0 {
                continue;
            }
            for chunk in buffer[..count as usize].chunks_exact(size_of::<RawInputEvent>()) {
                let event =
                    unsafe { std::ptr::read_unaligned(chunk.as_ptr().cast::<RawInputEvent>()) };
                if !matches!(event.event_type, EV_KEY | EV_REL | EV_ABS) {
                    continue;
                }
                let z_rz_right_stick = z_rz_nodes.get(index).copied().unwrap_or(false);
                let range = ranges.get(&(index, event.code));
                let normalized = range.and_then(|(minimum, maximum)| {
                    (*maximum != *minimum).then(|| {
                        let raw_ratio = (event.value - minimum) as f64 / (maximum - minimum) as f64;
                        let clamped = raw_ratio.clamp(0.0, 1.0);
                        if !z_rz_right_stick && (event.code == 2 || event.code == 5) {
                            clamped
                        } else {
                            clamped * 2.0 - 1.0
                        }
                    })
                });
                let state = if event.event_type == EV_KEY {
                    match event.value {
                        0 => Some("released"),
                        1 => Some("pressed"),
                        2 => Some("repeated"),
                        _ => None,
                    }
                } else {
                    None
                };
                let payload = serde_json::json!({
                    "event": "input",
                    "device_id": device.id,
                    "timestamp_us": event.time.tv_sec as i64 * 1_000_000 + event.time.tv_usec as i64,
                    "kind": kind(&device.class, event.event_type, event.code),
                    "control": control_name_with_layout(
                        &device.class,
                        event.event_type,
                        event.code,
                        z_rz_right_stick,
                    ),
                    "code": event.code,
                    "raw_value": event.value,
                    "state": state,
                    "normalized_value": normalized,
                    "node": files[index].0,
                });
                writeln!(stream, "{}", payload)?;
                stream.flush()?;
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_kernel_capability_bitmaps() {
        assert_eq!(parse_bitmap("0 3"), vec![0, 1]);
        assert_eq!(parse_bitmap("1 0"), vec![usize::BITS as u16]);
    }

    #[test]
    fn composite_node_filter_keeps_keyboard_and_consumer_key_interfaces() {
        assert!(remap_node_supports(
            &DeviceClass::Keyboard,
            &[30],
            false,
            false
        ));
        assert!(remap_node_supports(
            &DeviceClass::Keyboard,
            &[164],
            false,
            false
        ));
        assert!(!remap_node_supports(
            &DeviceClass::Keyboard,
            &[272],
            false,
            false
        ));
        assert!(!remap_node_supports(
            &DeviceClass::Keyboard,
            &[],
            false,
            false
        ));
        assert!(remap_node_supports(&DeviceClass::Mouse, &[], true, false));
        assert!(remap_node_supports(&DeviceClass::Gamepad, &[], false, true));
    }

    #[test]
    fn normalizes_standard_gamepad_names() {
        assert_eq!(
            control_name(&DeviceClass::Gamepad, EV_KEY, 304),
            "gamepad.button.south"
        );
        assert_eq!(
            control_name(&DeviceClass::Gamepad, EV_KEY, 312),
            "gamepad.button.left_trigger"
        );
        assert_eq!(
            control_name(&DeviceClass::Gamepad, EV_KEY, 313),
            "gamepad.button.right_trigger"
        );
        assert_eq!(
            control_name(&DeviceClass::Gamepad, EV_ABS, 3),
            "gamepad.stick.right.x"
        );
        assert!(uses_z_rz_as_right_stick(&[0, 1, 2, 5, 16, 17]));
        assert!(!uses_z_rz_as_right_stick(&[0, 1, 2, 3, 4, 5, 16, 17]));
        assert_eq!(
            control_name_with_layout(&DeviceClass::Gamepad, EV_ABS, 2, true),
            "gamepad.stick.right.x"
        );
        assert_eq!(
            control_name_with_layout(&DeviceClass::Gamepad, EV_ABS, 5, true),
            "gamepad.stick.right.y"
        );
        assert_eq!(
            control_name_with_layout(&DeviceClass::Gamepad, EV_ABS, 2, false),
            "gamepad.trigger.left"
        );
        assert_eq!(
            control_name(&DeviceClass::Touchpad, EV_ABS, 0),
            "touchpad.x"
        );
        assert_eq!(
            control_name(&DeviceClass::Mouse, EV_ABS, 0),
            "mouse.absolute.x"
        );
    }

    #[test]
    fn names_physical_keyboard_positions_for_qwerty_and_azerty_views() {
        for (code, name) in [
            (16, "q"),
            (30, "a"),
            (39, "semicolon"),
            (44, "z"),
            (50, "m"),
            (51, "comma"),
            (86, "non_us_backslash"),
        ] {
            assert_eq!(
                control_name(&DeviceClass::Keyboard, EV_KEY, code),
                format!("keyboard.key.{name}")
            );
        }
    }

    #[test]
    fn filters_auxiliary_motion_and_touchpad_nodes_on_gamepads() {
        assert!(is_auxiliary_gamepad_node_name(
            "Sony Interactive Entertainment Wireless Controller Motion Sensors"
        ));
        assert!(is_auxiliary_gamepad_node_name(
            "Sony Interactive Entertainment Wireless Controller Touchpad"
        ));
        assert!(!is_auxiliary_gamepad_node_name(
            "Sony Interactive Entertainment Wireless Controller"
        ));
        assert!(!is_auxiliary_gamepad_node_name("Microsoft X-Box 360 pad"));
    }

    #[test]
    fn builds_valid_linux_ff_rumble_effect_layout() {
        assert_eq!(size_of::<FfEffect>(), 48);
        let eff = build_rumble_effect(0x8000, 0x4000, 350);
        assert_eq!(eff.effect_type, FF_RUMBLE);
        assert_eq!(eff.id, -1);
        assert_eq!(eff.replay.length, 350);
        assert_eq!(u16::from_ne_bytes([eff.payload[0], eff.payload[1]]), 0x8000);
        assert_eq!(u16::from_ne_bytes([eff.payload[2], eff.payload[3]]), 0x4000);
    }

    #[test]
    fn eviocgabs_rejects_out_of_range_codes() {
        assert!(eviocgabs(0).is_some());
        assert!(eviocgabs(ABS_MAX).is_some());
        assert!(eviocgabs(ABS_MAX + 1).is_none());
    }
}
