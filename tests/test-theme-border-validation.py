#!/usr/bin/env python3
"""Regression coverage for issue #114: theme border validation.

quickshell_theme_apply.sh interpolated a custom theme's border values into
generated Hyprland Lua rgba(...) literals (and the legacy hyprland.conf sed
rewrite) with no validation: a value containing a quote character emitted a
Lua string literal that broke hyprland.lua syntax, and the trailing
`hyprctl reload || true` hid the failure while leaving the on-disk config
invalid for the next reload/login. Border values are now required to be
exactly eight hex digits before anything is written; the Sway and Umbriel
border helpers already failed closed the same way.
"""
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "config/hypr/scripts/quickshell_theme_apply.sh"
source = SCRIPT.read_text()

# Static contract: both borders are validated, and validation precedes the
# first write (the Lua rewrite).
assert '[[ "$active_border" =~ ^[0-9a-fA-F]{8}$ ]]' in source
assert '[[ "$inactive_border" =~ ^[0-9a-fA-F]{8}$ ]]' in source
assert source.index('[[ "$active_border" =~ ^[0-9a-fA-F]{8}$ ]]') < \
    source.index('python3 - "$HYPR_LUA"')

LUA_BASE = (
    'active_border = "rgba(11111111)",\n'
    'inactive_border = "rgba(22222222)",\n'
)
FLAGS = ("--skip-toolkits", "--skip-foot", "--skip-micro")


def setup_case(tmp: Path, name: str, theme_body: str | None):
    home = tmp / f"home-{name}"
    cfg = home / ".config"
    (cfg / "hypr/themes").mkdir(parents=True)
    (cfg / "hypr/hyprland.lua").write_text(LUA_BASE)
    if theme_body is not None:
        (cfg / "hypr/themes" / name).write_text(theme_body)
    return home, cfg


def run_apply(home: Path, cfg: Path, theme_name: str):
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(cfg),
               XDG_STATE_HOME=str(home / ".local/state"),
               XDG_DATA_HOME=str(home / ".local/share"),
               LC_ALL="C")
    return subprocess.run(["bash", str(SCRIPT), *FLAGS, theme_name],
                          capture_output=True, text=True, env=env, timeout=30)


def assert_refused(result, cfg: Path, needle: str):
    assert result.returncode != 0, \
        f"malformed theme was accepted: {result.stdout!r}"
    assert needle in result.stderr, \
        f"refusal did not name the offending key: {result.stderr!r}"
    assert (cfg / "hypr/hyprland.lua").read_text() == LUA_BASE, \
        "hyprland.lua was modified despite the refusal"
    state_file = cfg.parent / ".local/state/awtarchy/active-theme"
    assert not state_file.exists(), "state was written despite the refusal"


with tempfile.TemporaryDirectory(prefix="awtarchy-theme-border-") as tmp:
    base = Path(tmp)

    # A quote-bearing border value used to emit broken Lua syntax.
    home, cfg = setup_case(base, "quoted",
                           'NEW_ACTIVE_BORDER=a0a0"ff"12\n'
                           'NEW_INACTIVE_BORDER="4b4b4bff"\n')
    assert_refused(run_apply(home, cfg, "quoted"), cfg, "NEW_ACTIVE_BORDER")

    # A non-hex border value is equally invalid for rgba(...).
    home, cfg = setup_case(base, "nonhex",
                           'NEW_ACTIVE_BORDER="4b4b4bff"\n'
                           'NEW_INACTIVE_BORDER=red\n')
    assert_refused(run_apply(home, cfg, "nonhex"), cfg, "NEW_INACTIVE_BORDER")

    # A valid quoted custom theme still applies.
    home, cfg = setup_case(base, "valid",
                           'NEW_ACTIVE_BORDER="1a2b3c4d"\n'
                           'NEW_INACTIVE_BORDER="5e6f7080"\n')
    result = run_apply(home, cfg, "valid")
    assert result.returncode == 0, result.stderr
    lua = (cfg / "hypr/hyprland.lua").read_text()
    assert 'active_border = "rgba(1a2b3c4d)"' in lua, lua
    assert 'inactive_border = "rgba(5e6f7080)"' in lua, lua
    assert (home / ".local/state/awtarchy/active-theme").read_text() \
        .strip() == "valid"

    # A theme without border keys keeps the established defaults.
    home, cfg = setup_case(base, "defaults",
                           'QS_BACKGROUND="#353535"\n')
    result = run_apply(home, cfg, "defaults")
    assert result.returncode == 0, result.stderr
    lua = (cfg / "hypr/hyprland.lua").read_text()
    assert 'active_border = "rgba(a0a0a0ff)"' in lua, lua
    assert 'inactive_border = "rgba(4b4b4bff)"' in lua, lua

print("PASS: malformed theme borders are refused before any write; valid "
      "custom themes and default fallbacks are unchanged")
