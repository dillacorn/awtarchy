#!/usr/bin/env python3
"""Test Sway cursor selection without requiring a real Wayland session."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "compositors/sway/cursor-theme.sh"
with tempfile.TemporaryDirectory(prefix="sway-cursor-") as tmp:
    home = Path(tmp)
    config = home / ".config"
    cache = home / ".cache/awtarchy"
    data = home / ".local/share"
    icons = home / "icons"
    binpath = home / "bin"
    binpath.mkdir()
    cache.mkdir(parents=True)
    scripts = config / "sway/awtarchy/scripts"
    scripts.mkdir(parents=True)
    writer = scripts / "application-state.sh"
    writer.write_text("#!/bin/bash\nbash " + str(ROOT / "config/awtarchy/scripts/quickshell_application_state.sh") + ' "$@"\n')
    state = cache / "quickshell-state.json"
    state.write_text('{"enabled":true,"monitors":{},"personal":"keep"}')
    default = data / "icons/default/index.theme"
    default.parent.mkdir(parents=True)
    default.write_text("[Icon Theme]\nInherits=PersonalCursor\nComment=Keep\n")
    log = home / "calls.log"
    log.touch()
    mock = binpath / "swaymsg"
    mock.write_text("""#!/usr/bin/env python3
import json, os, sys
args = sys.argv[1:]
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args == ["-r", "-t", "get_seats"]:
    print(json.dumps([{"name":"seat0"}]))
elif args[:3] == ["-r", "-t", "command"]:
    print(json.dumps([{"success": os.environ.get("REJECT_CURSOR") != "1"}]))
else:
    sys.exit(3)
""")
    mock.chmod(0o755)
    for tool in ("gsettings", "flatpak", "systemctl", "dbus-update-activation-environment"):
        p = binpath / tool
        p.write_text("#!/bin/sh\nprintf '%s %s\\n' \"$0\" \"$*\" >> \"$MOCK_LOG\"\n")
        p.chmod(0o755)
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(config),
               XDG_CACHE_HOME=str(cache.parent), XDG_DATA_HOME=str(data),
               XDG_CURRENT_DESKTOP="sway", SWAYSOCK="test-socket",
               WAYLAND_DISPLAY="wayland-test", XCURSOR_SIZE="36",
               AWTARCHY_CURSOR_ICON_ROOT=str(icons), MOCK_LOG=str(log),
               PATH=str(binpath) + ":/usr/bin:/bin")

    def run(*args, check=True, **extra):
        return subprocess.run(["bash", str(HELPER), *args], env=dict(env, **extra),
                              text=True, capture_output=True, check=check, timeout=30)

    run("reapply")
    assert log.read_text() == ""  # No saved preference: no native writes.
    assert run("status").stdout.strip() == ""
    for color in ("ice", "classic", "amber"):
        for sharp in ("", "-sharp"):
            for hand in ("", "-right"):
                variant = color + sharp + hand
                theme = ("Bibata-" + ("Original" if sharp else "Modern") + "-" + color.title()
                         + ("-Right" if hand else ""))
                (icons / theme / "cursors").mkdir(parents=True)
                run("set", variant)
                assert run("status").stdout.strip() == variant
                assert json.loads(state.read_text())["personal"] == "keep"
                assert "Inherits=" + theme in default.read_text()
                assert "Comment=Keep" in default.read_text()
                assert f"seat seat0 xcursor_theme {theme} 36" in log.read_text()
    old_state, old_default = state.read_bytes(), default.read_bytes()
    assert run("set", "ice", check=False, REJECT_CURSOR="1").returncode != 0
    assert (state.read_bytes(), default.read_bytes()) == (old_state, old_default)
    writer.write_text("#!/bin/bash\nexit 9\n")
    failed = run("set", "ice", check=False)
    assert failed.returncode != 0 and "preference was not saved" in failed.stderr
    assert (state.read_bytes(), default.read_bytes()) == (old_state, old_default)
    run("reapply")
    assert "seat seat0 xcursor_theme Bibata-Original-Amber-Right 36" in log.read_text()
    assert run("set", "ice", check=False, XCURSOR_SIZE="").returncode != 0
    assert run("set", "ice", check=False, XDG_CURRENT_DESKTOP="Umbriel").returncode != 0
    profile = config / "sway/awtarchy/config/config"
    profile.parent.mkdir()
    profile.write_text("# Awtarchy cursor ownership: native\nseat seat0 xcursor_theme PersonalCursor 36\n")
    before = log.read_bytes()
    run("reapply")
    assert run("status").stdout.strip() == "native"
    assert run("set", "ice", check=False).returncode != 0
    assert log.read_bytes() == before
    profile.write_text("# Awtarchy cursor ownership: quick-settings\n")
    run("reapply")
    assert run("status").stdout.strip() == "amber-sharp-right"
    assert not (config / "hypr").exists()
print("PASS: all Sway cursor variants, acknowledged persistence, size and rejected writes")
