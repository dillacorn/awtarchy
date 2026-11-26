#!/usr/bin/env python3
"""#355: shared Foot terminal works without any installed Hyprland files."""
from __future__ import annotations

import hashlib
import importlib.util
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SHARED = ROOT / "config/awtarchy/scripts/default_terminal.sh"
LEGACY = ROOT / "config/hypr/scripts/default_terminal.sh"
RUNTIME = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
STOCK_HISTORY = (
    ROOT / "local/share/awtarchy/quickshell-managed-history.sha256"
).read_text()
source = SHARED.read_text()
assert "exec foot --app-id=\"$window_class\"" in source
assert "hyprctl" not in source and "swaymsg" not in source
assert "/hypr/scripts/" not in source
legacy = LEGACY.read_text()
assert "/awtarchy/scripts/default_terminal.sh" in legacy
assert "exec foot --app-id=" not in legacy
for path in (SHARED, LEGACY):
    subprocess.run(["bash", "-n", str(path)], check=True)

entry = ".config/awtarchy/scripts/default_terminal.sh"
digest = hashlib.sha256(SHARED.read_bytes()).hexdigest()
assert f"{digest}\\t{entry}".replace("\\t", "\t") in STOCK_HISTORY

sway_setup = (ROOT / "compositors/sway/setup.sh").read_text()
sway_sync = (ROOT / "compositors/sway/sync.py").read_text()
umbriel_sync = (ROOT / "compositors/umbriel/sync.py").read_text()
for text in (sway_setup, sway_sync, umbriel_sync, RUNTIME):
    assert "default_terminal.sh" in text
for variable in ("helper", "shared_helper"):
    inventories = re.findall(r"(?m)^\s*for " + variable + r" in ([^;\n]+); do$", RUNTIME)
    inventories = [entry.split() for entry in inventories if "default_applications.py" in entry.split()]
    assert len(inventories) == 1, (variable, inventories)
    assert "default_terminal.sh" in inventories[0]
for managed in (".config/hypr/scripts/default_terminal.sh", entry):
    assert f'[[ "$rel" == "{managed}" ]]' in RUNTIME
yazi_init = (ROOT / "config/yazi/init.lua").read_text()
yazi_keymap = (ROOT / "config/yazi/keymap.toml").read_text()
for text in (yazi_init, yazi_keymap):
    assert ".config/awtarchy/scripts/default_terminal.sh" in text
    assert ".config/hypr/scripts/default_terminal.sh" not in text

# An optional-compositor-only install can import and launch the same terminal
# wrapper without any Hyprland configuration, IPC or source script installed.
with tempfile.TemporaryDirectory(prefix="awtarchy-shared-foot-") as directory:
    home = Path(directory)
    config = home / "config"
    target = config / "awtarchy/scripts/default_terminal.sh"
    target.parent.mkdir(parents=True)
    shutil.copy2(SHARED, target)
    target.chmod(0o755)
    bin_dir = home / "bin"
    bin_dir.mkdir()
    fake_foot = bin_dir / "foot"
    fake_foot.write_text('#!/usr/bin/env bash\nprintf \'%s\\n\' "$@" > "$AWTARCHY_TEST_FOOT_LOG"\n')
    fake_foot.chmod(0o755)
    log = home / "foot-args.txt"
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(config),
               PATH=str(bin_dir) + os.pathsep + os.environ.get("PATH", ""),
               AWTARCHY_TEST_FOOT_LOG=str(log))

    def legacy_run(*args):
        log.unlink(missing_ok=True)
        return subprocess.run(["bash", str(LEGACY), *args], env=env,
                              text=True, capture_output=True, timeout=8)

    straightforward = legacy_run("--class", "smtty", "--", "smtty")
    assert straightforward.returncode == 0, straightforward.stderr
    assert log.read_text().splitlines() == ["--app-id=smtty", "smtty"]

    held = legacy_run("--class", "smtty-O", "--hold", "--", "smtty", "-O")
    assert held.returncode == 0, held.stderr
    args = log.read_text().splitlines()
    assert args[:3] == ["--app-id=smtty-O", "bash", "-lc"], args
    assert "smtty -O" in args[3], args
    assert "Press ENTER to close" in args[3], args

    direct = subprocess.run(
        ["bash", str(SHARED), "--class", "direct", "--", "true"],
        env=env, capture_output=True, text=True, timeout=8)
    assert direct.returncode == 0, direct.stderr
    assert log.read_text().splitlines() == ["--app-id=direct", "true"]

    target.unlink()
    missing = legacy_run("--class", "smtty", "--", "smtty")
    assert missing.returncode != 0
    assert not log.exists()
    assert "Missing safe shared Awtarchy terminal helper" in missing.stderr
    outside = home / "custom-foot"
    outside.write_bytes(SHARED.read_bytes())
    target.symlink_to(outside)
    linked = legacy_run("--class", "smtty", "--", "smtty")
    assert linked.returncode != 0
    assert not log.exists()
    assert outside.read_bytes() == SHARED.read_bytes()

    for compositor in ("sway", "umbriel"):
        path = ROOT / f"compositors/{compositor}/toggle-utility.py"
        with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config)}):
            spec = importlib.util.spec_from_file_location(
                f"awtarchy_{compositor}_terminal_inventory", path)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        for action in ("smtty", "smtty-O"):
            argv = module.UTILITIES[action][1]
            assert argv[0] == str(target), (compositor, action, argv)
            assert "hypr/scripts" not in argv[0]
            assert argv[-1] == ("-O" if action == "smtty-O" else "smtty")

# The update notification launcher uses the same shared implementation by
# default; caller-specific overrides remain available for tests and users.
notifier = (ROOT / "config/hypr/scripts/quickshell_update_notifications.sh").read_text()
assert 'DEFAULT_TERMINAL="${AWTARCHY_DEFAULT_TERMINAL:-${CONFIG_HOME}/awtarchy/scripts/default_terminal.sh}"' in notifier
assert "/hypr/scripts/default_terminal.sh" not in notifier

print("PASS: shared terminal, update notifier, Hyprland adapter, optional compositor and Yazi paths")
