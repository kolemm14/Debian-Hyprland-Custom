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
    let config_dir = dirs::config_dir().unwrap_or_else(|| Path::new("~/.config").to_path_buf());
    components_status.insert(
        "deblestia-bar".to_string(),
        config_dir.join("waybar").exists(),
    );
    components_status.insert(
        "deblestia-nova-lite".to_string(),
        config_dir.join("waybar/configs/[Deblestia] Nova").exists(),
    );
    components_status.insert(
        "deblestia-nova".to_string(),
        config_dir.join("quickshell/deblestia-nova").exists(),
    );
    components_status.insert(
        "deblestia-shell".to_string(),
        config_dir.join("caelestia").exists(),
    );
    let home = dirs::home_dir().unwrap_or_else(|| Path::new(".").to_path_buf());
    components_status.insert(
        "mpvpaper-engine".to_string(),
        home.join(".local/lib/mpvpaper-engine").exists(),
    );
    components_status.insert(
        "periphx".to_string(),
        home.join(".local/lib/debian-next-v3").exists(),
    );
    components_status.insert(
        "mirrorbridge".to_string(),
        home.join(".local/bin/mirrorbridge").exists(),
    );

    Ok(VerificationResult {
        hyprland_ok,
        components_status,
    })
}
