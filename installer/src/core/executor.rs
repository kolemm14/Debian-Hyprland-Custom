use super::planner::InstallPlan;
use anyhow::{anyhow, Result};
use std::process::Command;

pub fn execute(plan: &InstallPlan) -> Result<()> {
    if plan.is_dry_run {
        println!(
            "Dry run: would install components: {:?}",
            plan.components_to_install
        );
        return Ok(());
    }

    for component in &plan.components_to_install {
        // Find installer script
        let repo_dir = std::env::var("DHC_REPO_ROOT").unwrap_or_else(|_| {
            std::env::current_dir()
                .unwrap_or_else(|_| ".".into())
                .display()
                .to_string()
        });
        let script = format!("{}/install-{}.sh", repo_dir, component);
        if std::path::Path::new(&script).exists() {
            let status = Command::new("bash")
                .arg(&script)
                .status()
                .map_err(|e| anyhow!("Failed to execute {}: {}", script, e))?;

            if !status.success() {
                return Err(anyhow!(
                    "Installer script {} failed with status {}",
                    script,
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
