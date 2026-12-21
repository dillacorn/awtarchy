#!/usr/bin/env python3
"""Regression coverage for issue #107: stranded Hyprland-tree adapters.

The secure-lock focused-output helper and the Awtarchy Tips TUI were only
provisioned from the Hyprland script tree, so Sway-only and Umbriel-only
installs could never launch them. The remediation stages compositor-neutral
copies under the shared helper directory and makes every caller prefer the
shared path with the historical Hyprland path as a compatibility fallback.
"""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SHARED_FOCUS = ROOT / "config/awtarchy/scripts/quickshell_lock_focus_monitor.sh"
HYPRLAND_FOCUS = ROOT / "config/hypr/scripts/quickshell_lock_focus_monitor.sh"
TIPS_SOURCE = ROOT / "config/hypr/scripts/awtarchy-tips-tui.sh"

# The helper moved out of the Hyprland tree; nothing there may reference it.
assert SHARED_FOCUS.is_file() and not SHARED_FOCUS.is_symlink()
assert not HYPRLAND_FOCUS.exists(), (
    "quickshell_lock_focus_monitor.sh must live only in the shared directory")
subprocess.run(["bash", "-n", str(SHARED_FOCUS)], check=True)
# The Tips TUI canonical source stays in the Hyprland tree (Hyprland's native
# path and the staging source for optional compositors).
assert TIPS_SOURCE.is_file() and not TIPS_SOURCE.is_symlink()

SWAY_SYNC = (ROOT / "compositors/sway/sync.py").read_text()
UMBRIEL_SYNC = (ROOT / "compositors/umbriel/sync.py").read_text()
for name, sync in (("sway", SWAY_SYNC), ("umbriel", UMBRIEL_SYNC)):
    assert 'result[home / ".config/awtarchy/scripts/quickshell_lock_focus_monitor.sh"]' in sync, name
    assert 'result[home / ".config/awtarchy/scripts/awtarchy-tips-tui.sh"]' in sync, name

SETUP = (ROOT / "compositors/sway/setup.sh").read_text()
subprocess.run(["bash", "-n", str(ROOT / "compositors/sway/setup.sh")], check=True)
assert "shared_lock_focus_source=" in SETUP
assert "shared_lock_focus_target=" in SETUP
assert "shared_tips_source=" in SETUP
assert "shared_tips_target=" in SETUP

RUNTIME = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
assert RUNTIME.count("quickshell_lock_focus_monitor.sh") >= 2, (
    "runtime shared staging and permission lists must include the focus helper")

# Every caller prefers the shared path; the Hyprland path is only a fallback.
MARKER = ("    # Snapshot the compositor's active output before the session "
          "lock takes\n")
LAUNCH = '    if [[ -n "$capture_dir" ]]; then'
SHARED_REF = "awtarchy/scripts/quickshell_lock_focus_monitor.sh"
HYPRLAND_REF = "hypr/scripts/quickshell_lock_focus_monitor.sh"

def focus_block(manager_path):
    text = manager_path.read_text()
    assert text.count(MARKER) == 1, manager_path
    block = MARKER + text.split(MARKER, 1)[1].split(LAUNCH, 1)[0]
    assert SHARED_REF in block, manager_path
    assert block.index(SHARED_REF) < block.index(HYPRLAND_REF), manager_path
    return block

def resolve_case(manager_path, *, shared, hyprland):
    """Run the real lock-manager resolution block against stub helpers."""
    with tempfile.TemporaryDirectory(prefix="awtarchy-focus-") as tmp:
        config = Path(tmp) / "config"
        shared_dir = config / "awtarchy/scripts"
        hyprland_dir = config / "hypr/scripts"
        shared_dir.mkdir(parents=True)
        hyprland_dir.mkdir(parents=True)
        stub = '#!/usr/bin/env bash\nprintf "stub-monitor\\n"\n'
        if shared:
            (shared_dir / "quickshell_lock_focus_monitor.sh").write_text(stub)
        if hyprland:
            (hyprland_dir / "quickshell_lock_focus_monitor.sh").write_text(stub)
        block = focus_block(manager_path)
        script = (
            "set -u\n"
            "LOG_FILE=/dev/null\n"
            f"export XDG_CONFIG_HOME={config}\n"
            "resolve() {\n"
            + block +
            '  printf "helper=%s\\n" "${focus_helper:-}"\n'
            '  printf "monitor=%s\\n" "${preferred_monitor:-}"\n'
            "}\n"
            "resolve\n"
        )
        result = subprocess.run(["bash", "-c", script], capture_output=True,
                                text=True, timeout=15)
        assert result.returncode == 0, result.stderr
        return result.stdout

SWAY_MANAGER = ROOT / "compositors/sway/lock-manager.sh"
UMBRIEL_MANAGER = ROOT / "compositors/umbriel/lock-manager.sh"
for manager in (SWAY_MANAGER, UMBRIEL_MANAGER):
    subprocess.run(["bash", "-n", str(manager)], check=True)
    # Shared helper only: authoritative.
    out = resolve_case(manager, shared=True, hyprland=False)
    assert "helper=" in out and "awtarchy/scripts" in out and "monitor=stub-monitor" in out, out
    # Hyprland fallback only: still resolves for legacy installs.
    out = resolve_case(manager, shared=False, hyprland=True)
    assert "hypr/scripts" in out and "monitor=stub-monitor" in out, out
    # Both present: the shared copy wins.
    out = resolve_case(manager, shared=True, hyprland=True)
    assert "awtarchy/scripts" in out and "hypr/scripts" not in out.split("monitor=")[0], out
    # Neither present: empty hint, lock proceeds safely.
    out = resolve_case(manager, shared=False, hyprland=False)
    assert "helper=\n" in out and "monitor=\n" in out, out

# Session startup prefers the shared Tips TUI with the Hyprland fallback.
for name in ("sway", "umbriel"):
    session = (ROOT / "compositors" / name / "session.sh").read_text()
    subprocess.run(["bash", "-n", str(ROOT / "compositors" / name / "session.sh")],
                   check=True)
    assert "awtarchy/scripts/awtarchy-tips-tui.sh" in session, name
    assert "hypr/scripts/awtarchy-tips-tui.sh" in session, name
    assert session.index("awtarchy/scripts/awtarchy-tips-tui.sh") < \
        session.index("hypr/scripts/awtarchy-tips-tui.sh"), name
    # The Tips disable flag stays on the established shared preference path.
    assert "hypr/awtarchy-tips-disabled" in session, name

# Utility toggles resolve the shared Tips TUI with the Hyprland fallback.
for name in ("sway", "umbriel"):
    utility = (ROOT / "compositors" / name / "toggle-utility.py").read_text()
    compile(utility, f"toggle-utility.py:{name}", "exec")
    assert "TIPS_SCRIPT = SHARED_SCRIPTS / \"awtarchy-tips-tui.sh\"" in utility, name
    fallback = "HYPR_SCRIPTS" if name == "sway" else "SCRIPTS"
    assert (f"TIPS_SCRIPT = {fallback} / \"awtarchy-tips-tui.sh\"") in utility, name
    assert utility.index("TIPS_SCRIPT = SHARED_SCRIPTS") < \
        utility.index(f"TIPS_SCRIPT = {fallback}"), name
    assert "str(TIPS_SCRIPT)" in utility, name

# The rendered optional-compositor shell rewrites the Tips path at render
# time; the stock QuickSettings source keeps the Hyprland path (its own
# regression test asserts that launcher contract).
sway_render = (ROOT / "compositors/sway/render-quickshell.py").read_text()
assert '"/hypr/scripts/awtarchy-tips-tui.sh": "/awtarchy/scripts/awtarchy-tips-tui.sh"' \
    in sway_render
umbriel_render = (ROOT / "compositors/umbriel/render-quickshell.py").read_text()
assert "compositors/sway/render-quickshell.py" in umbriel_render, (
    "Umbriel must keep staging through the Sway renderer so the Tips mapping applies")
quicksettings = (ROOT / "config/quickshell/awtarchy/QuickSettings.qml").read_text()
assert 'configHome + "/hypr/scripts/awtarchy-tips-tui.sh", "--tui"' in quicksettings

DOC = (ROOT / "docs/COMPOSITOR_SCRIPT_LAYOUT.md").read_text()
assert "quickshell_lock_focus_monitor.sh" in DOC
assert "awtarchy-tips-tui.sh" in DOC

print("PASS: lock focus helper and Tips TUI are provisioned for optional "
      "compositors with Hyprland-path fallbacks")
