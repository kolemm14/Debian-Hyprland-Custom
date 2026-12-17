use anyhow::{anyhow, Context, Result};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use super::hardware::HardwareInfo;
use super::profiles::find_repo_root;

const PROFILE_IDS: [&str; 3] = ["LITE", "BALANCED", "FULL"];

#[derive(Debug, Serialize, Deserialize, Clone)]
pub struct CompatibilityResult {
    pub compatibility: String,
    pub profile: String,
    pub performance_score: u32,
    pub reasons: Vec<String>,
}

#[derive(Debug, Clone)]
struct ProfileRequirements {
    id: String,
    ram_mb: u32,
    storage_mb: u32,
    threads: u32,
}

pub fn evaluate(info: &HardwareInfo) -> Result<CompatibilityResult> {
    let repo_root = find_repo_root(Path::new("."))
        .ok_or_else(|| anyhow!("central profile catalog not found; set DHC_REPO_ROOT"))?;
    evaluate_with_catalog(info, &repo_root.join("manifests/profiles.json"))
}

fn evaluate_with_catalog(info: &HardwareInfo, catalog_path: &Path) -> Result<CompatibilityResult> {
    let catalog: Value = serde_json::from_slice(
        &fs::read(catalog_path)
            .with_context(|| format!("failed to read {}", catalog_path.display()))?,
    )
    .with_context(|| format!("failed to parse {}", catalog_path.display()))?;
    let requirements = load_requirements(&catalog)?;
    evaluate_with_requirements(info, &requirements)
}

fn load_requirements(catalog: &Value) -> Result<Vec<ProfileRequirements>> {
    if catalog["schema"].as_u64() != Some(1) {
        return Err(anyhow!("unsupported central profile catalog schema"));
    }
    let profiles = catalog["profiles"]
        .as_array()
        .ok_or_else(|| anyhow!("central profile catalog is missing profiles"))?;
    let mut by_id = BTreeMap::new();

    for profile in profiles {
        let id = profile["id"]
            .as_str()
            .ok_or_else(|| anyhow!("central profile has no id"))?;
        let values = &profile["requirements"];
        let levels = &values["levels"];
        let valid_levels = levels.as_object().is_some_and(|levels| {
            levels.len() == 3
                && levels["ram"].as_str() == Some("recommended")
                && levels["threads"].as_str() == Some("recommended")
                && levels["storage"].as_str() == Some("informational")
        });
        if !valid_levels {
            return Err(anyhow!("{id}: unsupported hardware requirement levels"));
        }

        let parse_threshold = |key: &str| -> Result<u32> {
            values[key]
                .as_u64()
                .and_then(|value| u32::try_from(value).ok())
                .filter(|value| *value > 0)
                .ok_or_else(|| anyhow!("{id}: invalid requirements.{key}"))
        };
        let requirement = ProfileRequirements {
            id: id.to_string(),
            ram_mb: parse_threshold("min_ram_mb")?,
            storage_mb: parse_threshold("min_storage_mb")?,
            threads: parse_threshold("min_threads")?,
        };
        if by_id.insert(id.to_string(), requirement).is_some() {
            return Err(anyhow!("duplicate profile id: {id}"));
        }
    }

    if by_id.len() != PROFILE_IDS.len()
        || PROFILE_IDS
            .iter()
            .any(|profile_id| !by_id.contains_key(*profile_id))
    {
        return Err(anyhow!(
            "central profile catalog must define LITE, BALANCED, and FULL"
        ));
    }
    Ok(PROFILE_IDS
        .iter()
        .map(|id| by_id.get(*id).expect("validated profile id").clone())
        .collect())
}

fn select_profile(ram_mb: u32, threads: u32, requirements: &[ProfileRequirements]) -> &str {
    if ram_mb == 0 || threads == 0 {
        return "LITE";
    }
    requirements
        .iter()
        .rev()
        .find(|profile| ram_mb >= profile.ram_mb && threads >= profile.threads)
        .map(|profile| profile.id.as_str())
        .unwrap_or("LITE")
}

fn evaluate_with_requirements(
    info: &HardwareInfo,
    requirements: &[ProfileRequirements],
) -> Result<CompatibilityResult> {
    let mut reasons = Vec::new();
    let supported_arch = matches!(
        info.system.architecture.as_str(),
        "x86_64" | "amd64" | "aarch64" | "arm64"
    );
    let debian = info.system.distribution == "debian";
    let restricted_environment = info.virtualization.starts_with("container");
    let graphics = info.hardware.gpu_type == "hw_accelerated"
        || (restricted_environment
            && !info.hardware.gpu.is_empty()
            && info.software.hyprland_installed);
    let software = info.hardware.gpu_type == "software";

    let mut compatibility = "RECOMMENDED";
    if !debian || !supported_arch || !graphics {
        compatibility = "UNSUPPORTED";
    } else if software || (info.virtualization != "none" && !restricted_environment) {
        compatibility = "LIMITED";
    } else if !info.software.hyprland_installed {
        compatibility = "COMPATIBLE";
    }

    if !debian {
        reasons.push("distribution non Debian".to_string());
    }
    if !supported_arch {
        reasons.push("architecture non prise en charge".to_string());
    }
    if !graphics {
        reasons.push("accélération graphique non détectée".to_string());
    }
    if software {
        reasons.push("rendu logiciel llvmpipe".to_string());
    }
    if info.virtualization != "none" && !restricted_environment {
        reasons.push("machine virtuelle détectée (profil LITE recommandé)".to_string());
    }

    let profile = if compatibility == "UNSUPPORTED" {
        "LEGACY"
    } else if (info.virtualization != "none" && !restricted_environment) || software {
        "LITE"
    } else {
        select_profile(
            info.hardware.ram_mb,
            info.hardware.cpu_threads,
            requirements,
        )
    };

    if compatibility != "UNSUPPORTED" {
        let lite = requirements
            .iter()
            .find(|profile| profile.id == "LITE")
            .expect("validated profile requirements");
        if info.hardware.ram_mb == 0 || info.hardware.cpu_threads == 0 {
            reasons.push(
                "RAM ou threads non détectés; profil LITE conseillé par défaut (seuils non bloquants)"
                    .to_string(),
            );
        } else if info.hardware.ram_mb < lite.ram_mb || info.hardware.cpu_threads < lite.threads {
            reasons.push("ressources matérielles limitées (profil LITE recommandé)".to_string());
        }

        if let Some(selected) = requirements.iter().find(|item| item.id == profile) {
            match info.hardware.storage_free_mb {
                None => reasons.push(
                    "espace disque libre non détecté (seuil informatif non évalué)".to_string(),
                ),
                Some(free_mb) if free_mb < selected.storage_mb => reasons.push(
                    "espace disque inférieur au repère informatif du profil conseillé".to_string(),
                ),
                Some(_) => {}
            }
        }
    }

    let ram_gib = info.hardware.ram_mb / 1024;
    let score = std::cmp::min(100, ram_gib * 3 + info.hardware.cpu_threads * 4);

    Ok(CompatibilityResult {
        compatibility: compatibility.to_string(),
        profile: profile.to_string(),
        performance_score: score,
        reasons,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::core::hardware::{HardwareDetails, SoftwareInfo, SystemInfo};

    fn info(ram_mb: u32, threads: u32, storage_mb: u32) -> HardwareInfo {
        HardwareInfo {
            schema_version: 1,
            status: "ok".to_string(),
            system: SystemInfo {
                distribution: "debian".to_string(),
                version: "13".to_string(),
                codename: "trixie".to_string(),
                architecture: "x86_64".to_string(),
                kernel: "test".to_string(),
            },
            hardware: HardwareDetails {
                cpu: "test".to_string(),
                cpu_threads: threads,
                ram_mb,
                gpu: vec!["test gpu".to_string()],
                gpu_type: "hw_accelerated".to_string(),
                storage_free_mb: Some(storage_mb),
                battery: false,
            },
            software: SoftwareInfo {
                session: "wayland".to_string(),
                wayland: true,
                display_manager: "gdm3".to_string(),
                hyprland_installed: true,
                gnome_installed: false,
                current_desktop: "Hyprland".to_string(),
            },
            virtualization: "none".to_string(),
        }
    }

    fn evaluate_test(info: &HardwareInfo) -> CompatibilityResult {
        let root = Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .expect("installer directory parent is repository root");
        evaluate_with_catalog(info, &root.join("manifests/profiles.json")).unwrap()
    }

    fn requirements() -> Vec<ProfileRequirements> {
        let catalog: Value =
            serde_json::from_str(include_str!("../../../manifests/profiles.json")).unwrap();
        load_requirements(&catalog).unwrap()
    }

    fn info_without_storage(ram_mb: u32, threads: u32) -> HardwareInfo {
        let mut info = info(ram_mb, threads, 0);
        info.hardware.storage_free_mb = None;
        info
    }

    #[test]
    fn resource_boundaries_follow_central_profile_recommendations() {
        let requirements = requirements();
        let lite_thresholds = &requirements[0];
        let balanced_thresholds = &requirements[1];
        let full_thresholds = &requirements[2];
        let ample_storage = full_thresholds.storage_mb + 1;
        let lite = info(
            lite_thresholds.ram_mb - 1,
            lite_thresholds.threads - 1,
            ample_storage,
        );
        let result = evaluate_test(&lite);
        assert_eq!(result.profile, "LITE");
        assert_ne!(result.compatibility, "UNSUPPORTED");
        assert!(result
            .reasons
            .contains(&"ressources matérielles limitées (profil LITE recommandé)".to_string()));
        assert_eq!(
            evaluate_test(&info(
                lite_thresholds.ram_mb,
                lite_thresholds.threads - 1,
                ample_storage,
            ))
            .profile,
            "LITE"
        );
        let lite_exact = evaluate_test(&info(
            lite_thresholds.ram_mb,
            lite_thresholds.threads,
            ample_storage,
        ));
        assert_eq!(lite_exact.profile, "LITE");
        assert!(!lite_exact
            .reasons
            .contains(&"ressources matérielles limitées (profil LITE recommandé)".to_string()));
        assert_eq!(
            evaluate_test(&info(
                lite_thresholds.ram_mb + 1,
                lite_thresholds.threads + 1,
                ample_storage,
            ))
            .profile,
            "LITE"
        );

        let below_balanced_ram = evaluate_test(&info(
            balanced_thresholds.ram_mb - 1,
            balanced_thresholds.threads,
            ample_storage,
        ));
        assert_eq!(below_balanced_ram.profile, "LITE");
        let below_balanced_threads = evaluate_test(&info(
            balanced_thresholds.ram_mb,
            balanced_thresholds.threads - 1,
            ample_storage,
        ));
        assert_eq!(below_balanced_threads.profile, "LITE");
        let balanced = evaluate_test(&info(
            balanced_thresholds.ram_mb,
            balanced_thresholds.threads,
            ample_storage,
        ));
        assert_eq!(balanced.profile, "BALANCED");
        let balanced_above = evaluate_test(&info(
            balanced_thresholds.ram_mb + 1,
            balanced_thresholds.threads + 1,
            ample_storage,
        ));
        assert_eq!(balanced_above.profile, "BALANCED");

        assert_eq!(
            evaluate_test(&info(
                full_thresholds.ram_mb - 1,
                full_thresholds.threads,
                ample_storage,
            ))
            .profile,
            "BALANCED"
        );
        assert_eq!(
            evaluate_test(&info(
                full_thresholds.ram_mb,
                full_thresholds.threads - 1,
                ample_storage,
            ))
            .profile,
            "BALANCED"
        );
        assert_eq!(
            evaluate_test(&info(
                full_thresholds.ram_mb,
                full_thresholds.threads,
                ample_storage,
            ))
            .profile,
            "FULL"
        );
        assert_eq!(
            evaluate_test(&info(
                full_thresholds.ram_mb + 1,
                full_thresholds.threads + 1,
                ample_storage,
            ))
            .profile,
            "FULL"
        );
    }

    #[test]
    fn storage_is_informational_and_does_not_change_the_recommended_profile() {
        let requirements = requirements();
        let balanced = &requirements[1];
        for (storage_mb, expected_advice) in [
            (0, true),
            (balanced.storage_mb - 1, true),
            (balanced.storage_mb, false),
            (balanced.storage_mb + 1, false),
        ] {
            let result = evaluate_test(&info(balanced.ram_mb, balanced.threads, storage_mb));
            assert_eq!(result.profile, "BALANCED");
            assert_eq!(
                result.reasons.contains(
                    &"espace disque inférieur au repère informatif du profil conseillé".to_string()
                ),
                expected_advice
            );
        }
    }

    #[test]
    fn unknown_hardware_measurements_are_advisory() {
        let requirements = requirements();
        let balanced = &requirements[1];
        let ample_storage = requirements[2].storage_mb + 1;
        let result = evaluate_test(&info(0, balanced.threads, ample_storage));
        assert_eq!(result.profile, "LITE");
        assert_ne!(result.compatibility, "UNSUPPORTED");
        assert!(result.reasons.contains(
            &"RAM ou threads non détectés; profil LITE conseillé par défaut (seuils non bloquants)"
                .to_string()
        ));

        let result = evaluate_test(&info(balanced.ram_mb, 0, ample_storage));
        assert_eq!(result.profile, "LITE");
        assert_ne!(result.compatibility, "UNSUPPORTED");
        assert!(result.reasons.contains(
            &"RAM ou threads non détectés; profil LITE conseillé par défaut (seuils non bloquants)"
                .to_string()
        ));
    }

    #[test]
    fn unknown_storage_is_reported_as_unavailable() {
        let requirements = requirements();
        let balanced = &requirements[1];
        let result = evaluate_test(&info_without_storage(balanced.ram_mb, balanced.threads));
        assert_eq!(result.profile, "BALANCED");
        assert!(result.reasons.contains(
            &"espace disque libre non détecté (seuil informatif non évalué)".to_string()
        ));
    }

    #[test]
    fn rejects_invalid_catalog_schema_and_requirement_classifications() {
        let valid_catalog: Value =
            serde_json::from_str(include_str!("../../../manifests/profiles.json")).unwrap();
        let mut invalid_schema = valid_catalog.clone();
        invalid_schema["schema"] = Value::Number(2.into());
        assert!(load_requirements(&invalid_schema).is_err());

        let mut catalog = valid_catalog;
        catalog["profiles"][0]["requirements"]["levels"]["storage"] =
            Value::String("recommended".to_string());
        assert!(load_requirements(&catalog).is_err());
    }
}
