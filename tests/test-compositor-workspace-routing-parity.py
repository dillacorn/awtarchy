#!/usr/bin/env python3
"""Keep native Umbriel/Sway workspace rules aligned with Hyprland app routing."""
from __future__ import annotations

import ast
from pathlib import Path
import re
import tomllib

ROOT = Path(__file__).resolve().parents[1]
hyprland = (ROOT / "config/hypr/hyprland.lua").read_text(encoding="utf-8")
sway = (ROOT / "compositors/sway/config").read_text(encoding="utf-8")
umbriel = tomllib.loads(
    (ROOT / "compositors/umbriel/config.toml").read_text(encoding="utf-8")
)
umbriel_rules = umbriel["window_rule"]

hypr_rules = []
for line in hyprland.splitlines():
    match = re.search(
        r'hl\.window_rule\(\{ match = \{ (class|title) = ("(?:\\.|[^"\\])*") \},'
        r' workspace = "(\d+) silent" \}\)',
        line,
    )
    if match:
        hypr_rules.append(
            (match.group(1), re.compile(ast.literal_eval(match.group(2))),
             int(match.group(3)))
        )

game_line = re.search(r'^local games = ("(?:\\.|[^"\\])*")$', hyprland, re.M)
assert game_line, "Hyprland game workspace rule moved"
games = re.compile(ast.literal_eval(game_line.group(1)))
assert 'hl.window_rule({ match = { class = games }, workspace = "1 silent" })' in hyprland
assert len(hypr_rules) >= 11, "Expected all native Hyprland workspace categories"

sway_rules = []
for line in sway.splitlines():
    match = re.fullmatch(
        r'assign \[(app_id|class|title)="([^"]+)"\] workspace number (\d+)',
        line.strip(),
    )
    if match:
        sway_rules.append(
            (match.group(1), re.compile(match.group(2)), int(match.group(3)))
        )


def get_hyprland(app_id: str, title: str) -> int | None:
    workspace = 1 if games.search(app_id) else None
    for field, expression, target in hypr_rules:
        if expression.search(title if field == "title" else app_id):
            workspace = target
    return workspace


def get_umbriel(app_id: str, title: str) -> int | None:
    workspace = None
    for rule in umbriel_rules:
        if "default_workspace" not in rule:
            continue
        selectors = rule.get("match", {})
        if any(re.search(pattern, app_id if key == "app_id" else title)
               for key, pattern in selectors.items()
               if key in ("app_id", "title")):
            workspace = int(rule["default_workspace"])
    return workspace


def get_sway(app_id: str, title: str, *, xwayland: bool) -> int | None:
    workspace = None
    for field, expression, target in sway_rules:
        if field == "title" or field == ("class" if xwayland else "app_id"):
            if expression.search(title if field == "title" else app_id):
                workspace = target
    return workspace


# Exact user-observed XWayland identity and title, followed by each other
# app category present in Hyprland's explicit workspace rules. Both native
# Wayland app_id and XWayland WM_CLASS paths must remain aligned in Sway.
cases = (
    ("com.github.th_ch.youtube_music", "YouTube Music", 5),
    ("unknown.desktop", "YouTube Music", 5),
    ("brave-music.youtube.com__-Profile1", "YouTube Music", 5),
    ("Spotify", "Spotify", 5),
    ("com.spotify.Client", "Spotify", 5),
    ("brave-app.revolt.chat__-Default", "Revolt", 3),
    ("chat.revolt.RevoltDesktop", "Revolt", 3),
    ("vesktop", "Discord", 3),
    ("brave-web.telegram.org__a_-Default", "Telegram Web", 6),
    ("brave-messages.google.com__-Profile1", "Messages", 6),
    ("unknown.desktop", "Telegram Web", 6),
    ("org.telegram.desktop", "Telegram", 6),
    ("firefox", "Awtarchy Development Review", 2),
    ("steam", "Friends List", 4),
    ("steam_app_1234", "Game", 1),
    ("rustdesk", "Remote Desktop", 7),
    ("com.github.IsmaelMartinez.teams_for_linux", "Teams", 8),
    ("org.kde.krita", "Krita", 9),
    ("com.obsproject.Studio", "OBS Studio", 10),
)
for app_id, title, workspace in cases:
    assert get_hyprland(app_id, title) == workspace, (
        "Hyprland baseline changed", app_id, title, workspace
    )
    assert get_umbriel(app_id, title) == workspace, (
        "Umbriel routing mismatch", app_id, title, workspace
    )
    for xwayland in (False, True):
        assert get_sway(app_id, title, xwayland=xwayland) == workspace, (
            "Sway routing mismatch", app_id, title, workspace, xwayland
        )

# The actual XWayland class stays on workspace 5 even if its title changes.
# This is intentionally stronger than Hyprland's title-only fallback.
assert get_umbriel("com.github.th_ch.youtube_music", "Now Playing") == 5
for xwayland in (False, True):
    assert get_sway("com.github.th_ch.youtube_music", "Now Playing",
                    xwayland=xwayland) == 5

for app_id, title in (
    ("unknown.desktop", "YouTube"),
    ("unknown.desktop", "Music"),
    ("random-editor", "Telegram Information"),
):
    assert get_hyprland(app_id, title) is None
    assert get_umbriel(app_id, title) is None
    assert get_sway(app_id, title, xwayland=True) is None

# Umbriel's native default_focused opening rule prevents an app routed to
# another workspace from stealing focus. Keep regular new windows focusable:
# there is no unqualified global default_focused = false window rule.
assert all(rule.get("default_focused") is False
           for rule in umbriel_rules
           if "default_workspace" in rule), "Routed Umbriel apps must not steal focus"
assert all(rule.get("focus_on_activate") is False
           for rule in umbriel_rules
           if "default_workspace" in rule), "XDG activation tokens must not bypass silent routing"
assert all(rule.get("match", {}).get("is_dialog") is False
           for rule in umbriel_rules
           if "default_workspace" in rule), "Dialog focus must not be suppressed by app routing"
assert all("default_focused" not in rule
           for rule in umbriel_rules
           if "default_workspace" not in rule), "Do not suppress ordinary window focus"
assert umbriel["general"]["focus_on_activate"] is False
print("PASS: Hyprland/Sway/Umbriel routing parity and Umbriel background focus protection.")

# Numbered moves must not follow the window; explicit workspace switch
# shortcuts retain their existing behavior in every input mode.
assert re.search(r"hl\.dsp\.window\.move\(\{\s*window = window,\s*workspace = workspace,\s*follow = false,", hyprland)
keys = umbriel["keybinds"]
for n in range(1, 11):
    key = str(n % 10)
    for prefix in ("Super", "Alt", "submap[noalt],Super", "submap[vm],Super+Alt"):
        assert keys[f"{prefix}+Shift+{key}"] == f"window-move-to-workspace-silent --name {n}"
        assert keys[f"{prefix}+{key}"] == f"workspace-switch --name {n}"
    for prefix in ("$super", "$alt", "$super+$alt"):
        assert f"bindsym {prefix}+Shift+{key} move container to workspace number {n}" in sway
actions = [binding["action"] if isinstance(binding, dict) else binding
           for binding in keys.values()]
assert not any(action.startswith("window-move-to-workspace --") for action in actions)
print("PASS: all 40 Umbriel numbered window moves are silent; switch bindings retained")
