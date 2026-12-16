use anyhow::{anyhow, Result};
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::Path;
use std::process::Command;
use std::time::{SystemTime, UNIX_EPOCH};

#[derive(Debug, Serialize, Deserialize)]
pub struct BackupManifest {
    pub schema_version: u32,
    pub installation_id: String,
    pub profile: String,
    pub components: Vec<String>,
    pub files: Vec<String>,
}

pub fn create_backup(profile: &str, components: &[String]) -> Result<String> {
    let timestamp = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
    let base_dir = dirs::data_dir()
        .unwrap_or_else(|| Path::new(".").to_path_buf())
        .join("deblestia/backups");
    let backup_dir = base_dir.join(timestamp.to_string());
    fs::create_dir_all(&backup_dir)?;

    let manifest = BackupManifest {
        schema_version: 1,
        installation_id: format!("inst_{}", timestamp),
        profile: profile.to_string(),
        components: components.to_vec(),
        files: vec![],
    };

    let manifest_path = backup_dir.join("manifest.json");
    fs::write(manifest_path, serde_json::to_string_pretty(&manifest)?)?;

    let config_base = dirs::config_dir().unwrap_or_else(|| Path::new(".").to_path_buf());
    let config_dirs = ["hypr", "waybar", "caelestia"];
    for dir in &config_dirs {
        let src = config_base.join(dir);
        let dst = backup_dir.join(dir);
        if src.exists() {
            let status = Command::new("cp").arg("-r").arg(&src).arg(&dst).status()?;
            if !status.success() {
                return Err(anyhow!("Failed to back up {}", src.display()));
            }
        }
    }

    Ok(backup_dir.display().to_string())
}

pub fn list_backups() -> Result<Vec<String>> {
    let mut backups = Vec::new();
    let base_dir = dirs::data_dir()
        .unwrap_or_else(|| Path::new(".").to_path_buf())
        .join("deblestia/backups");
    if base_dir.exists() {
        for entry in fs::read_dir(base_dir)? {
            let entry = entry?;
            if entry.path().is_dir() {
                backups.push(entry.file_name().into_string().unwrap_or_default());
            }
        }
    }
    Ok(backups)
}

pub fn restore_backup(timestamp: &str) -> Result<()> {
    let base_dir = dirs::data_dir()
        .unwrap_or_else(|| Path::new(".").to_path_buf())
        .join("deblestia/backups");
    let backup_dir = base_dir.join(timestamp);
    if !backup_dir.exists() {
        return Err(anyhow::anyhow!("Backup not found"));
    }

    let config_base = dirs::config_dir().unwrap_or_else(|| Path::new(".").to_path_buf());
    let config_dirs = ["hypr", "waybar", "caelestia"];
    for dir in &config_dirs {
        let src = backup_dir.join(dir);
        let dst = config_base.join(dir);
        if src.exists() {
            let status = Command::new("cp").arg("-r").arg(&src).arg(&dst).status()?;
            if !status.success() {
                return Err(anyhow!("Failed to restore {}", dst.display()));
            }
        }
    }

    Ok(())
}
