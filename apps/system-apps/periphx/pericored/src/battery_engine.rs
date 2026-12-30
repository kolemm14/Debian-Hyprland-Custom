//! Multi-source battery detection engine for PeriphX.
//!
//! Strictly separates system batteries (e.g. laptop `BAT0`) from peripheral
//! batteries (`hidpp_battery_*`, `ps-controller-battery-*`, BlueZ `Battery1`).
//! Never fabricates `0%` when a battery reading is absent or invalid.

use serde::Serialize;
use std::collections::{BTreeMap, VecDeque};
use std::fs;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

pub const DEFAULT_POWER_SUPPLY_ROOT: &str = "/sys/class/power_supply";
pub const STALE_AFTER_MS: u128 = 5 * 60 * 1000;
pub const DEFAULT_MIN_REFRESH_MS: u128 = 15_000;
pub const MAX_HISTORY_POINTS: usize = 32;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BatteryStatus {
    Charging,
    Discharging,
    Full,
    NotCharging,
    Unknown,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BatterySource {
    PowerSupply,
    BluezDbus,
    HidReport,
    None,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BatteryConfidence {
    High,
    Medium,
    Low,
    None,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BatteryScope {
    System,
    Device,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum BatteryMeasurementKind {
    Measured,
    Estimated,
    Unknown,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct BatteryReading {
    pub name: String,
    pub scope: BatteryScope,
    pub percentage: Option<u8>,
    pub status: BatteryStatus,
    pub source: BatterySource,
    pub measurement_kind: BatteryMeasurementKind,
    pub available: bool,
    pub confidence: BatteryConfidence,
    pub last_updated_ms: u128,
    pub stale: bool,
    pub device_path: Option<String>,
    pub manufacturer: Option<String>,
    pub model: Option<String>,
    #[serde(skip_serializing_if = "Option::is_none")]
    pub error: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct HidBatteryField {
    pub report_type: &'static str,
    pub report_id: Option<u8>,
    pub usage_page: u16,
    pub usage_id: u16,
    pub bit_size: u32,
    pub report_count: u32,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct BatteryHistoryPoint {
    pub timestamp_ms: u128,
    pub percentage: Option<u8>,
    pub status: BatteryStatus,
}

/// Throttled, event-friendly cache for battery snapshots and bounded history.
pub struct BatteryManager {
    min_refresh_ms: u128,
    last_refresh_ms: Option<u128>,
    cached: Option<BatterySnapshot>,
    history: BTreeMap<String, VecDeque<BatteryHistoryPoint>>,
}

impl BatteryManager {
    pub fn new(min_refresh_ms: u128) -> Self {
        Self {
            min_refresh_ms,
            last_refresh_ms: None,
            cached: None,
            history: BTreeMap::new(),
        }
    }

    pub fn refresh_with<F>(&mut self, force: bool, collect: F) -> BatterySnapshot
    where
        F: FnOnce() -> BatterySnapshot,
    {
        self.refresh_at(now_ms(), force, collect)
    }

    pub fn refresh_at<F>(&mut self, current_ms: u128, force: bool, collect: F) -> BatterySnapshot
    where
        F: FnOnce() -> BatterySnapshot,
    {
        if !force {
            if let (Some(last), Some(snap)) = (self.last_refresh_ms, &self.cached) {
                if current_ms.saturating_sub(last) < self.min_refresh_ms {
                    return snap.clone();
                }
            }
        }
        let snap = collect();
        self.record_history(&snap, current_ms);
        self.last_refresh_ms = Some(current_ms);
        self.cached = Some(snap.clone());
        snap
    }

    fn record_history(&mut self, snap: &BatterySnapshot, ts_ms: u128) {
        for reading in snap.system.iter().chain(snap.devices.iter()) {
            let key = format!("{:?}:{}", reading.scope, reading.name);
            let ring = self.history.entry(key).or_default();
            if ring
                .back()
                .is_some_and(|p| p.percentage == reading.percentage && p.status == reading.status)
            {
                continue;
            }
            ring.push_back(BatteryHistoryPoint {
                timestamp_ms: ts_ms,
                percentage: reading.percentage,
                status: reading.status,
            });
            while ring.len() > MAX_HISTORY_POINTS {
                ring.pop_front();
            }
        }
    }

    pub fn history_for(&self, scope: BatteryScope, name: &str) -> Vec<BatteryHistoryPoint> {
        let key = format!("{scope:?}:{name}");
        self.history
            .get(&key)
            .map(|ring| ring.iter().cloned().collect())
            .unwrap_or_default()
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct BatterySnapshot {
    pub system: Vec<BatteryReading>,
    pub devices: Vec<BatteryReading>,
    pub total: usize,
}

fn now_ms() -> u128 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis()
}

fn read_trimmed(path: &Path) -> Option<String> {
    fs::read_to_string(path)
        .ok()
        .map(|s| s.trim().to_string())
        .filter(|s| !s.is_empty())
}

pub fn parse_capacity(raw: Option<&str>) -> Option<u8> {
    let val = raw?.trim().parse::<u8>().ok()?;
    (val <= 100).then_some(val)
}

pub fn parse_status(raw: Option<&str>) -> BatteryStatus {
    match raw.map(|s| s.trim().to_ascii_lowercase()).as_deref() {
        Some("charging") => BatteryStatus::Charging,
        Some("discharging") => BatteryStatus::Discharging,
        Some("full") => BatteryStatus::Full,
        Some("not charging") | Some("not_charging") => BatteryStatus::NotCharging,
        _ => BatteryStatus::Unknown,
    }
}

fn is_device_scope(name: &str, scope_attr: Option<&str>, device_path: Option<&str>) -> bool {
    if scope_attr.is_some_and(|s| s.eq_ignore_ascii_case("device")) {
        return true;
    }
    let lower_name = name.to_ascii_lowercase();
    if [
        "hidpp",
        "ps-controller",
        "gip",
        "sony",
        "wacom",
        "dualshock",
        "dualsense",
    ]
    .iter()
    .any(|tag| lower_name.contains(tag))
    {
        return true;
    }
    if let Some(path) = device_path {
        let lower_path = path.to_ascii_lowercase();
        if ["/usb", "/bluetooth", "/hid"]
            .iter()
            .any(|bus| lower_path.contains(bus))
        {
            return true;
        }
    }
    false
}

/// Scan a Linux `power_supply` directory into structured `BatteryReading` entries.
pub fn scan_power_supply(root: &Path) -> Vec<BatteryReading> {
    let Ok(entries) = fs::read_dir(root) else {
        return Vec::new();
    };
    let mut paths: Vec<_> = entries.flatten().map(|e| e.path()).collect();
    paths.sort();

    let ts = now_ms();
    let mut readings = Vec::new();
    for path in paths {
        let Some(name) = path
            .file_name()
            .and_then(|n| n.to_str())
            .map(str::to_string)
        else {
            continue;
        };
        let supply_type = read_trimmed(&path.join("type")).map(|s| s.to_ascii_lowercase());
        if supply_type.as_deref().is_some_and(|t| t != "battery") {
            continue;
        }
        let raw_capacity = read_trimmed(&path.join("capacity"));
        let raw_status = read_trimmed(&path.join("status"));
        let raw_scope = read_trimmed(&path.join("scope"));
        let percentage = parse_capacity(raw_capacity.as_deref());
        let status = parse_status(raw_status.as_deref());
        if percentage.is_none() && status == BatteryStatus::Unknown {
            continue;
        }
        let device_path = fs::canonicalize(path.join("device"))
            .ok()
            .map(|p| p.to_string_lossy().into_owned());
        let scope = if is_device_scope(&name, raw_scope.as_deref(), device_path.as_deref()) {
            BatteryScope::Device
        } else {
            BatteryScope::System
        };
        let confidence = if percentage.is_some() {
            BatteryConfidence::High
        } else {
            BatteryConfidence::Medium
        };
        readings.push(BatteryReading {
            name,
            scope,
            percentage,
            status,
            source: BatterySource::PowerSupply,
            measurement_kind: if percentage.is_some() {
                BatteryMeasurementKind::Measured
            } else {
                BatteryMeasurementKind::Unknown
            },
            available: true,
            confidence,
            last_updated_ms: ts,
            stale: false,
            device_path,
            manufacturer: read_trimmed(&path.join("manufacturer")),
            model: read_trimmed(&path.join("model_name")),
            error: None,
        });
    }
    readings
}

/// Produce a full snapshot separating system (laptop) and peripheral batteries.
pub fn snapshot(root: &Path) -> BatterySnapshot {
    let mut system = Vec::new();
    let mut devices = Vec::new();
    for reading in scan_power_supply(root) {
        match reading.scope {
            BatteryScope::System => system.push(reading),
            BatteryScope::Device => devices.push(reading),
        }
    }
    let total = system.len() + devices.len();
    BatterySnapshot {
        system,
        devices,
        total,
    }
}

/// Check if a battery reading has become stale.
pub fn is_stale(reading: &BatteryReading, current_ms: u128) -> bool {
    current_ms.saturating_sub(reading.last_updated_ms) > STALE_AFTER_MS
}

/// Read-only HID report descriptor scanner for standard battery usages:
/// - Usage Page `0x85` (Battery System)
/// - Usage Page `0x84` (Power Device)
/// - Usage Page `0x06` (Generic Device Controls) with Usage `0x20` (Battery Strength)
///
/// Never opens or writes to any device node.
pub fn scan_hid_descriptor_battery_fields(descriptor: &[u8]) -> Vec<HidBatteryField> {
    let mut fields = Vec::new();
    let mut i = 0usize;
    let mut usage_page: u16 = 0;
    let mut report_id: Option<u8> = None;
    let mut report_size: u32 = 0;
    let mut report_count: u32 = 0;
    let mut usages: Vec<u16> = Vec::new();

    while i < descriptor.len() {
        let prefix = descriptor[i];
        i += 1;
        if prefix == 0xFE {
            if i + 2 > descriptor.len() {
                break;
            }
            let len = descriptor[i] as usize;
            i = i.saturating_add(2 + len);
            continue;
        }
        let size_code = prefix & 0x03;
        let data_len = if size_code == 3 {
            4
        } else {
            size_code as usize
        };
        if i + data_len > descriptor.len() {
            break;
        }
        let data = &descriptor[i..i + data_len];
        i += data_len;
        let val = data
            .iter()
            .enumerate()
            .fold(0u32, |acc, (idx, b)| acc | ((*b as u32) << (idx * 8)));

        let item_type = (prefix >> 2) & 0x03;
        let item_tag = (prefix >> 4) & 0x0F;

        match (item_type, item_tag) {
            (1, 0x0) => usage_page = val as u16,
            (1, 0x7) => report_size = val,
            (1, 0x8) => report_id = Some(val as u8),
            (1, 0x9) => report_count = val,
            (2, 0x0) => usages.push(val as u16),
            (0, 0x8) | (0, 0x9) | (0, 0xB) => {
                let report_type = match item_tag {
                    0x8 => "input",
                    0x9 => "output",
                    _ => "feature",
                };
                for usage in &usages {
                    let is_battery = usage_page == 0x85
                        || usage_page == 0x84
                        || (usage_page == 0x06 && *usage == 0x20);
                    if is_battery {
                        fields.push(HidBatteryField {
                            report_type,
                            report_id,
                            usage_page,
                            usage_id: *usage,
                            bit_size: report_size,
                            report_count,
                        });
                    }
                }
                usages.clear();
            }
            (0, 0xA) | (0, 0xC) => usages.clear(),
            _ => {}
        }
    }
    fields
}

/// Read-only decoder for standard DualShock 3 / PS3-compatible Input Report `0x01` (49 bytes).
///
/// Maps the 5 discrete console battery steps (`0x00..=0x05`) and charging states (`0xEE`/`0xEF`)
/// without sending any unverified HID write (no `Feature Report 0xF4`).
/// Returns `BatteryConfidence::Low` for `0x00`/`0xEE` because clones may omit a voltage sensor.
pub fn decode_ds3_hid_report(
    report: &[u8],
) -> Option<(Option<u8>, BatteryStatus, BatteryConfidence)> {
    if report.len() != 49 || report[0] != 0x01 {
        return None;
    }
    match report[30] {
        0x05 => Some((
            Some(100),
            BatteryStatus::Discharging,
            BatteryConfidence::Medium,
        )),
        0x04 => Some((
            Some(80),
            BatteryStatus::Discharging,
            BatteryConfidence::Medium,
        )),
        0x03 => Some((
            Some(60),
            BatteryStatus::Discharging,
            BatteryConfidence::Medium,
        )),
        0x02 => Some((
            Some(40),
            BatteryStatus::Discharging,
            BatteryConfidence::Medium,
        )),
        0x01 => Some((
            Some(20),
            BatteryStatus::Discharging,
            BatteryConfidence::Medium,
        )),
        0x00 => Some((Some(0), BatteryStatus::Discharging, BatteryConfidence::Low)),
        0xEE => Some((None, BatteryStatus::Charging, BatteryConfidence::Low)),
        0xEF => Some((Some(100), BatteryStatus::Full, BatteryConfidence::Medium)),
        _ => None,
    }
}

/// Read-only decoder for DualShock 4 USB Input Report `0x01` (64 bytes, byte 30).
pub fn decode_ds4_usb_hid_report(
    report: &[u8],
) -> Option<(Option<u8>, BatteryStatus, BatteryConfidence)> {
    if report.len() != 64 || report[0] != 0x01 {
        return None;
    }
    let raw = report[30];
    let level = raw & 0x0F;
    let cable = (raw & 0x10) != 0;
    if level > 11 {
        return None;
    }
    if cable {
        let pct = (level.saturating_mul(10)).min(100);
        let status = if level >= 11 {
            BatteryStatus::Full
        } else {
            BatteryStatus::Charging
        };
        Some((Some(pct), status, BatteryConfidence::Medium))
    } else {
        let pct = (level.saturating_mul(10).saturating_add(5)).min(100);
        Some((
            Some(pct),
            BatteryStatus::Discharging,
            BatteryConfidence::Medium,
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn write_file(dir: &Path, name: &str, content: &str) {
        fs::write(dir.join(name), content).unwrap();
    }

    #[test]
    fn parses_capacity_and_rejects_out_of_range() {
        assert_eq!(parse_capacity(Some("0")), Some(0));
        assert_eq!(parse_capacity(Some("85\n")), Some(85));
        assert_eq!(parse_capacity(Some("100")), Some(100));
        assert_eq!(parse_capacity(Some("101")), None);
        assert_eq!(parse_capacity(Some("-5")), None);
        assert_eq!(parse_capacity(Some("abc")), None);
        assert_eq!(parse_capacity(None), None);
    }

    #[test]
    fn decodes_ds3_and_ds4_hid_battery_reports_read_only() {
        let mut ds3 = [0u8; 49];
        ds3[0] = 0x01;
        ds3[30] = 0x05;
        assert_eq!(
            decode_ds3_hid_report(&ds3),
            Some((
                Some(100),
                BatteryStatus::Discharging,
                BatteryConfidence::Medium
            ))
        );
        ds3[30] = 0x03;
        assert_eq!(
            decode_ds3_hid_report(&ds3),
            Some((
                Some(60),
                BatteryStatus::Discharging,
                BatteryConfidence::Medium
            ))
        );
        ds3[30] = 0x01;
        assert_eq!(
            decode_ds3_hid_report(&ds3),
            Some((
                Some(20),
                BatteryStatus::Discharging,
                BatteryConfidence::Medium
            ))
        );
        ds3[30] = 0xEE;
        assert_eq!(
            decode_ds3_hid_report(&ds3),
            Some((None, BatteryStatus::Charging, BatteryConfidence::Low))
        );
        ds3[30] = 0x42;
        assert_eq!(decode_ds3_hid_report(&ds3), None);
        assert_eq!(decode_ds3_hid_report(&[0x01; 16]), None);

        let mut ds4 = [0u8; 64];
        ds4[0] = 0x01;
        ds4[30] = 0x1a; // Real byte captured from user's DualShock 4 v2 (054c:09cc)
        assert_eq!(
            decode_ds4_usb_hid_report(&ds4),
            Some((
                Some(100),
                BatteryStatus::Charging,
                BatteryConfidence::Medium
            ))
        );
    }

    #[test]
    fn parses_battery_statuses() {
        assert_eq!(parse_status(Some("Charging")), BatteryStatus::Charging);
        assert_eq!(
            parse_status(Some("Discharging")),
            BatteryStatus::Discharging
        );
        assert_eq!(parse_status(Some("Full")), BatteryStatus::Full);
        assert_eq!(
            parse_status(Some("Not charging")),
            BatteryStatus::NotCharging
        );
        assert_eq!(parse_status(Some("weird")), BatteryStatus::Unknown);
    }

    #[test]
    fn separates_laptop_battery_from_peripheral_battery_and_ignores_invalid() {
        let dir = std::env::temp_dir().join(format!("pericored-bat-eng-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        let ac = dir.join("AC");
        let bat0 = dir.join("BAT0");
        let mouse = dir.join("hidpp_battery_0");
        let invalid = dir.join("hidpp_bad");
        fs::create_dir_all(&ac).unwrap();
        fs::create_dir_all(&bat0).unwrap();
        fs::create_dir_all(&mouse).unwrap();
        fs::create_dir_all(&invalid).unwrap();

        write_file(&ac, "type", "Mains\n");
        write_file(&bat0, "type", "Battery\n");
        write_file(&bat0, "capacity", "100\n");
        write_file(&bat0, "status", "Full\n");
        write_file(&mouse, "type", "Battery\n");
        write_file(&mouse, "scope", "Device\n");
        write_file(&mouse, "capacity", "42\n");
        write_file(&mouse, "status", "Discharging\n");
        write_file(&invalid, "type", "Battery\n");
        write_file(&invalid, "capacity", "not-a-number\n");

        let snap = snapshot(&dir);
        assert_eq!(snap.system.len(), 1);
        assert_eq!(snap.system[0].name, "BAT0");
        assert_eq!(snap.system[0].percentage, Some(100));
        assert_eq!(snap.devices.len(), 1);
        assert_eq!(snap.devices[0].name, "hidpp_battery_0");
        assert_eq!(snap.devices[0].percentage, Some(42));
        assert_eq!(snap.total, 2);

        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn scans_hid_descriptors_for_battery_fields_read_only() {
        // Real captured descriptor from BT5.4 Mouse (E8:B5:27:DC:D4:E9): no battery field.
        let bt54_mouse_desc: [u8; 46] = [
            0x05, 0x01, 0x09, 0x02, 0xa1, 0x01, 0x85, 0x01, 0x09, 0x01, 0xa1, 0x00, 0x05, 0x09,
            0x19, 0x01, 0x29, 0x08, 0x15, 0x00, 0x25, 0x01, 0x75, 0x01, 0x95, 0x08, 0x81, 0x02,
            0x05, 0x01, 0x09, 0x30, 0x09, 0x31, 0x09, 0x38, 0x15, 0x81, 0x25, 0x7f, 0x75, 0x08,
            0x95, 0x03, 0x81, 0x06,
        ];
        assert!(scan_hid_descriptor_battery_fields(&bt54_mouse_desc).is_empty());

        // Synthetic Generic Device Controls (0x06) + Battery Strength (0x20) Input report id 0x05.
        let battery_strength_desc: [u8; 16] = [
            0x05, 0x06, 0x09, 0x20, 0x85, 0x05, 0x15, 0x00, 0x25, 0x64, 0x75, 0x08, 0x95, 0x01,
            0x81, 0x02,
        ];
        let fields = scan_hid_descriptor_battery_fields(&battery_strength_desc);
        assert_eq!(fields.len(), 1);
        assert_eq!(fields[0].report_type, "input");
        assert_eq!(fields[0].report_id, Some(5));
        assert_eq!(fields[0].usage_page, 0x06);
        assert_eq!(fields[0].usage_id, 0x20);
        assert_eq!(fields[0].bit_size, 8);
    }

    #[test]
    fn battery_manager_throttles_refresh_and_tracks_bounded_history() {
        let mut mgr = BatteryManager::new(15_000);
        let mut calls = 0u32;
        let make_snap = |pct: u8| BatterySnapshot {
            system: vec![],
            devices: vec![BatteryReading {
                name: "TestMouse".into(),
                scope: BatteryScope::Device,
                percentage: Some(pct),
                status: BatteryStatus::Discharging,
                source: BatterySource::HidReport,
                measurement_kind: BatteryMeasurementKind::Measured,
                available: true,
                confidence: BatteryConfidence::Medium,
                last_updated_ms: 1_000,
                stale: false,
                device_path: None,
                manufacturer: None,
                model: None,
                error: None,
            }],
            total: 1,
        };

        let s1 = mgr.refresh_at(1_000, false, || {
            calls += 1;
            make_snap(80)
        });
        assert_eq!(calls, 1);
        assert_eq!(s1.devices[0].percentage, Some(80));

        let s2 = mgr.refresh_at(5_000, false, || {
            calls += 1;
            make_snap(75)
        });
        assert_eq!(calls, 1);
        assert_eq!(s2.devices[0].percentage, Some(80));

        let s3 = mgr.refresh_at(6_000, true, || {
            calls += 1;
            make_snap(75)
        });
        assert_eq!(calls, 2);
        assert_eq!(s3.devices[0].percentage, Some(75));
        assert_eq!(mgr.history_for(BatteryScope::Device, "TestMouse").len(), 2);
    }

    #[test]
    fn detects_stale_readings() {
        let reading = BatteryReading {
            name: "BAT0".into(),
            scope: BatteryScope::System,
            percentage: Some(50),
            status: BatteryStatus::Discharging,
            source: BatterySource::PowerSupply,
            measurement_kind: BatteryMeasurementKind::Measured,
            available: true,
            confidence: BatteryConfidence::High,
            last_updated_ms: 1_000,
            stale: false,
            device_path: None,
            manufacturer: None,
            model: None,
            error: None,
        };
        assert!(!is_stale(&reading, 1_000 + 10_000));
        assert!(is_stale(&reading, 1_000 + STALE_AFTER_MS + 1));
    }
}
