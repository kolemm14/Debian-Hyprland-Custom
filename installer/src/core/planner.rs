use super::profiles::Profile;
use anyhow::{anyhow, Context, Result};
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::Path;

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct InstallPlan {
    pub profile_id: String,
    pub components_to_install: Vec<String>,
    pub packages_needed: Vec<String>,
    pub files_to_create: Vec<String>,
    pub services_to_enable: Vec<String>,
    pub is_dry_run: bool,
}

pub fn create_plan(profile: &Profile, manifest_path: &Path, dry_run: bool) -> Result<InstallPlan> {
    let mut plan = InstallPlan {
        profile_id: profile.profile.id.clone(),
        components_to_install: Vec::new(),
        packages_needed: Vec::new(),
        files_to_create: Vec::new(),
        services_to_enable: Vec::new(),
        is_dry_run: dry_run,
    };

    let repo_root = manifest_path
        .parent()
        .and_then(|path| path.parent())
        .unwrap_or_else(|| Path::new("."));
    let central_components = repo_root.join("manifests/components.json");
    let central_profiles = repo_root.join("manifests/profiles.json");

    if central_profiles.exists() || central_components.exists() {
        if !central_profiles.exists() {
            return Err(anyhow!(
                "Central profile catalog missing: {}",
                central_profiles.display()
            ));
        }
        if !central_components.exists() {
            return Err(anyhow!(
                "Central component catalog missing: {}",
                central_components.display()
            ));
        }
        let profiles: serde_json::Value = serde_json::from_slice(
            &fs::read(central_profiles).context("Failed to read central profiles")?,
        )
        .context("Failed to parse central profiles")?;
        let components: serde_json::Value = serde_json::from_slice(
            &fs::read(central_components).context("Failed to read central components")?,
        )
        .context("Failed to parse central components")?;
        if profiles["schema"].as_u64() != Some(1)
            || !profiles["profiles"].is_array()
            || components["schema"].as_u64() != Some(1)
            || !components["components"].is_array()
        {
            return Err(anyhow!("Invalid central Deblestia registry schema"));
        }
        let profile_id = profile.profile.id.to_ascii_uppercase();
        let definition = profiles["profiles"]
            .as_array()
            .and_then(|profiles| {
                profiles.iter().find(|item| {
                    item["id"]
                        .as_str()
                        .unwrap_or_default()
                        .eq_ignore_ascii_case(&profile_id)
                })
            })
            .ok_or_else(|| anyhow!("Unknown central profile {profile_id}"))?;
        let catalog_ids = components["components"]
            .as_array()
            .map(|items| {
                items
                    .iter()
                    .filter_map(|item| item["id"].as_str())
                    .collect::<std::collections::HashSet<_>>()
            })
            .unwrap_or_default();
        for section in ["installed", "recommended"] {
            if let Some(ids) = definition[section].as_array() {
                for id in ids.iter().filter_map(|value| value.as_str()) {
                    if id != "hyprland" {
                        if !catalog_ids.contains(id) {
                            return Err(anyhow!(
                                "Central profile {profile_id} references unknown component {id}"
                            ));
                        }
                        if !plan.components_to_install.contains(&id.to_string()) {
                            plan.components_to_install.push(id.to_string());
                        }
                    }
                }
            }
        }
        return Ok(plan);
    }

    if manifest_path.exists() {
        let content = fs::read_to_string(manifest_path).context("Failed to read manifest")?;
        for line in content.lines().skip(1) {
            let parts: Vec<&str> = line.split('\t').collect();
            if parts.len() >= 4 {
                let id = parts[0];
                let _profiles = parts[3];
                // For simplicity, add if it matches our basic components
                if (id == "deblestia-bar" && profile.components.deblestia_bar)
                    || (id == "deblestia-nova-lite" && profile.components.nova_lite)
                    || (id == "deblestia-nova" && profile.components.deblestia_nova)
                    || (id == "deblestia-shell" && profile.components.deblestia_shell)
                    || (id == "aurora-core" && profile.components.aurora_core)
                    || (id == "mpvpaper-engine" && profile.components.mpvpaper_engine)
                    || (id == "periphx" && profile.components.periphx)
                    || (id == "mirrorbridge" && profile.components.mirrorbridge)
                {
                    plan.components_to_install.push(id.to_string());
                }
            }
        }
    }

    Ok(plan)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::core::profiles::load_profile;

    #[test]
    fn balanced_plan_matches_central_profile() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        let repo = root.parent().expect("installer parent");
        let profile = load_profile(root.join("data/profiles/balanced.toml")).unwrap();
        let plan = create_plan(&profile, &repo.join("manifests/components.tsv"), true).unwrap();
        assert_eq!(plan.profile_id, "BALANCED");
        assert!(plan
            .components_to_install
            .contains(&"deblestia-bar".to_string()));
        assert!(plan
            .components_to_install
            .contains(&"mpvpaper-engine".to_string()));
        assert!(plan.components_to_install.contains(&"periphx".to_string()));
        assert!(!plan
            .components_to_install
            .contains(&"mirrorbridge".to_string()));
    }

    #[test]
    fn full_plan_uses_nova_shell_without_optional_mirrorbridge() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        let repo = root.parent().expect("installer parent");
        let profile = load_profile(root.join("data/profiles/full.toml")).unwrap();
        let plan = create_plan(&profile, &repo.join("manifests/components.tsv"), true).unwrap();
        assert_eq!(plan.profile_id, "FULL");
        assert!(plan
            .components_to_install
            .contains(&"deblestia-nova".to_string()));
        assert!(plan
            .components_to_install
            .contains(&"mpvpaper-engine".to_string()));
        assert!(plan.components_to_install.contains(&"periphx".to_string()));
        assert!(!plan
            .components_to_install
            .contains(&"deblestia-nova-lite".to_string()));
        assert!(!plan
            .components_to_install
            .contains(&"mirrorbridge".to_string()));
    }
}
