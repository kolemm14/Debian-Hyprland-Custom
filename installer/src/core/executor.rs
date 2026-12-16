use super::planner::InstallPlan;
use anyhow::{anyhow, Result};
use std::path::Path;
use std::process::Command;

pub fn execute(plan: &InstallPlan, repo_dir: &Path) -> Result<()> {
    let scripts = plan
        .components_to_install
        .iter()
        .map(|component| {
            let script_name = installer_script(component)?;
            let script = repo_dir.join(script_name);
            if !script.is_file() {
                return Err(anyhow!(
                    "Installer script for component {} not found: {}",
                    component,
                    script.display()
                ));
            }
            Ok(script)
        })
        .collect::<Result<Vec<_>>>()?;

    if plan.is_dry_run {
        println!(
            "Dry run: would install components: {:?}",
            plan.components_to_install
        );
        return Ok(());
    }

    for script in scripts {
        let status = Command::new("bash")
            .arg(&script)
            .status()
            .map_err(|e| anyhow!("Failed to execute {}: {}", script.display(), e))?;

        if !status.success() {
            return Err(anyhow!(
                "Installer script {} failed with status {}",
                script.display(),
                status
            ));
        }
    }

    Ok(())
}

fn installer_script(component: &str) -> Result<&'static str> {
    Ok(match component {
        "aurora-core" => "install-aurora.sh",
        "deblestia-bar" => "install-deblestia-bar.sh",
        "deblestia-nova-lite" => "install-deblestia-nova-lite.sh",
        "deblestia-nova" => "install-deblestia-nova.sh",
        "deblestia-shell" => "install-deblestia-shell.sh",
        "nova2" => "install-deblestia-nova2.sh",
        "caelestia-v2" => "install-custom-debian-v2.sh",
        "mpvpaper-engine" => "install-mpvpaper-engine.sh",
        "periphx" => "install-periphx.sh",
        "mirrorbridge" => "install-mirrorbridge.sh",
        _ => {
            return Err(anyhow!(
                "No installer script registered for component {component}"
            ))
        }
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::{SystemTime, UNIX_EPOCH};

    fn temporary_root() -> std::path::PathBuf {
        let nonce = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_nanos();
        let path = std::env::temp_dir().join(format!(
            "deblestia-executor-test-{}-{nonce}",
            std::process::id()
        ));
        std::fs::create_dir(&path).unwrap();
        path
    }

    #[test]
    fn maps_catalog_components_to_existing_installer_scripts() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .expect("installer parent");
        for component in [
            "aurora-core",
            "deblestia-bar",
            "deblestia-nova-lite",
            "deblestia-nova",
            "deblestia-shell",
            "nova2",
            "caelestia-v2",
            "mpvpaper-engine",
            "periphx",
            "mirrorbridge",
        ] {
            assert!(
                root.join(installer_script(component).unwrap()).is_file(),
                "missing installer for {component}"
            );
        }
    }

    #[test]
    fn rejects_unknown_components_before_running_any_installer() {
        let temp = temporary_root();
        let marker = temp.join("marker");
        std::fs::write(
            temp.join("install-deblestia-bar.sh"),
            format!("#!/bin/sh\ntouch '{}'\n", marker.display()),
        )
        .unwrap();
        let plan = InstallPlan {
            profile_id: "LITE".to_string(),
            components_to_install: vec!["deblestia-bar".to_string(), "unknown".to_string()],
            packages_needed: Vec::new(),
            files_to_create: Vec::new(),
            services_to_enable: Vec::new(),
            is_dry_run: false,
        };
        assert!(execute(&plan, &temp).is_err());
        assert!(!marker.exists());
        let dry_run = InstallPlan {
            is_dry_run: true,
            ..plan
        };
        assert!(execute(&dry_run, &temp).is_err());
        assert!(!marker.exists());
        std::fs::remove_dir_all(temp).unwrap();
    }

    #[test]
    fn rejects_missing_scripts_before_running_any_installer() {
        let temp = temporary_root();
        let plan = InstallPlan {
            profile_id: "LITE".to_string(),
            components_to_install: vec!["deblestia-bar".to_string()],
            packages_needed: Vec::new(),
            files_to_create: Vec::new(),
            services_to_enable: Vec::new(),
            is_dry_run: false,
        };
        assert!(execute(&plan, &temp).is_err());
        std::fs::remove_dir_all(temp).unwrap();
    }
}
