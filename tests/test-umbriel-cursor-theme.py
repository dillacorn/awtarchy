#!/usr/bin/env python3
"""Exercise the actual Umbriel cursor adapter without a compositor."""
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "compositors/umbriel/cursor-theme.py"
with tempfile.TemporaryDirectory(prefix="umbriel-cursor-") as tmp:
    home = Path(tmp)
    config = home / ".config"
    cache = home / ".cache/awtarchy"
    data = home / ".local/share"
    icons = home / "icons"
    binpath = home / "bin"
    binpath.mkdir()
    cache.mkdir(parents=True)
    scriptdir = config / "umbriel/awtarchy/scripts"
    scriptdir.mkdir(parents=True)
    # Preserve other state fields via the real shared state writer.
    writer = scriptdir / "application-state.sh"
    writer.write_text("#!/bin/bash\nbash " + str(ROOT / "config/awtarchy/scripts/quickshell_application_state.sh") + ' "$@"\n')
    state = cache / "quickshell-state.json"
    state.write_text('{"enabled":true,"monitors":{},"cursor_variant":"ice","personal":"keep"}')
    native = home / "native.json"
    native.write_text(json.dumps({"value":"Bibata-Modern-Ice","override":False}))
    native_config = config / "umbriel/config.toml"
    native_config.write_text('[input.cursor]\nsize = 36\nhardware_cursor = false\n')
    native_original = native_config.read_bytes()
    gtk = config / "gtk-3.0/settings.ini"
    gtk.parent.mkdir()
    gtk.write_text("[Settings]\ngtk-cursor-theme-name=Bibata-Modern-Ice\ngtk-font-name=Custom 12\n")
    default = data / "icons/default/index.theme"
    default.parent.mkdir(parents=True)
    default.write_text("[Icon Theme]\nInherits=Bibata-Modern-Ice\nComment=Keep\n")
    log = home / "calls.log"
    mock = binpath / "umbriel"
    mock.write_text("""#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
p = Path(os.environ["MOCK_NATIVE"])
args = sys.argv[1:]
with open(os.environ["MOCK_LOG"], "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[:2] == ["config", "get"]:
    if args[2] == "input.cursor.size":
        print(json.dumps({"value":36,"override":False}))
    else:
        print(p.read_text())
elif args[:2] == ["config", "set"]:
    if os.environ.get("REJECT_CURSOR") == "1":
        sys.exit(2)
    p.write_text(json.dumps({"value":json.loads(args[3]),"override":True}))
elif args[:2] == ["config", "unset"]:
    p.write_text(json.dumps({"value":os.environ.get("MOCK_NATIVE_THEME","Bibata-Modern-Ice"),"override":False}))
else:
    sys.exit(3)
""")
    mock.chmod(0o755)
    for tool in ("gsettings", "flatpak", "systemctl", "dbus-update-activation-environment"):
        path = binpath / tool
        path.write_text("#!/bin/sh\nprintf '%s %s\\n' \"$0\" \"$*\" >> \"$MOCK_LOG\"\n")
        path.chmod(0o755)
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(config),
               XDG_CACHE_HOME=str(cache.parent), XDG_DATA_HOME=str(data),
               XDG_CURRENT_DESKTOP="Umbriel", WAYLAND_DISPLAY="wayland-test",
               AWTARCHY_CURSOR_ICON_ROOT=str(icons), MOCK_NATIVE=str(native),
               MOCK_LOG=str(log), PATH=str(binpath) + ":/usr/bin:/bin")

    def run(*args, check=True, **extra):
        return subprocess.run(["python3", str(HELPER), *args], env=dict(env, **extra),
                              text=True, capture_output=True, check=check, timeout=20)

    for color in ("ice", "classic", "amber"):
        for sharp in ("", "-sharp"):
            for hand in ("", "-right"):
                variant = color + sharp + hand
                theme = ("Bibata-" + ("Original" if sharp else "Modern") + "-" + color.title()
                         + ("-Right" if hand else ""))
                (icons / theme / "cursors").mkdir(parents=True)
                run("set", variant)
                assert json.loads(native.read_text())["value"] == theme
                assert run("status").stdout.strip() == variant
                assert json.loads(state.read_text())["cursor_variant"] == variant
                assert json.loads(state.read_text())["personal"] == "keep"
                assert "gtk-font-name=Custom 12" in gtk.read_text()
                assert "Inherits=" + theme in default.read_text()
                assert "Comment=Keep" in default.read_text()
                assert native_config.read_bytes() == native_original
    before_state, before_native, before_gtk = state.read_bytes(), native.read_bytes(), gtk.read_bytes()
    assert run("set", "ice", check=False, REJECT_CURSOR="1").returncode != 0
    assert (state.read_bytes(), native.read_bytes(), gtk.read_bytes()) == (before_state, before_native, before_gtk)
    # A successful native update followed by a failed persistence write
    # must restore the previous live variant and existing app config files.
    writer.write_text("#!/bin/bash\nexit 9\n")
    assert run("set", "ice", check=False).returncode != 0
    assert (state.read_bytes(), native.read_bytes(), gtk.read_bytes()) == (before_state, before_native, before_gtk)
    native.write_text(json.dumps({"value":"Bibata-Modern-Ice","override":False}))
    run("reapply")
    assert run("status").stdout.strip() == json.loads(state.read_text())["cursor_variant"]
    assert native_config.read_bytes() == native_original
    assert "cursor-size 36" in log.read_text()
    assert not (config / "hypr").exists()
    assert run("set", "ice", check=False, XDG_CURRENT_DESKTOP="Hyprland").returncode != 0
    # No saved choice: do not replace an explicit custom native theme.
    state.write_text('{"enabled":true}')
    native.write_text(json.dumps({"value":"PersonalCursor","override":False}))
    run("reapply")
    assert json.loads(native.read_text())["value"] == "PersonalCursor"
    assert run("status").stdout.strip() == ""
    # A saved UI preference must not mask an explicit native owner.
    state.write_text('{"enabled":true,"cursor_variant":"ice"}')
    profile = config / "umbriel/awtarchy/config/config.toml"
    profile.parent.mkdir()
    profile.write_text("# Awtarchy cursor ownership: native\n[input.cursor]\ntheme = \"PersonalCursor\"\n")
    native.write_text(json.dumps({"value":"Bibata-Modern-Ice","override":True}))
    run("reapply", MOCK_NATIVE_THEME="PersonalCursor")
    assert json.loads(native.read_text()) == {"value":"PersonalCursor","override":False}
    assert run("status").stdout.strip() == "native"
    assert run("set", "ice", check=False).returncode != 0
    assert json.loads(state.read_text())["cursor_variant"] == "ice"
print("PASS: Umbriel native cursor variants, status, persistence, rollback and size preservation")
