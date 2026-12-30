//! Hardware compatibility and capability detection engine for PeriphX.
//!
//! Inspired by DS4Windows' VID/PID feature flags, adapted strictly to Linux
//! interfaces (`udev`, `evdev`, `hidraw`, BlueZ). Recognizing a VID/PID never
//! implies certifying unverified features such as gyro, rumble, or battery.

use serde::{Deserialize, Serialize};

pub const COMPAT_SCHEMA_VERSION: u8 = 1;

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DeviceBus {
    Usb,
    Bluetooth,
    I2c,
    Virtual,
    Platform,
    Unknown,
}

impl DeviceBus {
    pub fn from_connection(connection: &str) -> Self {
        let lower = connection.trim().to_ascii_lowercase();
        if lower.contains("usb") {
            Self::Usb
        } else if lower.contains("bluetooth") || lower == "bt" {
            Self::Bluetooth
        } else if lower.contains("i2c") {
            Self::I2c
        } else if lower.contains("virtual") {
            Self::Virtual
        } else if lower.contains("i8042") || lower.contains("platform") || lower.contains("pci") {
            Self::Platform
        } else {
            Self::Unknown
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DeviceIdentity {
    pub vendor_id: Option<u16>,
    pub product_id: Option<u16>,
    pub interface_number: Option<i32>,
    pub bus: DeviceBus,
    pub model: Option<String>,
    pub modalias: Option<String>,
    pub sysfs_path: Option<String>,
}

impl DeviceIdentity {
    pub fn parse_hex_id(raw: Option<&str>) -> Option<u16> {
        let cleaned = raw?
            .trim()
            .trim_start_matches("0x")
            .trim_start_matches("0X");
        if cleaned.is_empty() || cleaned.len() > 4 {
            return None;
        }
        u16::from_str_radix(cleaned, 16).ok()
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CapabilitySupport {
    Supported,
    Unsupported,
    Unknown,
    NotExposed,
    RequiresSpecificProtocol,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "PascalCase")]
pub enum CompatFlag {
    NoBatteryReading,
    NoGyroCalib,
    NoOutputData,
    OnlyInputData0x01,
    OnlyOutputData0x05,
    VendorDefinedDevice,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum ProfileConfidence {
    Confirmed,
    Compatible,
    Partial,
    UntestedProtocol,
    Unknown,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DeviceCapabilities {
    pub battery: CapabilitySupport,
    pub remapping: CapabilitySupport,
    pub analog_axes: CapabilitySupport,
    pub gyro: CapabilitySupport,
    pub rumble: CapabilitySupport,
    pub rgb: CapabilitySupport,
}

impl DeviceCapabilities {
    pub fn unknown() -> Self {
        Self {
            battery: CapabilitySupport::Unknown,
            remapping: CapabilitySupport::Unknown,
            analog_axes: CapabilitySupport::Unknown,
            gyro: CapabilitySupport::Unknown,
            rumble: CapabilitySupport::Unknown,
            rgb: CapabilitySupport::Unknown,
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
pub struct DeviceCompatibilityProfile {
    pub schema_version: u8,
    pub id: String,
    pub label: String,
    pub vendor_id: u16,
    pub product_id: u16,
    pub bus: Option<DeviceBus>,
    pub confidence: ProfileConfidence,
    pub capabilities: DeviceCapabilities,
    pub flags: Vec<CompatFlag>,
    pub notes: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct CompatibilityAssessment {
    pub identity: DeviceIdentity,
    pub matched_profile: Option<String>,
    pub confidence: ProfileConfidence,
    pub capabilities: DeviceCapabilities,
    pub flags: Vec<CompatFlag>,
    pub notes: String,
}

/// Built-in versioned compatibility database grounded in verified Linux behavior
/// and hardware observed on Deblestia hosts. No unverified protocol is claimed.
pub fn builtin_profiles() -> Vec<DeviceCompatibilityProfile> {
    vec![
        DeviceCompatibilityProfile {
            schema_version: COMPAT_SCHEMA_VERSION,
            id: "microsoft-xbox360-usb".to_string(),
            label: "Microsoft Xbox 360 Wired Controller".to_string(),
            vendor_id: 0x045e,
            product_id: 0x028e,
            bus: Some(DeviceBus::Usb),
            confidence: ProfileConfidence::Compatible,
            capabilities: DeviceCapabilities {
                battery: CapabilitySupport::NotExposed,
                remapping: CapabilitySupport::Supported,
                analog_axes: CapabilitySupport::Supported,
                gyro: CapabilitySupport::Unsupported,
                rumble: CapabilitySupport::RequiresSpecificProtocol,
                rgb: CapabilitySupport::Unsupported,
            },
            flags: vec![CompatFlag::NoBatteryReading, CompatFlag::NoGyroCalib],
            notes: "Wired USB controller via xpad/evdev; does not expose a Linux battery node."
                .to_string(),
        },
        DeviceCompatibilityProfile {
            schema_version: COMPAT_SCHEMA_VERSION,
            id: "shanwan-zdvplus-usb".to_string(),
            label: "ZD-V+ Wired Gaming Controller (ShenZhen ShanWan Technology)".to_string(),
            vendor_id: 0x2563,
            product_id: 0x0575,
            bus: Some(DeviceBus::Usb),
            confidence: ProfileConfidence::Partial,
            capabilities: DeviceCapabilities {
                battery: CapabilitySupport::NotExposed,
                remapping: CapabilitySupport::Supported,
                analog_axes: CapabilitySupport::Supported,
                gyro: CapabilitySupport::Unsupported,
                rumble: CapabilitySupport::Unknown,
                rgb: CapabilitySupport::Unsupported,
            },
            flags: vec![
                CompatFlag::NoBatteryReading,
                CompatFlag::NoGyroCalib,
                CompatFlag::NoOutputData,
            ],
            notes: "ShenZhen ShanWan Technology ZD-V+ wired USB controller (not a Nintendo product). No verified battery or force-feedback protocol."
                .to_string(),
        },
        DeviceCompatibilityProfile {
            schema_version: COMPAT_SCHEMA_VERSION,
            id: "sinowealth-keyboard-usb".to_string(),
            label: "Sino Wealth USB Keyboard".to_string(),
            vendor_id: 0x258a,
            product_id: 0x013b,
            bus: Some(DeviceBus::Usb),
            confidence: ProfileConfidence::Partial,
            capabilities: DeviceCapabilities {
                battery: CapabilitySupport::Unknown,
                remapping: CapabilitySupport::Supported,
                analog_axes: CapabilitySupport::Unsupported,
                gyro: CapabilitySupport::Unsupported,
                rumble: CapabilitySupport::Unsupported,
                rgb: CapabilitySupport::RequiresSpecificProtocol,
            },
            flags: vec![CompatFlag::VendorDefinedDevice],
            notes: "Dual HID interface keyboard; vendor-defined protocol requires verification before any write."
                .to_string(),
        },
        DeviceCompatibilityProfile {
            schema_version: COMPAT_SCHEMA_VERSION,
            id: "usb-receiver-367b-1919".to_string(),
            label: "USB Receiver (367b:1919)".to_string(),
            vendor_id: 0x367b,
            product_id: 0x1919,
            bus: Some(DeviceBus::Usb),
            confidence: ProfileConfidence::UntestedProtocol,
            capabilities: DeviceCapabilities {
                battery: CapabilitySupport::Unknown,
                remapping: CapabilitySupport::Supported,
                analog_axes: CapabilitySupport::Unsupported,
                gyro: CapabilitySupport::Unsupported,
                rumble: CapabilitySupport::Unsupported,
                rgb: CapabilitySupport::Unknown,
            },
            flags: vec![CompatFlag::NoBatteryReading],
            notes: "Mouse receiver identified via USB/evdev; no Linux power_supply battery exposed."
                .to_string(),
        },
        DeviceCompatibilityProfile {
            schema_version: COMPAT_SCHEMA_VERSION,
            id: "unverified-bt-ps3-clone".to_string(),
            label: "Bluetooth Gamepad (1949:0402 — non-Sony)".to_string(),
            vendor_id: 0x1949,
            product_id: 0x0402,
            bus: Some(DeviceBus::Bluetooth),
            confidence: ProfileConfidence::UntestedProtocol,
            capabilities: DeviceCapabilities {
                battery: CapabilitySupport::Unknown,
                remapping: CapabilitySupport::Unknown,
                analog_axes: CapabilitySupport::Unknown,
                gyro: CapabilitySupport::Unknown,
                rumble: CapabilitySupport::Unknown,
                rgb: CapabilitySupport::Unknown,
            },
            flags: vec![CompatFlag::NoBatteryReading, CompatFlag::NoGyroCalib],
            notes: "Not certified as an original Sony DualShock 3; protocol must be verified while connected."
                .to_string(),
        },
    ]
}

/// Evaluate real capabilities for a device identity without assuming
/// unverified features are supported.
pub fn assess_device(
    identity: DeviceIdentity,
    has_vendor_hid_page: bool,
    has_battery_node: bool,
) -> CompatibilityAssessment {
    let profiles = builtin_profiles();
    let matched = profiles.into_iter().find(|profile| {
        identity.vendor_id == Some(profile.vendor_id)
            && identity.product_id == Some(profile.product_id)
            && profile.bus.is_none_or(|b| b == identity.bus)
    });

    if let Some(profile) = matched {
        let mut caps = profile.capabilities;
        let mut flags = profile.flags;
        if has_battery_node {
            caps.battery = CapabilitySupport::Supported;
            flags.retain(|f| *f != CompatFlag::NoBatteryReading);
        }
        if has_vendor_hid_page && !flags.contains(&CompatFlag::VendorDefinedDevice) {
            flags.push(CompatFlag::VendorDefinedDevice);
        }
        return CompatibilityAssessment {
            identity,
            matched_profile: Some(profile.id),
            confidence: profile.confidence,
            capabilities: caps,
            flags,
            notes: profile.notes,
        };
    }

    let mut caps = DeviceCapabilities::unknown();
    let mut flags = Vec::new();
    if has_battery_node {
        caps.battery = CapabilitySupport::Supported;
    } else {
        flags.push(CompatFlag::NoBatteryReading);
    }
    if has_vendor_hid_page {
        flags.push(CompatFlag::VendorDefinedDevice);
    }

    CompatibilityAssessment {
        identity,
        matched_profile: None,
        confidence: ProfileConfidence::Unknown,
        capabilities: caps,
        flags,
        notes: "No verified compatibility profile for this VID/PID; read-only inspection only."
            .to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_hex_vendor_and_product_ids() {
        assert_eq!(DeviceIdentity::parse_hex_id(Some("0x258a")), Some(0x258a));
        assert_eq!(DeviceIdentity::parse_hex_id(Some("045E")), Some(0x045e));
        assert_eq!(DeviceIdentity::parse_hex_id(Some("invalid")), None);
        assert_eq!(DeviceIdentity::parse_hex_id(None), None);
    }

    #[test]
    fn matches_observed_xbox360_without_claiming_gyro_or_battery() {
        let id = DeviceIdentity {
            vendor_id: Some(0x045e),
            product_id: Some(0x028e),
            interface_number: Some(0),
            bus: DeviceBus::Usb,
            model: Some("Microsoft X-Box 360 pad".into()),
            modalias: None,
            sysfs_path: None,
        };
        let result = assess_device(id, false, false);
        assert_eq!(
            result.matched_profile.as_deref(),
            Some("microsoft-xbox360-usb")
        );
        assert_eq!(result.capabilities.battery, CapabilitySupport::NotExposed);
        assert_eq!(result.capabilities.gyro, CapabilitySupport::Unsupported);
        assert!(result.flags.contains(&CompatFlag::NoBatteryReading));
    }

    #[test]
    fn unknown_device_stays_unknown_and_flags_vendor_hid() {
        let id = DeviceIdentity {
            vendor_id: Some(0xabcd),
            product_id: Some(0x1234),
            interface_number: None,
            bus: DeviceBus::Usb,
            model: Some("Unknown Device".into()),
            modalias: None,
            sysfs_path: None,
        };
        let result = assess_device(id, true, false);
        assert!(result.matched_profile.is_none());
        assert_eq!(result.confidence, ProfileConfidence::Unknown);
        assert!(result.flags.contains(&CompatFlag::VendorDefinedDevice));
        assert!(result.flags.contains(&CompatFlag::NoBatteryReading));
    }

    #[test]
    fn bt_ps3_clone_is_never_certified_as_sony_ds3() {
        let id = DeviceIdentity {
            vendor_id: Some(0x1949),
            product_id: Some(0x0402),
            interface_number: None,
            bus: DeviceBus::Bluetooth,
            model: Some("PLAYSTATION(R)3Controller-ghic".into()),
            modalias: Some("usb:v1949p0402d011B".into()),
            sysfs_path: None,
        };
        let result = assess_device(id, false, false);
        assert_eq!(result.confidence, ProfileConfidence::UntestedProtocol);
        assert_eq!(result.capabilities.gyro, CapabilitySupport::Unknown);
    }

    #[test]
    fn battery_node_overrides_no_battery_flag() {
        let id = DeviceIdentity {
            vendor_id: Some(0x258a),
            product_id: Some(0x013b),
            interface_number: Some(0),
            bus: DeviceBus::Usb,
            model: None,
            modalias: None,
            sysfs_path: None,
        };
        let result = assess_device(id, false, true);
        assert_eq!(result.capabilities.battery, CapabilitySupport::Supported);
        assert!(!result.flags.contains(&CompatFlag::NoBatteryReading));
    }
}
