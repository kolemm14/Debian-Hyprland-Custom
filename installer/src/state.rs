use std::path::{Path, PathBuf};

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
        Self::resolve_repo_dir_from(
            std::env::var_os("DHC_REPO_ROOT").map(PathBuf::from),
            std::env::current_dir().ok(),
            std::env::current_exe().ok(),
        )
    }

    fn resolve_repo_dir_from(
        env_root: Option<PathBuf>,
        current_dir: Option<PathBuf>,
        current_exe: Option<PathBuf>,
    ) -> PathBuf {
        if let Some(path) = env_root {
            if path.join("manifests/profiles.json").is_file() {
                return path;
            }
        }

        for start in [
            current_dir.clone(),
            current_exe.and_then(|path| path.parent().map(PathBuf::from)),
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

        current_dir.unwrap_or_else(|| PathBuf::from("."))
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;
    use std::time::{SystemTime, UNIX_EPOCH};

    struct TestTempDir(PathBuf);

    impl TestTempDir {
        fn new() -> Self {
            let nonce = SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap()
                .as_nanos();
            let path = std::env::temp_dir().join(format!(
                "deblestia-state-test-{}-{nonce}",
                std::process::id()
            ));
            fs::create_dir(&path).unwrap();
            Self(path)
        }

        fn path(&self) -> &Path {
            &self.0
        }

        fn make_repository(&self) -> PathBuf {
            let repo = self.0.join("repository");
            fs::create_dir_all(repo.join("manifests")).unwrap();
            fs::write(repo.join("manifests/profiles.json"), "{}").unwrap();
            repo
        }
    }

    impl Drop for TestTempDir {
        fn drop(&mut self) {
            let _ = fs::remove_dir_all(&self.0);
        }
    }

    #[test]
    fn prefers_a_valid_dhc_repo_root() {
        let temp = TestTempDir::new();
        let preferred = temp.make_repository();
        let cwd_repo = temp.path().join("cwd-repository");
        fs::create_dir_all(cwd_repo.join("manifests")).unwrap();
        fs::write(cwd_repo.join("manifests/profiles.json"), "{}").unwrap();

        assert_eq!(
            InstallerState::resolve_repo_dir_from(
                Some(preferred.clone()),
                Some(cwd_repo.clone()),
                None
            ),
            preferred
        );
    }

    #[test]
    fn ignores_an_invalid_override_and_finds_the_repository_above_the_executable() {
        let temp = TestTempDir::new();
        let repo = temp.make_repository();
        let executable = repo.join("installer/target/debug/installer");
        let cwd = temp.path().join("unrelated");
        fs::create_dir_all(executable.parent().unwrap()).unwrap();
        fs::create_dir_all(&cwd).unwrap();

        assert_eq!(
            InstallerState::resolve_repo_dir_from(
                Some(temp.path().join("not-a-repository")),
                Some(cwd),
                Some(executable)
            ),
            repo
        );
    }

    #[test]
    fn finds_the_repository_from_a_nested_working_directory() {
        let temp = TestTempDir::new();
        let repo = temp.make_repository();
        let cwd = repo.join("nested/working/directory");
        fs::create_dir_all(&cwd).unwrap();

        assert_eq!(
            InstallerState::resolve_repo_dir_from(None, Some(cwd), None),
            repo
        );
    }
}
