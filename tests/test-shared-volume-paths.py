#!/usr/bin/env python3
"""Shared volume helper must exist in every compositor's installed Quickshell."""
from pathlib import Path
import os
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
shared = ROOT / "config/awtarchy/scripts/quickshell_volume.sh"
legacy = ROOT / "config/hypr/scripts/quickshell_volume.sh"
assert shared.is_file() and legacy.is_file()
assert "wpctl set-volume" in shared.read_text()
assert "wpctl set-volume" not in legacy.read_text()
assert 'bash "$helper" "$@"' in legacy.read_text()
for source in (shared, legacy):
    subprocess.run(["bash", "-n", str(source)], check=True)
with tempfile.TemporaryDirectory(prefix="awtarchy-shared-volume-") as root:
    home = Path(root) / "home"
    config = home / ".config"
    installed = config / "awtarchy/scripts/quickshell_volume.sh"
    installed.parent.mkdir(parents=True)
    installed.write_bytes(shared.read_bytes())
    installed.chmod(0o755)
    runtime = home / "runtime"
    runtime.mkdir(mode=0o700)
    fake_bin = home / "bin"
    fake_bin.mkdir()
    wpctl = fake_bin / "wpctl"
    wpctl.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$@" >"$AWTARCHY_TEST_WPCTL_LOG"\n')
    wpctl.chmod(0o755)
    wpctl_log = home / "wpctl.log"
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(config),
               XDG_RUNTIME_DIR=str(runtime), AWTARCHY_TEST_WPCTL_LOG=str(wpctl_log),
               PATH=str(fake_bin) + os.pathsep + os.environ["PATH"])
    def call(*args):
        return subprocess.run(["bash", str(legacy), *args], env=env,
                              capture_output=True, text=True, timeout=8)
    result = call("set", "120")
    assert result.returncode == 0, result.stderr
    assert wpctl_log.read_text().splitlines() == [
        "set-volume", "@DEFAULT_AUDIO_SINK@", "120%", "--limit", "1.2"
    ]
    wpctl_log.unlink()
    # A missing/linked shared helper cannot be silently replaced by a legacy
    # duplicate or followed outside the configured Awtarchy scripts folder.
    installed.unlink()
    assert call("set", "120").returncode != 0
    assert not wpctl_log.exists()
    custom = home / "user-volume-script"
    custom.write_text("#!/usr/bin/env bash\n")
    installed.symlink_to(custom)
    assert call("set", "120").returncode != 0
    assert custom.read_text() == "#!/usr/bin/env bash\n"
    installed.unlink()
    installed.parent.rename(config / "awtarchy/personal-scripts")
    installed.parent.symlink_to(config / "awtarchy/personal-scripts")
    assert call("set", "120").returncode != 0
    assert not wpctl_log.exists()
for path in ("config/quickshell/awtarchy/Bar.qml",
             "config/quickshell/awtarchy/AudioLimitState.qml"):
    body = (ROOT / path).read_text()
    assert 'configHome + "/awtarchy/scripts/quickshell_volume.sh"' in body, path
    assert "/hypr/scripts/quickshell_volume.sh" not in body, path

runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
assert runtime.count("obs_output_active.sh quickshell_lock_focus_monitor.sh quickshell_volume.sh awtwall.sh cpu_temp.sh system_temperatures.sh memory_topology.sh quickshell_battery_care.sh quickshell_battery_health.sh; do") == 2
assert '".config/awtarchy/scripts/awtwall.sh"' in runtime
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
