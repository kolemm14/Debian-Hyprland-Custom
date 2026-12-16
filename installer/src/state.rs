use std::path::PathBuf;

#[derive(Debug, Clone)]
pub enum InstallerPage {
    Welcome,
    Diagnostic,
    Recommendation,
    Custom,
    Plan,
    Confirmation,
    Progress,
    Verification,
    Finish,
}

#[derive(Debug, Clone)]
pub struct HardwareInfo {
    pub cpu: String,
    pub ram: u64,
}

#[derive(Debug, Clone)]
pub struct CompatibilityResult {
    pub is_compatible: bool,
    pub issues: Vec<String>,
}

#[derive(Debug, Clone)]
pub struct InstallerState {
    pub current_page: InstallerPage,
    pub hardware_info: Option<HardwareInfo>,
    pub compatibility: Option<CompatibilityResult>,
    pub selected_profile: Option<String>,
    pub selected_components: Vec<String>,
    pub dry_run: bool,
    pub language: String,
    pub repo_dir: PathBuf,
    pub installation_log: Vec<String>,
}

impl InstallerState {
    pub fn new() -> Self {
        let repo_dir = Self::resolve_repo_dir();
        Self {
            current_page: InstallerPage::Welcome,
            hardware_info: None,
            compatibility: None,
            selected_profile: None,
            selected_components: Vec::new(),
            dry_run: false,
            language: "en".to_string(),
            repo_dir,
            installation_log: Vec::new(),
        }
    }

    pub fn resolve_repo_dir() -> PathBuf {
        if let Ok(path) = std::env::var("DHC_REPO_ROOT") {
            let path = PathBuf::from(path);
            if path.join("manifests/profiles.json").is_file() {
                return path;
            }
        }

        for start in [
            std::env::current_dir().ok(),
            std::env::current_exe()
                .ok()
                .and_then(|path| path.parent().map(PathBuf::from)),
        ]
        .into_iter()
        .flatten()
        {
            let mut current = Some(start.as_path());
            while let Some(directory) = current {
                if directory.join("manifests/profiles.json").is_file() {
                    return directory.to_path_buf();
                }
                current = directory.parent();
            }
        }

        std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
    }
}
