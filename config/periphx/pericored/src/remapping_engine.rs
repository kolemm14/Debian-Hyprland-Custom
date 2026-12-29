//! Remapping engine for keyboards, mice, and gamepads.
//!
//! Pure, deterministic event transformation with strict validation, conflict
//! detection, and bounded analog axis math.

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub const MAX_REMAP_RULES: usize = 256;

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum DeviceKind {
    Keyboard,
    Mouse,
    Gamepad,
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum RemapTarget {
    Disable,
    Key { code: String },
    Combo { keys: Vec<String> },
    Button { code: String },
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct RemapRule {
    pub source: String,
    pub target: RemapTarget,
    #[serde(default = "default_true")]
    pub enabled: bool,
}

fn default_true() -> bool {
    true
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct AxisConfig {
    pub deadzone: f64,
    pub sensitivity: f64,
    pub invert: bool,
}

impl Default for AxisConfig {
    fn default() -> Self {
        Self {
            deadzone: 0.05,
            sensitivity: 1.0,
            invert: false,
        }
    }
}

impl AxisConfig {
    pub fn validate(&self) -> Result<(), String> {
        if !(0.0..=0.45).contains(&self.deadzone) {
            return Err("deadzone must be between 0.0 and 0.45".to_string());
        }
        if !(0.2..=3.0).contains(&self.sensitivity) {
            return Err("sensitivity must be between 0.2 and 3.0".to_string());
        }
        Ok(())
    }

    /// Transform a normalized axis value in `[-1.0, 1.0]` with deadzone, curve, invert, and clamp.
    pub fn transform(&self, raw_normalized: f64) -> f64 {
        let clamped = raw_normalized.clamp(-1.0, 1.0);
        let abs = clamped.abs();
        if abs <= self.deadzone {
            return 0.0;
        }
        let rescaled = (abs - self.deadzone) / (1.0 - self.deadzone).max(1e-6);
        let curved = rescaled.powf(self.sensitivity).clamp(0.0, 1.0);
        let signed = curved.copysign(clamped);
        if self.invert {
            -signed
        } else {
            signed
        }
    }
}

/// Apply a circular deadzone to a 2D stick pair `(x, y)` in `[-1.0, 1.0]`.
pub fn apply_circular_deadzone(x: f64, y: f64, deadzone: f64) -> (f64, f64) {
    let dz = deadzone.clamp(0.0, 0.45);
    let mag = (x * x + y * y).sqrt();
    if mag <= dz || mag <= 1e-9 {
        return (0.0, 0.0);
    }
    let scaled = ((mag - dz) / (1.0 - dz).max(1e-6)).clamp(0.0, 1.0);
    let factor = scaled / mag;
    ((x * factor).clamp(-1.0, 1.0), (y * factor).clamp(-1.0, 1.0))
}

fn valid_code_name(name: &str) -> bool {
    !name.is_empty()
        && name.len() <= 48
        && name
            .chars()
            .all(|c| c.is_ascii_uppercase() || c.is_ascii_digit() || c == '_')
        && (name.starts_with("KEY_") || name.starts_with("BTN_") || name.starts_with("ABS_"))
}

/// Validate a set of remap rules and report any duplicate/conflicting sources.
pub fn validate_rules(rules: &[RemapRule]) -> Result<(), String> {
    if rules.len() > MAX_REMAP_RULES {
        return Err(format!("too many remap rules (max {MAX_REMAP_RULES})"));
    }
    let mut seen_sources = BTreeSet::new();
    for rule in rules {
        if !valid_code_name(&rule.source) {
            return Err(format!("invalid source code: {}", rule.source));
        }
        if rule.enabled && !seen_sources.insert(rule.source.as_str()) {
            return Err(format!(
                "duplicate active remap for source: {}",
                rule.source
            ));
        }
        match &rule.target {
            RemapTarget::Disable => {}
            RemapTarget::Key { code } | RemapTarget::Button { code } => {
                if !valid_code_name(code) {
                    return Err(format!("invalid target code: {code}"));
                }
            }
            RemapTarget::Combo { keys } => {
                if keys.is_empty() || keys.len() > 8 {
                    return Err("combo must contain between 1 and 8 keys".to_string());
                }
                for key in keys {
                    if !valid_code_name(key) {
                        return Err(format!("invalid combo key: {key}"));
                    }
                }
            }
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_keyboard_remap_and_combo() {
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
                    keys: vec![
                        "KEY_LEFTCTRL".into(),
                        "KEY_LEFTSHIFT".into(),
                        "KEY_ESC".into(),
                    ],
                },
                enabled: true,
            },
        ];
        assert!(validate_rules(&rules).is_ok());
    }

    #[test]
    fn rejects_duplicate_active_source() {
        let rules = vec![
            RemapRule {
                source: "KEY_A".into(),
                target: RemapTarget::Disable,
                enabled: true,
            },
            RemapRule {
                source: "KEY_A".into(),
                target: RemapTarget::Key {
                    code: "KEY_B".into(),
                },
                enabled: true,
            },
        ];
        assert!(validate_rules(&rules).is_err());
    }

    #[test]
    fn analog_axis_deadzone_invert_and_clamp() {
        let cfg = AxisConfig {
            deadzone: 0.10,
            sensitivity: 1.0,
            invert: true,
        };
        assert_eq!(cfg.transform(0.05), 0.0);
        assert_eq!(cfg.transform(-0.09), 0.0);
        assert!((cfg.transform(1.5) + 1.0).abs() < 1e-6);
        assert!((cfg.transform(-1.5) - 1.0).abs() < 1e-6);
    }

    #[test]
    fn circular_deadzone_preserves_zero_and_unit_bounds() {
        assert_eq!(apply_circular_deadzone(0.03, 0.04, 0.10), (0.0, 0.0));
        let (x, y) = apply_circular_deadzone(1.0, 0.0, 0.10);
        assert!((x - 1.0).abs() < 1e-6);
        assert!(y.abs() < 1e-6);
    }
}
