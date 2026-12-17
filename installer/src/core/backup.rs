use anyhow::{anyhow, Context, Result};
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
    let data_dir = dirs::data_dir()
        .unwrap_or_else(|| Path::new(".").to_path_buf())
        .join("deblestia");
    let config_dir = dirs::config_dir().unwrap_or_else(|| Path::new(".").to_path_buf());
    create_backup_at(&config_dir, &data_dir, profile, components)
}

fn create_backup_at(
    config_dir: &Path,
    data_dir: &Path,
    profile: &str,
    components: &[String],
) -> Result<String> {
    let elapsed = SystemTime::now().duration_since(UNIX_EPOCH)?;
    let backup_id = format!("{}-{}", elapsed.as_secs(), elapsed.subsec_nanos());
    let base_dir = data_dir.join("backups");
    fs::create_dir_all(&base_dir)?;
    let backup_dir = base_dir.join(&backup_id);
    fs::create_dir(&backup_dir)?;

    let config_dirs = ["hypr", "waybar", "caelestia"];
    let mut backed_up = Vec::new();
    for dir in config_dirs {
        let src = config_dir.join(dir);
        if src.exists() {
            let dst = backup_dir.join(dir);
            let status = Command::new("cp").arg("-a").arg(&src).arg(&dst).status()?;
            if !status.success() {
                return Err(anyhow!("Failed to back up {}", src.display()));
            }
            backed_up.push(dir.to_string());
        }
    }

    let manifest = BackupManifest {
        schema_version: 1,
        installation_id: format!("inst_{}", backup_id),
        profile: profile.to_string(),
        components: components.to_vec(),
        files: backed_up,
    };

    let manifest_path = backup_dir.join("manifest.json");
    fs::write(manifest_path, serde_json::to_string_pretty(&manifest)?)?;
    Ok(backup_dir.display().to_string())
}

pub fn list_backups() -> Result<Vec<String>> {
    let data_dir = dirs::data_dir()
        .unwrap_or_else(|| Path::new(".").to_path_buf())
        .join("deblestia");
    list_backups_at(&data_dir)
}

fn list_backups_at(data_dir: &Path) -> Result<Vec<String>> {
    let mut backups = Vec::new();
    let base_dir = data_dir.join("backups");
    if base_dir.exists() {
        for entry in fs::read_dir(base_dir)? {
            let entry = entry?;
            if entry.path().is_dir() && entry.path().join("manifest.json").is_file() {
                if let Some(name) = entry.file_name().to_str() {
                    backups.push(name.to_string());
                }
            }
        }
    }
    backups.sort();
    Ok(backups)
}

pub fn restore_backup(timestamp: &str) -> Result<()> {
    let data_dir = dirs::data_dir()
        .unwrap_or_else(|| Path::new(".").to_path_buf())
        .join("deblestia");
    let config_dir = dirs::config_dir().unwrap_or_else(|| Path::new(".").to_path_buf());
    restore_backup_at(&config_dir, &data_dir, timestamp)
}

fn restore_backup_at(config_dir: &Path, data_dir: &Path, backup_id: &str) -> Result<()> {
    if backup_id.is_empty()
        || backup_id.contains('/')
        || backup_id.contains('\\')
        || backup_id == "."
        || backup_id == ".."
    {
        return Err(anyhow!("Invalid backup identifier"));
    }
    let backup_dir = data_dir.join("backups").join(backup_id);
    let manifest_path = backup_dir.join("manifest.json");
    if !backup_dir.is_dir() || !manifest_path.is_file() {
        return Err(anyhow::anyhow!("Backup not found"));
    }
    let manifest: BackupManifest = serde_json::from_slice(
        &fs::read(&manifest_path).context("Failed to read backup manifest")?,
    )
    .context("Invalid backup manifest")?;
    if manifest.schema_version != 1 {
        return Err(anyhow!("Unsupported backup manifest version"));
    }

    let config_dirs = ["hypr", "waybar", "caelestia"];
    for dir in &manifest.files {
        if !config_dirs.contains(&dir.as_str()) || !backup_dir.join(dir).exists() {
            return Err(anyhow!(
                "Invalid or incomplete configuration path in backup manifest"
            ));
        }
    }
    for dir in manifest.files {
        let src = backup_dir.join(&dir);
        let dst = config_dir.join(&dir);
        fs::create_dir_all(&dst)?;
        let status = Command::new("cp")
            .arg("-a")
            .arg(src.join("."))
            .arg(dst.join("."))
            .status()?;
        if !status.success() {
            return Err(anyhow!("Failed to restore {}", dst.display()));
        }
    }

    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::os::unix::fs::PermissionsExt;
    use std::path::PathBuf;
    use std::time::{SystemTime, UNIX_EPOCH};

    struct TestTempDir(PathBuf);

    impl TestTempDir {
        fn new() -> Self {
            let nonce = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos();
            let path = std::env::temp_dir().join(format!(
                "deblestia-backup-test-{}-{nonce}",
                std::process::id()
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }

        fn path(&self) -> &Path {
            &self.0
        }
    }

    impl Drop for TestTempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    fn write(path: &Path, content: &str) {
        fs::create_dir_all(path.parent().unwrap()).unwrap();
        fs::write(path, content).unwrap();
    }

    #[test]
    fn creates_lists_and_restores_backup_only_inside_temporary_roots() {
        let temp = TestTempDir::new();
        let config = temp.path().join("config");
        let data = temp.path().join("data");
        write(&config.join("hypr/hyprland.conf"), "source = original\n");
        write(&config.join("waybar/config"), "bar = original\n");
        fs::create_dir_all(config.join("caelestia")).unwrap();

        let backup_path =
            create_backup_at(&config, &data, "BALANCED", &["deblestia-bar".to_string()]).unwrap();
        let backup_dir = Path::new(&backup_path);
        let manifest: BackupManifest =
            serde_json::from_slice(&fs::read(backup_dir.join("manifest.json")).unwrap()).unwrap();
        assert_eq!(manifest.schema_version, 1);
        assert_eq!(manifest.profile, "BALANCED");
        assert_eq!(manifest.files, ["hypr", "waybar", "caelestia"]);
        assert_eq!(
            fs::read_to_string(backup_dir.join("hypr/hyprland.conf")).unwrap(),
            "source = original\n"
        );
        let second_backup =
            create_backup_at(&config, &data, "BALANCED", &["deblestia-bar".to_string()]).unwrap();
        assert_ne!(backup_path, second_backup);
        assert_eq!(list_backups_at(&data).unwrap().len(), 2);

        write(&config.join("hypr/hyprland.conf"), "source = changed\n");
        restore_backup_at(
            &config,
            &data,
            backup_dir.file_name().unwrap().to_str().unwrap(),
        )
        .unwrap();
        assert_eq!(
            fs::read_to_string(config.join("hypr/hyprland.conf")).unwrap(),
            "source = original\n"
        );
    }

    #[test]
    fn missing_config_directories_are_skipped_and_restorable() {
        let temp = TestTempDir::new();
        let config = temp.path().join("empty-config");
        let data = temp.path().join("data");
        fs::create_dir_all(&config).unwrap();

        let backup_path = create_backup_at(&config, &data, "LITE", &[]).unwrap();
        let backup_dir = Path::new(&backup_path);
        let manifest: BackupManifest =
            serde_json::from_slice(&fs::read(backup_dir.join("manifest.json")).unwrap()).unwrap();
        assert!(manifest.files.is_empty());
        restore_backup_at(
            &config,
            &data,
            backup_dir.file_name().unwrap().to_str().unwrap(),
        )
        .unwrap();
    }

    #[test]
    fn refuses_missing_incomplete_and_traversal_backups_without_writes() {
        let temp = TestTempDir::new();
        let config = temp.path().join("config");
        let data = temp.path().join("data");
        fs::create_dir_all(&config).unwrap();
        fs::create_dir_all(data.join("backups/incomplete")).unwrap();

        assert!(restore_backup_at(&config, &data, "absent").is_err());
        assert!(restore_backup_at(&config, &data, "incomplete").is_err());
        assert!(restore_backup_at(&config, &data, "../outside").is_err());
        assert!(list_backups_at(&data).unwrap().is_empty());
        assert!(!config.join("hypr").exists());
    }

    #[test]
    fn reports_permission_errors_when_run_as_an_unprivileged_user() {
        let uid = Command::new("id").arg("-u").output().unwrap();
        if String::from_utf8_lossy(&uid.stdout).trim() == "0" {
            return;
        }
        let temp = TestTempDir::new();
        let config = temp.path().join("config");
        let data = temp.path().join("data");
        fs::create_dir_all(config.join("hypr")).unwrap();
        fs::create_dir_all(&data).unwrap();
        fs::set_permissions(&data, fs::Permissions::from_mode(0o500)).unwrap();
        assert!(create_backup_at(&config, &data, "LITE", &[]).is_err());
    }

    #[test]
    fn reports_restore_permission_errors_when_run_as_an_unprivileged_user() {
        let uid = Command::new("id").arg("-u").output().unwrap();
        if String::from_utf8_lossy(&uid.stdout).trim() == "0" {
            return;
        }
        let temp = TestTempDir::new();
        let config = temp.path().join("config");
        let data = temp.path().join("data");
        write(&config.join("hypr/hyprland.conf"), "source = original\n");
        let backup_path = create_backup_at(&config, &data, "LITE", &[]).unwrap();
        write(&config.join("hypr/hyprland.conf"), "source = changed\n");
        let destination = config.join("hypr");
        fs::set_permissions(&destination, fs::Permissions::from_mode(0o500)).unwrap();
        fs::set_permissions(
            destination.join("hyprland.conf"),
            fs::Permissions::from_mode(0o400),
        )
        .unwrap();

        assert!(restore_backup_at(
            &config,
            &data,
            Path::new(&backup_path)
                .file_name()
                .unwrap()
                .to_str()
                .unwrap()
        )
        .is_err());
        fs::set_permissions(
            destination.join("hyprland.conf"),
            fs::Permissions::from_mode(0o600),
        )
        .unwrap();
        fs::set_permissions(&destination, fs::Permissions::from_mode(0o700)).unwrap();
    }

    #[test]
    fn refuses_manifest_paths_outside_the_known_configuration_roots() {
        let temp = TestTempDir::new();
        let config = temp.path().join("config");
        let data = temp.path().join("data");
        let backup = data.join("backups/snapshot");
        fs::create_dir_all(&backup).unwrap();
        fs::write(
            backup.join("manifest.json"),
            r#"{"schema_version":1,"installation_id":"snapshot","profile":"LITE","components":[],"files":["../outside"]}"#,
        )
        .unwrap();
        assert!(restore_backup_at(&config, &data, "snapshot").is_err());
        assert!(!data.join("backups/outside").exists());
    }

    #[test]
    fn validates_all_manifest_paths_before_restoring_any_directory() {
        let temp = TestTempDir::new();
        let config = temp.path().join("config");
        let data = temp.path().join("data");
        let backup = data.join("backups/snapshot");
        write(&backup.join("hypr/hyprland.conf"), "backup\n");
        fs::write(
            backup.join("manifest.json"),
            r#"{"schema_version":1,"installation_id":"snapshot","profile":"LITE","components":[],"files":["hypr","../outside"]}"#,
        )
        .unwrap();

        assert!(restore_backup_at(&config, &data, "snapshot").is_err());
        assert!(!config.join("hypr").exists());
    }

    #[test]
    fn refuses_a_manifest_that_references_a_missing_directory() {
        let temp = TestTempDir::new();
        let config = temp.path().join("config");
        let data = temp.path().join("data");
        let backup = data.join("backups/snapshot");
        fs::create_dir_all(&backup).unwrap();
        fs::write(
            backup.join("manifest.json"),
            r#"{"schema_version":1,"installation_id":"snapshot","profile":"LITE","components":[],"files":["hypr"]}"#,
        )
        .unwrap();
        assert!(restore_backup_at(&config, &data, "snapshot").is_err());
        assert!(!config.join("hypr").exists());
    }
}
