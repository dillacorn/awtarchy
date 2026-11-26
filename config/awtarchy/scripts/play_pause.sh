#!/usr/bin/env bash
# Shared MPRIS play/pause policy for Awtarchy's native compositor bindings.
# Spotify first, then YouTube Music, then other players; prefer a playing
# player within each group. Query only the compositor named by the binding.
set -euo pipefail
compositor="${1:-}"
case "$compositor" in
    hyprland|sway|umbriel) ;;
    *) printf 'Usage: %s hyprland|sway|umbriel\n' "$0" >&2; exit 2 ;;
esac
PLAYERCTL="${PLAYERCTL:-playerctl}"
TIMEOUT_BIN="${TIMEOUT_BIN:-timeout}"
command -v "$PLAYERCTL" >/dev/null 2>&1 || { echo "playerctl not found" >&2; exit 1; }
command -v "$TIMEOUT_BIN" >/dev/null 2>&1 || { echo "timeout not found" >&2; exit 1; }
pc() { "$TIMEOUT_BIN" 1s "$PLAYERCTL" "$@" 2>/dev/null; }

# Some Electron apps publish a chromium.instance<PID> player without useful
# metadata. Use positive native window PIDs, not unrelated browser processes.
window_pids() {
    command -v jq >/dev/null 2>&1 || return 0
    local snapshot
    case "$compositor" in
        hyprland) snapshot="$("$TIMEOUT_BIN" 1s hyprctl -j clients 2>/dev/null)" || return 0 ;;
        sway) snapshot="$("$TIMEOUT_BIN" 1s swaymsg -r -t get_tree 2>/dev/null)" || return 0 ;;
        umbriel) snapshot="$("$TIMEOUT_BIN" 1s umbriel windows --json 2>/dev/null)" || return 0 ;;
    esac
    jq -r --arg compositor "$compositor" '
      (if $compositor == "sway" then (.. | objects)
       elif type == "array" then (.[] | objects)
       elif type == "object" then ((.ok // .windows // []) | arrays | .[] | objects)
       else empty end)
      | select([.class, .initialClass, .app_id, .title, .name, .window_properties.class]
               | map(strings | ascii_downcase) | any(test("youtube[-_ ]?music")))
      | .pid | select(type == "number" and . > 0 and . == floor)
    ' <<< "$snapshot" 2>/dev/null || true
}

mapfile -t players < <(pc -l | sed '/^$/d' | sort -u || true)
(("${#players[@]}" > 0)) || exit 0
mapfile -t pids < <(window_pids)
target=""
best=6
# A non-whitespace separator preserves empty metadata fields.
format=$'{{mpris:identity}}\x1f{{xesam:url}}\x1f{{mpris:desktop-entry}}'
for p in "${players[@]}"; do
    [[ -n "$p" ]] || continue
    lp="${p,,}"
    group=2
    if [[ "$lp" == spotify* || "$lp" == *spotifyd* || "$lp" == *ncspot* ]]; then
        group=0
    else
        meta="$(pc -p "$p" metadata --format "$format" || true)"
        IFS=$'\x1f' read -r ident url de <<< "$meta"
        li="${ident,,}"; lu="${url,,}"; ld="${de,,}"
        if [[ "$lp" == *youtube-music* || "$lp" == *youtube_music* || "$lp" == *youtubemusic* ||
              "$lp" == *ytmdesktop* || "$li" == *"youtube music"* ||
              "$lu" == *music.youtube.com* || "$ld" == *youtube-music* ||
              "$ld" == *youtube_music* || "$ld" == *youtubemusic* || "$ld" == *ytmdesktop* ]]; then
            group=1
        else
            for pid in "${pids[@]}"; do
                if [[ "$p" == "chromium.instance$pid" ]]; then group=1; break; fi
            done
        fi
    fi
    status="$(pc -p "$p" status || true)"
    rank=$((group * 2))
    [[ "$status" == Playing ]] || rank=$((rank + 1))
    if ((rank < best)); then
        best="$rank"
        target="$p"
    fi
done
[[ -n "$target" ]] || exit 0
if ! pc -p "$target" play-pause; then
    printf 'Selected media player rejected play/pause: %s\n' "$target" >&2
    exit 1
fi
