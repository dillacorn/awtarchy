#!/usr/bin/env python3
"""Shared volume helper must exist in every compositor's installed Quickshell."""
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
shared = ROOT / "config/awtarchy/scripts/quickshell_volume.sh"
legacy = ROOT / "config/hypr/scripts/quickshell_volume.sh"
assert shared.is_file() and shared.read_bytes() == legacy.read_bytes()
subprocess.run(["bash", "-n", str(shared)], check=True)
for path in ("config/quickshell/awtarchy/Bar.qml",
             "config/quickshell/awtarchy/AudioLimitState.qml"):
    body = (ROOT / path).read_text()
    assert 'configHome + "/awtarchy/scripts/quickshell_volume.sh"' in body, path
    assert "/hypr/scripts/quickshell_volume.sh" not in body, path

runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
assert runtime.count("obs_output_active.sh quickshell_volume.sh; do") == 2
assert '".config/awtarchy/scripts/quickshell_volume.sh"' in runtime
sway_setup = (ROOT / "compositors/sway/setup.sh").read_text()
for token in ("shared_volume_source", "shared_volume_target",
              'install -m 0755 -- "$shared_volume_source" "$shared_volume_target"'):
    assert token in sway_setup, token
sway_sync = (ROOT / "compositors/sway/sync.py").read_text()
assert sway_sync.count('".config/awtarchy/scripts/quickshell_volume.sh"') == 3
umbriel_sync = (ROOT / "compositors/umbriel/sync.py").read_text()
assert 'result[home / ".config/awtarchy/scripts/quickshell_volume.sh"]' in umbriel_sync
print("PASS: shared volume helper, QML callers and all three install/update inventories")
