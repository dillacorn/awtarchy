#!/usr/bin/env python3
"""Verify optional Yazi Lua customizations independently from Yazi's UI."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "config/yazi/init.lua"
source = SOURCE.read_text(encoding="utf-8")
start_marker = "-- BEGIN AWTARCHY USER CUSTOM LUA"
end_marker = "-- END AWTARCHY USER CUSTOM LUA"
assert source.count(start_marker) == source.count(end_marker) == 1
assert source.index(start_marker) > source.index(
    "Status:children_add(function(self)\n    return self:modified_time()")
loader = source.split(start_marker, 1)[1].split(end_marker, 1)[0]
assert "dofile(custom)" in loader and 'io.open(custom, "r")' in loader
TEMPLATE = SOURCE.parent / "custom.lua"
assert TEMPLATE.is_file(), "GitHub should show the commented custom.lua starter"
template = TEMPLATE.read_text(encoding="utf-8")
assert "ADD YOUR CUSTOM LUA BELOW THIS LINE" in template
assert template.lstrip().startswith("--"), "The starter must be safe to load unchanged"
assert "custom/plugins.lua" in template and "custom/appearance.lua" in template

lua = shutil.which("lua5.4") or shutil.which("lua")
luac = shutil.which("luac5.4") or shutil.which("luac")
assert lua, "The Yazi Lua loader test requires Lua 5.4"
assert luac, "The Yazi syntax test requires luac"
subprocess.run([luac, "-p", str(SOURCE)], check=True, timeout=15)

with tempfile.TemporaryDirectory(prefix="yazi-user-extension-") as name:
    root = Path(name)
    home = root / "home"
    home.mkdir()
    config = root / "custom-root"
    config.mkdir()
    state = root / "custom-loaded"
    env = dict(os.environ, HOME=str(home), YAZI_CONFIG_HOME=str(config),
               CUSTOM_LOAD_RESULT=str(state))
    env.pop("XDG_CONFIG_HOME", None)
    env.pop("APPDATA", None)

    def run(extra_env=env):
        return subprocess.run([lua, "-"], input=loader,
                              text=True, capture_output=True, timeout=10,
                              env=extra_env)

    # Absent optional file must be silent, successful and create nothing.
    empty = run()
    assert empty.returncode == 0, empty.stderr
    assert not state.exists() and list(config.iterdir()) == []

    custom = config / "custom.lua"
    custom.write_text(
        'local file = assert(io.open(os.getenv("CUSTOM_LOAD_RESULT"), "w"))\n'
        'file:write("custom-loaded")\n'
        'file:close()\n', encoding="utf-8")
    loaded = run()
    assert loaded.returncode == 0, loaded.stderr
    assert state.read_text() == "custom-loaded"
    assert custom.is_file(), "Extension must remain user-owned and intact"

    # One custom.lua can explicitly load multiple independent modules in order.
    extra = config / "custom"
    extra.mkdir()
    (extra / "plugins.lua").write_text(
        'local f = assert(io.open(os.getenv("CUSTOM_LOAD_RESULT"), "w"))\n'
        'f:write("plugins")\n'
        'f:close()\n', encoding="utf-8")
    (extra / "appearance.lua").write_text(
        'local f = assert(io.open(os.getenv("CUSTOM_LOAD_RESULT"), "a"))\n'
        'f:write("+appearance")\n'
        'f:close()\n', encoding="utf-8")
    custom.write_text(
        template +
        '\nlocal root = assert(os.getenv("YAZI_CONFIG_HOME"))\n'
        'dofile(root .. "/custom/plugins.lua")\n'
        'dofile(root .. "/custom/appearance.lua")\n', encoding="utf-8")
    multiple = run()
    assert multiple.returncode == 0, multiple.stderr
    assert state.read_text() == "plugins+appearance"

    # Invalid user modules fail visibly; do not silently skip or remove them.
    (extra / "appearance.lua").write_text("invalid Lua!!!\n", encoding="utf-8")
    invalid_module = run()
    assert invalid_module.returncode != 0
    assert "appearance.lua" in invalid_module.stderr
    assert (extra / "plugins.lua").is_file()

    # A malformed custom file must not be silently swallowed or replaced.
    state.unlink()
    custom.write_text("this is invalid Lua syntax (\n", encoding="utf-8")
    malformed = run()
    assert malformed.returncode != 0
    assert "custom.lua" in malformed.stderr, malformed.stderr
    assert custom.read_text() == "this is invalid Lua syntax (\n"

    # The YAZI_CONFIG_HOME override always takes precedence over default
    # Linux (XDG_CONFIG_HOME / HOME) or Windows (APPDATA) roots.
    custom.unlink()
    default = root / "platform-default"
    default = root / "xdg" / "yazi"
    state.unlink() if state.exists() else None
    default_file = default / "custom.lua"
    default_file.parent.mkdir(parents=True, exist_ok=True)
    default_file.write_text(
        'local file = assert(io.open(os.getenv("CUSTOM_LOAD_RESULT"), "w"))\n'
        'file:write("platform-default")\n'
        'file:close()\n', encoding="utf-8")
    fallback_env = dict(env)
    fallback_env.pop("YAZI_CONFIG_HOME", None)
    fallback_env["XDG_CONFIG_HOME"] = str(root / "xdg")
    fallback = run(fallback_env)
    assert fallback.returncode == 0, fallback.stderr
    assert state.read_text() == "platform-default"
    # Restore explicit override and ensure it does not load fallback instead.
    state.unlink()
    override = run(env)
    assert override.returncode == 0, override.stderr
    assert not state.exists()

runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
assert 'if [[ "$UPDATE_MODE" == "preserve" && "$rel" == .config/yazi/* ]]' in runtime
assert '[[ "${yazi_source##*/}" == custom.lua ]] && continue' in runtime
assert 'rm -f -- "${target_home}/.config/yazi/custom.lua"' in runtime
assert 'seed_user_yazi_custom_lua "$repo_dir/config/yazi/custom.lua"' in runtime

print("PASS: Yazi starter, multiple user modules, and unmanaged preserve-mode staging")
