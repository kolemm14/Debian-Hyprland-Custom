#!/usr/bin/env bash

deblestia_repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
deblestia_state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/deblestia/setup"
deblestia_manifest="$deblestia_repo_dir/manifests/components.tsv"
# shellcheck source=core/i18n.sh
source "$deblestia_repo_dir/core/i18n.sh"

deblestia_profile() {
    python3 "$deblestia_repo_dir/core/compatibility.py" --json | jq -r .profile
}

deblestia_compatibility() {
    python3 "$deblestia_repo_dir/core/compatibility.py" --json | jq -r .compatibility
}

deblestia_component_field() {
    local catalog_field component_json
    case "$2" in
        2) catalog_field=name ;;
        *) catalog_field= ;;
    esac
    if [ -f "$deblestia_repo_dir/manifests/components.json" ] &&
       [ -n "$catalog_field" ]; then
        component_json="$(python3 "$deblestia_repo_dir/core/registry/catalog.py" --component "$1")" ||
            return $?
        printf '%s\n' "$component_json" |
            python3 -c 'import json,sys; d=json.load(sys.stdin); print(d.get(sys.argv[1], ""))' "$catalog_field"
        return
    fi
    awk -F '\t' -v id="$1" -v field="$2" \
        '$0 !~ /^#/ && $1 == id {print $field; exit}' "$deblestia_manifest"
}

deblestia_components_for_profile() {
    if [ -f "$deblestia_repo_dir/manifests/profiles.json" ]; then
        python3 "$deblestia_repo_dir/core/registry/profiles.py" --validate >/dev/null ||
            return $?
        if [ -f "$deblestia_repo_dir/manifests/components.json" ]; then
            python3 "$deblestia_repo_dir/core/registry/catalog.py" --validate >/dev/null ||
                return $?
        fi
        python3 - "$deblestia_repo_dir/manifests/profiles.json" "$deblestia_manifest" \
            "$1" "$deblestia_repo_dir/manifests/components.json" <<'PY'
import json
import sys

profile_path, manifest_path, profile_id, component_catalog_path = sys.argv[1:5]
with open(profile_path, encoding="utf-8") as handle:
    profiles = json.load(handle)["profiles"]
profile = next(
    (item for item in profiles if item["id"] == profile_id.upper()),
    None,
)
if profile is None:
    raise SystemExit(f"unknown central profile: {profile_id}")

legacy_ids = set()
with open(manifest_path, encoding="utf-8") as handle:
    for line in handle:
        line = line.strip()
        if line and not line.startswith("#"):
            fields = line.split("\t")
            if len(fields) >= 1:
                legacy_ids.add(fields[0])

profile_ids = []
for section in ("installed", "recommended", "optional"):
    values = profile[section]
    if any(not isinstance(value, str) for value in values):
        raise SystemExit(f"{profile_id}: {section} must contain component IDs")
    profile_ids.extend(values)

catalog_ids = None
try:
    with open(component_catalog_path, encoding="utf-8") as handle:
        catalog = json.load(handle)
except FileNotFoundError:
    pass
else:
    catalog_ids = {component["id"] for component in catalog["components"]}

if catalog_ids is not None:
    missing_catalog_ids = sorted(set(profile_ids) - catalog_ids - {"hyprland"})
    if missing_catalog_ids:
        raise SystemExit(
            f"{profile_id}: profile components missing from components.json: "
            + ", ".join(missing_catalog_ids)
        )

selected_ids = set(profile["installed"] + profile["recommended"])
missing_installers = sorted(selected_ids - legacy_ids - {"hyprland"})
if missing_installers:
    raise SystemExit(
        f"{profile_id}: selected profile components lack a legacy installer mapping: "
        + ", ".join(missing_installers)
    )

seen = set()
for component_id in profile["installed"] + profile["recommended"]:
    if component_id != "hyprland" and component_id not in seen:
        seen.add(component_id)
        print(component_id)
PY
        return $?
    fi
    awk -F '\t' -v profile="$1" \
        '$0 !~ /^#/ && ("," $4 ",") ~ ("," profile ",") {print $1}' \
        "$deblestia_manifest"
}

deblestia_record_component() {
    mkdir -p "$deblestia_state_dir"
    touch "$deblestia_state_dir/components"
    grep -Fqx "$1" "$deblestia_state_dir/components" 2>/dev/null || \
        printf '%s\n' "$1" >>"$deblestia_state_dir/components"
}

deblestia_progress_event() {
    local event_type="$1" step="$2"
    shift 2
    local json
    json=$(jq -n --arg event "$event_type" --arg step "$step" '{event: $event, step: $step}')
    if [ -n "${1:-}" ]; then
        json=$(printf '%s\n' "$json" | jq --arg msg "$1" '. + {message: $msg}')
    fi
    if [ -n "${2:-}" ] && [ -n "${3:-}" ]; then
        json=$(printf '%s\n' "$json" | jq --argjson current "$2" --argjson total "$3" '. + {current: $current, total: $total}')
    fi
    if [ "${DEBLESTIA_PROGRESS:-0}" = 1 ]; then
        printf '%s\n' "$json"
    fi
}

deblestia_install_component() {
    local component="$1" installer label critical
    installer="$(deblestia_component_field "$component" 3)"
    label="$(deblestia_component_field "$component" 2)"
    critical="$(deblestia_component_field "$component" 5)"
    if [ -z "$installer" ] || [ ! -x "$deblestia_repo_dir/$installer" ]; then
        deblestia_t installer_missing "$component" >&2; printf '\n' >&2
        deblestia_progress_event "error" "$component" "Installer missing or not executable"
        return 1
    fi
    printf '\n'; deblestia_t installing "$label"; printf '\n'
    deblestia_progress_event "start" "$component"
    if "$deblestia_repo_dir/$installer" check && "$deblestia_repo_dir/$installer" install; then
        deblestia_record_component "$component"
        deblestia_progress_event "done" "$component"
        return 0
    fi
    if [ "$critical" = yes ]; then
        deblestia_t critical_failure "$label" >&2; printf '\n' >&2
        deblestia_progress_event "error" "$component" "Critical failure"
        return 1
    fi
    deblestia_t optional_failure "$label" >&2; printf '\n' >&2
    deblestia_progress_event "error" "$component" "Optional failure"
}

deblestia_packages() {
    printf '%s\n' hyprland waybar kitty rofi jq playerctl cava pipewire wireplumber \
        python3 python3-gi gir1.2-gtk-3.0
}

deblestia_missing_packages() {
    local package
    while IFS= read -r package; do
        dpkg-query -W -f='${db:Status-Abbrev}' "$package" 2>/dev/null | grep -q '^ii ' || \
            printf '%s\n' "$package"
    done < <(deblestia_packages)
}
