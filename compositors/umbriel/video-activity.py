#!/usr/bin/env python3
"""Check active visible video at Umbriel's idle timeout, without a daemon.

Exit 0 only for confidently matched, playing MPRIS video on a visible window.
Missing playerctl/IPC/metadata fails closed (the ordinary idle policy applies).
"""
import json
import os
import re
import shutil
import subprocess
import sys

BROWSER_ID = re.compile(
    r"^(firefox|org\.mozilla\.firefox|firefoxdeveloperedition|librewolf|"
    r"floorp|zen|zen-browser|chromium|chromium-browser|org\.chromium\.chromium|"
    r"google-chrome.*|brave-browser.*|com\.brave\.browser|vivaldi.*|"
    r"microsoft-edge.*)$", re.I)
BROWSER_PLAYER = re.compile(
    r"^(firefox|librewolf|floorp|zen|chromium|google-chrome|chrome|"
    r"brave|vivaldi|microsoft-edge|edge)([._-]|$)", re.I)
VIDEO_ID = re.compile(
    r"^(mpv|vlc|org\.videolan\.vlc|celluloid|io\.github\.celluloid_player\.celluloid|"
    r"haruna|org\.kde\.haruna|smplayer|totem|org\.gnome\.totem|clapper|"
    r"com\.github\.rafostar\.clapper|stremio|com\.stremio\.stremio|"
    r"jellyfin-media-player|com\.github\.iwalton3\.jellyfin-media-player|"
    r"freetube|io\.freetubeapp\.freetube)$", re.I)
VIDEO_PLAYER = re.compile(r"(mpv|vlc|celluloid|haruna|smplayer|totem|clapper|stremio|jellyfin|freetube)", re.I)
AUDIO_PLAYER = re.compile(
    r"^(spotify|ncspot|cider|amberol|rhythmbox|lollypop|audacious|"
    r"strawberry|elisa|tauon|deadbeef|cmus|musikcube)([._-]|$)", re.I)
AUDIO_URL = re.compile(
    r"(music\.youtube\.com|open\.spotify\.com|soundcloud\.com|music\.apple\.com|"
    r"tidal\.com|bandcamp\.com|deezer\.com|pandora\.com|music\.amazon\.)|"
    r"\.(mp3|flac|ogg|oga|opus|m4a|aac|wav|wma)([?#]|$)", re.I)
AUDIO_TITLE = re.compile(
    r"(spotify|soundcloud|youtube music|apple music|bandcamp|tidal|deezer|pandora|amazon music)", re.I)
FORMAT = "{{xesam:title}}\x1f{{xesam:url}}\x1f{{xesam:album}}\x1f{{xesam:artist}}"


def command(args, seconds=2):
    try:
        result = subprocess.run(args, capture_output=True, text=True,
                                timeout=seconds, check=False)
    except (OSError, subprocess.TimeoutExpired, UnicodeError):
        return None
    return result.stdout if result.returncode == 0 else None


def visible_windows():
    raw = command(["umbriel", "windows", "--json"], 2)
    if raw is None:
        return ()
    try:
        windows = json.loads(raw)
        if isinstance(windows, dict):
            windows = windows.get("ok", windows.get("windows"))
    except (ValueError, TypeError):
        return ()
    if not isinstance(windows, list):
        return ()
    return tuple(
        (window.get("app_id", ""), window.get("title", ""))
        for window in windows
        if isinstance(window, dict)
        and window.get("visible") is True
        and window.get("minimized") is not True
        and isinstance(window.get("app_id"), str)
        and isinstance(window.get("title"), str)
    )


def media_is_audio(player, title, url, album):
    return bool(AUDIO_PLAYER.search(player) or AUDIO_URL.search(url)
                or AUDIO_TITLE.search(title) or album.strip())


def playing_visible_video(windows):
    if not windows or not shutil.which("playerctl"):
        return False
    names = command(["playerctl", "--list-all"], 2)
    if names is None:
        return False
    # One-shot calls at the idle timeout; bound the work even if MPRIS is busy.
    for player in names.splitlines()[:12]:
        if not (BROWSER_PLAYER.search(player) or VIDEO_PLAYER.search(player)):
            continue
        if command(["playerctl", "--player=" + player, "status"], 1) != "Playing\n":
            continue
        metadata = command(["playerctl", "--player=" + player, "metadata",
                            "--format", FORMAT], 1)
        if metadata is None:
            continue
        fields = metadata.rstrip("\n").split("\x1f")
        if len(fields) < 4:
            continue
        title, url, album, _artist = fields[:4]
        if media_is_audio(player, title, url, album):
            continue
        if VIDEO_PLAYER.search(player):
            if any(VIDEO_ID.search(app_id) for app_id, _ in windows):
                return True
        elif BROWSER_PLAYER.search(player) and len(title) >= 4:
            needle = title.casefold()
            if any(BROWSER_ID.search(app_id) and needle in window_title.casefold()
                   for app_id, window_title in windows):
                return True
    return False


def main():
    if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != "umbriel"
            or not os.environ.get("WAYLAND_DISPLAY")):
        return 1
    return 0 if playing_visible_video(visible_windows()) else 1


if __name__ == "__main__":
    sys.exit(main())
