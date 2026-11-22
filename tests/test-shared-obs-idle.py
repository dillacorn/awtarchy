#!/usr/bin/env python3
"""Test shared OBS output detection and Sway/Umbriel independence from Hyprland."""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "config/awtarchy/scripts/obs_output_active.sh"
assert SCRIPT.is_file()
for wm in ("sway", "umbriel"):
    action = (ROOT / "compositors" / wm / "idle-action.sh").read_text()
    assert "config/awtarchy/scripts/obs_output_active.sh" in action
    assert "hypr/scripts/hypridle_action.sh" not in action
    inventory = (ROOT / "compositors" / wm / "sync.py").read_text()
    assert "config/awtarchy/scripts/obs_output_active.sh" in inventory
assert "shared_obs_source=" in (ROOT / "compositors/sway/setup.sh").read_text()
assert (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text().count("obs_output_active.sh") >= 3

with tempfile.TemporaryDirectory(prefix="awtarchy-obs-") as temporary:
    home = Path(temporary)
    log = home / "obs-current.txt"
    bin_dir = home / "bin"
    bin_dir.mkdir()
    pgrep = bin_dir / "pgrep"
    pgrep.write_text("#!/bin/sh\nexit 1\n")
    pgrep.chmod(0o755)
    env = dict(os.environ, HOME=str(home),
               PATH=str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
               OBS_LOG_FILE_OVERRIDE=str(log), OBS_PROCESS_REQUIRED="0")
    def active(events, **overrides):
        log.write_text(events)
        result = subprocess.run(["bash", str(SCRIPT), "obs-active"],
                                capture_output=True, text=True, timeout=5,
                                env=dict(env, **overrides))
        return result.returncode == 0
    assert not active("")
    assert active("==== Recording Start\n")
    assert not active("==== Recording Start\n==== Recording Stop\n")
    assert active("==== Streaming Start\n")
    assert not active("==== Streaming Start\nUser stopped the stream\n")
    assert active("==== Replay Buffer Start\n")
    assert not active("==== Replay Buffer Start\n==== Replay Buffer Stop\n")
    assert active("Starting Virtual Camera output\n")
    assert not active("Starting Virtual Camera output\nFailed to start virtual camera\n")
    assert not active("==== Recording Start\n", OBS_PROCESS_REQUIRED="1")
    log.unlink()
    assert subprocess.run(["bash", str(SCRIPT), "obs-active"], env=env,
                          capture_output=True, timeout=5).returncode != 0
    assert subprocess.run(["bash", str(SCRIPT), "bad-command"], env=env,
                          capture_output=True, timeout=5).returncode == 2
print("PASS: shared OBS guard handles active/stopped outputs without Hyprland")
