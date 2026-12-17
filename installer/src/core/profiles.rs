use anyhow::{Context, Result};
use serde::{Deserialize, Serialize};
use std::fs;
use std::path::Path;
use std::path::PathBuf;

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct ProfileDef {
    pub id: String,
    pub name: String,
    pub display_name_en: String,
    pub display_name_fr: String,
    pub description_en: String,
    pub description_fr: String,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct ComponentsConfig {
    #[serde(default)]
    pub hyprland: bool,
    #[serde(default)]
    pub deblestia_bar: bool,
    #[serde(default)]
    pub nova_lite: bool,
    #[serde(default)]
    pub notifications: bool,
    #[serde(default)]
    pub launcher: bool,
    #[serde(default)]
    pub lockscreen: bool,
    #[serde(default)]
    pub mpvpaper_engine: bool,
    #[serde(default)]
    pub periphx: bool,
    #[serde(default)]
    pub mirrorbridge: bool,
    #[serde(default)]
    pub deblestia_nova: bool,
    #[serde(default)]
    pub deblestia_shell: bool,
    #[serde(default)]
    pub aurora_core: bool,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct VisualConfig {
    pub animations: String,
    pub blur: String,
    pub heavy_effects: bool,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct PerformanceConfig {
    pub default_wallpaper_profile: String,
    pub optional_background_services: bool,
}

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct Profile {
    pub profile: ProfileDef,
    pub components: ComponentsConfig,
    pub visual: VisualConfig,
    pub performance: PerformanceConfig,
}

pub fn load_profile<P: AsRef<Path>>(path: P) -> Result<Profile> {
    let path = path.as_ref();

    if let Some(repo_root) = find_repo_root(path) {
        let profile_catalog = repo_root.join("manifests/profiles.json");
        if profile_catalog.exists() {
            let content = fs::read_to_string(&profile_catalog)
                .with_context(|| format!("Failed to read {}", profile_catalog.display()))?;
            let catalog: serde_json::Value = serde_json::from_slice(content.as_bytes())
                .with_context(|| format!("Failed to parse {}", profile_catalog.display()))?;
            if catalog["schema"].as_u64() != Some(1) || !catalog["profiles"].is_array() {
                return Err(anyhow::anyhow!(
                    "{}: unsupported central profile catalog",
                    profile_catalog.display()
                ));
            }
            if let Some(profile_id) = path.file_stem().and_then(|value| value.to_str()) {
                if let Some(definition) = catalog["profiles"].as_array().and_then(|profiles| {
                    profiles.iter().find(|item| {
                        item["id"]
                            .as_str()
                            .map(|id| id.eq_ignore_ascii_case(profile_id))
                            .unwrap_or(false)
                    })
                }) {
                    for field in [
                        "id",
                        "name",
                        "description",
                        "installed",
                        "recommended",
                        "optional",
                        "compatible_variants",
                        "visual",
                        "services",
                        "performance",
                        "requirements",
                        "conflicts",
                    ] {
                        if definition.get(field).is_none() {
                            return Err(anyhow::anyhow!(
                                "{}: central profile {} missing field {}",
                                profile_catalog.display(),
                                profile_id,
                                field
                            ));
                        }
                    }
                    return Ok(Profile {
                        profile: ProfileDef {
                            id: definition["id"].as_str().unwrap_or(profile_id).to_string(),
                            name: definition["name"]
                                .as_str()
                                .unwrap_or(profile_id)
                                .to_string(),
                            display_name_en: definition["name"]
                                .as_str()
                                .unwrap_or(profile_id)
                                .to_string(),
                            display_name_fr: definition["name"]
                                .as_str()
                                .unwrap_or(profile_id)
                                .to_string(),
                            description_en: definition["description"]
                                .as_str()
                                .unwrap_or_default()
                                .to_string(),
                            description_fr: definition["description"]
                                .as_str()
                                .unwrap_or_default()
                                .to_string(),
                        },
                        components: components_from_profile(definition),
                        visual: VisualConfig {
                            animations: definition["visual"]["animations"]
                                .as_str()
                                .unwrap_or("normal")
                                .to_string(),
                            blur: definition["visual"]["blur"]
                                .as_str()
                                .unwrap_or("enabled")
                                .to_string(),
                            heavy_effects: definition["visual"]["heavy_effects"]
                                .as_bool()
                                .unwrap_or(false),
                        },
                        performance: PerformanceConfig {
                            default_wallpaper_profile: definition["performance"]
                                ["default_wallpaper_profile"]
                                .as_str()
                                .unwrap_or("balanced")
                                .to_string(),
                            optional_background_services: definition["performance"]
                                ["optional_background_services"]
                                .as_bool()
                                .unwrap_or(false),
                        },
                    });
                }
                return Err(anyhow::anyhow!(
                    "{}: unknown central profile {}",
                    profile_catalog.display(),
                    profile_id
                ));
            }
        }
    }

    let content = fs::read_to_string(path)?;
    let profile: Profile = toml::from_str(&content)?;
    Ok(profile)
}

pub fn find_repo_root(path: &Path) -> Option<PathBuf> {
    if let Ok(path) = std::env::var("DHC_REPO_ROOT") {
        let path = PathBuf::from(path);
        if path.join("manifests/profiles.json").is_file() {
            return Some(path);
        }
    }

    for start in [
        std::env::current_dir().ok(),
        std::env::current_exe()
            .ok()
            .and_then(|value| value.parent().map(PathBuf::from)),
    ]
    .into_iter()
    .flatten()
    {
        let mut current = Some(start.as_path());
        while let Some(directory) = current {
            if directory.join("manifests/profiles.json").is_file() {
                return Some(directory.to_path_buf());
            }
            current = directory.parent();
        }
    }

    let mut current = path.parent();
    while let Some(directory) = current {
        if directory.join("manifests/profiles.json").is_file() {
            return Some(directory.to_path_buf());
        }
        current = directory.parent();
    }
    None
}

fn components_from_profile(definition: &serde_json::Value) -> ComponentsConfig {
    let contains = |key: &str| {
        ["installed", "recommended"]
            .iter()
            .filter_map(|section| definition[*section].as_array())
            .flatten()
            .filter_map(|value| value.as_str())
            .any(|value| value == key)
    };
    ComponentsConfig {
        hyprland: contains("hyprland"),
        deblestia_bar: contains("deblestia-bar"),
        nova_lite: contains("deblestia-nova-lite"),
        notifications: true,
        launcher: true,
        lockscreen: true,
        mpvpaper_engine: contains("mpvpaper-engine"),
        periphx: contains("periphx"),
        mirrorbridge: contains("mirrorbridge"),
        deblestia_nova: contains("deblestia-nova"),
        deblestia_shell: contains("deblestia-shell"),
        aurora_core: contains("aurora-core"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn loads_lite_from_central_profile_catalog() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        let path = root.join("data/profiles/lite.toml");
        let profile = load_profile(path).expect("lite profile should load");
        assert_eq!(profile.profile.id, "LITE");
        assert!(!profile.components.deblestia_bar);
        assert!(profile.components.nova_lite);
        assert!(!profile.components.mpvpaper_engine);
        assert!(!profile.components.periphx);
        assert!(!profile.components.mirrorbridge);
    }

    #[test]
    fn loads_balanced_recommended_components_from_central_catalog() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        let profile = load_profile(root.join("data/profiles/balanced.toml")).unwrap();
        assert_eq!(profile.profile.id, "BALANCED");
        assert!(profile.components.deblestia_bar);
        assert!(!profile.components.nova_lite);
        assert!(profile.components.mpvpaper_engine);
        assert!(profile.components.periphx);
        assert!(!profile.components.mirrorbridge);
    }

    #[test]
    fn loads_full_without_preselecting_optional_mirrorbridge() {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"));
        let profile = load_profile(root.join("data/profiles/full.toml")).unwrap();
        assert_eq!(profile.profile.id, "FULL");
        assert!(profile.components.deblestia_nova);
        assert!(profile.components.mpvpaper_engine);
        assert!(profile.components.periphx);
        assert!(!profile.components.mirrorbridge);
    }

    #[test]
    fn rejects_invalid_central_profile_catalog_instead_of_falling_back() {
        let temporary =
            std::env::temp_dir().join(format!("deblestia-invalid-profile-{}", std::process::id()));
        std::fs::create_dir_all(temporary.join("manifests")).unwrap();
        std::fs::write(
            temporary.join("manifests/profiles.json"),
            r#"{"schema":1,"profiles":[]}"#,
        )
        .unwrap();
        let requested = temporary.join("lite.toml");
        std::env::set_var("DHC_REPO_ROOT", &temporary);
        let result = load_profile(&requested);
        std::env::remove_var("DHC_REPO_ROOT");
        assert!(result.is_err());
        std::fs::remove_dir_all(temporary).unwrap();
    }
}
