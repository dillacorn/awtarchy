#!/usr/bin/env bash
# Apply theme to the isolated Umbriel Quickshell UI and shared application palettes.

set -euo pipefail

login_restore=0
skip_toolkits=0
skip_foot=0
skip_micro=0
while [[ "${1:-}" == --* ]]; do
    case "$1" in
        --login-restore) login_restore=1 ;;
        --skip-toolkits) skip_toolkits=1 ;;
        --skip-foot) skip_foot=1 ;;
        --skip-micro) skip_micro=1 ;;
        *) exit 2 ;;
    esac
    shift
done
[[ $# -eq 1 ]] || exit 2
name="$1"
[[ -n "$name" && "$name" != */* && "$name" != .* ]] || exit 2

CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
THEME_DIR="$CONFIG_HOME/hypr/themes"
THEME="$THEME_DIR/$name"
QS_THEME="$CONFIG_HOME/quickshell/awtarchy-umbriel/theme.json"
STATE_DIR="${XDG_STATE_HOME:-$HOME/.local/state}/awtarchy"
MICRO_SETTINGS="$CONFIG_HOME/micro/settings.json"
FOOT_CONF="$CONFIG_HOME/foot/foot.ini"

# Global application opt-outs are user-owned and also honored during login.
theme_foot=1
theme_micro=1
engine="$CONFIG_HOME/awtarchy/scripts/theme_engine.py"
if [[ -e "$engine" || -L "$engine" ]]; then
    [[ -f "$engine" && ! -L "$engine" && -O "$engine" ]] || exit 1
    app_policy="$(python3 -I "$engine" app-policy)"
    [[ "$app_policy" =~ ^[01]\ [01]$ ]] || exit 1
    read -r theme_foot theme_micro <<<"$app_policy"
fi
if (( skip_foot )); then theme_foot=0; fi
if (( skip_micro )); then theme_micro=0; fi

FOOT_PALETTE="$CONFIG_HOME/foot/themes/${name}.ini"
stock_modified=0
if [[ -e "$THEME" || -L "$THEME" ]]; then
    [[ -f "$THEME" && ! -L "$THEME" && -O "$THEME" ]] || exit 1
    if [[ -f "$engine" ]]; then
        stock_modified="$(python3 -I "$engine" stock-modified "$name")"
        [[ "$stock_modified" =~ ^[01]$ ]] || exit 1
    fi
fi
if [[ ! -f "$THEME" || "$stock_modified" == 1 ]]; then
    engine="$CONFIG_HOME/awtarchy/scripts/theme_engine.py"
    [[ -f "$engine" && ! -L "$engine" && -O "$engine" ]] || exit 1
    theme_stage="$(mktemp -d)"
    trap 'rm -rf -- "$theme_stage"' EXIT
    python3 "$engine" materialize "$name" "$theme_stage"
    THEME="$theme_stage/theme"
    FOOT_PALETTE="$theme_stage/foot.ini"
fi

# Read the trusted theme's known assignment keys in one pass. Values remain
# data; never source or evaluate a theme file.
declare -A theme_values=()
theme_rows="$(awk -F= '
    $1 ~ /^(NEW_ACTIVE_BORDER|NEW_INACTIVE_BORDER|QS_BACKGROUND|QS_HOVER|QS_FOCUS|QS_ACTIVE|QS_URGENT|QS_CHARGING|QS_CRITICAL|QS_FOREGROUND|QS_DARK|QS_MUTED|MICRO_COLORSCHEME)$/ && !seen[$1]++ {
        key=$1; value=$0
        sub(/^[^=]*=/, "", value)
        gsub(/^[[:space:]]*["\047]|["\047][[:space:]]*$/, "", value)
        printf "%s\t%s\n", key, value
    }' "$THEME")"
while IFS=$'\t' read -r key value; do
    [[ -n "$key" ]] || continue
    theme_values["$key"]="$value"
done <<<"$theme_rows"

active_border="${theme_values[NEW_ACTIVE_BORDER]:-a0a0a0ff}"
inactive_border="${theme_values[NEW_INACTIVE_BORDER]:-4b4b4bff}"

background="${theme_values[QS_BACKGROUND]:-#353535}"
hover="${theme_values[QS_HOVER]:-#404040}"
focus="${theme_values[QS_FOCUS]:-#4a4a4a}"
active="${theme_values[QS_ACTIVE]:-#2b2b2b}"
urgent="${theme_values[QS_URGENT]:-#ff5555}"
charging="${theme_values[QS_CHARGING]:-#6a9955}"
critical="${theme_values[QS_CRITICAL]:-#ff5555}"
foreground="${theme_values[QS_FOREGROUND]:-#d0d0d0}"
dark="${theme_values[QS_DARK]:-#1a1a1a}"
muted="${theme_values[QS_MUTED]:-$hover}"
lock_accent="$foreground"
if [[ $active_border =~ ^[[:xdigit:]]{8}$ ]]; then
    lock_accent="#${active_border:0:6}"
fi

micro_scheme="${theme_values[MICRO_COLORSCHEME]:-geany}"
if [[ "$theme_micro" == 1 && -f "$MICRO_SETTINGS" && ! -f "$THEME_DIR/$name" ]]; then
    micro_scheme="$(python3 -I "$engine" prepare-micro "$name")"
    [[ "$micro_scheme" == awtarchy-managed-tc ]] || exit 1
fi


# Umbriel theme changes must never modify Hyprland or Sway compositor settings.
# Bar/launcher colors use the isolated awtarchy-umbriel theme.json. Foot and
# Micro remain user-level applications, so their selected palettes are shared.

if [[ "$theme_micro" == 1 && -n "$micro_scheme" && -f "$MICRO_SETTINGS" ]]; then
    python3 - "$MICRO_SETTINGS" "$micro_scheme" <<'PY'
from pathlib import Path
import json
import re
import sys

path = Path(sys.argv[1])
text = path.read_text(encoding="utf-8")
try:
    data = json.loads(text)
except json.JSONDecodeError:
    # Legacy Awtarchy theme scripts could leave trailing commas in Micro's
    # settings.json. Repair those before applying the new colorscheme.
    repaired = re.sub(r",(\s*[}\]])", r"\1", text)
    data = json.loads(repaired)

data["colorscheme"] = sys.argv[2]
path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
PY
fi

if [[ "$theme_foot" == 1 && -f "$FOOT_CONF" ]]; then
    # Exact 18-color palettes migrated from Awtarchy's former Alacritty themes.
    # Custom themes without a Foot palette retain the Quickshell-derived fallback.
    python3 - "$FOOT_CONF" "$FOOT_PALETTE" "$background" "$foreground" "$urgent" "$charging" "$focus" "$lock_accent" <<'PY'
from pathlib import Path
import re
import sys

path = Path(sys.argv[1])
palette_path = Path(sys.argv[2])
names = ("background", "foreground", *(f"regular{i}" for i in range(8)), *(f"bright{i}" for i in range(8)))
fallback_names = ("background", "foreground", "regular1", "regular2", "regular4", "regular5")
colors = {}

if palette_path.is_file():
    for line in palette_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(r"([a-z]+[0-9]?)=([0-9a-fA-F]{6})", line)
        if not match or match.group(1) not in names or match.group(1) in colors:
            raise SystemExit(f"invalid Foot palette entry in {palette_path}")
        colors[match.group(1)] = match.group(2).lower()
    if set(colors) != set(names):
        raise SystemExit(f"incomplete Foot palette in {palette_path}")
else:
    for name, value in zip(fallback_names, sys.argv[3:]):
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise SystemExit(f"invalid Foot theme color for {name}")
        colors[name] = value[1:].lower()

# Match the live helper's dark palette. Light colors and other sections
# can legitimately use the same keys and must remain byte-for-byte intact.
lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
section = ""
seen = set()
for index, line in enumerate(lines):
    stripped = line.strip()
    if stripped.startswith("[") and stripped.endswith("]"):
        section = stripped[1:-1].strip()
        continue
    if section != "colors-dark":
        continue
    key, sep, value = line.partition("=")
    name = key.strip()
    if not sep or name not in colors:
        continue
    if name in seen or not re.fullmatch(r"[0-9a-fA-F]{6}", value.strip()):
        raise SystemExit(f"invalid or duplicate Foot palette entry: {name}")
    seen.add(name)
    lines[index] = key + sep + value.replace(value.strip(), colors[name], 1)
if seen != set(colors):
    raise SystemExit("missing Foot colors-dark palette entries")
path.write_bytes("".join(lines).encode("utf-8"))
PY
fi

# Recolor existing Foot windows without restarting their shell, Yazi, or
# scrollback. The helper targets only our user's Foot-owned PTYs, never other
# terminals or the isolated PolicyKit authentication frontend. Newly opened
# Foot windows read the updated foot.ini normally.
FOOT_LIVE_THEME="$CONFIG_HOME/awtarchy/scripts/foot_theme_live.py"
if [[ "$theme_foot" == 1 && -f "$FOOT_CONF" && -f "$FOOT_LIVE_THEME" ]]; then
    python3 "$FOOT_LIVE_THEME" "$FOOT_CONF" || \
        printf '%s\n' 'Foot live recoloring failed; new Foot windows still use the updated theme.' >&2
fi

mkdir -p "$(dirname "$QS_THEME")" "$STATE_DIR"
python3 - "$QS_THEME" \
    "$background" "$hover" "$focus" "$active" "$urgent" \
    "$charging" "$critical" "$foreground" "$dark" "$muted" \
    "$lock_accent" <<'PY'
import json
import os
import sys
import tempfile

path = sys.argv[1]
keys = (
    "background", "hover", "focus", "active", "urgent",
    "charging", "critical", "foreground", "dark", "muted",
    "lockAccent",
)
data = dict(zip(keys, sys.argv[2:]))
fd, tmp = tempfile.mkstemp(prefix="theme.", suffix=".json", dir=os.path.dirname(path))
try:
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2)
        handle.write("\n")
    os.replace(tmp, path)
finally:
    if os.path.exists(tmp):
        os.unlink(tmp)
PY

if (( skip_toolkits == 0 )) && [[ -f "$engine" ]]; then
    python3 -I "$engine" prepare-toolkits "$name" >/dev/null
fi

printf '%s\n' "$name" >"$STATE_DIR/active-theme-umbriel"

# Apply the same selected palette to Umbriel's native border colors.
# Its separate TOML include reloads automatically when the file changes.
# Reject an absent or modified helper rather than silently pretending that
# window colors were applied.
THEME_HELPER="$CONFIG_HOME/umbriel/awtarchy/scripts/theme-colors.py"
[[ -f "$THEME_HELPER" && ! -L "$THEME_HELPER" ]] || {
    printf 'Umbriel theme helper unavailable: %s\n' "$THEME_HELPER" >&2
    exit 1
}
python3 "$THEME_HELPER" "$name"

if (( login_restore == 0 )); then
# The PolicyKit terminal uses a trusted root-owned base config plus sanitized
# visual overrides from the user's current Foot config. Restart the hidden
# agent after a theme change so its next prompt reflects the new theme.
if [[ "$theme_foot" == 1 ]] && command -v systemctl >/dev/null 2>&1 \
    && systemctl --user is-active --quiet awtarchy-polkit-agent.service 2>/dev/null;
then
    systemctl --user try-restart awtarchy-polkit-agent.service >/dev/null 2>&1 || true
fi
fi
