#!/usr/bin/env python3
"""Compositor-independent Quickshell telemetry and preservation contract."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "config/awtarchy/scripts"
NAMES = (
    "cpu_temp.sh",
    "system_temperatures.sh",
    "memory_topology.sh",
    "quickshell_battery_care.sh",
    "quickshell_battery_health.sh",
)
for name in NAMES:
    backend = SHARED / name
    assert backend.is_file() and not backend.is_symlink(), name
    assert backend.read_text().startswith("#!/usr/bin/env bash"), name
    subprocess.run(["bash", "-n", str(backend)], check=True, timeout=8)
    assert (ROOT / "config/hypr/scripts" / name).is_file(), (
        "Historic Hyprland helper unexpectedly removed: " + name)
assert 'CPU_TEMP_SCRIPT="$CONFIG_HOME/awtarchy/scripts/cpu_temp.sh"' in (
    SHARED / "system_temperatures.sh").read_text()

for qml, subset in (
    ("SystemState.qml", NAMES[:3]),
    ("BatteryCareCard.qml", NAMES[3:]),
):
    source = (ROOT / "config/quickshell/awtarchy" / qml).read_text()
    for name in subset:
        assert '"/awtarchy/scripts/' + name + '"' in source
        assert '"/hypr/scripts/' + name + '"' not in source

setup = (ROOT / "compositors/sway/setup.sh").read_text()
sway = (ROOT / "compositors/sway/sync.py").read_text()
umbriel = (ROOT / "compositors/umbriel/sync.py").read_text()
runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
launcher = (ROOT / "local/bin/awtarchy").read_text()
history = (ROOT / "local/share/awtarchy/quickshell-managed-history.sha256").read_text()
for name in NAMES:
    rel = ".config/awtarchy/scripts/" + name
    assert name in setup and 'config/awtarchy/scripts/$helper' in setup
    assert '"' + rel + '"' in sway and 'result[home / ".config/awtarchy/scripts" / name]' in sway
    assert 'result[home / ".config/awtarchy/scripts" / name]' in umbriel
    assert name in runtime
    assert '"' + rel + '"' in runtime, "Missing preserve-mode guard: " + name
    assert '"' + rel + '"' in launcher, "Missing menu health inventory: " + name
    assert rel in history, "Missing managed-stock history: " + name
assert runtime.count("for helper in default_applications.py default_terminal.sh screenshot_sound.sh") == 1
assert runtime.count("for shared_helper in default_applications.py default_terminal.sh screenshot_sound.sh") == 1

print("PASS: Quickshell telemetry uses shared backends and safe install/update inventories")
