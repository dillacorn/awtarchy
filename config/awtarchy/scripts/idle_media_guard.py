#!/usr/bin/env python3
"""Selective game/video protection for Awtarchy's Sway and Umbriel sessions.

Match Hyprland's existing application classes, playing MPRIS metadata and
visible workspace policy. Native Wayland inhibitors remain independent.
No input-device access, simulated input, process control or power actions.
"""
import json
import os
import re
import subprocess
import sys

GAME = re.compile(r"^(steam_app_.*|lutris_game_class|minigalaxy|playnite_game_class|gamescope|chiaki|moonlight|com\.moonlight_stream\.Moonlight|.*\.exe)$", re.I)
BROWSER = re.compile(r"^(firefox|org\.mozilla\.firefox|firefoxdeveloperedition|librewolf|floorp|zen|zen-browser|chromium|chromium-browser|org\.chromium\.Chromium|google-chrome.*|brave-browser.*|com\.brave\.Browser|vivaldi.*|microsoft-edge.*|mullvad browser|cromite|io\.github\.ungoogled_software\.ungoogled_chromium)$", re.I)
BROWSER_PLAYER = re.compile(r"^(firefox|librewolf|floorp|zen|chromium|google-chrome|chrome|brave|vivaldi|microsoft-edge|edge|mullvad|cromite)([._-]|$)", re.I)
VIDEO = re.compile(r"^(mpv|vlc|org\.videolan\.VLC|celluloid|io\.github\.celluloid_player\.Celluloid|haruna|org\.kde\.haruna|smplayer|totem|org\.gnome\.Totem|clapper|com\.github\.rafostar\.Clapper|stremio|com\.stremio\.Stremio|jellyfin-media-player|com\.github\.iwalton3\.jellyfin-media-player|freetube|io\.freetubeapp\.FreeTube)$", re.I)
VIDEO_PLAYER = re.compile(r"(mpv|vlc|celluloid|haruna|smplayer|totem|clapper|stremio|jellyfin|freetube)", re.I)
AUDIO_PLAYER = re.compile(r"^(spotify|ncspot|cider|amberol|rhythmbox|lollypop|audacious|strawberry|elisa|tauon|deadbeef|cmus|musikcube)([._-]|$)", re.I)
AUDIO_URL = re.compile(r"(music\.youtube\.com|open\.spotify\.com|soundcloud\.com|music\.apple\.com|tidal\.com|bandcamp\.com|deezer\.com|pandora\.com|music\.amazon\.)|\.(mp3|flac|ogg|oga|opus|m4a|aac|wav|wma)([?#]|$)", re.I)
AUDIO_TITLE = re.compile(r"(spotify|soundcloud|youtube music|apple music|bandcamp|tidal|deezer|pandora|amazon music)", re.I)
TEAMS = re.compile(r"^(com\.github\.IsmaelMartinez\.teams_for_linux|teams[-_]?for[-_]?linux|microsoft[-_ ]?teams)$", re.I)


def command(argv, timeout=2):
    return subprocess.run(argv, capture_output=True, text=True,
                          check=True, timeout=timeout).stdout


def query(argv):
    return json.loads(command(argv))


def unwrap(data, name):
    if isinstance(data, dict):
        data = data.get("ok", data.get(name))
    if not isinstance(data, list) or any(not isinstance(x, dict) for x in data):
        raise ValueError("Invalid " + name + " snapshot")
    return data


def sway_windows(tree, workspaces):
    if not isinstance(tree, dict):
        raise ValueError("Invalid Sway tree")
    visible = {ws["id"] for ws in unwrap(workspaces, "workspaces")
               if ws.get("visible") is True}
    windows = []

    def walk(node, workspace=None, scratch=False):
        if not isinstance(node, dict):
            raise ValueError("Invalid Sway node")
        if node.get("type") == "workspace":
            workspace = node.get("id")
            scratch = node.get("name") == "__i3_scratch"
        props = node.get("window_properties") or {}
        if not isinstance(props, dict):
            raise ValueError("Invalid Xwayland window properties")
        app_ids = (node.get("app_id"), props.get("class"), props.get("instance"))
        if node.get("type") in ("con", "floating_con") and any(app_ids):
            inhibitors = node.get("idle_inhibitors") or {}
            windows.append({
                "ids": [x for x in app_ids if isinstance(x, str)],
                "title": str(node.get("name") or ""),
                "visible": workspace in visible and not scratch
                           and node.get("visible", True) is not False,
                "game": node.get("content_type") == "game",
                "native": isinstance(inhibitors, dict)
                          and inhibitors.get("application") == "enabled",
            })
        for child in (node.get("nodes") or []) + (node.get("floating_nodes") or []):
            walk(child, workspace, scratch)

    walk(tree)
    return windows


def umbriel_windows(windows, workspaces):
    visible = {(str(ws["id"]), ws.get("output")) for ws in unwrap(workspaces, "workspaces")
               if ws.get("active") is True}
    return [{
        "ids": [str(w.get("app_id") or "")],
        "title": str(w.get("title") or ""),
        "visible": (str(w.get("workspace")), w.get("output")) in visible
                   and not w.get("minimized", False),
        "game": w.get("content_type") == "game",
        # Umbriel's current window IPC does not expose per-window inhibitors.
        # Do not attribute a global inhibitor to an arbitrary browser.
        "native": False,
    } for w in unwrap(windows, "windows")]


def session_windows(component):
    if not os.environ.get("WAYLAND_DISPLAY"):
        raise ValueError("No active Wayland session")
    if os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != component:
        raise ValueError("Wrong compositor session")
    if component == "sway":
        if not os.environ.get("SWAYSOCK"):
            raise ValueError("No active Sway socket")
        return sway_windows(query(["swaymsg", "-r", "-t", "get_tree"]),
                            query(["swaymsg", "-r", "-t", "get_workspaces"]))
    if component == "umbriel":
        return umbriel_windows(query(["umbriel", "windows", "--json"]),
                               query(["umbriel", "workspaces", "--json"]))
    raise ValueError("Unsupported compositor")


def matches(window, pattern):
    return any(pattern.fullmatch(app_id) for app_id in window["ids"])


def audio_only(player, title, url, album):
    return bool(AUDIO_PLAYER.search(player) or AUDIO_URL.search(url)
                or AUDIO_TITLE.search(title) or album.strip())


def media_players():
    try:
        players = command(["playerctl", "--list-all"]).splitlines()
    except (OSError, subprocess.SubprocessError):
        return
    for player in players:
        if not (VIDEO_PLAYER.search(player) or BROWSER_PLAYER.search(player)):
            continue
        try:
            if command(["playerctl", "--player=" + player, "status"], 1).strip() != "Playing":
                continue
            fields = command(["playerctl", "--player=" + player, "metadata", "--format",
                              "{{xesam:title}}\x1f{{xesam:url}}\x1f{{xesam:album}}"], 1).rstrip("\n").split("\x1f")
            if len(fields) != 3:
                continue
            yield player, *fields
        except (OSError, subprocess.SubprocessError):
            continue


def protection(windows, players=None):
    if any(w["game"] or matches(w, GAME) for w in windows):
        return "game active"
    if any(w["native"] and matches(w, TEAMS) for w in windows):
        return "Teams inhibitor"
    visible = [w for w in windows if w["visible"]]
    if any(w["native"] and matches(w, VIDEO) for w in visible):
        return "visible video playback active"
    for player, title, url, album in media_players() if players is None else players:
        if audio_only(player, title, url, album):
            continue
        if VIDEO_PLAYER.search(player) and any(matches(w, VIDEO) for w in visible):
            return "visible video playback active"
        if BROWSER_PLAYER.search(player) and len(title) >= 4 and any(
                matches(w, BROWSER) and title.casefold() in w["title"].casefold()
                for w in visible):
            return "visible video playback active"
    return None


def main():
    if len(sys.argv) != 2:
        return 2
    try:
        reason = protection(session_windows(sys.argv[1]))
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        print("Idle media guard unavailable: " + str(error), file=sys.stderr)
        # Unknown window state is not permission to lock or suspend.
        return 2
    if reason:
        print(reason)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
