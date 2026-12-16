use super::planner::InstallPlan;
use anyhow::{anyhow, Result};
use std::path::Path;
use std::process::Command;

pub fn execute(plan: &InstallPlan, repo_dir: &Path) -> Result<()> {
    if plan.is_dry_run {
        println!(
            "Dry run: would install components: {:?}",
            plan.components_to_install
        );
        return Ok(());
    }

    for component in &plan.components_to_install {
        // Find installer script
        let script_name = match component.as_str() {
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
            _ => continue,
        };
        let script = repo_dir.join(script_name);
        if std::path::Path::new(&script).exists() {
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
        } else {
            // Just simulate
            println!("Simulating installation of {}", component);
        }
    }

    Ok(())
}
