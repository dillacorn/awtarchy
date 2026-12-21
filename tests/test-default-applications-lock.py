#!/usr/bin/env python3
"""Regression coverage for issue #89: locked default-applications writes.

set_default() performed an unlocked read-modify-write (load -> mutate one
category -> atomic save), so two concurrent writers could silently drop each
other's category change: the later writer's snapshot predated the earlier
writer's save. Writes are now serialized with an flock on a dedicated
non-symlink, current-user-owned lock file beside the preferences, matching
the screenshot_sound.sh session-lock pattern.
"""
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "config/awtarchy/scripts/default_applications.py"

source = SCRIPT.read_text()
assert "import fcntl" in source
assert "fcntl.flock(lock, fcntl.LOCK_EX)" in source
set_default_src = source.split("def set_default")[1].split("def label")[0]
assert "_locked_preferences()" in set_default_src, \
    "set_default no longer serializes its read-modify-write"
subprocess.run(["python3", "-m", "py_compile", str(SCRIPT)], check=True, timeout=30)

spec = importlib.util.spec_from_file_location("default_applications", SCRIPT)
assert spec and spec.loader
apps = importlib.util.module_from_spec(spec)
spec.loader.exec_module(apps)

FAKES = ("foot", "kitty", "firefox", "chromium", "pcmanfm-qt", "thunar",
         "micro", "nvim")


def fake_bindir(base: Path) -> Path:
    bindir = base / "bin"
    bindir.mkdir()
    for name in FAKES:
        fake = bindir / name
        fake.write_text("#!/bin/sh\nexit 0\n")
        fake.chmod(0o755)
    return bindir


def env_for(config: Path, bindir: Path) -> dict[str, str]:
    return dict(os.environ, XDG_CONFIG_HOME=str(config),
                PATH=str(bindir) + os.pathsep + os.environ["PATH"])


with tempfile.TemporaryDirectory(prefix="awtarchy-defaults-lock-") as tmp:
    base = Path(tmp)
    bindir = fake_bindir(base)
    cfg = base / "config"
    (cfg / "awtarchy").mkdir(parents=True)
    state = cfg / "awtarchy" / "default-applications.json"
    lock_path = cfg / "awtarchy" / "default-applications.lock"
    state.write_text(json.dumps({"terminal": "foot"}) + "\n")

    # 1. A writer that holds the lock blocks concurrent set_default calls.
    #    Pre-fix code ignored the lock and completed immediately.
    lock_fd = os.open(lock_path, os.O_RDWR | os.O_CREAT, 0o600)
    held = os.fdopen(lock_fd, "rb+")
    with held:
        fcntl.flock(held, fcntl.LOCK_EX)
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "set", "browser", "chromium"],
            env=env_for(cfg, bindir),
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            proc.wait(timeout=4)
            raise AssertionError(
                "set completed while another writer holds the preferences lock")
        except subprocess.TimeoutExpired:
            pass
        fcntl.flock(held, fcntl.LOCK_UN)
        assert proc.wait(timeout=15) == 0
    assert json.loads(state.read_text()) == {
        "terminal": "foot", "browser": "chromium"}
    assert lock_path.is_file() and not lock_path.is_symlink()
    assert lock_path.stat().st_mode & 0o077 == 0

    # 2. Concurrent writers for different categories all survive. Repeat
    #    enough rounds that an unlocked implementation would lose updates.
    for round_index in range(12):
        round_cfg = base / f"round-{round_index}"
        (round_cfg / "awtarchy").mkdir(parents=True)
        writers = []
        for category, app in (("terminal", "kitty"),
                              ("browser", "firefox"),
                              ("file-manager", "thunar"),
                              ("editor", "nvim")):
            writers.append(subprocess.Popen(
                [sys.executable, str(SCRIPT), "set", category, app],
                env=env_for(round_cfg, bindir),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        for writer in writers:
            assert writer.wait(timeout=30) == 0
        final = json.loads(
            (round_cfg / "awtarchy/default-applications.json").read_text())
        assert final == {"terminal": "kitty", "browser": "firefox",
                         "file-manager": "thunar", "editor": "nvim"}, \
            f"round {round_index} lost a concurrent update: {final}"

    # 3. A symlinked lock file is refused fail-closed and no preference is
    #    written (mirrors the session-sound lock safety contract).
    hostile = base / "hostile"
    (hostile / "awtarchy").mkdir(parents=True)
    hostile_state = hostile / "awtarchy/default-applications.json"
    victim = base / "victim-target"
    victim.write_text("do not touch\n")
    (hostile / "awtarchy/default-applications.lock").symlink_to(victim)
    with mock.patch.dict(os.environ, env_for(hostile, bindir)):
        try:
            apps.set_default("terminal", "foot")
            raise AssertionError("Symlinked lock file was followed")
        except ValueError:
            pass
    assert not hostile_state.exists()
    assert victim.read_text() == "do not touch\n"

print("PASS: default-applications writes serialize on a safe lock file; "
      "concurrent writers no longer lose category updates")
