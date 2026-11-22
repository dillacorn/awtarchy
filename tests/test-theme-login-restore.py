#!/usr/bin/env python3
"""Offline login/theme regression for Hyprland, Sway and Umbriel."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
RESTORE = ROOT / "config/awtarchy/scripts/quickshell_theme_restore.sh"
LEGACY_RESTORE = ROOT / "config/hypr/scripts/quickshell_theme_restore.sh"
SCRIPTS = {
    "hyprland": (ROOT / "config/hypr/scripts/quickshell_theme_apply.sh",
                 "hypr/scripts/quickshell_theme_apply.sh", "awtarchy"),
    "sway": (ROOT / "compositors/sway/theme-apply.sh",
             "sway/awtarchy/scripts/theme-apply.sh", "awtarchy-sway"),
    "umbriel": (ROOT / "compositors/umbriel/theme-apply.sh",
                "umbriel/awtarchy/scripts/theme-apply.sh", "awtarchy-umbriel"),
}
for script in [RESTORE, LEGACY_RESTORE, *(item[0] for item in SCRIPTS.values()),
               ROOT / "compositors/sway/session.sh",
               ROOT / "compositors/umbriel/session.sh"]:
    subprocess.run(["bash", "-n", str(script)], check=True)
for script in ("compositors/sway/session.sh", "compositors/umbriel/session.sh"):
    content = (ROOT / script).read_text()
    assert 'bash "$theme_restore"' in content
    assert content.index('bash "$theme_restore"') < content.index('bash "$manager" start')
assert 'quickshell_theme_restore.sh' in (ROOT / "config/hypr/scripts/quickshell.sh").read_text()
assert '~/.config/hypr/scripts/quickshell.sh start &' in (ROOT / "config/hypr/hyprland.lua").read_text()

with tempfile.TemporaryDirectory(prefix="awtarchy-theme-login-") as tmp:
    home = Path(tmp)
    cfg = home / ".config"
    state = home / ".local/state/awtarchy"
    (cfg / "hypr/scripts").mkdir(parents=True)
    (cfg / "hypr/themes").mkdir(parents=True)
    (cfg / "awtarchy/scripts").mkdir(parents=True)
    (cfg / "foot/themes").mkdir(parents=True)
    (cfg / "micro").mkdir(parents=True)
    state.mkdir(parents=True)
    (cfg / "quickshell").mkdir()
    shutil.copy2(RESTORE, cfg / "awtarchy/scripts/quickshell_theme_restore.sh")
    shutil.copy2(LEGACY_RESTORE, cfg / "hypr/scripts/quickshell_theme_restore.sh")
    # Do not send OSC color changes to real Foot terminals running tests.
    # Exercise the shared-helper path with an isolated fixture instead.
    (cfg / "awtarchy/scripts/foot_theme_live.py").write_text(
        'from pathlib import Path\n'
        'import os\n'
        'with Path(os.environ["THEME_TEST_LOG"]).open("a") as output:\n'
        '    output.write("foot-live\\n")\n')
    for src, relative, _ in SCRIPTS.values():
        dest = cfg / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
    shutil.copy2(ROOT / "compositors/umbriel/theme-colors.py",
                 cfg / "umbriel/awtarchy/scripts/theme-colors.py")
    sway_border = cfg / "sway/awtarchy/scripts/theme-colors.sh"
    sway_border.write_text('#!/usr/bin/env bash\nprintf "sway:%s\\n" "$*" >>"$THEME_TEST_LOG"\n')
    (cfg / "foot/foot.ini").write_bytes(
        (ROOT / "config/foot/foot.ini").read_bytes())
    (cfg / "micro/settings.json").write_text('{"colorscheme":"default","autosave":1}\n')
    (cfg / "hypr/hyprland.lua").write_text(
        'active_border = "rgba(a0a0a0ff)",\n'
        'inactive_border = "rgba(4b4b4bff)",\n')
    themes = {"hyprland": "gruvbox", "sway": "pink", "umbriel": "catppuccin-frappé"}
    for theme in themes.values():
        shutil.copy2(ROOT / "config/hypr/themes" / theme, cfg / "hypr/themes" / theme)
        shutil.copy2(ROOT / "config/foot/themes" / (theme + ".ini"),
                     cfg / "foot/themes" / (theme + ".ini"))
    (state / "active-theme").write_text(themes["hyprland"] + "\n")
    (state / "active-theme-sway").write_text(themes["sway"] + "\n")
    (state / "active-theme-umbriel").write_text(themes["umbriel"] + "\n")
    log = home / "actions.log"
    log.write_text("")
    fake = home / "bin"
    fake.mkdir()
    for name in ("hyprctl", "systemctl"):
        command = fake / name
        command.write_text('#!/usr/bin/env bash\n'
                           'printf "' + name + ':%s\\n" "$*" >>"$THEME_TEST_LOG"\n')
        command.chmod(0o755)
    env = dict(os.environ, HOME=str(home), XDG_CONFIG_HOME=str(cfg),
               XDG_STATE_HOME=str(home / ".local/state"),
               WAYLAND_DISPLAY="wayland-test", LC_ALL="C",
               PATH=str(fake) + os.pathsep + os.environ.get("PATH", ""),
               THEME_TEST_LOG=str(log), SWAYSOCK="/mock/sway.sock")
    def restore(compositor, expected=True):
        out = subprocess.run(["bash", str(RESTORE)],
                             env=dict(env, XDG_CURRENT_DESKTOP=compositor),
                             capture_output=True, text=True, timeout=25)
        assert (out.returncode == 0) is expected, (compositor, out.stderr)
        return out
    def assert_palette(compositor):
        theme = themes[compositor]
        foot = (cfg / "foot/foot.ini").read_text()
        palette = (cfg / "foot/themes" / (theme + ".ini")).read_text().splitlines()
        for line in palette:
            if line.strip() and not line.startswith("#"):
                assert re.search(r"(?m)^" + re.escape(line) + r"$", foot), (compositor, line)
        assert "alpha=0.85" in foot and "pad=22x22" in foot
        qs_name = SCRIPTS[compositor][2]
        ui = json.loads((cfg / "quickshell" / qs_name / "theme.json").read_text())
        theme_source = (cfg / "hypr/themes" / theme).read_text()
        background = re.search(r'^QS_BACKGROUND="(#[0-9a-fA-F]{6})"$',
                               theme_source, re.MULTILINE).group(1)
        assert ui["background"].lower() == background.lower(), (compositor, ui)
        theme_values = dict(re.findall(r'(?m)^([A-Z_]+)="([^"]+)"$', theme_source))
        for key, source in (("background", "QS_BACKGROUND"), ("foreground", "QS_FOREGROUND"),
                            ("hover", "QS_HOVER"), ("focus", "QS_FOCUS"),
                            ("active", "QS_ACTIVE"), ("urgent", "QS_URGENT"),
                            ("charging", "QS_CHARGING"), ("critical", "QS_CRITICAL"),
                            ("dark", "QS_DARK"), ("muted", "QS_MUTED")):
            assert ui[key].lower() == theme_values[source].lower(), (compositor, key)
        assert ui["lockAccent"].lower() == "#" + theme_values["NEW_ACTIVE_BORDER"][:6].lower()
        settings = json.loads((cfg / "micro/settings.json").read_text())
        assert settings["colorscheme"] == theme_values["MICRO_COLORSCHEME"]
        assert settings["autosave"] == 1, "Micro personalized setting was lost"
        if compositor == "hyprland":
            lua = (cfg / "hypr/hyprland.lua").read_text()
            assert f'active_border = "rgba({theme_values["NEW_ACTIVE_BORDER"]})"' in lua
            assert f'inactive_border = "rgba({theme_values["NEW_INACTIVE_BORDER"]})"' in lua
        if compositor == "umbriel":
            native = tomllib.loads((cfg / "umbriel/awtarchy/config/theme.toml").read_text())
            assert native["colors"]["border"]["focused"].lower() == "#" + theme_values["NEW_ACTIVE_BORDER"].lower()
            assert native["colors"]["border"]["unfocused"].lower() == "#" + theme_values["NEW_INACTIVE_BORDER"].lower()
        assert (state / ("active-theme" + ("" if compositor == "hyprland"
                 else "-" + compositor))).read_text().strip() == theme

    for compositor in ("hyprland", "sway", "umbriel", "hyprland"):
        restore(compositor)
        assert_palette(compositor)
        assert "hyprctl:" not in log.read_text(), "Login restore reloaded Hyprland"
        assert "systemctl:" not in log.read_text(), "Login restore restarted PolicyKit"
    assert "foot-live" in log.read_text(), "Shared Foot helper not reached"
    for rel in ("compositors/sway/session.sh", "compositors/umbriel/session.sh",
                "config/hypr/scripts/quickshell.sh"):
        assert "awtarchy/scripts/quickshell_theme_restore.sh" in (ROOT / rel).read_text()
    legacy_result = subprocess.run(
        ["bash", str(cfg / "hypr/scripts/quickshell_theme_restore.sh")],
        env=dict(env, XDG_CURRENT_DESKTOP="umbriel"),
        capture_output=True, text=True, timeout=25)
    assert legacy_result.returncode == 0, legacy_result.stderr
    assert_palette("umbriel")
    assert "sway:pink" in log.read_text()
    assert (cfg / "umbriel/awtarchy/config/theme.toml").is_file()
    assert (state / "active-theme-sway").read_text() == "pink\n"
    assert (state / "active-theme-umbriel").read_text() == "catppuccin-frappé\n"

    # Simulate an update that re-staged the global Hyprland Foot palette.
    # The post-update hook must restore the *current* compositor selection
    # immediately, without requiring logout or changing Hyprland's selection.
    runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
    hook_start = runtime.index("reapply_active_compositor_theme_after_update() {")
    hook_end = runtime.index("\n}\n", hook_start) + 2
    hook = runtime[hook_start:hook_end]
    assert "\n  reapply_active_compositor_theme_after_update\n" in runtime
    def restore_after_update(compositor):
        harness = (
            "set -euo pipefail\n"
            "run_target() { \"$@\"; }\n"
            "warn() { printf '%s\\n' \"$*\" >&2; }\n"
            "log() { :; }\n"
            "HOME_DIR=\"$HOME\"\n"
            "STATE_DIR=\"$HOME/.local/state/awtarchy\"\n"
            + hook + "\n"
            "reapply_active_compositor_theme_after_update\n"
        )
        result = subprocess.run(["bash", "-c", harness],
                                env=dict(env, XDG_CURRENT_DESKTOP=compositor),
                                capture_output=True, text=True, timeout=25)
        assert result.returncode == 0, (compositor, result.stderr)
        return result

    stock_foot = (ROOT / "config/foot/foot.ini").read_bytes()
    for compositor in ("umbriel", "sway"):
        (cfg / "foot/foot.ini").write_bytes(stock_foot)
        restore_after_update(compositor)
        assert_palette(compositor)
        assert (state / "active-theme").read_text() == "gruvbox\n"

    (cfg / "foot/foot.ini").write_bytes(stock_foot)
    restore_after_update("hyprland")
    assert (cfg / "foot/foot.ini").read_bytes() == stock_foot

    # An optional compositor with no selection inherits Hyprland only once.
    (state / "active-theme-sway").unlink()
    restore("sway")
    themes["sway"] = "gruvbox"
    assert_palette("sway")

    # Do not silently replace a broken local preference with another theme.
    before = (cfg / "foot/foot.ini").read_bytes()
    (state / "active-theme-umbriel").write_text("../unsafe\n")
    restore("umbriel", False)
    assert (cfg / "foot/foot.ini").read_bytes() == before
    (state / "active-theme-umbriel").unlink()
    (state / "active-theme-umbriel").symlink_to(state / "active-theme")
    restore("umbriel", False)
    assert (cfg / "foot/foot.ini").read_bytes() == before
    (state / "active-theme-umbriel").unlink()
    (state / "active-theme").unlink()
    (state / "active-theme-sway").unlink()
    restore("umbriel")
    assert (cfg / "foot/foot.ini").read_bytes() == before

print("PASS: compositor-specific login palette restore and Foot/Micro isolation")
