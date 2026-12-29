//! Declarative, validated macro engine (no arbitrary shell execution).

use serde::{Deserialize, Serialize};
use std::collections::BTreeSet;

pub const MACRO_SCHEMA_VERSION: u8 = 1;
pub const MAX_MACRO_ACTIONS: usize = 128;
pub const MAX_DELAY_MS: u64 = 10_000;
pub const MAX_REPEATS: u32 = 50;

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum MacroTrigger {
    Manual,
    KeyDown { key: String },
    KeyUp { key: String },
    KeyHold { key: String },
    ButtonDown { button: String },
    AxisThreshold { axis: String, threshold: f64 },
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(tag = "type", rename_all = "snake_case")]
pub enum MacroAction {
    KeyDown { key: String },
    KeyUp { key: String },
    ButtonDown { button: String },
    ButtonUp { button: String },
    DelayMs { ms: u64 },
}

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
pub struct MacroDefinition {
    pub schema_version: u8,
    pub name: String,
    pub device_type: String,
    pub trigger: MacroTrigger,
    pub actions: Vec<MacroAction>,
    #[serde(default = "default_repeat")]
    pub repeat: u32,
    #[serde(default = "default_true")]
    pub enabled: bool,
}

fn default_repeat() -> u32 {
    1
}

fn default_true() -> bool {
    true
}

fn valid_input_code(code: &str) -> bool {
    !code.is_empty()
        && code.len() <= 48
        && code
            .chars()
            .all(|c| c.is_ascii_uppercase() || c.is_ascii_digit() || c == '_')
        && (code.starts_with("KEY_") || code.starts_with("BTN_") || code.starts_with("ABS_"))
}

impl MacroDefinition {
    pub fn validate(&self) -> Result<(), String> {
        if self.schema_version != MACRO_SCHEMA_VERSION {
            return Err("unsupported macro schema_version".to_string());
        }
        if self.name.trim().is_empty() || self.name.len() > 64 {
            return Err("macro name must be between 1 and 64 characters".to_string());
        }
        if !matches!(self.device_type.as_str(), "keyboard" | "mouse" | "gamepad") {
            return Err("device_type must be keyboard, mouse, or gamepad".to_string());
        }
        if self.repeat == 0 || self.repeat > MAX_REPEATS {
            return Err(format!("repeat must be between 1 and {MAX_REPEATS}"));
        }
        if self.actions.is_empty() || self.actions.len() > MAX_MACRO_ACTIONS {
            return Err(format!(
                "actions must contain between 1 and {MAX_MACRO_ACTIONS} items"
            ));
        }
        match &self.trigger {
            MacroTrigger::Manual => {}
            MacroTrigger::KeyDown { key }
            | MacroTrigger::KeyUp { key }
            | MacroTrigger::KeyHold { key } => {
                if !valid_input_code(key) {
                    return Err(format!("invalid trigger key: {key}"));
                }
            }
            MacroTrigger::ButtonDown { button } => {
                if !valid_input_code(button) {
                    return Err(format!("invalid trigger button: {button}"));
                }
            }
            MacroTrigger::AxisThreshold { axis, threshold } => {
                if !valid_input_code(axis) || !(-1.0..=1.0).contains(threshold) {
                    return Err("invalid axis threshold trigger".to_string());
                }
            }
        }
        let mut held = BTreeSet::new();
        for action in &self.actions {
            match action {
                MacroAction::KeyDown { key } | MacroAction::KeyUp { key } => {
                    if !valid_input_code(key) {
                        return Err(format!("invalid action key: {key}"));
                    }
                    let changed = if matches!(action, MacroAction::KeyDown { .. }) {
                        held.insert(key.clone())
                    } else {
                        held.remove(key)
                    };
                    if !changed {
                        return Err(format!("unbalanced macro key action: {key}"));
                    }
                }
                MacroAction::ButtonDown { button } | MacroAction::ButtonUp { button } => {
                    if !valid_input_code(button) {
                        return Err(format!("invalid action button: {button}"));
                    }
                    let changed = if matches!(action, MacroAction::ButtonDown { .. }) {
                        held.insert(button.clone())
                    } else {
                        held.remove(button)
                    };
                    if !changed {
                        return Err(format!("unbalanced macro button action: {button}"));
                    }
                }
                MacroAction::DelayMs { ms } => {
                    if *ms > MAX_DELAY_MS {
                        return Err(format!("delay_ms exceeds limit ({MAX_DELAY_MS} ms)"));
                    }
                }
            }
        }
        Ok(())
    }

    /// Return any keys/buttons that would remain stuck pressed after the sequence ends.
    pub fn unclosed_holds(&self) -> Vec<String> {
        let mut held = BTreeSet::new();
        for action in &self.actions {
            match action {
                MacroAction::KeyDown { key } => {
                    held.insert(key.clone());
                }
                MacroAction::KeyUp { key } => {
                    held.remove(key);
                }
                MacroAction::ButtonDown { button } => {
                    held.insert(button.clone());
                }
                MacroAction::ButtonUp { button } => {
                    held.remove(button);
                }
                MacroAction::DelayMs { .. } => {}
            }
        }
        held.into_iter().collect()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn validates_copy_macro_and_checks_releases() {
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
        assert!(copy.validate().is_ok());
        assert!(copy.unclosed_holds().is_empty());
    }

    #[test]
    fn rejects_excessive_delay_and_repeat() {
        let bad = MacroDefinition {
            schema_version: 1,
            name: "TooSlow".into(),
            device_type: "mouse".into(),
            trigger: MacroTrigger::ButtonDown {
                button: "BTN_SIDE".into(),
            },
            actions: vec![MacroAction::DelayMs {
                ms: MAX_DELAY_MS + 1,
            }],
            repeat: 1,
            enabled: true,
        };
        assert!(bad.validate().is_err());

        let loop_bad = MacroDefinition {
            repeat: MAX_REPEATS + 1,
            actions: vec![MacroAction::DelayMs { ms: 10 }],
            ..bad
        };
        assert!(loop_bad.validate().is_err());
    }

    #[test]
    fn detects_unclosed_key_hold() {
        let stuck = MacroDefinition {
            schema_version: 1,
            name: "Stuck".into(),
            device_type: "keyboard".into(),
            trigger: MacroTrigger::KeyDown {
                key: "KEY_F7".into(),
            },
            actions: vec![MacroAction::KeyDown {
                key: "KEY_LEFTCTRL".into(),
            }],
            repeat: 1,
            enabled: true,
        };
        assert!(stuck.validate().is_ok());
        assert_eq!(stuck.unclosed_holds(), vec!["KEY_LEFTCTRL"]);
    }

    #[test]
    fn accepts_manual_trigger_without_a_physical_input_code() {
        let manual = MacroDefinition {
            schema_version: 1,
            name: "Manual".into(),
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
        assert!(manual.validate().is_ok());
    }
}
