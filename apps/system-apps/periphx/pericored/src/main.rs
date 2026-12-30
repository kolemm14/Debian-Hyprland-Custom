use anyhow::Result;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, VecDeque};
use std::env;
use std::fs;
use std::io::{BufRead, BufReader, Read, Write};
use std::os::fd::AsRawFd;
use std::os::unix::fs::PermissionsExt;
use std::os::unix::net::{UnixListener, UnixStream};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::{Arc, Mutex};
use std::thread;
use std::time::{Duration, SystemTime, UNIX_EPOCH};
use udev::{Device, Enumerator, EventType, MonitorBuilder};

mod battery_engine;
mod bluetooth;
mod device_compatibility;
mod drivers;
mod hid;
mod input;
mod input_studio;
mod macro_engine;
mod monitor;
mod remapping_engine;
mod virtual_device;

const MAX_IPC_REQUEST_BYTES: u64 = 256 * 1024;
const MAX_IPC_CLIENTS: usize = 32;
const MAX_EVENT_HISTORY: usize = 200;
const IPC_IDLE_TIMEOUT: Duration = Duration::from_secs(5);
const REMAP_LEASE_DEFAULT: Duration = Duration::from_secs(15);
const MACRO_LEASE_DEFAULT: Duration = Duration::from_secs(15);

#[derive(Debug, Serialize, Clone, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum DeviceClass {
    Keyboard,
    Mouse,
    Touchpad,
    Gamepad,
    Monitor,
    Gpu,
    Hid,
    Unknown,
}

#[derive(Debug, Serialize, Clone)]
struct BatteryState {
    percent: Option<u8>,
    charging: Option<bool>,
    low: Option<bool>,
}

#[derive(Debug, Serialize, Clone)]
struct DeviceRecord {
    id: String,
    class: DeviceClass,
    classes: Vec<DeviceClass>,
    name: String,
    manufacturer: Option<String>,
    vendor_id: Option<String>,
    product_id: Option<String>,
    serial: Option<String>,
    connected: bool,
    nodes: Vec<String>,
    syspath: String,
    connection: String,
    external: bool,
    driver: String,
    capabilities: Vec<String>,
    battery: BatteryState,
    #[serde(skip_serializing_if = "Option::is_none")]
    hid: Option<hid::HidDescriptor>,
    #[serde(skip)]
    hid_interfaces: Vec<hid::HidInterface>,
}

#[derive(Debug, Serialize, Clone)]
struct EventEntry {
    timestamp_ms: u128,
    action: String,
    syspath: String,
    device_id: Option<String>,
}

#[derive(Default)]
struct DeviceRegistry {
    devices: BTreeMap<String, DeviceRecord>,
    nodes: BTreeMap<String, String>,
    driver_registry: drivers::DriverRegistry,
    events: VecDeque<EventEntry>,
    studio: input_studio::InputStudioState,
}

struct ActiveClientGuard(Arc<AtomicUsize>);

impl Drop for ActiveClientGuard {
    fn drop(&mut self) {
        self.0.fetch_sub(1, Ordering::Relaxed);
    }
}

#[derive(Debug, Deserialize)]
struct Request {
    method: String,
    request_id: Option<String>,
    params: Option<serde_json::Value>,
}

type SharedRegistry = Arc<Mutex<DeviceRegistry>>;
type InputSessions = Arc<Mutex<BTreeMap<String, Arc<AtomicBool>>>>;

fn value(device: &Device, key: &str) -> Option<String> {
    device
        .property_value(key)
        .or_else(|| device.attribute_value(key))
        .map(|value| value.to_string_lossy().into_owned())
        .filter(|value| !value.is_empty())
}

fn inherited_value(device: &Device, key: &str) -> Option<String> {
    let mut current = Some(device.clone());
    while let Some(item) = current {
        if let Some(found) = value(&item, key) {
            return Some(found);
        }
        current = item.parent();
    }
    None
}

fn devnode(device: &Device) -> Option<String> {
    device
        .devnode()
        .map(|path| path.to_string_lossy().into_owned())
}

fn physical_syspath(device: &Device) -> PathBuf {
    if let Some(anchor) = device
        .parent_with_subsystem_devtype("usb", "usb_device")
        .ok()
        .flatten()
        .or_else(|| device.parent_with_subsystem("hid").ok().flatten())
    {
        return anchor.syspath().to_path_buf();
    }
    if device.subsystem().and_then(|value| value.to_str()) == Some("input") {
        for path in device.syspath().ancestors() {
            let is_input_root = path
                .file_name()
                .and_then(|name| name.to_str())
                .and_then(|name| name.strip_prefix("input"))
                .is_some_and(|suffix| {
                    !suffix.is_empty() && suffix.chars().all(|item| item.is_ascii_digit())
                });
            if is_input_root {
                return path.to_path_buf();
            }
        }
    }
    device.syspath().to_path_buf()
}

fn stable_id(device: &Device, vendor: &Option<String>, product: &Option<String>) -> String {
    let anchor = physical_syspath(device);
    let vendor = vendor.as_deref().unwrap_or("unknown");
    let product = product.as_deref().unwrap_or("unknown");
    if let Some(serial) =
        inherited_value(device, "ID_SERIAL_SHORT").or_else(|| inherited_value(device, "serial"))
    {
        return format!("usb:{vendor}:{product}:{serial}");
    }
    format!("sys:{vendor}:{product}:{}", anchor.to_string_lossy())
}

fn classify(device: &Device) -> DeviceClass {
    if inherited_value(device, "ID_INPUT_KEYBOARD").as_deref() == Some("1") {
        return DeviceClass::Keyboard;
    }
    if inherited_value(device, "ID_INPUT_TOUCHPAD").as_deref() == Some("1") {
        return DeviceClass::Touchpad;
    }
    if inherited_value(device, "ID_INPUT_MOUSE").as_deref() == Some("1") {
        return DeviceClass::Mouse;
    }
    if inherited_value(device, "ID_INPUT_JOYSTICK").as_deref() == Some("1")
        || inherited_value(device, "ID_INPUT_GAMEPAD").as_deref() == Some("1")
    {
        return DeviceClass::Gamepad;
    }
    match device.subsystem().and_then(|value| value.to_str()) {
        Some("drm") => DeviceClass::Monitor,
        Some("pci") if value(device, "PCI_CLASS").as_deref() == Some("0x030000") => {
            DeviceClass::Gpu
        }
        Some("hidraw") => DeviceClass::Hid,
        _ => DeviceClass::Unknown,
    }
}

fn connection(device: &Device) -> String {
    inherited_value(device, "ID_BUS")
        .or_else(|| inherited_value(device, "DEVTYPE"))
        .unwrap_or_else(|| "unknown".to_string())
}

fn is_external(device: &Device) -> bool {
    let identity = [
        inherited_value(device, "ID_BUS"),
        inherited_value(device, "ID_PATH"),
        inherited_value(device, "HID_UNIQ"),
    ]
    .into_iter()
    .flatten()
    .collect::<Vec<_>>()
    .join(" ")
    .to_ascii_lowercase();
    ["usb", "bluetooth"]
        .iter()
        .any(|marker| identity.contains(marker))
}

fn read_battery_from_dir(supply_dir: &Path) -> Option<BatteryState> {
    let entries = fs::read_dir(supply_dir).ok()?;
    for entry in entries.flatten() {
        let path = entry.path();
        let percent = fs::read_to_string(path.join("capacity"))
            .ok()
            .and_then(|raw| raw.trim().parse::<u8>().ok())
            .filter(|value| *value <= 100);
        let status = fs::read_to_string(path.join("status"))
            .ok()
            .map(|raw| raw.trim().to_ascii_lowercase());
        let level = fs::read_to_string(path.join("capacity_level"))
            .ok()
            .map(|raw| raw.trim().to_ascii_lowercase());
        if percent.is_some() || status.is_some() || level.is_some() {
            let charging = status.as_deref().map(|value| value == "charging");
            let low = level
                .as_deref()
                .map(|value| matches!(value, "low" | "critical"))
                .or_else(|| percent.map(|value| value <= 20));
            return Some(BatteryState {
                percent,
                charging,
                low,
            });
        }
    }
    None
}

fn read_battery(device: &Device, anchor: &Path) -> BatteryState {
    // Walk from the child input/hidraw syspath up through its HID parent to the USB anchor
    // so drivers like `hid-playstation` (`.../0003:054C:09CC.xxxx/power_supply/...`) are found.
    for path in device.syspath().ancestors() {
        if let Some(battery) = read_battery_from_dir(&path.join("power_supply")) {
            return battery;
        }
        if path == anchor || !path.starts_with(anchor) {
            break;
        }
    }
    if let Some(battery) = read_battery_from_dir(&anchor.join("power_supply")) {
        return battery;
    }
    BatteryState {
        percent: None,
        charging: None,
        low: None,
    }
}

fn record_from_device(device: &Device) -> Option<DeviceRecord> {
    let subsystem = device.subsystem().and_then(|value| value.to_str())?;
    if !matches!(subsystem, "input" | "hidraw" | "drm" | "pci") {
        return None;
    }
    let vendor_id =
        inherited_value(device, "ID_VENDOR_ID").or_else(|| inherited_value(device, "idVendor"));
    let product_id =
        inherited_value(device, "ID_MODEL_ID").or_else(|| inherited_value(device, "idProduct"));
    let id = stable_id(device, &vendor_id, &product_id);
    let class = classify(device);
    if subsystem == "pci" && class == DeviceClass::Unknown {
        return None;
    }
    let name = inherited_value(device, "NAME")
        .or_else(|| inherited_value(device, "ID_MODEL_FROM_DATABASE"))
        .or_else(|| inherited_value(device, "ID_MODEL"))
        .unwrap_or_else(|| subsystem.to_string())
        .trim_matches('"')
        .to_string();
    let anchor = physical_syspath(device);
    let syspath = anchor.to_string_lossy().into_owned();
    let battery = read_battery(device, &anchor);
    let node = devnode(device).unwrap_or_else(|| device.syspath().to_string_lossy().into_owned());
    let hid = if subsystem == "hidraw" {
        hid::read_descriptor(device.syspath())
    } else {
        None
    };
    let hid_interfaces = hid
        .as_ref()
        .map(|descriptor| {
            let candidate = descriptor.usage_pages.iter().any(|page| page.id >= 0xff00);
            let role = if candidate {
                "vendor-defined"
            } else if descriptor
                .collections
                .iter()
                .any(|collection| collection.usage.is_some_and(|usage| usage.page == 0x0d))
            {
                "digitizer"
            } else if descriptor.collections.iter().any(|collection| {
                collection
                    .usage
                    .is_some_and(|usage| usage.page == 0x01 && usage.id == 0x06)
            }) {
                "keyboard"
            } else if descriptor.collections.iter().any(|collection| {
                collection
                    .usage
                    .is_some_and(|usage| usage.page == 0x01 && usage.id == 0x02)
            }) {
                "mouse"
            } else {
                "standard"
            };
            let kernel_name = device
                .parent_with_subsystem("hid")
                .ok()
                .flatten()
                .and_then(|parent| parent.sysname().to_str().map(str::to_string))
                .unwrap_or_else(|| device.sysname().to_string_lossy().into_owned());
            let interface_path = inherited_value(device, "ID_PATH")
                .unwrap_or_else(|| device.syspath().to_string_lossy().into_owned());
            hid::HidInterface {
                id: format!(
                    "path:{}:{}:{interface_path}",
                    vendor_id.as_deref().unwrap_or("unknown"),
                    product_id.as_deref().unwrap_or("unknown")
                ),
                name: kernel_name.clone(),
                kernel_name,
                interface_number: inherited_value(device, "ID_USB_INTERFACE_NUM"),
                vendor_id: vendor_id.clone(),
                product_id: product_id.clone(),
                nodes: vec![node.clone()],
                role: role.to_string(),
                risk: if candidate {
                    "proprietary-candidate".to_string()
                } else {
                    "standard-read-only".to_string()
                },
                candidate,
                descriptor_size: descriptor.size,
                descriptor_sha256: descriptor.descriptor_sha256.clone(),
                usage_pages: descriptor.usage_pages.clone(),
                collections: descriptor.collections.clone(),
                reports: descriptor.reports.clone(),
            }
        })
        .into_iter()
        .collect();
    Some(DeviceRecord {
        id,
        class: class.clone(),
        classes: vec![class.clone()],
        name,
        manufacturer: inherited_value(device, "ID_VENDOR_FROM_DATABASE")
            .or_else(|| inherited_value(device, "ID_VENDOR")),
        vendor_id,
        product_id,
        serial: inherited_value(device, "ID_SERIAL_SHORT")
            .or_else(|| inherited_value(device, "serial")),
        connected: true,
        nodes: vec![node],
        syspath,
        connection: connection(device),
        external: is_external(device),
        driver: String::new(),
        capabilities: Vec::new(),
        battery,
        hid,
        hid_interfaces,
    })
}

fn class_priority(class: &DeviceClass) -> u8 {
    match class {
        DeviceClass::Gamepad => 5,
        DeviceClass::Touchpad => 4,
        DeviceClass::Keyboard => 3,
        DeviceClass::Mouse => 2,
        DeviceClass::Monitor | DeviceClass::Gpu => 2,
        DeviceClass::Hid => 1,
        DeviceClass::Unknown => 0,
    }
}

fn useful_name(name: &str) -> bool {
    !matches!(name, "input" | "hidraw" | "drm" | "pci" | "unknown")
}

fn merge_record(existing: &mut DeviceRecord, incoming: DeviceRecord) {
    existing.connected = true;
    if class_priority(&incoming.class) > class_priority(&existing.class) {
        existing.class = incoming.class.clone();
        if useful_name(&incoming.name) {
            existing.name = incoming.name.clone();
        }
    }
    for class in incoming.classes {
        if !existing.classes.contains(&class) {
            existing.classes.push(class);
        }
    }
    if useful_name(&incoming.name) && !useful_name(&existing.name) {
        existing.name = incoming.name;
    }
    if existing.manufacturer.is_none() {
        existing.manufacturer = incoming.manufacturer;
    }
    if existing.vendor_id.is_none() {
        existing.vendor_id = incoming.vendor_id;
    }
    if existing.product_id.is_none() {
        existing.product_id = incoming.product_id;
    }
    if existing.serial.is_none() {
        existing.serial = incoming.serial;
    }
    if existing.connection == "unknown" {
        existing.connection = incoming.connection;
    }
    existing.external |= incoming.external;
    if incoming.battery.percent.is_some() || incoming.battery.charging.is_some() {
        existing.battery = incoming.battery;
    }
    if existing.hid.is_none() {
        existing.hid = incoming.hid;
    }
    for interface in incoming.hid_interfaces {
        if !existing
            .hid_interfaces
            .iter()
            .any(|item| item.id == interface.id)
        {
            existing.hid_interfaces.push(interface);
        }
    }
    for node in incoming.nodes {
        if !existing.nodes.contains(&node) {
            existing.nodes.push(node);
        }
    }
    existing.nodes.sort();
}

impl DeviceRegistry {
    fn apply_driver(&self, record: &mut DeviceRecord) {
        let driver = self.driver_registry.select(record);
        record.driver = driver.name().to_string();
        record.capabilities = driver
            .capabilities(record)
            .into_iter()
            .map(|capability| {
                if capability.writable {
                    format!("{}.write", capability.name)
                } else {
                    capability.name
                }
            })
            .collect();
    }

    fn add(&mut self, record: DeviceRecord) {
        let id = record.id.clone();
        let mut merged = if let Some(mut existing) = self.devices.remove(&id) {
            merge_record(&mut existing, record);
            existing
        } else {
            record
        };
        self.apply_driver(&mut merged);
        for node in &merged.nodes {
            self.nodes.insert(node.clone(), id.clone());
        }
        self.devices.insert(id, merged);
    }

    fn record_event(&mut self, action: &str, syspath: String, device_id: Option<String>) {
        if self.events.len() >= MAX_EVENT_HISTORY {
            self.events.pop_front();
        }
        let timestamp_ms = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap_or_default()
            .as_millis();
        self.events.push_back(EventEntry {
            timestamp_ms,
            action: action.to_string(),
            syspath,
            device_id,
        });
    }

    fn remove_node(&mut self, node: &str) -> Option<String> {
        let id = self.nodes.remove(node)?;
        if let Some(mut record) = self.devices.remove(&id) {
            record.nodes.retain(|item| item != node);
            record.hid_interfaces.retain_mut(|interface| {
                interface.nodes.retain(|item| item != node);
                !interface.nodes.is_empty()
            });
            if !record
                .nodes
                .iter()
                .any(|item| item.starts_with("/dev/hidraw"))
            {
                record.hid = None;
            }
            record.connected = !record.nodes.is_empty();
            if record.connected {
                self.apply_driver(&mut record);
                self.devices.insert(id.clone(), record);
            }
        }
        Some(id)
    }

    fn remove(&mut self, device: &Device) -> Option<String> {
        let node =
            devnode(device).unwrap_or_else(|| device.syspath().to_string_lossy().into_owned());
        self.remove_node(&node)
    }

    fn inventory_json(&self, reason: &str) -> serde_json::Value {
        let devices: Vec<_> = self
            .devices
            .values()
            .filter(|item| item.connected)
            .collect();
        serde_json::json!({
            "event": "inventory",
            "reason": reason,
            "devices": devices,
        })
    }

    fn device(&self, id: &str) -> Option<&DeviceRecord> {
        self.devices.get(id).filter(|device| device.connected)
    }

    fn reload_drivers(&mut self) {
        self.driver_registry = drivers::DriverRegistry::default();
        let ids: Vec<_> = self.devices.keys().cloned().collect();
        for id in ids {
            if let Some(mut device) = self.devices.remove(&id) {
                self.apply_driver(&mut device);
                self.devices.insert(id, device);
            }
        }
    }
}

fn socket_path() -> PathBuf {
    env::var_os("PERIPHX_SOCKET")
        .map(PathBuf::from)
        .or_else(|| {
            env::var_os("XDG_RUNTIME_DIR")
                .map(|dir| PathBuf::from(dir).join("periphx/pericored.sock"))
        })
        .unwrap_or_else(|| PathBuf::from("/tmp/periphx-pericored.sock"))
}

fn response(request_id: Option<String>, result: serde_json::Value) -> serde_json::Value {
    serde_json::json!({"ok": true, "request_id": request_id, "result": result, "error": null})
}

fn error_response(request_id: Option<String>, code: &str, message: &str) -> serde_json::Value {
    serde_json::json!({
        "ok": false,
        "request_id": request_id,
        "result": null,
        "error": {"code": code, "message": message}
    })
}

fn read_ipc_line<R: BufRead>(reader: &mut R) -> std::io::Result<Option<Vec<u8>>> {
    let mut line = Vec::new();
    let bytes_read = reader
        .by_ref()
        .take(MAX_IPC_REQUEST_BYTES + 1)
        .read_until(b'\n', &mut line)?;
    Ok((bytes_read != 0).then_some(line))
}

#[cfg(test)]
fn handle_request(
    request: Request,
    registry: &SharedRegistry,
    sessions: &InputSessions,
) -> serde_json::Value {
    handle_request_for_client(
        request,
        registry,
        sessions,
        &format!("test:{}", std::process::id()),
    )
}

fn handle_request_for_client(
    request: Request,
    registry: &SharedRegistry,
    sessions: &InputSessions,
    owner_id: &str,
) -> serde_json::Value {
    if matches!(
        request.method.as_str(),
        "MonitorHid" | "monitor_hid" | "MonitorHidAll" | "monitor_hid_all"
    ) {
        return handle_monitor_request(request, registry);
    }
    let mut guard = match registry.lock() {
        Ok(guard) => guard,
        Err(_) => {
            return error_response(
                request.request_id,
                "registry_unavailable",
                "registry unavailable",
            )
        }
    };
    match request.method.as_str() {
        "Ping" | "ping" => response(request.request_id, serde_json::json!({"pong": true})),
        "Version" | "version" => response(
            request.request_id,
            serde_json::json!({"api": "0.3", "daemon": "0.1.0"}),
        ),
        "ListDevices" | "list_devices" | "inventory" => {
            response(request.request_id, guard.inventory_json("ipc"))
        }
        "GetDevice" | "get_device" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|params| params.get("id"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            match guard.device(device_id) {
                Some(device) => response(request.request_id, serde_json::json!(device)),
                None => error_response(request.request_id, "not_found", "device not found"),
            }
        }
        "GetCapabilities" | "get_capabilities" => response(
            request.request_id,
            serde_json::json!({
                "device_count": guard.devices.values().filter(|device| device.connected).count(),
                "supported": [
                    "ping", "version", "list_devices", "get_device", "get_capabilities",
                    "get_state", "inspect", "get_hid_interfaces", "monitor_hid", "monitor_hid_all",
                    "get_input_capabilities", "start_input_test", "stop_input_test",
                    "reload_drivers", "get_drivers", "get_events", "get_diagnostics",
                    "get_input_studio_status", "get_input_devices",
                    "get_device_compatibility", "get_compatibility_profiles", "get_batteries",
                    "get_bluetooth_adapters", "get_bluetooth_devices", "get_bluetooth_device_info",
                    "start_input_remapping", "stop_input_remapping", "apply_remapping",
                    "get_active_remappings", "heartbeat_input_remappings", "validate_macro", "start_macro",
                    "run_macro", "stop_macro", "heartbeat_macros", "get_macro_status", "validate_remap",
                    "test_gamepad_rumble",
                ],
                "drivers": guard.driver_registry.names(),
            }),
        ),
        "GetDeviceCompatibility" | "get_device_compatibility" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|p| p.get("device_id").or_else(|| p.get("id")))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            match guard.device(device_id) {
                Some(dev) => {
                    let identity = device_compatibility::DeviceIdentity {
                        vendor_id: device_compatibility::DeviceIdentity::parse_hex_id(
                            dev.vendor_id.as_deref(),
                        ),
                        product_id: device_compatibility::DeviceIdentity::parse_hex_id(
                            dev.product_id.as_deref(),
                        ),
                        interface_number: dev
                            .hid_interfaces
                            .first()
                            .and_then(|i| i.interface_number.as_deref())
                            .and_then(|s| i32::from_str_radix(s, 16).ok()),
                        bus: device_compatibility::DeviceBus::from_connection(&dev.connection),
                        model: Some(dev.name.clone()),
                        modalias: None,
                        sysfs_path: Some(dev.syspath.clone()),
                    };
                    let has_vendor_hid_page = dev
                        .hid
                        .as_ref()
                        .is_some_and(|d| d.usage_pages.iter().any(|p| p.id >= 0xff00));
                    let has_battery = dev.battery.percent.is_some();
                    let assessment = device_compatibility::assess_device(
                        identity,
                        has_vendor_hid_page,
                        has_battery,
                    );
                    response(request.request_id, serde_json::json!(assessment))
                }
                None => error_response(request.request_id, "not_found", "device not found"),
            }
        }
        "GetCompatibilityProfiles" | "get_compatibility_profiles" => response(
            request.request_id,
            serde_json::json!({
                "schema_version": device_compatibility::COMPAT_SCHEMA_VERSION,
                "profiles": device_compatibility::builtin_profiles(),
            }),
        ),
        "GetBatteries" | "get_batteries" => {
            static BATTERY_MANAGER: std::sync::OnceLock<Mutex<battery_engine::BatteryManager>> =
                std::sync::OnceLock::new();
            let manager = BATTERY_MANAGER.get_or_init(|| {
                Mutex::new(battery_engine::BatteryManager::new(
                    battery_engine::DEFAULT_MIN_REFRESH_MS,
                ))
            });
            let force = request
                .params
                .as_ref()
                .and_then(|p| p.get("force"))
                .and_then(|v| v.as_bool())
                .unwrap_or(false);
            let snap = match manager.lock() {
                Ok(mut mgr) => mgr.refresh_with(force, || {
                    let mut collected = battery_engine::snapshot(Path::new(
                        battery_engine::DEFAULT_POWER_SUPPLY_ROOT,
                    ));
                    let bt_snap = bluetooth::snapshot();
                    let bt_bats = bluetooth::battery_readings(&bt_snap);
                    collected.devices.extend(bt_bats);
                    collected.total = collected.system.len() + collected.devices.len();
                    collected
                }),
                Err(_) => {
                    let mut collected = battery_engine::snapshot(Path::new(
                        battery_engine::DEFAULT_POWER_SUPPLY_ROOT,
                    ));
                    let bt_snap = bluetooth::snapshot();
                    collected
                        .devices
                        .extend(bluetooth::battery_readings(&bt_snap));
                    collected.total = collected.system.len() + collected.devices.len();
                    collected
                }
            };
            response(request.request_id, serde_json::json!(snap))
        }
        "GetBluetoothAdapters" | "get_bluetooth_adapters" => {
            let snap = bluetooth::snapshot();
            response(
                request.request_id,
                serde_json::json!({
                    "available": snap.available,
                    "backend": snap.backend,
                    "adapters": snap.adapters,
                    "error": snap.error,
                }),
            )
        }
        "GetBluetoothDevices" | "get_bluetooth_devices" => {
            let snap = bluetooth::snapshot();
            response(
                request.request_id,
                serde_json::json!({
                    "available": snap.available,
                    "backend": snap.backend,
                    "devices": snap.devices,
                    "error": snap.error,
                }),
            )
        }
        "GetBluetoothDeviceInfo" | "get_bluetooth_device_info" => {
            let address = request
                .params
                .as_ref()
                .and_then(|p| p.get("address").or_else(|| p.get("id")))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            let target = bluetooth::normalize_mac(address);
            let snap = bluetooth::snapshot();
            if !snap.available {
                return error_response(
                    request.request_id,
                    "bluez_unavailable",
                    snap.error.as_deref().unwrap_or("BlueZ unavailable"),
                );
            }
            match snap
                .devices
                .into_iter()
                .find(|d| bluetooth::normalize_mac(&d.address) == target)
            {
                Some(dev) => response(request.request_id, serde_json::json!(dev)),
                None => error_response(
                    request.request_id,
                    "not_found",
                    "bluetooth device not found",
                ),
            }
        }
        "GetInputDevices" | "get_input_devices" => {
            let devices: Vec<_> = guard
                .devices
                .values()
                .filter(|d| {
                    d.connected
                        && d.external
                        && !virtual_device::is_virtual_device_name(&d.name)
                        && matches!(
                            d.class,
                            DeviceClass::Keyboard
                                | DeviceClass::Mouse
                                | DeviceClass::Touchpad
                                | DeviceClass::Gamepad
                        )
                })
                .collect();
            response(
                request.request_id,
                serde_json::json!({ "devices": devices }),
            )
        }
        "GetInputStudioStatus" | "get_input_studio_status" => {
            let uinput = virtual_device::probe_uinput();
            let input_devices: Vec<_> = guard
                .devices
                .values()
                .filter(|d| {
                    d.connected
                        && d.external
                        && !virtual_device::is_virtual_device_name(&d.name)
                        && matches!(
                            d.class,
                            DeviceClass::Keyboard
                                | DeviceClass::Mouse
                                | DeviceClass::Touchpad
                                | DeviceClass::Gamepad
                        )
                })
                .collect();
            response(
                request.request_id,
                serde_json::json!({
                    "uinput": uinput,
                    "input_device_count": input_devices.len(),
                    "safety": "read-only-until-uinput-authorized",
                    "keystroke_logging": false,
                }),
            )
        }
        "StartInputRemapping" | "start_input_remapping" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|p| p.get("device_id").or_else(|| p.get("id")))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default()
                .to_string();
            let rules_val = request
                .params
                .as_ref()
                .and_then(|p| p.get("rules"))
                .cloned()
                .unwrap_or(serde_json::json!([]));
            let rules = match serde_json::from_value::<Vec<remapping_engine::RemapRule>>(rules_val)
            {
                Ok(r) => r,
                Err(err) => {
                    return error_response(request.request_id, "invalid_remap", &err.to_string())
                }
            };
            let Some(dev) = guard.device(&device_id).cloned() else {
                return error_response(request.request_id, "not_found", "device not found");
            };
            if !dev.external {
                return error_response(
                    request.request_id,
                    "not_external",
                    "remapping is restricted to external peripherals",
                );
            }
            let exclusive_grab = request
                .params
                .as_ref()
                .and_then(|p| p.get("exclusive_grab"))
                .and_then(serde_json::Value::as_bool)
                .unwrap_or(false);
            let event_nodes = input::remap_event_nodes(&dev);
            if let Err(message) =
                input_studio::validate_remap_sources(&rules, &input::remap_key_codes(&dev))
            {
                return error_response(request.request_id, "invalid_remap", &message);
            }
            match guard.studio.start_remapping(
                &device_id,
                &dev.name,
                &event_nodes,
                rules,
                exclusive_grab,
                owner_id,
            ) {
                Ok(info) => response(request.request_id, serde_json::json!(info)),
                Err((code, msg)) => error_response(request.request_id, code, &msg),
            }
        }
        "ApplyRemapping" | "apply_remapping" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|p| p.get("device_id").or_else(|| p.get("id")))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default()
                .to_string();
            let rules_val = request
                .params
                .as_ref()
                .and_then(|p| p.get("rules"))
                .cloned()
                .unwrap_or(serde_json::json!([]));
            let rules = match serde_json::from_value::<Vec<remapping_engine::RemapRule>>(rules_val)
            {
                Ok(r) => r,
                Err(err) => {
                    return error_response(request.request_id, "invalid_remap", &err.to_string())
                }
            };
            let Some(device) = guard.device(&device_id).cloned() else {
                return error_response(request.request_id, "not_found", "device not found");
            };
            if !device.external {
                return error_response(
                    request.request_id,
                    "not_external",
                    "remapping is restricted to external peripherals",
                );
            }
            if let Err(message) =
                input_studio::validate_remap_sources(&rules, &input::remap_key_codes(&device))
            {
                return error_response(request.request_id, "invalid_remap", &message);
            }
            match guard.studio.apply_remapping(&device_id, rules, owner_id) {
                Ok(info) => response(request.request_id, serde_json::json!(info)),
                Err((code, msg)) => error_response(request.request_id, code, &msg),
            }
        }
        "StopInputRemapping" | "stop_input_remapping" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|p| p.get("device_id").or_else(|| p.get("id")))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            match guard.studio.stop_remapping_owned(device_id, owner_id) {
                Ok(stopped) => response(
                    request.request_id,
                    serde_json::json!({ "device_id": device_id, "stopped": stopped }),
                ),
                Err((code, message)) => error_response(request.request_id, code, &message),
            }
        }
        "HeartbeatInputRemappings" | "heartbeat_input_remappings" => {
            let renewed = guard.studio.heartbeat_remappings(owner_id);
            response(
                request.request_id,
                serde_json::json!({ "renewed": renewed, "lease_seconds": remap_lease().as_secs() }),
            )
        }
        "GetActiveRemappings" | "get_active_remappings" => response(
            request.request_id,
            serde_json::json!({ "sessions": guard.studio.active_remappings() }),
        ),
        "StartMacro" | "start_macro" => {
            let Some(params) = request.params else {
                return error_response(request.request_id, "invalid_params", "missing macro JSON");
            };
            let device_id = params
                .get("device_id")
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            let Some(device) = guard.device(device_id).cloned() else {
                return error_response(
                    request.request_id,
                    "not_found",
                    "macro start requires a connected device_id",
                );
            };
            if !device.external
                && device.class != DeviceClass::Keyboard
                && !device.classes.contains(&DeviceClass::Keyboard)
            {
                return error_response(
                    request.request_id,
                    "not_external",
                    "macro triggers are restricted to external peripherals or internal keyboards",
                );
            }
            let definition_json = params
                .get("definition")
                .cloned()
                .unwrap_or_else(|| params.clone());
            match serde_json::from_value::<macro_engine::MacroDefinition>(definition_json) {
                Ok(def) => {
                    let kind_matches = match def.device_type.as_str() {
                        "keyboard" => device.class == DeviceClass::Keyboard,
                        "mouse" => device.class == DeviceClass::Mouse,
                        "gamepad" => device.class == DeviceClass::Gamepad,
                        _ => false,
                    };
                    if !kind_matches {
                        return error_response(
                            request.request_id,
                            "device_type_mismatch",
                            "macro device_type does not match the selected physical device",
                        );
                    }
                    let event_nodes = input::remap_event_nodes(&device);
                    let available_keys = input::remap_key_codes(&device);
                    let trigger_present = match &def.trigger {
                        macro_engine::MacroTrigger::Manual => false,
                        macro_engine::MacroTrigger::KeyDown { key }
                        | macro_engine::MacroTrigger::KeyUp { key }
                        | macro_engine::MacroTrigger::KeyHold { key }
                        | macro_engine::MacroTrigger::ButtonDown { button: key } => {
                            input_studio::code_from_name(key)
                                .is_some_and(|code| available_keys.contains(&code))
                        }
                        macro_engine::MacroTrigger::AxisThreshold { axis, .. } => {
                            input_studio::axis_code_from_name(axis).is_some_and(|code| {
                                event_nodes
                                    .iter()
                                    .any(|node| input::event_abs_codes(node).contains(&code))
                            })
                        }
                    };
                    if !trigger_present {
                        return error_response(
                            request.request_id,
                            "trigger_not_supported",
                            "selected device does not expose this macro trigger",
                        );
                    }
                    match guard.studio.start_macro(
                        owner_id,
                        device_id,
                        &device.name,
                        &event_nodes,
                        def,
                    ) {
                        Ok(info) => response(request.request_id, serde_json::json!(info)),
                        Err((code, msg)) => error_response(request.request_id, code, &msg),
                    }
                }
                Err(err) => error_response(request.request_id, "invalid_macro", &err.to_string()),
            }
        }
        "RunMacro" | "run_macro" => {
            let Some(params) = request.params else {
                return error_response(request.request_id, "invalid_params", "missing macro JSON");
            };
            let definition_json = params.get("definition").cloned().unwrap_or(params);
            match serde_json::from_value::<macro_engine::MacroDefinition>(definition_json) {
                Ok(definition) => match guard.studio.run_macro_once(owner_id, definition) {
                    Ok(info) => response(request.request_id, serde_json::json!(info)),
                    Err((code, message)) => error_response(request.request_id, code, &message),
                },
                Err(error) => {
                    error_response(request.request_id, "invalid_macro", &error.to_string())
                }
            }
        }
        "StopMacro" | "stop_macro" => {
            let name = request
                .params
                .as_ref()
                .and_then(|p| p.get("name"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            match guard.studio.stop_macro_owned(name, owner_id) {
                Ok(stopped) => response(
                    request.request_id,
                    serde_json::json!({ "name": name, "stopped": stopped }),
                ),
                Err((code, message)) => error_response(request.request_id, code, &message),
            }
        }
        "HeartbeatMacros" | "heartbeat_macros" => {
            let renewed = guard.studio.heartbeat_macros(owner_id);
            response(
                request.request_id,
                serde_json::json!({ "renewed": renewed, "lease_seconds": macro_lease().as_secs() }),
            )
        }
        "TestGamepadRumble" | "test_gamepad_rumble" => {
            let Some(params) = request.params else {
                return error_response(request.request_id, "invalid_params", "missing device_id");
            };
            let device_id = params
                .get("device_id")
                .or_else(|| params.get("id"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            let Some(device) = guard.device(device_id).cloned() else {
                return error_response(request.request_id, "not_found", "gamepad not found");
            };
            let strong = params
                .get("strong")
                .and_then(serde_json::Value::as_u64)
                .unwrap_or(0x9000)
                .min(0xffff) as u16;
            let weak = params
                .get("weak")
                .and_then(serde_json::Value::as_u64)
                .unwrap_or(0x6000)
                .min(0xffff) as u16;
            let duration_ms = params
                .get("duration_ms")
                .and_then(serde_json::Value::as_u64)
                .unwrap_or(450)
                .clamp(100, 2000) as u16;
            drop(guard);
            match input::test_rumble(&device, strong, weak, duration_ms) {
                Ok(result) => response(request.request_id, result),
                Err(error) => {
                    let code = match error.kind() {
                        std::io::ErrorKind::PermissionDenied => "permission_denied",
                        std::io::ErrorKind::Unsupported => "not_supported",
                        std::io::ErrorKind::InvalidInput => "invalid_params",
                        _ => "rumble_error",
                    };
                    error_response(request.request_id, code, &error.to_string())
                }
            }
        }
        "GetMacroStatus" | "get_macro_status" => response(
            request.request_id,
            serde_json::json!({ "macros": guard.studio.macro_status() }),
        ),
        "ValidateMacro" | "validate_macro" => {
            let Some(params) = request.params else {
                return error_response(request.request_id, "invalid_params", "missing macro JSON");
            };
            match serde_json::from_value::<macro_engine::MacroDefinition>(params) {
                Ok(def) => match input_studio::validate_macro_runtime(&def) {
                    Ok(()) => response(
                        request.request_id,
                        serde_json::json!({
                            "valid": true,
                            "name": def.name,
                            "unclosed_holds": def.unclosed_holds(),
                        }),
                    ),
                    Err(msg) => error_response(request.request_id, "invalid_macro", &msg),
                },
                Err(err) => error_response(request.request_id, "invalid_macro", &err.to_string()),
            }
        }
        "ValidateRemap" | "validate_remap" => {
            let rules_val = request
                .params
                .as_ref()
                .and_then(|p| p.get("rules"))
                .cloned()
                .unwrap_or(serde_json::json!([]));
            match serde_json::from_value::<Vec<remapping_engine::RemapRule>>(rules_val) {
                Ok(rules) => match input_studio::validate_remap_runtime(&rules) {
                    Ok(()) => response(
                        request.request_id,
                        serde_json::json!({"valid": true, "rule_count": rules.len()}),
                    ),
                    Err(msg) => error_response(request.request_id, "invalid_remap", &msg),
                },
                Err(err) => error_response(request.request_id, "invalid_remap", &err.to_string()),
            }
        }
        "GetDrivers" | "get_drivers" => response(
            request.request_id,
            serde_json::json!({
                "drivers": guard.driver_registry.infos(),
                "errors": guard.driver_registry.load_errors(),
            }),
        ),
        "GetEvents" | "get_events" => {
            let limit = request
                .params
                .as_ref()
                .and_then(|params| params.get("limit"))
                .and_then(serde_json::Value::as_u64)
                .unwrap_or(50)
                .clamp(1, MAX_EVENT_HISTORY as u64) as usize;
            let events: Vec<_> = guard.events.iter().rev().take(limit).cloned().collect();
            response(
                request.request_id,
                serde_json::json!({
                    "events": events,
                    "total_buffered": guard.events.len(),
                }),
            )
        }
        "GetDiagnostics" | "get_diagnostics" => {
            let connected_count = guard.devices.values().filter(|d| d.connected).count();
            let hid_count = guard
                .devices
                .values()
                .filter(|d| d.connected && d.nodes.iter().any(|n| n.starts_with("/dev/hidraw")))
                .count();
            let input_count = guard
                .devices
                .values()
                .filter(|d| {
                    d.connected && d.nodes.iter().any(|n| n.starts_with("/dev/input/event"))
                })
                .count();
            response(
                request.request_id,
                serde_json::json!({
                    "daemon": "pericored",
                    "version": "0.1.0",
                    "api": "0.2",
                    "socket": socket_path(),
                    "device_count": connected_count,
                    "hid_device_count": hid_count,
                    "input_device_count": input_count,
                    "drivers": guard.driver_registry.infos(),
                    "driver_errors": guard.driver_registry.load_errors(),
                    "recent_events": guard.events.len(),
                }),
            )
        }
        "GetState" | "get_state" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|params| params.get("id"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            match guard.device(device_id) {
                Some(device) => response(
                    request.request_id,
                    serde_json::json!({"connection": device.connection, "battery": device.battery, "capabilities": device.capabilities}),
                ),
                None => error_response(request.request_id, "not_found", "device not found"),
            }
        }
        "GetHidInterfaces" | "get_hid_interfaces" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|params| params.get("id"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            match guard.device(device_id) {
                Some(device) => response(
                    request.request_id,
                    serde_json::json!({"interfaces": device.hid_interfaces, "safety": "read-only"}),
                ),
                None => error_response(request.request_id, "not_found", "device not found"),
            }
        }
        "GetInputCapabilities" | "get_input_capabilities" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|params| params.get("id").or_else(|| params.get("device_id")))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            match guard.device(device_id) {
                Some(device) => response(request.request_id, input::capabilities(device)),
                None => error_response(request.request_id, "not_found", "device not found"),
            }
        }
        "StopInputTest" | "stop_input_test" => {
            let session_id = request
                .params
                .as_ref()
                .and_then(|params| params.get("session_id"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            let stopped = sessions
                .lock()
                .ok()
                .and_then(|mut active| active.remove(session_id))
                .map(|flag| {
                    flag.store(true, Ordering::Relaxed);
                    true
                })
                .unwrap_or(false);
            response(
                request.request_id,
                serde_json::json!({
                    "session_id": session_id,
                    "stopped": stopped,
                }),
            )
        }
        "ReloadDrivers" | "reload_drivers" => {
            guard.reload_drivers();
            response(
                request.request_id,
                serde_json::json!({"drivers": guard.driver_registry.names()}),
            )
        }
        "Inspect" | "inspect" => {
            let device_id = request
                .params
                .as_ref()
                .and_then(|params| params.get("id"))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            match guard.device(device_id) {
                Some(device) => {
                    let usage = device
                        .hid
                        .as_ref()
                        .and_then(|descriptor| descriptor.collections.first())
                        .and_then(|collection| collection.usage);
                    let fingerprint = serde_json::json!({
                        "descriptor_sha256": device.hid.as_ref().map(|item| &item.descriptor_sha256),
                        "interface": device.hid_interfaces.first().and_then(|item| item.interface_number.as_ref()),
                        "pid": device.product_id,
                        "serial": device.serial,
                        "usage": usage.map(|item| format!("0x{:04x}", item.id)),
                        "usage_page": usage.map(|item| format!("0x{:04x}", item.page)),
                        "vid": device.vendor_id,
                    });
                    response(
                        request.request_id,
                        serde_json::json!({
                            "device": device,
                            "hid": {
                                "descriptor": device.hid,
                                "fingerprint": fingerprint,
                                "nodes": device.nodes,
                                "writable_protocol": "unknown",
                            },
                            "safety": "read-only",
                        }),
                    )
                }
                None => error_response(request.request_id, "not_found", "device not found"),
            }
        }
        "SetProperty" | "set_property" | "ApplyProfile" | "apply_profile" => error_response(
            request.request_id,
            "unsupported_capability",
            "no writable driver is registered for this device",
        ),
        _ => error_response(request.request_id, "unknown_method", "unknown method"),
    }
}

fn handle_monitor_request(request: Request, registry: &SharedRegistry) -> serde_json::Value {
    let device_id = request
        .params
        .as_ref()
        .and_then(|params| params.get("id"))
        .and_then(serde_json::Value::as_str)
        .unwrap_or_default();
    let device = match registry.lock() {
        Ok(guard) => guard.device(device_id).cloned(),
        Err(_) => {
            return error_response(
                request.request_id,
                "registry_unavailable",
                "registry unavailable",
            )
        }
    };
    let Some(device) = device else {
        return error_response(request.request_id, "not_found", "device not found");
    };
    let all = matches!(request.method.as_str(), "MonitorHidAll" | "monitor_hid_all");
    match monitor::capture(&device, request.params.as_ref(), all) {
        Ok(result) => response(request.request_id, result),
        Err(error) => error_response(request.request_id, "hid_unavailable", &error),
    }
}

fn serve_client(
    mut stream: UnixStream,
    registry: SharedRegistry,
    sessions: InputSessions,
) -> Result<()> {
    configure_client_stream(&stream)?;
    let owner_id = client_owner_id(&stream)?;
    let mut reader = BufReader::new(stream.try_clone()?);
    while let Some(line) = read_ipc_line(&mut reader)? {
        if line.len() as u64 > MAX_IPC_REQUEST_BYTES {
            let result = error_response(None, "request_too_large", "IPC request exceeds 256 KiB");
            writeln!(stream, "{}", serde_json::to_string(&result)?)?;
            stream.flush()?;
            break;
        }
        let request = match serde_json::from_slice::<Request>(&line) {
            Ok(request) => request,
            Err(error) => {
                let result = error_response(
                    None,
                    "invalid_request",
                    &format!("invalid request: {error}"),
                );
                writeln!(stream, "{}", serde_json::to_string(&result)?)?;
                stream.flush()?;
                continue;
            }
        };
        let Request {
            method,
            request_id,
            params,
        } = &request;
        if matches!(method.as_str(), "StartInputTest" | "start_input_test") {
            let device_id = params
                .as_ref()
                .and_then(|value| value.get("id").or_else(|| value.get("device_id")))
                .and_then(serde_json::Value::as_str)
                .unwrap_or_default();
            let device = registry
                .lock()
                .ok()
                .and_then(|guard| guard.device(device_id).cloned());
            let Some(device) = device else {
                let result = error_response(request_id.clone(), "not_found", "device not found");
                writeln!(stream, "{}", serde_json::to_string(&result)?)?;
                stream.flush()?;
                continue;
            };
            if !device.external
                && device.class != DeviceClass::Keyboard
                && !device.classes.contains(&DeviceClass::Keyboard)
            {
                let result = error_response(
                    request_id.clone(),
                    "not_external",
                    "input tests are restricted to external peripherals or internal keyboards",
                );
                writeln!(stream, "{}", serde_json::to_string(&result)?)?;
                stream.flush()?;
                continue;
            }
            let session_id = request_id
                .clone()
                .unwrap_or_else(|| format!("input-{}", std::process::id()));
            let stop = Arc::new(AtomicBool::new(false));
            if let Ok(mut active) = sessions.lock() {
                if let Some(previous) = active.insert(session_id.clone(), Arc::clone(&stop)) {
                    previous.store(true, Ordering::Relaxed);
                }
            }
            let result = response(
                request_id.clone(),
                serde_json::json!({
                    "session_id": session_id,
                    "capabilities": input::capabilities(&device),
                    "safety": "read-only",
                }),
            );
            writeln!(stream, "{}", serde_json::to_string(&result)?)?;
            stream.flush()?;
            let stream_result = input::stream_events(&device, &mut stream, &stop);
            if let Ok(mut active) = sessions.lock() {
                active.remove(&session_id);
            }
            stream_result?;
            break;
        }
        let result = handle_request_for_client(request, &registry, &sessions, &owner_id);
        writeln!(stream, "{}", serde_json::to_string(&result)?)?;
        stream.flush()?;
    }
    Ok(())
}

fn client_owner_id(stream: &UnixStream) -> std::io::Result<String> {
    let mut credentials: libc::ucred = unsafe { std::mem::zeroed() };
    let mut length = std::mem::size_of::<libc::ucred>() as libc::socklen_t;
    // SAFETY: credentials and length are valid writable buffers for SO_PEERCRED.
    let result = unsafe {
        libc::getsockopt(
            stream.as_raw_fd(),
            libc::SOL_SOCKET,
            libc::SO_PEERCRED,
            (&mut credentials as *mut libc::ucred).cast(),
            &mut length,
        )
    };
    if result < 0 {
        return Err(std::io::Error::last_os_error());
    }
    Ok(format!("uid:{}:pid:{}", credentials.uid, credentials.pid))
}

fn remap_lease() -> Duration {
    let seconds = env::var("PERIPHX_REMAP_LEASE_SECONDS")
        .ok()
        .and_then(|value| value.parse::<u64>().ok())
        .unwrap_or(REMAP_LEASE_DEFAULT.as_secs())
        .clamp(5, 120);
    Duration::from_secs(seconds)
}

fn macro_lease() -> Duration {
    let seconds = env::var("PERIPHX_MACRO_LEASE_SECONDS")
        .ok()
        .and_then(|value| value.parse::<u64>().ok())
        .unwrap_or(MACRO_LEASE_DEFAULT.as_secs())
        .clamp(5, 120);
    Duration::from_secs(seconds)
}

fn configure_client_stream(stream: &UnixStream) -> std::io::Result<()> {
    stream.set_read_timeout(Some(IPC_IDLE_TIMEOUT))?;
    stream.set_write_timeout(Some(IPC_IDLE_TIMEOUT))
}

fn start_ipc_server(registry: SharedRegistry) -> Result<()> {
    let path = socket_path();
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let _ = fs::remove_file(&path);
    let listener = UnixListener::bind(&path)?;
    fs::set_permissions(&path, fs::Permissions::from_mode(0o600))?;
    eprintln!("pericored IPC: {}", path.display());
    let sessions: InputSessions = Arc::new(Mutex::new(BTreeMap::new()));
    let active_clients = Arc::new(AtomicUsize::new(0));
    thread::spawn(move || {
        for stream in listener.incoming() {
            match stream {
                Ok(mut stream) => {
                    let current = active_clients.load(Ordering::Relaxed);
                    if current >= MAX_IPC_CLIENTS {
                        let error = error_response(
                            None,
                            "too_many_clients",
                            "maximum concurrent IPC clients reached",
                        );
                        let _ = writeln!(stream, "{}", error);
                        let _ = stream.flush();
                        continue;
                    }
                    active_clients.fetch_add(1, Ordering::Relaxed);
                    let guard = ActiveClientGuard(Arc::clone(&active_clients));
                    let registry = Arc::clone(&registry);
                    let sessions = Arc::clone(&sessions);
                    thread::spawn(move || {
                        let _guard = guard;
                        let _ = serve_client(stream, registry, sessions);
                    });
                }
                Err(error) => eprintln!("pericored IPC error: {error}"),
            }
        }
    });
    Ok(())
}

fn initial_scan(registry: &mut DeviceRegistry) -> Result<()> {
    for subsystem in ["input", "hidraw", "drm", "pci"] {
        let mut enumerator = Enumerator::new()?;
        enumerator.match_subsystem(subsystem)?;
        for device in enumerator.scan_devices()? {
            if let Some(record) = record_from_device(&device) {
                registry.add(record);
            }
        }
    }
    Ok(())
}

fn main() -> Result<()> {
    let mut initial_registry = DeviceRegistry::default();
    let mut monitor_builder = MonitorBuilder::new()?;
    for subsystem in ["input", "hidraw", "drm", "pci"] {
        monitor_builder = monitor_builder.match_subsystem(subsystem)?;
    }
    let monitor = monitor_builder.listen()?;
    initial_scan(&mut initial_registry)?;
    let registry = Arc::new(Mutex::new(initial_registry));
    start_ipc_server(Arc::clone(&registry))?;
    if let Ok(registry) = registry.lock() {
        println!(
            "{}",
            serde_json::json!({
                "event": "daemon-started",
                "device_count": registry.devices.values().filter(|device| device.connected).count(),
                "drivers": registry.driver_registry.names(),
            })
        );
    }

    let mut poll_fd = libc::pollfd {
        fd: monitor.as_raw_fd(),
        events: libc::POLLIN,
        revents: 0,
    };
    loop {
        // SAFETY: poll_fd points to a valid initialized pollfd for the udev monitor socket.
        let ready = unsafe { libc::poll(&mut poll_fd, 1, 500) };
        if let Ok(mut current) = registry.lock() {
            for id in current.studio.expire_orphan_remappings(remap_lease()) {
                eprintln!("pericored remapping lease expired; stopped session for {id}");
            }
            for name in current.studio.expire_orphan_macros(macro_lease()) {
                eprintln!("pericored macro owner lease expired; stopped session for {name}");
            }
        }
        if ready < 0 {
            continue;
        }
        if ready == 0 {
            continue;
        }
        for event in monitor.iter() {
            let action = event
                .action()
                .and_then(|value| value.to_str())
                .unwrap_or("change");
            let event_syspath = event.syspath().to_string_lossy().into_owned();
            let mut affected_id = None;
            match event.event_type() {
                EventType::Add | EventType::Bind | EventType::Change => {
                    if let Some(record) = record_from_device(&event) {
                        affected_id = Some(record.id.clone());
                        if let Ok(mut registry) = registry.lock() {
                            registry.add(record);
                            registry.record_event(
                                action,
                                event_syspath.clone(),
                                affected_id.clone(),
                            );
                        }
                    }
                }
                EventType::Remove | EventType::Unbind => {
                    if let Ok(mut registry) = registry.lock() {
                        affected_id = registry.remove(&event);
                        if let Some(id) = affected_id.as_deref() {
                            if registry.device(id).is_none() {
                                registry.studio.stop_remapping(id);
                            }
                        }
                        registry.record_event(action, event_syspath.clone(), affected_id.clone());
                    }
                }
                _ => {}
            }
            println!(
                "{}",
                serde_json::json!({
                    "event": "device-change",
                    "action": action,
                    "syspath": event_syspath,
                    "device_id": affected_id,
                })
            );
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn record(class: DeviceClass, name: &str, node: &str) -> DeviceRecord {
        DeviceRecord {
            id: "usb:1234:5678:serial".to_string(),
            class: class.clone(),
            classes: vec![class],
            name: name.to_string(),
            manufacturer: None,
            vendor_id: Some("1234".to_string()),
            product_id: Some("5678".to_string()),
            serial: Some("serial".to_string()),
            connected: true,
            nodes: vec![node.to_string()],
            syspath: "/sys/test/device".to_string(),
            connection: "usb".to_string(),
            external: true,
            driver: String::new(),
            capabilities: Vec::new(),
            battery: BatteryState {
                percent: None,
                charging: None,
                low: None,
            },
            hid: None,
            hid_interfaces: Vec::new(),
        }
    }

    #[test]
    fn physical_nodes_merge_without_losing_specific_class() {
        let mut registry = DeviceRegistry::default();
        registry.add(record(
            DeviceClass::Keyboard,
            "External Keyboard",
            "/dev/input/event9",
        ));
        registry.add(record(DeviceClass::Hid, "hidraw", "/dev/hidraw4"));

        let device = registry.devices.values().next().unwrap();
        assert_eq!(registry.devices.len(), 1);
        assert_eq!(device.class, DeviceClass::Keyboard);
        assert_eq!(device.name, "External Keyboard");
        assert_eq!(device.driver, "generic-hid");
        assert_eq!(device.nodes, vec!["/dev/hidraw4", "/dev/input/event9"]);
        assert!(device
            .capabilities
            .contains(&"keyboard.buttons".to_string()));
        assert!(!device
            .capabilities
            .iter()
            .any(|item| item.ends_with(".write")));
    }

    #[test]
    fn touchpad_interface_promotes_mouse_identity() {
        let mut existing = record(DeviceClass::Mouse, "Composite Mouse", "/dev/input/event1");
        let incoming = record(
            DeviceClass::Touchpad,
            "Composite Touchpad",
            "/dev/input/event2",
        );
        merge_record(&mut existing, incoming);
        assert_eq!(existing.class, DeviceClass::Touchpad);
        assert_eq!(existing.name, "Composite Touchpad");
        assert!(existing.classes.contains(&DeviceClass::Mouse));
        assert!(existing.classes.contains(&DeviceClass::Touchpad));
    }

    #[test]
    fn ipc_reader_never_buffers_more_than_the_limit() {
        let source = vec![b'a'; MAX_IPC_REQUEST_BYTES as usize + 10_000];
        let mut reader = std::io::Cursor::new(source);
        let line = read_ipc_line(&mut reader).unwrap().unwrap();
        assert_eq!(line.len() as u64, MAX_IPC_REQUEST_BYTES + 1);
    }

    #[test]
    fn ipc_clients_have_bounded_idle_time() {
        let (stream, _peer) = UnixStream::pair().unwrap();
        configure_client_stream(&stream).unwrap();
        assert_eq!(stream.read_timeout().unwrap(), Some(IPC_IDLE_TIMEOUT));
        assert_eq!(stream.write_timeout().unwrap(), Some(IPC_IDLE_TIMEOUT));
    }

    #[test]
    fn remove_node_cleans_stale_interfaces_and_reapplies_driver() {
        let mut registry = DeviceRegistry::default();
        let keyboard = record(DeviceClass::Keyboard, "Ext Keyboard", "/dev/input/event9");
        let mut hid_rec = record(DeviceClass::Hid, "hidraw", "/dev/hidraw4");
        hid_rec.hid = Some(hid::parse_descriptor(&[0x05, 0x01, 0x09, 0x06]));
        hid_rec.hid_interfaces.push(hid::HidInterface {
            id: "iface-4".to_string(),
            name: "hidraw4".to_string(),
            kernel_name: "hid4".to_string(),
            interface_number: Some("00".to_string()),
            vendor_id: Some("1234".to_string()),
            product_id: Some("5678".to_string()),
            nodes: vec!["/dev/hidraw4".to_string()],
            role: "keyboard".to_string(),
            risk: "standard-read-only".to_string(),
            candidate: false,
            descriptor_size: 4,
            descriptor_sha256: "0".repeat(64),
            usage_pages: Vec::new(),
            collections: Vec::new(),
            reports: Vec::new(),
        });
        registry.add(keyboard);
        registry.add(hid_rec);
        assert_eq!(
            registry.device("usb:1234:5678:serial").unwrap().driver,
            "generic-hid"
        );

        registry.remove_node("/dev/hidraw4");
        let remaining = registry.device("usb:1234:5678:serial").unwrap();
        assert_eq!(remaining.driver, "generic-input");
        assert!(remaining.hid.is_none());
        assert!(remaining.hid_interfaces.is_empty());

        registry.remove_node("/dev/input/event9");
        assert!(registry.device("usb:1234:5678:serial").is_none());
    }

    #[test]
    fn event_history_buffer_is_bounded() {
        let mut registry = DeviceRegistry::default();
        for index in 0..(MAX_EVENT_HISTORY + 25) {
            registry.record_event("add", format!("/sys/dev/{index}"), None);
        }
        assert_eq!(registry.events.len(), MAX_EVENT_HISTORY);
    }

    #[test]
    fn ipc_capabilities_do_not_advertise_unsupported_methods() {
        let registry = Arc::new(Mutex::new(DeviceRegistry::default()));
        let sessions = Arc::new(Mutex::new(BTreeMap::new()));
        let version = handle_request(
            Request {
                method: "version".into(),
                request_id: None,
                params: None,
            },
            &registry,
            &sessions,
        );
        assert_eq!(version["result"]["api"], "0.3");
        let result = handle_request(
            Request {
                method: "get_capabilities".into(),
                request_id: None,
                params: None,
            },
            &registry,
            &sessions,
        );
        let supported = result["result"]["supported"].as_array().unwrap();
        let names = supported
            .iter()
            .filter_map(serde_json::Value::as_str)
            .collect::<Vec<_>>();
        assert!(names.contains(&"heartbeat_input_remappings"));
        assert!(names.contains(&"run_macro"));
        assert!(names.contains(&"heartbeat_macros"));
        assert!(!names.contains(&"set_property"));
        assert!(!names.contains(&"apply_profile"));

        let unsupported = handle_request(
            Request {
                method: "set_property".into(),
                request_id: None,
                params: None,
            },
            &registry,
            &sessions,
        );
        assert_eq!(unsupported["ok"], false);
        assert_eq!(unsupported["error"]["code"], "unsupported_capability");
    }

    #[test]
    fn ipc_owner_identity_comes_from_kernel_peer_credentials() {
        let (_client, server) = UnixStream::pair().unwrap();
        let owner = client_owner_id(&server).unwrap();
        assert!(owner.contains(&format!("uid:{}", unsafe { libc::getuid() })));
        assert!(owner.contains(&format!("pid:{}", std::process::id())));
    }

    #[test]
    fn ipc_refuses_remap_and_macro_sessions_for_internal_devices() {
        let mut internal = record(
            DeviceClass::Keyboard,
            "Internal Keyboard",
            "/dev/input/event9",
        );
        internal.external = false;
        let mut device_registry = DeviceRegistry::default();
        device_registry.add(internal);
        let registry = Arc::new(Mutex::new(device_registry));
        let sessions = Arc::new(Mutex::new(BTreeMap::new()));
        let remap = handle_request(
            Request {
                method: "start_input_remapping".into(),
                request_id: None,
                params: Some(
                    serde_json::json!({ "device_id": "usb:1234:5678:serial", "rules": [] }),
                ),
            },
            &registry,
            &sessions,
        );
        assert_eq!(remap["error"]["code"], "not_external");
        let macro_start = handle_request(
            Request {
                method: "start_macro".into(),
                request_id: None,
                params: Some(
                    serde_json::json!({ "device_id": "usb:1234:5678:serial", "definition": {} }),
                ),
            },
            &registry,
            &sessions,
        );
        // Internal keyboards are now allowed past the external check; an empty definition fails validation.
        assert_eq!(macro_start["error"]["code"], "invalid_macro");

        let manual_run = handle_request(
            Request {
                method: "run_macro".into(),
                request_id: None,
                params: Some(serde_json::json!({
                    "definition": {
                        "schema_version": 1,
                        "name": "Unsafe hold",
                        "device_type": "keyboard",
                        "trigger": { "type": "manual" },
                        "actions": [{ "type": "key_down", "key": "KEY_LEFTCTRL" }],
                        "repeat": 1,
                        "enabled": true
                    }
                })),
            },
            &registry,
            &sessions,
        );
        assert_eq!(manual_run["error"]["code"], "unclosed_hold");
    }

    #[test]
    fn reads_power_supply_battery_state() {
        let dir = env::temp_dir().join(format!("pericored-bat-test-{}", std::process::id()));
        let supply = dir.join("hidpp_battery_0");
        fs::create_dir_all(&supply).unwrap();
        fs::write(supply.join("capacity"), "85\n").unwrap();
        fs::write(supply.join("status"), "Discharging\n").unwrap();
        fs::write(supply.join("capacity_level"), "High\n").unwrap();
        let battery = read_battery_from_dir(&dir).unwrap();
        assert_eq!(battery.percent, Some(85));
        assert_eq!(battery.charging, Some(false));
        assert_eq!(battery.low, Some(false));
        let _ = fs::remove_dir_all(&dir);
    }
}
