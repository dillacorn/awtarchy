#!/usr/bin/env python3
"""Test game cursor policy, live rule verification and rollback without a compositor."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import tomllib
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "compositors/umbriel"
spec = importlib.util.spec_from_file_location("cursor_lock", SRC / "game-cursor-lock.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
rules = tomllib.loads(mod.ON.decode())["window_rule"]
assert len(rules) == 2 and all(r["confine_pointer"] is True for r in rules)
pattern = rules[0]["match"]["app_id"]
assert all(re.fullmatch(pattern, x) for x in ("gamescope", "steam_app_730", "steam_app_123456"))
assert not any(re.fullmatch(pattern, x) for x in (
    "steam", "steam_app_default", "steam_app_0", "battle.net.exe", "firefox",
    "vesktop", "notepad.exe", "steam_app_battlenetlocal"))
assert rules[1]["match"] == {"content_type": "game", "is_dialog": False}
assert all(r["match"]["is_dialog"] is False for r in rules)
assert "window_rule" not in tomllib.loads(mod.OFF.decode())
native = tomllib.loads((SRC / "native-config.toml").read_text())
assert "awtarchy/config/game-cursor-rules.toml" in native["include"]["files"]
keys = tomllib.loads((SRC / "config.toml").read_text())["keybinds"]
for chord in ("Super+F12", "submap[noalt],Super+F12",
              "submap[mouse],Super+Alt+F12", "submap[vm],Super+Alt+F12"):
    assert keys[chord]["action"].endswith("game-cursor-lock.py toggle")
    assert keys[chord]["repeat"] is False
    assert keys[chord]["allow_when_inhibited"] is True

with tempfile.TemporaryDirectory(prefix="umbriel-cursor-lock-") as tmp:
    root = Path(tmp)
    runtime = root / "runtime"
    runtime.mkdir(mode=0o700)
    config = root / "config"
    target = config / "umbriel/awtarchy/config/game-cursor-rules.toml"
    target.parent.mkdir(parents=True)
    target.write_bytes(mod.OFF)
    state = runtime / "awtarchy-umbriel-game-cursor-lock-state"
    env = {"XDG_CONFIG_HOME": str(config), "XDG_RUNTIME_DIR": str(runtime),
           "XDG_CURRENT_DESKTOP": "Umbriel", "WAYLAND_DISPLAY": "wayland-1"}
    live = {"rules": [], "override": False, "reject": False, "ignore": False}
    unrelated = {"match": {"app_id": "^firefox$"}, "focus_on_activate": False}

    def fake(argv, **kwargs):
        if argv == ["umbriel", "config", "get", "window_rule", "--json"]:
            return SimpleNamespace(stdout=json.dumps({
                "value": [unrelated, *live["rules"]], "override": live["override"]}))
        if argv == ["umbriel", "config", "validate"]:
            if live["reject"]:
                raise subprocess.CalledProcessError(1, argv)
        elif argv == ["umbriel", "msg", "config-reload"]:
            if not live["ignore"]:
                live["rules"] = tomllib.loads(target.read_text()).get("window_rule", [])
        else:
            raise AssertionError(argv)
        return SimpleNamespace(stdout="", returncode=0)

    def invoke(*args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            mod.run(list(args))
        return out.getvalue().strip()

    def fails(*args):
        try:
            invoke(*args)
        except (ValueError, subprocess.SubprocessError):
            return
        raise AssertionError("Unexpected success: " + str(args))

    with patch.dict(os.environ, env), patch.object(mod.os, "geteuid", return_value=1000), \
            patch.object(mod.subprocess, "run", side_effect=fake):
        assert invoke("status") == "disabled"
        assert not state.exists()
        assert invoke("toggle") == "enabled" and target.read_bytes() == mod.ON
        # A new graphical login has no previous runtime status file.
        state.unlink()
        live["rules"] = tomllib.loads(target.read_text())["window_rule"]
        assert invoke("status") == "enabled"
        assert invoke("toggle") == "disabled" and target.read_bytes() == mod.OFF
        assert state.read_text() == "disabled\n"
        state.unlink()
        live["rules"] = tomllib.loads(target.read_text()).get("window_rule", [])
        assert invoke("status") == "disabled"
        assert invoke("set", "on") == "enabled" and target.read_bytes() == mod.ON
        assert state.read_text() == "enabled\n"
        assert invoke("set", "on") == "enabled"
        live["reject"] = True
        fails("set", "off")
        assert target.read_bytes() == mod.ON and live["rules"] == rules
        assert state.read_text() == "enabled\n"
        live["reject"] = False
        live["ignore"] = True
        fails("toggle")
        assert target.read_bytes() == mod.ON and state.read_text() == "enabled\n"
        live["ignore"] = False
        live["override"] = True
        fails("toggle")
        assert target.read_bytes() == mod.ON
        live["override"] = False
        target.write_text("# custom rule\n")
        fails("toggle")
        assert target.read_text() == "# custom rule\n"
        target.unlink()
        personal = root / "personal"
        personal.write_text("# do not overwrite\n")
        target.symlink_to(personal)
        fails("toggle")
        assert personal.read_text() == "# do not overwrite\n"

print("PASS: Umbriel game cursor lock selectors, preference, active IPC, rollback and preservation")
