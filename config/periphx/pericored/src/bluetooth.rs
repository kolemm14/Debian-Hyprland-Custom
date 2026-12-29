//! Native Rust BlueZ D-Bus integration via `zbus::blocking`.
//!
//! Queries `org.freedesktop.DBus.ObjectManager.GetManagedObjects` on `org.bluez`
//! to discover adapters (`Adapter1`), devices (`Device1`), and exposed battery
//! percentages (`Battery1`). Never shells out to `bluetoothctl`, never performs
//! automatic pairing or continuous scanning, and never fabricates `0%`.

use crate::battery_engine::{
    BatteryConfidence, BatteryReading, BatteryScope, BatterySource, BatteryStatus,
};
use serde::Serialize;
use std::collections::HashMap;
use std::time::{SystemTime, UNIX_EPOCH};
use zbus::blocking::Connection;
use zbus::zvariant::{OwnedObjectPath, OwnedValue};

const BLUEZ_DEST: &str = "org.bluez";
const OBJ_MANAGER_IFACE: &str = "org.freedesktop.DBus.ObjectManager";
const ADAPTER_IFACE: &str = "org.bluez.Adapter1";
const DEVICE_IFACE: &str = "org.bluez.Device1";
const BATTERY_IFACE: &str = "org.bluez.Battery1";

type ManagedObjects = HashMap<OwnedObjectPath, HashMap<String, HashMap<String, OwnedValue>>>;

#[derive(Debug, Clone, Serialize)]
pub struct BluetoothAdapter {
    pub path: String,
    pub address: String,
    pub name: String,
    pub powered: bool,
    pub discovering: bool,
    pub pairable: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct BluetoothDevice {
    pub path: String,
    pub address: String,
    pub name: String,
    pub adapter: String,
    pub paired: bool,
    pub trusted: bool,
    pub connected: bool,
    pub icon: String,
    pub modalias: Option<String>,
    pub uuids: Vec<String>,
    pub battery_percent: Option<u8>,
    pub battery_exposed: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct BluetoothSnapshot {
    pub available: bool,
    pub backend: &'static str,
    pub adapters: Vec<BluetoothAdapter>,
    pub devices: Vec<BluetoothDevice>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

fn now_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis()
}

fn get_string(props: &HashMap<String, OwnedValue>, key: &str) -> Option<String> {
    let val = props.get(key)?;
    val.downcast_ref::<zbus::zvariant::Str<'_>>()
        .ok()
        .map(|s| s.to_string())
        .or_else(|| {
            val.downcast_ref::<zbus::zvariant::ObjectPath<'_>>()
                .ok()
                .map(|p| p.to_string())
        })
        .filter(|s| !s.is_empty())
}

fn get_bool(props: &HashMap<String, OwnedValue>, key: &str) -> bool {
    props
        .get(key)
        .and_then(|v| v.downcast_ref::<bool>().ok())
        .unwrap_or(false)
}

fn get_u8(props: &HashMap<String, OwnedValue>, key: &str) -> Option<u8> {
    let val = props.get(key)?;
    val.downcast_ref::<u8>().ok()
}

fn get_string_array(props: &HashMap<String, OwnedValue>, key: &str) -> Vec<String> {
    let Some(val) = props.get(key) else {
        return Vec::new();
    };
    Vec::<String>::try_from(val.clone()).unwrap_or_default()
}

/// Query BlueZ over the system D-Bus for adapters, devices, and Battery1 levels.
pub fn snapshot() -> BluetoothSnapshot {
    let connection = match Connection::system() {
        Ok(conn) => conn,
        Err(err) => {
            return BluetoothSnapshot {
                available: false,
                backend: "zbus",
                adapters: Vec::new(),
                devices: Vec::new(),
                error: Some(format!("D-Bus system connection failed: {err}")),
            };
        }
    };

    let reply = match connection.call_method(
        Some(BLUEZ_DEST),
        "/",
        Some(OBJ_MANAGER_IFACE),
        "GetManagedObjects",
        &(),
    ) {
        Ok(msg) => msg,
        Err(err) => {
            return BluetoothSnapshot {
                available: false,
                backend: "zbus",
                adapters: Vec::new(),
                devices: Vec::new(),
                error: Some(format!("BlueZ GetManagedObjects failed: {err}")),
            };
        }
    };

    let objects: ManagedObjects = match reply.body().deserialize() {
        Ok(obj) => obj,
        Err(err) => {
            return BluetoothSnapshot {
                available: false,
                backend: "zbus",
                adapters: Vec::new(),
                devices: Vec::new(),
                error: Some(format!("BlueZ response decode failed: {err}")),
            };
        }
    };

    let mut adapters = Vec::new();
    let mut devices = Vec::new();

    for (path, ifaces) in objects {
        let path_str = path.to_string();
        if let Some(props) = ifaces.get(ADAPTER_IFACE) {
            adapters.push(BluetoothAdapter {
                path: path_str.clone(),
                address: get_string(props, "Address").unwrap_or_default(),
                name: get_string(props, "Alias")
                    .or_else(|| get_string(props, "Name"))
                    .unwrap_or_else(|| path_str.clone()),
                powered: get_bool(props, "Powered"),
                discovering: get_bool(props, "Discovering"),
                pairable: get_bool(props, "Pairable"),
            });
        }
        if let Some(props) = ifaces.get(DEVICE_IFACE) {
            let battery_iface = ifaces.get(BATTERY_IFACE);
            let battery_percent = battery_iface
                .and_then(|bp| get_u8(bp, "Percentage"))
                .filter(|p| *p <= 100);
            let address = get_string(props, "Address").unwrap_or_default();
            devices.push(BluetoothDevice {
                path: path_str,
                name: get_string(props, "Alias")
                    .or_else(|| get_string(props, "Name"))
                    .unwrap_or_else(|| address.clone()),
                address,
                adapter: get_string(props, "Adapter").unwrap_or_default(),
                paired: get_bool(props, "Paired"),
                trusted: get_bool(props, "Trusted"),
                connected: get_bool(props, "Connected"),
                icon: get_string(props, "Icon").unwrap_or_default(),
                modalias: get_string(props, "Modalias"),
                uuids: get_string_array(props, "UUIDs"),
                battery_percent,
                battery_exposed: battery_iface.is_some(),
            });
        }
    }

    adapters.sort_by(|a, b| a.path.cmp(&b.path));
    devices.sort_by(|a, b| {
        b.connected
            .cmp(&a.connected)
            .then_with(|| b.paired.cmp(&a.paired))
            .then_with(|| a.name.to_lowercase().cmp(&b.name.to_lowercase()))
    });

    BluetoothSnapshot {
        available: true,
        backend: "zbus",
        adapters,
        devices,
        error: None,
    }
}

/// Convert BlueZ `Battery1` entries into common `BatteryReading` records.
/// Devices without `Battery1` or with invalid values are skipped (never `0%`).
pub fn battery_readings(snap: &BluetoothSnapshot) -> Vec<BatteryReading> {
    if !snap.available {
        return Vec::new();
    }
    let ts = now_ms();
    snap.devices
        .iter()
        .filter_map(|dev| {
            let pct = dev.battery_percent?;
            if pct > 100 {
                return None;
            }
            Some(BatteryReading {
                name: dev.name.clone(),
                scope: BatteryScope::Device,
                percentage: Some(pct),
                status: if dev.connected {
                    BatteryStatus::Discharging
                } else {
                    BatteryStatus::Unknown
                },
                source: BatterySource::BluezDbus,
                measurement_kind: crate::battery_engine::BatteryMeasurementKind::Measured,
                available: true,
                confidence: BatteryConfidence::High,
                last_updated_ms: ts,
                stale: !dev.connected,
                device_path: Some(dev.path.clone()),
                manufacturer: None,
                model: dev.modalias.clone(),
                error: None,
            })
        })
        .collect()
}

/// Normalize a MAC address for case-insensitive matching.
pub fn normalize_mac(mac: &str) -> String {
    mac.trim().to_ascii_uppercase()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn converts_only_valid_bluez_batteries_and_marks_disconnected_stale() {
        let snap = BluetoothSnapshot {
            available: true,
            backend: "zbus",
            adapters: Vec::new(),
            devices: vec![
                BluetoothDevice {
                    path: "/org/bluez/hci0/dev_AA".into(),
                    address: "AA:BB:CC:DD:EE:01".into(),
                    name: "BT Mouse".into(),
                    adapter: "/org/bluez/hci0".into(),
                    paired: true,
                    trusted: true,
                    connected: true,
                    icon: "input-mouse".into(),
                    modalias: None,
                    uuids: Vec::new(),
                    battery_percent: Some(67),
                    battery_exposed: true,
                },
                BluetoothDevice {
                    path: "/org/bluez/hci0/dev_BB".into(),
                    address: "AA:BB:CC:DD:EE:02".into(),
                    name: "Old Pad".into(),
                    adapter: "/org/bluez/hci0".into(),
                    paired: true,
                    trusted: true,
                    connected: false,
                    icon: "input-gaming".into(),
                    modalias: None,
                    uuids: Vec::new(),
                    battery_percent: Some(40),
                    battery_exposed: true,
                },
                BluetoothDevice {
                    path: "/org/bluez/hci0/dev_CC".into(),
                    address: "AA:BB:CC:DD:EE:03".into(),
                    name: "No Battery".into(),
                    adapter: "/org/bluez/hci0".into(),
                    paired: true,
                    trusted: false,
                    connected: true,
                    icon: "input-keyboard".into(),
                    modalias: None,
                    uuids: Vec::new(),
                    battery_percent: None,
                    battery_exposed: false,
                },
            ],
            error: None,
        };
        let readings = battery_readings(&snap);
        assert_eq!(readings.len(), 2);
        assert_eq!(readings[0].percentage, Some(67));
        assert_eq!(readings[0].source, BatterySource::BluezDbus);
        assert!(!readings[0].stale);
        assert_eq!(readings[1].percentage, Some(40));
        assert!(readings[1].stale);
    }

    #[test]
    fn normalizes_mac_case() {
        assert_eq!(normalize_mac(" 98:b6:4c:2a:25:c4 "), "98:B6:4C:2A:25:C4");
    }
}
