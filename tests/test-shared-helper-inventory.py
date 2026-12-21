#!/usr/bin/env python3
"""Static source-to-install inventory for compositor-neutral Awtarchy helpers.

Physical GUI/IPC execution is out of scope; the existing optional-compositor
and privacy regressions cover those contracts separately.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SHARED = (
    "default_applications.py",
    "default_terminal.sh",
    "play_pause.sh",
    "foot_theme_live.py",
    "quickshell_theme_restore.sh",
    "quickshell_application_state.sh",
    "idle_inhibitor_global.sh",
    "obs_output_active.sh",
    "quickshell_lock_focus_monitor.sh",
    "login_sound.sh",
    "screenshot_sound.sh",
    "quickshell_volume.sh",
    "quickshell_wireguard.sh",
    "cpu_temp.sh",
    "system_temperatures.sh",
    "memory_topology.sh",
    "quickshell_battery_health.sh",
    "quickshell_battery_care.sh",
    "awtwall.sh",
)
SOURCE = ROOT / "config/awtarchy/scripts"
paths = {
    "sway-install": ROOT / "compositors/sway/setup.sh",
    "sway-update": ROOT / "compositors/sway/sync.py",
    "umbriel-update-and-install": ROOT / "compositors/umbriel/sync.py",
    "base-install-and-update": ROOT / "local/share/awtarchy/awtarchy-runtime.sh",
    "documentation": ROOT / "docs/COMPOSITOR_SCRIPT_LAYOUT.md",
}
sources = {name: path.read_text(encoding="utf-8") for name, path in paths.items()}
assert len(SHARED) == len(set(SHARED))
assert 'XDG_CONFIG_HOME' in sources["sway-install"]
assert 'target_scripts' in sources["umbriel-update-and-install"]

for helper in SHARED:
    source = SOURCE / helper
    assert source.is_file() and not source.is_symlink(), str(source)
    assert source.stat().st_size > 0, str(source)
    for scope in ("sway-install", "sway-update",
                  "umbriel-update-and-install", "documentation"):
        assert helper in sources[scope], (scope, helper)
    # The original proven Hyprland WireGuard implementation is retained
    # as the native helper. Only optional compositors need the shared copy.
    if helper != "quickshell_wireguard.sh":
        assert helper in sources["base-install-and-update"], helper

legacy_vpn = (ROOT / "config/hypr/scripts/quickshell_wireguard.sh")
shared_vpn = SOURCE / "quickshell_wireguard.sh"
assert legacy_vpn.is_file() and not legacy_vpn.is_symlink()
assert legacy_vpn.read_bytes() == shared_vpn.read_bytes(), (
    "Shared WireGuard implementation diverged from the native proven backend")
hypr_vpn = (ROOT / "config/quickshell/awtarchy/NetworkVpnSection.qml").read_text()
assert '/hypr/scripts/quickshell_wireguard.sh' in hypr_vpn
render = (ROOT / "compositors/sway/render-quickshell.py").read_text()
assert '"/hypr/scripts/quickshell_wireguard.sh": "/awtarchy/scripts/quickshell_wireguard.sh"' in render

native_sway = (ROOT / "compositors/sway/config").read_text()
native_umbriel = (ROOT / "compositors/umbriel/config.toml").read_text()
assert '/hypr/scripts/default_applications.py' not in native_sway + native_umbriel
assert "awtarchy/scripts/default_applications.py" in native_sway + native_umbriel
assert "awtarchy/scripts/quickshell_wireguard.sh" in sources["documentation"]
print("PASS: shared helper source, optional install/update and docs inventories agree")
