use anyhow::Result;
use serde::{Deserialize, Serialize};
use std::path::Path;
use std::process::Command;

#[derive(Debug, Serialize, Deserialize)]
pub struct VerificationResult {
    pub hyprland_ok: bool,
    pub components_status: std::collections::HashMap<String, bool>,
}

pub fn verify() -> Result<VerificationResult> {
    let hyprland_ok = Command::new("which")
        .arg("Hyprland")
        .output()
        .map(|o| o.status.success())
        .unwrap_or(false);

    let mut components_status = std::collections::HashMap::new();
    let waybar_dir = dirs::config_dir()
        .unwrap_or_else(|| Path::new("~/.config").to_path_buf())
        .join("waybar");
    components_status.insert("deblestia-bar".to_string(), waybar_dir.exists());

    Ok(VerificationResult {
        hyprland_ok,
        components_status,
    })
}
