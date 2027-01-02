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
    (cfg / "gtk-3.0").mkdir()
    (cfg / "gtk-3.0/gtk.css").write_text("/* preserve user CSS */\n")
    for major in (5, 6):
        root = cfg / f"qt{major}ct"
        root.mkdir()
        shutil.copy2(ROOT / f"config/qt{major}ct/qt{major}ct.conf", root / f"qt{major}ct.conf")
    state.mkdir(parents=True)
    (cfg / "quickshell").mkdir()
    shutil.copy2(RESTORE, cfg / "awtarchy/scripts/quickshell_theme_restore.sh")
    engine = ROOT / "config/awtarchy/scripts/theme_engine.py"
    shutil.copy2(engine, cfg / "awtarchy/scripts/theme_engine.py")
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
               XDG_DATA_HOME=str(home / ".local/share"),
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
        palette = (cfg / "foot/themes" / (theme + ".ini")).read_text().splitlines() if (cfg / "foot/themes" / (theme + ".ini")).is_file() else imported_bundle["foot"].splitlines()
        for line in palette:
            if line.strip() and not line.startswith("#"):
                assert re.search(r"(?m)^" + re.escape(line) + r"$", foot), (compositor, line)
        assert "alpha=0.85" in foot and "pad=22x22" in foot
        qs_name = SCRIPTS[compositor][2]
        ui = json.loads((cfg / "quickshell" / qs_name / "theme.json").read_text())
        theme_source = (cfg / "hypr/themes" / theme).read_text() if (cfg / "hypr/themes" / theme).is_file() else imported_bundle["legacy"]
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
        if (cfg / "hypr/themes" / theme).is_file():
            assert settings["colorscheme"] == theme_values["MICRO_COLORSCHEME"]
        else:
            assert settings["colorscheme"] == "awtarchy-managed-tc"
            scheme = (cfg / "micro/colorschemes/awtarchy-managed-tc.micro").read_text()
            assert f'color-link default "{theme_values["QS_FOREGROUND"]},{theme_values["QS_BACKGROUND"]}"' in scheme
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

    # Install a real library palette, then run all three real adapters.
    install_code = """
import importlib.util, sys, json
spec = importlib.util.spec_from_file_location("engine", sys.argv[1])
engine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(engine)
item = engine.Library().install(dict(
    source="https://github.com/Example/theme", name="Imported", commit="a"*40,
    colors=dict(background="#101020", foreground="#eeeeff", accent="#123456",
                red="#aa3344", green="#33aa44", yellow="#aaaa44", blue="#3344aa",
                magenta="#aa33aa", cyan="#33aaaa")))
print(json.dumps(dict(id=item["id"], bundle=engine.legacy_bundle(item))))
"""
    installed = json.loads(subprocess.check_output(
        ["python3", "-c", install_code, str(engine)], env=env, text=True))
    ident, imported_bundle = installed["id"], installed["bundle"]
    old_themes = dict(themes)
    for compositor in themes:
        leaf = "active-theme" + ("" if compositor == "hyprland" else "-" + compositor)
        (state / leaf).write_text(ident + "\n")
        themes[compositor] = ident
        restore(compositor)
        assert_palette(compositor)
        assert not (cfg / "hypr/themes" / ident).exists()
        assert not (cfg / "foot/themes" / (ident + ".ini")).exists()
    catalog = json.loads(subprocess.check_output(
        ["bash", str(ROOT / "config/hypr/scripts/quickshell_theme_catalog.sh")], env=env, text=True))
    preview = next(item for item in catalog if item["name"] == ident)
    assert preview["borders"]["active"] == "123456ff"
    assert preview["palette"]["background"] == "#101020"
    # Guarded interactive application must exercise the same real adapters.
    # Without an association the wallpaper API must never be invoked.
    (cfg / "awtarchy/scripts/awtwall.sh").write_text(
        '#!/usr/bin/env bash\n'
        'printf "unexpected-wallpaper-call\\n" >>"$THEME_TEST_LOG"\n'
        'false\n')
    for compositor in themes:
        leaf = "active-theme" + ("" if compositor == "hyprland" else "-" + compositor)
        prior = old_themes[compositor]
        (state / leaf).write_text(prior + "\n")
        action = subprocess.run(
            ["python3", str(engine), "session-apply", ident],
            env=dict(env, XDG_CURRENT_DESKTOP=compositor),
            capture_output=True, text=True, timeout=75)
        assert action.returncode == 0, (compositor, action.stderr)
        assert json.loads(action.stdout) == {
            "applied": ident, "previous": prior, "undo_available": True,
            "wallpapers": {"applied": [], "skipped": [], "warnings": []},
        }, action.stdout
        journal = state / ("theme-undo-" + compositor + ".json")
        record = json.loads(journal.read_text())
        assert record["phase"] == "ready" and record["outputs"] == {}
        assert record["applied"] == ident and record["previous"] == prior
        status = subprocess.check_output(
            ["python3", str(engine), "session-undo-status"],
            env=dict(env, XDG_CURRENT_DESKTOP=compositor), text=True, timeout=25)
        assert json.loads(status) == {"available": True, "previous": prior}
        assert "unexpected-wallpaper-call" not in log.read_text()
        assert_palette(compositor)
    # Reproduce a real desktop's GTK4 symlink. A linked optional stylesheet
    # must not prevent stock/imported switching or mutate its referent.
    gtk4_link = cfg / "gtk-4.0/gtk.css"
    gtk4_original = gtk4_link.read_bytes()
    gtk4_link.unlink()
    external_css = home / "external-gtk4.css"
    external_css.write_text("/* external theme */\n")
    gtk4_link.symlink_to(external_css)
    for compositor in themes:
        for selected in (old_themes[compositor], ident):
            action = subprocess.run(
                ["python3", str(engine), "session-apply", selected],
                env=dict(env, XDG_CURRENT_DESKTOP=compositor),
                capture_output=True, text=True, timeout=75)
            assert action.returncode == 0, (compositor, action.stderr)
            outcome = json.loads(action.stdout)
            assert outcome["applied"] == selected, outcome
            assert any("gtk4 skipped: Linked theme target" in row
                       for row in outcome["application_warnings"]), outcome
            assert gtk4_link.is_symlink()
            assert external_css.read_text() == "/* external theme */\n"
        assert_palette(compositor)
    gtk4_link.unlink()
    gtk4_link.write_bytes(gtk4_original)

    # Simulate a backend failing after modifying the Foot file and selection.
    backend = cfg / SCRIPTS["hyprland"][1]
    saved_backend = backend.read_bytes()
    saved_foot = (cfg / "foot/foot.ini").read_bytes()
    saved_state = (state / "active-theme").read_bytes()
    undo_path = state / "theme-undo-hyprland.json"
    saved_undo = undo_path.read_bytes()
    backend.write_text(
        '#!/usr/bin/env bash\n'
        'printf "partial failure" >"$XDG_CONFIG_HOME/foot/foot.ini"\n'
        'printf "%s\\n" "$1" >"$XDG_STATE_HOME/awtarchy/active-theme"\n'
        'exit 1\n')
    failed = subprocess.run(
        ["python3", str(engine), "session-apply", old_themes["hyprland"]],
        env=dict(env, XDG_CURRENT_DESKTOP="hyprland"),
        capture_output=True, text=True, timeout=75)
    backend.write_bytes(saved_backend)
    assert failed.returncode != 0 and "previous configuration restored" in failed.stderr, failed.stderr
    assert (cfg / "foot/foot.ini").read_bytes() == saved_foot
    assert (state / "active-theme").read_bytes() == saved_state
    assert undo_path.read_bytes() == saved_undo
    assert "unexpected-wallpaper-call" not in log.read_text()

    # Exercise the updater's exact staged rendering functions.
    start = runtime.index("valid_theme_name() {")
    end = runtime.index("\ncapture_fuzzel_anchor() {", start)
    stage = home / "stage"
    stage.mkdir()
    shutil.copytree(ROOT / "config/foot", stage / ".config/foot")
    light = b"\n[colors-light]\r\nbackground=eeeeee\r\n"
    with (stage / ".config/foot/foot.ini").open("ab") as output:
        output.write(light)
    for major in (5, 6):
        shutil.copytree(ROOT / f"config/qt{major}ct", stage / f".config/qt{major}ct")
    (stage / ".config/hypr").mkdir()
    shutil.copy2(cfg / "hypr/hyprland.lua", stage / ".config/hypr/hyprland.lua")
    harness = (
        'set -euo pipefail\nrun_target() { "$@"; }\nwarn() { printf "%s\\n" "$*" >&2; }\n'
        'log() { :; }\nHOME_DIR="$HOME"\nTMPD="$HOME/staging-tmp"\nmkdir -p "$TMPD"\n'
        'ACTIVE_THEME_FILE="$HOME/.local/state/awtarchy/active-theme"\n'
        + runtime[start:end] + '\n'
        'test "$(infer_active_theme "$1")" = "$3"\n'
        'apply_theme_to_target "$1" "$2" "$3"\n')
    result = subprocess.run(["bash", "-c", harness, "_", str(ROOT), str(stage), ident],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    rendered = json.loads((stage / ".config/quickshell/awtarchy/theme.json").read_text())
    assert rendered["background"] == "#101020" and rendered["lockAccent"] == "#123456"
    assert not (stage / ".config/foot/themes" / (ident + ".ini")).exists()
    assert all(line in (stage / ".config/foot/foot.ini").read_text().splitlines()
               for line in imported_bundle["foot"].splitlines())
    assert (stage / ".config/foot/foot.ini").read_bytes().endswith(light)
    # Font controls survive compositor restore and staged updater rendering.
    foot_file = cfg / "foot/foot.ini"
    original_font_lines = [line for line in foot_file.read_text().splitlines() if re.match(r"font(?:-bold|-italic|-bold-italic)?=", line)]
    subprocess.run(["python3", str(engine), "set-terminal-font", "Noto Sans Mono", "15"],
                   env=env, check=True, stdout=subprocess.DEVNULL)
    selected_font_lines = [line for line in foot_file.read_text().splitlines() if re.match(r"font(?:-bold|-italic|-bold-italic)?=", line)]
    assert selected_font_lines != original_font_lines
    for compositor in themes:
        restore(compositor)
        assert all(line in foot_file.read_text().splitlines() for line in selected_font_lines)
    result = subprocess.run(["bash", "-c", harness, "_", str(ROOT), str(stage), ident],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert all(line in (stage / ".config/foot/foot.ini").read_text().splitlines() for line in selected_font_lines)
    subprocess.run(["python3", str(engine), "set-terminal-font", "", "0"],
                   env=env, check=True, stdout=subprocess.DEVNULL)
    assert all(line in foot_file.read_text().splitlines() for line in original_font_lines)
    # Toolkit color integration must not replace user CSS or change widget style.
    gtk = cfg / "gtk-3.0/gtk.css"
    assert gtk.read_text().startswith("/* preserve user CSS */\n")
    assert "@define-color theme_bg_color #101020;" in gtk.read_text()
    assert "--window-bg-color: #101020;" in (cfg / "gtk-4.0/gtk.css").read_text()
    toolkit_files = [gtk, cfg / "gtk-4.0/gtk.css"]
    for major in (5, 6):
        root = cfg / f"qt{major}ct"
        conf = root / f"qt{major}ct.conf"
        scheme = root / "colors/awtarchy-managed.conf"
        assert "style=kvantum-dark" in conf.read_text()
        assert "icon_theme=Papirus-Dark" in conf.read_text()
        assert "#ff101020" in scheme.read_text()
        toolkit_files.extend([conf, scheme])
    toolkit_before = {path: path.read_bytes() for path in toolkit_files}
    # Disabling application colors must be honored by all login/apply paths
    # and preserve the exact existing Foot palette in the staged updater.
    for app in ("foot", "micro", "gtk", "qt"):
        subprocess.run(["python3", str(engine), "set-app", app, "false"], env=env, check=True, stdout=subprocess.DEVNULL)
    foot_path = cfg / "foot/foot.ini"
    micro_path = cfg / "micro/settings.json"
    custom_foot = re.sub(r"(?m)^background=[0-9a-fA-F]{6}$", "background=abcdef", foot_path.read_text())
    foot_path.write_text(custom_foot)
    custom_micro = '{"colorscheme":"custom","autosave":1}\n'
    generated_scheme = cfg / "micro/colorschemes/awtarchy-managed-tc.micro"
    previous_scheme = generated_scheme.read_bytes()
    micro_path.write_text(custom_micro)
    for compositor in themes:
        log.write_text("")
        restore(compositor)
        assert foot_path.read_text() == custom_foot
        assert micro_path.read_text() == custom_micro
        assert "foot-live" not in log.read_text()
        action = subprocess.run(
            ["python3", str(engine), "session-apply", old_themes[compositor]],
            env=dict(env, XDG_CURRENT_DESKTOP=compositor),
            capture_output=True, text=True, timeout=75)
        assert action.returncode == 0, action.stderr
        assert foot_path.read_text() == custom_foot
        assert micro_path.read_text() == custom_micro
        assert generated_scheme.read_bytes() == previous_scheme
        assert {path: path.read_bytes() for path in toolkit_files} == toolkit_before
        assert "foot-live" not in log.read_text()
    (state / "active-theme").write_text(ident + "\n")
    result = subprocess.run(["bash", "-c", harness, "_", str(ROOT), str(stage), ident],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "background=abcdef" in (stage / ".config/foot/foot.ini").read_text().splitlines()
    for major in (5, 6):
        conf = stage / f".config/qt{major}ct/qt{major}ct.conf"
        expected = cfg / f"qt{major}ct/colors/awtarchy-managed.conf"
        assert f'color_scheme_path="{expected}"' in conf.read_text()
        assert "style=kvantum-dark" in conf.read_text()
    assert {path: path.read_bytes() for path in toolkit_files} == toolkit_before
    # A missing active selection must not discard explicit font preferences
    # or excluded palettes. Do not synthesize a different release theme.
    no_selection = harness.replace('test "$(infer_active_theme "$1")" = "$3"\n', "")
    staged_foot = stage / ".config/foot/foot.ini"
    staged_shell = stage / ".config/quickshell/awtarchy/theme.json"
    shell_before = staged_shell.read_bytes()
    native_before = (stage / ".config/hypr/hyprland.lua").read_bytes()
    subprocess.run(["python3", str(engine), "set-terminal-font", "Noto Sans Mono", "17"],
                   env=env, check=True, stdout=subprocess.DEVNULL)
    staged_foot.write_bytes(stock_foot)
    result = subprocess.run(["bash", "-c", no_selection, "_", str(ROOT), str(stage), ""],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "background=abcdef" in staged_foot.read_text().splitlines()
    assert "font=Noto Sans Mono:size=17," in staged_foot.read_text()
    assert staged_shell.read_bytes() == shell_before
    assert (stage / ".config/hypr/hyprland.lua").read_bytes() == native_before
    for major in (5, 6):
        conf = stage / f".config/qt{major}ct/qt{major}ct.conf"
        assert f'color_scheme_path="{cfg / f"qt{major}ct/colors/awtarchy-managed.conf"}"' in conf.read_text()
    subprocess.run(["python3", str(engine), "set-terminal-font", "", "0"],
                   env=env, check=True, stdout=subprocess.DEVNULL)
    assert foot_path.read_text() == custom_foot
    for app in ("foot", "micro", "gtk", "qt"):
        subprocess.run(["python3", str(engine), "set-app", app, "true"], env=env, check=True, stdout=subprocess.DEVNULL)
    for compositor, theme in old_themes.items():
        leaf = "active-theme" + ("" if compositor == "hyprland" else "-" + compositor)
        (state / leaf).write_text(theme + "\n")
        themes[compositor] = theme
        restore(compositor)

    # The same stock override must be used by the catalog, login and updater.
    for compositor, theme in old_themes.items():
        source = cfg / "hypr/themes" / theme
        terminal = cfg / "foot/themes" / (theme + ".ini")
        original_source, original_terminal = source.read_bytes(), terminal.read_bytes()
        changes = {"shell.background": "#123456", "border.active": "#abcdef",
                   "foot.regular1": "#334455"}
        command = ["python3", str(engine), "session-stock-edit", theme]
        action = subprocess.run(command + [json.dumps(changes)],
                                env=dict(env, XDG_CURRENT_DESKTOP=compositor),
                                capture_output=True, text=True, timeout=75)
        assert action.returncode == 0, (compositor, action.stderr)
        assert json.loads(action.stdout)["active"] == theme
        restore(compositor)
        qs_name = SCRIPTS[compositor][2]
        ui = json.loads((cfg / "quickshell" / qs_name / "theme.json").read_text())
        assert ui["background"] == "#123456" and ui["lockAccent"] == "#abcdef"
        assert "regular1=334455" in foot_path.read_text().splitlines()
        assert re.search(r"(?m)^background=[0-9a-fA-F]{6}$", original_terminal.decode()).group() in foot_path.read_text().splitlines()
        if compositor == "umbriel":
            native = tomllib.loads((cfg / "umbriel/awtarchy/config/theme.toml").read_text())
            assert native["colors"]["border"]["focused"].lower().startswith("#abcdef")
        if compositor == "hyprland":
            result = subprocess.run(["bash", "-c", harness, "_", str(ROOT), str(stage), theme],
                                    env=env, capture_output=True, text=True, timeout=30)
            assert result.returncode == 0, result.stderr
            ui = json.loads((stage / ".config/quickshell/awtarchy/theme.json").read_text())
            assert ui["background"] == "#123456" and ui["lockAccent"] == "#abcdef"
            assert "regular1=334455" in (stage / ".config/foot/foot.ini").read_text().splitlines()
        assert source.read_bytes() == original_source
        assert terminal.read_bytes() == original_terminal
        reset = subprocess.run(command + ["{}", "--reset"],
                               env=dict(env, XDG_CURRENT_DESKTOP=compositor),
                               capture_output=True, text=True, timeout=75)
        assert reset.returncode == 0, reset.stderr
        assert_palette(compositor)

    # Active removal restores a valid previous stock theme, but must not
    # invalidate another compositor's saved selection.
    (state / "active-theme-umbriel").write_text(ident + "\n")
    blocked = subprocess.run(
        ["python3", str(engine), "session-remove", ident],
        env=dict(env, XDG_CURRENT_DESKTOP="hyprland"),
        capture_output=True, text=True, timeout=30)
    assert blocked.returncode != 0 and "another compositor" in blocked.stderr
    removed = subprocess.run(
        ["python3", str(engine), "session-remove", ident, "--fallback", old_themes["umbriel"]],
        env=dict(env, XDG_CURRENT_DESKTOP="umbriel"),
        capture_output=True, text=True, timeout=75)
    assert removed.returncode == 0, removed.stderr
    assert json.loads(removed.stdout)["active"] == old_themes["umbriel"]
    assert_palette("umbriel")

    # Explicit shared mode mirrors selections without touching the other live
    # compositor configs; those adopt the selection at their next login.
    mode = subprocess.run(
        ["python3", str(engine), "selection-mode", "shared"],
        env=dict(env, XDG_CURRENT_DESKTOP="umbriel"),
        capture_output=True, text=True, timeout=75)
    assert mode.returncode == 0, mode.stderr
    assert json.loads(mode.stdout)["selection_mode"] == "shared"
    for leaf in ("active-theme", "active-theme-sway", "active-theme-umbriel"):
        assert (state / leaf).read_text().strip() == old_themes["umbriel"]
    shared = subprocess.run(
        ["python3", str(engine), "session-apply", old_themes["hyprland"]],
        env=dict(env, XDG_CURRENT_DESKTOP="umbriel"),
        capture_output=True, text=True, timeout=75)
    assert shared.returncode == 0, shared.stderr
    for compositor in themes:
        themes[compositor] = old_themes["hyprland"]
        restore(compositor)
        assert_palette(compositor)
    mode = subprocess.run(
        ["python3", str(engine), "selection-mode", "independent"],
        env=dict(env, XDG_CURRENT_DESKTOP="umbriel"),
        capture_output=True, text=True, timeout=75)
    assert mode.returncode == 0, mode.stderr
    for compositor, theme in old_themes.items():
        leaf = "active-theme" + ("" if compositor == "hyprland" else "-" + compositor)
        (state / leaf).write_text(theme + "\n")
        themes[compositor] = theme
        restore(compositor)

    # An optional compositor with no selection inherits Hyprland only once.
    (state / "active-theme-sway").unlink()
    restore("sway")
    themes["sway"] = "gruvbox"
    assert_palette("sway")

    # Login restore must wait for the interactive lock and read selection only
    # after acquisition, rather than replaying a stale pre-lock selection.
    import fcntl
    import time
    with (state / "theme-apply.lock").open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        waiting = subprocess.Popen(["bash", str(RESTORE)],
            env=dict(env, XDG_CURRENT_DESKTOP="sway"), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            time.sleep(.2)
            assert waiting.poll() is None, "Login restore bypassed the application lock"
            (state / "active-theme-sway").write_text("pink\n")
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)
            _, error = waiting.communicate(timeout=30)
        assert waiting.returncode == 0, error
    themes["sway"] = "pink"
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
