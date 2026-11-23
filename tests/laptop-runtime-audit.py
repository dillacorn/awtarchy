#!/usr/bin/env python3
"""Read-only, privacy-bounded laptop evidence for Awtarchy issue acceptance.

Never interpret a successful probe as proof of reboot persistence, live capture
exclusion, HDR stability, a fresh installation, or upstream portal behavior.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tomllib

LIMIT = 512 * 1024
APP_ID = "^awtarchy-umbriel-quickshell$"
SHARED = (
    "default_applications.py", "default_terminal.sh", "foot_theme_live.py",
    "quickshell_theme_restore.sh", "quickshell_application_state.sh",
    "idle_inhibitor_global.sh", "obs_output_active.sh", "login_sound.sh",
    "screenshot_sound.sh", "quickshell_volume.sh", "quickshell_wireguard.sh",
    "cpu_temp.sh", "system_temperatures.sh", "memory_topology.sh",
    "quickshell_battery_health.sh", "quickshell_battery_care.sh",
    "awtwall.sh",
)
ALLOWED = {
    ("umbriel", "outputs", "--json"),
    ("umbriel", "color", "--json"),
    ("umbriel", "windows", "--json"),
    ("umbriel", "config", "get", "window_rule", "--json"),
    ("systemctl", "is-active", "tlp.service"),
    ("systemctl", "is-active", "power-profiles-daemon.service"),
    ("systemctl", "is-active", "tuned.service"),
}


def safe_file(path: Path) -> bool:
    try:
        info = path.lstat()
        return (stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid()
                and info.st_size <= LIMIT)
    except OSError:
        return False


def content(path: Path) -> str | None:
    if not safe_file(path):
        return None
    try:
        # Opening is read-only. Inspect only bounded, user-owned regular files.
        with path.open("rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                return None
            data = stream.read(LIMIT + 1)
        return data.decode("utf-8") if len(data) <= LIMIT else None
    except (OSError, UnicodeError):
        return None


def native_toml(path: Path) -> dict | None:
    value = content(path)
    if value is None:
        return None
    try:
        data = tomllib.loads(value)
        return data if isinstance(data, dict) else None
    except (ValueError, TypeError):
        return None


def query(argv: list[str]) -> tuple[bool, str]:
    validate = (len(argv) == 6 and argv[:4] ==
                ["umbriel", "config", "validate", "-c"]
                and argv[-1] == "--json")
    if tuple(argv) not in ALLOWED and not validate:
        raise ValueError("Probe command not allowlisted")
    try:
        response = subprocess.run(argv, capture_output=True, text=True,
                                  timeout=6, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return False, ""
    if response.returncode or len(response.stdout) > LIMIT:
        return False, ""
    return True, response.stdout


def unpack(raw: str) -> object:
    try:
        value = json.loads(raw)
        if isinstance(value, dict) and "ok" in value and "err" not in value:
            return value["ok"]
        return value
    except (ValueError, TypeError):
        return None


def workspace(value: object) -> str:
    if isinstance(value, dict):
        value = value.get("name", value.get("num", value.get("id")))
    if isinstance(value, int) and 0 <= value <= 999:
        return str(value)
    if isinstance(value, str):
        result = re.search(r"(?:^|:)([0-9]{1,3})$", value)
        if result:
            return result.group(1)
    return "unknown"


def check(state: str, detail: str, **extra) -> dict:
    return {"status": state, "detail": detail, **extra}


def report(home: Path, env: dict, source: Path) -> dict:
    override = env.get("XDG_CONFIG_HOME", "")
    config = Path(override) if override.startswith("/") else home / ".config"
    desktop = env.get("XDG_CURRENT_DESKTOP", "").lower().strip()
    desktop = desktop if desktop in ("umbriel", "sway", "hyprland") else "other"
    wayland = bool(env.get("WAYLAND_DISPLAY"))
    live = desktop == "umbriel" and wayland and bool(shutil.which("umbriel"))
    evidence = {
        "schema": "awtarchy-laptop-evidence-v1", "source_sha": "unknown",
        "desktop": desktop, "wayland": wayland, "checks": {},
        "limitations": [
            "fresh installs and personalized upgrades not performed",
            "reboot and relogin persistence not performed",
            "screenshot, recording and portal capture pixels not inspected",
            "OBS and non-OBS requesters not compared",
            "game HDR oscillation not reproduced",
        ],
    }
    try:
        git = subprocess.run(
            ["git", "-C", str(source), "rev-parse", "--verify", "HEAD"],
            capture_output=True, text=True, timeout=5, check=False)
        if git.returncode == 0 and re.fullmatch(r"[0-9a-f]{40}\n?", git.stdout):
            evidence["source_sha"] = git.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    c = evidence["checks"]

    entry = config / "umbriel/config.toml"
    native = native_toml(entry)
    files = native.get("include", {}).get("files", []) if native else []
    includes = (isinstance(files, list)
                and "awtarchy/config/config.toml" in files
                and all("migrated.toml" not in str(item) for item in files))
    owned_native = native_toml(config / "umbriel/awtarchy/config/config.toml")
    c["347"] = check(
        "observed" if includes and owned_native else "not-tested",
        "Umbriel native include and config parsed; no first-install claim")
    if live and native:
        valid, _ = query(["umbriel", "config", "validate", "-c", str(entry), "--json"])
        c["347"]["live_config_valid"] = valid
        if not valid:
            c["347"]["status"] = "attention"

    sway = content(config / "sway/config")
    sway_managed = content(config / "sway/awtarchy/config/config")
    c["348"] = check(
        "observed" if sway and "include awtarchy/config/config" in sway
        and sway_managed and "include ../../workspaces" in sway_managed
        else "not-tested",
        "Sway native includes checked; fresh install and native runtime not verified")

    baselines = sum(safe_file(home / ".local/state/awtarchy" /
                             (comp + "-managed-baseline.json"))
                    for comp in ("sway", "umbriel"))
    c["349"] = check(
        "observed" if baselines else "not-tested",
        f"{baselines}/2 compositor managed baselines present; no recovery invoked")

    displays = (
        config / "sway/outputs", config / "sway/workspaces",
        config / "umbriel/awtarchy/config/display.toml",
        config / "umbriel/awtarchy/config/display-settings.toml",
    )
    c["352"] = check("observed", f"{sum(safe_file(p) for p in displays)}/4 "
                     "possible target display state files present; no writes")

    organized = sum(
        (config / comp / "awtarchy" / part).is_dir()
        and not (config / comp / "awtarchy" / part).is_symlink()
        for comp in ("sway", "umbriel") for part in ("config", "scripts", "assets")
    )
    c["354"] = check("observed", f"{organized}/6 organized compositor "
                     "directories present; preservation not exercised")

    shared_count = sum(safe_file(config / "awtarchy/scripts" / name)
                       for name in SHARED)
    c["355"] = check("observed" if shared_count == len(SHARED) else "attention",
                     f"{shared_count}/{len(SHARED)} shared helper files present")

    if live:
        success, raw = query(["umbriel", "config", "get", "window_rule", "--json"])
        rules = unpack(raw) if success else None
        if isinstance(rules, dict):
            rules = rules.get("value")
        protected = isinstance(rules, list) and any(
            isinstance(r, dict) and r.get("block_capture") is True
            and isinstance(r.get("match"), dict)
            and r["match"].get("app_id") == APP_ID for r in rules)
        c["383"] = check(
            "observed" if protected else "not-tested",
            "Native protected XDG rule queried; captured pixels not verified")

        color_ok, _ = query(["umbriel", "color", "--json"])
        outputs_ok, outputs_raw = query(["umbriel", "outputs", "--json"])
        outputs = unpack(outputs_raw) if outputs_ok else None
        c["386"] = check(
            "observed" if color_ok and isinstance(outputs, list) else "not-tested",
            "Color/output query only; HDR switching not tested",
            output_count=len(outputs) if isinstance(outputs, list) else None)

        windows_ok, raw = query(["umbriel", "windows", "--json"])
        windows = unpack(raw) if windows_ok else None
        found = []
        for item in windows if isinstance(windows, list) else []:
            if not isinstance(item, dict):
                continue
            app = item.get("app_id")
            role = ("obs" if app == "com.obsproject.Studio" else
                    "picker" if app == "dev.noctalia.UmbrielSharePicker" else None)
            if role:
                found.append({
                    "role": role, "workspace": workspace(item.get("workspace")),
                    "floating": item.get("floating") is True,
                    "active": item.get("active") is True,
                    "has_parent": bool(item.get("parent")),
                })
        c["397"] = check(
            "observed" if windows_ok else "not-tested",
            "Sanitized window snapshot; requester's identity is not exposed by portal",
            windows=found)
    else:
        for issue in ("383", "386", "397"):
            c[issue] = check("not-tested", "Requires active Umbriel laptop session")

    services = {}
    for service in ("tlp.service", "power-profiles-daemon.service", "tuned.service"):
        good, output = query(["systemctl", "is-active", service])
        services[service] = good and output.strip() == "active"
    c["295"] = check("observed", "Power service read-only snapshot; no policy change",
                     active_services=services)
    c["229"] = check("not-tested",
                     "Legacy NVIDIA suspend recovery needs affected GPU and real cycles")
    return evidence


def main() -> int:
    # No flags change system state; --json is accepted for an explicit format.
    if sys.argv[1:] not in ([], ["--json"]):
        print("Usage: laptop-runtime-audit.py [--json]", file=sys.stderr)
        return 2
    result = report(Path.home(), dict(os.environ), Path(__file__).resolve().parents[1])
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
