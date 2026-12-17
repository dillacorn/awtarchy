#!/usr/bin/env bash
# Apply Awtarchy's persisted Bibata XCursor selection.

set -Eeuo pipefail
IFS=$'\n\t'

CONFIG_HOME="${XDG_CONFIG_HOME:-$HOME/.config}"
CACHE_HOME="${XDG_CACHE_HOME:-$HOME/.cache}"
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}"
STATE_FILE="${CACHE_HOME}/awtarchy/quickshell-state.json"
STATE_SCRIPT="${AWTARCHY_APPLICATION_STATE_SCRIPT:-${CONFIG_HOME}/hypr/scripts/quickshell_application_state.sh}"
ICON_ROOT="${AWTARCHY_CURSOR_ICON_ROOT:-/usr/share/icons}"
HYPR_CONFIG="${AWTARCHY_HYPR_CONFIG:-${CONFIG_HOME}/hypr/hyprland.lua}"
GTK3_SETTINGS="${AWTARCHY_GTK3_SETTINGS:-${CONFIG_HOME}/gtk-3.0/settings.ini}"
NWG_SETTINGS="${AWTARCHY_NWG_SETTINGS:-${DATA_HOME}/nwg-look/gsettings}"
XRESOURCES="${AWTARCHY_XRESOURCES_FILE:-${HOME}/.Xresources}"
CURSOR_SIZE=24
X_CURSOR_SIZE=24

variant_theme() {
    case "$1" in
        amber) printf '%s\n' 'Bibata-Modern-Amber' ;;
        classic) printf '%s\n' 'Bibata-Modern-Classic' ;;
        ice) printf '%s\n' 'Bibata-Modern-Ice' ;;
        amber-sharp) printf '%s\n' 'Bibata-Original-Amber' ;;
        classic-sharp) printf '%s\n' 'Bibata-Original-Classic' ;;
        ice-sharp) printf '%s\n' 'Bibata-Original-Ice' ;;
        amber-right) printf '%s\n' 'Bibata-Modern-Amber-Right' ;;
        classic-right) printf '%s\n' 'Bibata-Modern-Classic-Right' ;;
        ice-right) printf '%s\n' 'Bibata-Modern-Ice-Right' ;;
        amber-sharp-right) printf '%s\n' 'Bibata-Original-Amber-Right' ;;
        classic-sharp-right) printf '%s\n' 'Bibata-Original-Classic-Right' ;;
        ice-sharp-right) printf '%s\n' 'Bibata-Original-Ice-Right' ;;
        *) return 2 ;;
    esac
}

saved_variant() {
    local value="classic"
    if [[ -s "$STATE_FILE" ]] && command -v jq >/dev/null 2>&1; then
        value="$(jq -r '.cursor_variant // "classic"' "$STATE_FILE" 2>/dev/null || printf '%s' classic)"
    fi
    if variant_theme "$value" >/dev/null 2>&1; then
        printf '%s\n' "$value"
    else
        printf '%s\n' classic
    fi
}

sync_theme_to_user_icons() {
    local theme="$1" source="${ICON_ROOT}/${theme}" destination="${DATA_HOME}/icons/${theme}"
    [[ -d "$source" ]] || return 1
    mkdir -p -- "$destination" || return 1
    cp -a -- "$source/." "$destination/"
}

require_bibata_theme() {
    local theme="$1"
    if [[ ! -d "${ICON_ROOT}/${theme}" && ! -d "${DATA_HOME}/icons/${theme}" ]]; then
        printf 'quickshell_cursor_theme.sh: Bibata theme is unavailable: %s\n' "$theme" >&2
        return 1
    fi
}

sync_bibata_theme() {
    local theme="$1"
    if [[ -d "${ICON_ROOT}/${theme}" ]]; then
        sync_theme_to_user_icons "$theme"
    fi
}

ensure_hyprcursor_theme() {
    local theme="$1"
    local theme_dir="${DATA_HOME}/icons/${theme}"
    local work_root extract_parent create_parent extracted="" compiled="" candidate

    if [[ -f "${theme_dir}/manifest.hl" && -d "${theme_dir}/hyprcursors" ]]; then
        return 0
    fi

    command -v hyprcursor-util >/dev/null 2>&1 || {
        printf 'quickshell_cursor_theme.sh: hyprcursor-util is unavailable; current-session compositor cursor cannot be switched.\n' >&2
        return 1
    }
    command -v xcur2png >/dev/null 2>&1 || {
        printf 'quickshell_cursor_theme.sh: xcur2png is unavailable; current-session compositor cursor cannot be switched.\n' >&2
        return 1
    }
    [[ -d "$theme_dir" ]] || return 1

    mkdir -p -- "${CACHE_HOME}/awtarchy" || return 1
    work_root="$(mktemp -d "${CACHE_HOME}/awtarchy/hyprcursor.XXXXXX")" || return 1
    extract_parent="${work_root}/extract"
    create_parent="${work_root}/create"
    mkdir -p -- "$extract_parent" "$create_parent" || { rm -rf -- "$work_root"; return 1; }

    if ! hyprcursor-util --extract "$theme_dir" --output "$extract_parent" >/dev/null 2>&1; then
        rm -rf -- "$work_root"
        printf 'quickshell_cursor_theme.sh: failed to extract %s for hyprcursor conversion.\n' "$theme" >&2
        return 1
    fi

    for candidate in "$extract_parent"/*; do
        if [[ -d "$candidate" && -f "$candidate/manifest.hl" ]]; then
            extracted="$candidate"
            break
        fi
    done
    if [[ -z "$extracted" ]]; then
        rm -rf -- "$work_root"
        printf 'quickshell_cursor_theme.sh: hyprcursor extraction output is missing for %s.\n' "$theme" >&2
        return 1
    fi

    if ! hyprcursor-util --create "$extracted" --output "$create_parent" >/dev/null 2>&1; then
        rm -rf -- "$work_root"
        printf 'quickshell_cursor_theme.sh: failed to compile %s as hyprcursor.\n' "$theme" >&2
        return 1
    fi

    for candidate in "$create_parent"/*; do
        if [[ -d "$candidate" && -f "$candidate/manifest.hl" && -d "$candidate/hyprcursors" ]]; then
            compiled="$candidate"
            break
        fi
    done
    if [[ -z "$compiled" ]]; then
        rm -rf -- "$work_root"
        printf 'quickshell_cursor_theme.sh: compiled hyprcursor output is missing for %s.\n' "$theme" >&2
        return 1
    fi

    if ! cp -a -- "${compiled}/manifest.hl" "${theme_dir}/manifest.hl" ||
       ! rm -rf -- "${theme_dir}/hyprcursors" ||
       ! cp -a -- "${compiled}/hyprcursors" "${theme_dir}/hyprcursors"; then
        rm -rf -- "$work_root"
        return 1
    fi
    rm -rf -- "$work_root"
}

# Validate all managed fields before writing, keep custom cursor sizes and
# roll back exact staged file content when native application or saving fails.
write_managed_files() {
    local theme="$1" variant="$2" persist="$3"
    python3 - "$HYPR_CONFIG" "$GTK3_SETTINGS" "$NWG_SETTINGS" "$XRESOURCES" \
        "$DATA_HOME/icons/default/index.theme" "$theme" "$variant" "$persist" "$STATE_SCRIPT" <<'PY'
from pathlib import Path
import os
import re
import stat
import subprocess
import sys
import tempfile

hypr, gtk3, nwg, xresources, alias = map(Path, sys.argv[1:6])
theme, variant, persist, writer = sys.argv[6:]
live = bool(os.environ.get("HYPRLAND_INSTANCE_SIGNATURE"))
records = {}
applied = []


def snapshot(path, optional=False):
    if path.is_symlink() or path.parent.resolve() != path.parent.absolute():
        raise ValueError(f"Refusing linked cursor settings: {path}")
    if not path.exists():
        if optional:
            return None, 0o600
        raise ValueError(f"Missing cursor settings: {path}")
    info = path.stat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
        raise ValueError(f"Unsafe cursor settings: {path}")
    return path.read_bytes(), stat.S_IMODE(info.st_mode)


def replace(path, expected, data, mode):
    if snapshot(path, optional=True)[0] != expected:
        raise ValueError(f"Cursor settings changed concurrently: {path}")
    if data is None:
        path.unlink()
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=".awtarchy-cursor-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        if snapshot(path, optional=True)[0] != expected:
            raise ValueError(f"Cursor settings changed concurrently: {path}")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def stage(path, updated, original):
    before, mode = original
    after = updated.encode()
    if before != after:
        records[path] = (before, after, mode)


def required(text, pattern, replacement, label):
    updated, count = re.subn(pattern, replacement, text, flags=re.MULTILINE)
    if count != 1:
        raise ValueError(f"{label}: expected exactly one managed cursor setting")
    return updated


def env_pattern(key):
    return rf'^hl\.env\("{re.escape(key)}",\s*"([^"]+)"\)$'


def env_value(text, key, optional=False):
    matches = re.findall(env_pattern(key), text, re.MULTILINE)
    if len(matches) == 1:
        return matches[0]
    if optional and not matches:
        return None
    raise ValueError(f"Hyprland: expected exactly one {key} setting")


def upsert(text, key, value, after):
    replacement = f'hl.env("{key}", "{value}")'
    if env_value(text, key, optional=True) is not None:
        return required(text, env_pattern(key), replacement, key)
    return required(text, env_pattern(after),
                    lambda match: match.group(0) + "\n" + replacement, after)


def size(value):
    if not re.fullmatch(r"[1-9][0-9]{0,2}", value) or int(value) > 512:
        raise ValueError("Invalid configured cursor size; no changes made")
    return value


def command(args):
    result = subprocess.run(args, text=True, capture_output=True, timeout=15)
    if result.returncode or (args[0] == "hyprctl" and result.stdout.strip()
                             not in ("", "ok")):
        raise RuntimeError(result.stderr.strip() or result.stdout.strip()
                           or f"{args[0]} failed ({result.returncode})")


native_attempted = False
try:
    hypr_before = snapshot(hypr)
    source = hypr_before[0].decode()
    previous = env_value(source, "HYPRCURSOR_THEME", optional=True) or env_value(source, "XCURSOR_THEME")
    xsize = size(env_value(source, "XCURSOR_SIZE"))
    hsize = size(env_value(source, "HYPRCURSOR_SIZE", optional=True) or xsize)
    updated = required(source, env_pattern("XCURSOR_THEME"),
                       f'hl.env("XCURSOR_THEME", "{theme}")', "Hyprland XCursor")
    updated = upsert(updated, "HYPRCURSOR_THEME", theme, "XCURSOR_THEME")
    if env_value(updated, "HYPRCURSOR_SIZE", optional=True) is None:
        updated = upsert(updated, "HYPRCURSOR_SIZE", hsize, "XCURSOR_SIZE")
    stage(hypr, updated, hypr_before)
    for path, pattern, replacement, label in (
        (gtk3, r"^gtk-cursor-theme-name=.*$", f"gtk-cursor-theme-name={theme}", "GTK3"),
        (nwg, r"^cursor-theme=.*$", f"cursor-theme={theme}", "nwg-look"),
        (xresources, r"^Xcursor\.theme:.*$", f"Xcursor.theme: {theme}", "Xresources"),
    ):
        before = snapshot(path)
        stage(path, required(before[0].decode(), pattern, replacement, label), before)
    alias_before = snapshot(alias, optional=True)
    original = alias_before[0]
    alias_text = ("[Icon Theme]\nInherits=" + theme + "\n" if original is None else
                  required(original.decode(), r"^Inherits=.*$", "Inherits=" + theme, "Default icon theme"))
    stage(alias, alias_text, alias_before)
    for path, (before, after, mode) in records.items():
        replace(path, before, after, mode)
        applied.append(path)
    if live:
        native_attempted = True
        command(["hyprctl", "reload"])
        command(["hyprctl", "setcursor", theme, hsize])
    if persist == "1":
        command(["bash", writer, "set-cursor-theme", variant])
except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
    print("Hyprland cursor: " + str(exc), file=sys.stderr)
    for path in reversed(applied):
        before, after, mode = records[path]
        try:
            replace(path, after, before, mode)
        except (OSError, ValueError) as error:
            print("Cursor rollback failed: " + str(error), file=sys.stderr)
    if native_attempted:
        try:
            command(["hyprctl", "reload"])
            command(["hyprctl", "setcursor", previous, hsize])
        except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
            print("Native cursor rollback not confirmed: " + str(error), file=sys.stderr)
    sys.exit(1)
print(xsize + "\t" + hsize)
PY
}

apply_live_settings() {
    local theme="$1"

    if command -v gsettings >/dev/null 2>&1; then
        gsettings set org.gnome.desktop.interface cursor-theme "$theme" >/dev/null 2>&1 || true
        gsettings set org.gnome.desktop.interface cursor-size "$X_CURSOR_SIZE" >/dev/null 2>&1 || true
    fi

    if command -v flatpak >/dev/null 2>&1; then
        flatpak override --user --env="GTK_CURSOR_THEME=${theme}" >/dev/null 2>&1 || true
    fi

    if command -v systemctl >/dev/null 2>&1; then
        systemctl --user set-environment "XCURSOR_THEME=${theme}" "XCURSOR_SIZE=${X_CURSOR_SIZE}" "HYPRCURSOR_THEME=${theme}" "HYPRCURSOR_SIZE=${CURSOR_SIZE}" >/dev/null 2>&1 || true
    fi

    if command -v dbus-update-activation-environment >/dev/null 2>&1; then
        XCURSOR_THEME="$theme" XCURSOR_SIZE="$X_CURSOR_SIZE" \
            HYPRCURSOR_THEME="$theme" HYPRCURSOR_SIZE="$CURSOR_SIZE" \
            dbus-update-activation-environment --systemd XCURSOR_THEME XCURSOR_SIZE HYPRCURSOR_THEME HYPRCURSOR_SIZE >/dev/null 2>&1 || true
    fi
}

apply_variant() {
    local variant="$1" persist="${2:-0}" theme sizes
    theme="$(variant_theme "$variant")" || {
        printf 'quickshell_cursor_theme.sh: invalid cursor variant: %s\n' "$variant" >&2
        return 2
    }

    require_bibata_theme "$theme" || return 1
    # Compile the selected theme before touching settings or preferences.
    sync_bibata_theme "$theme" || return 1
    ensure_hyprcursor_theme "$theme" || return 1
    sizes="$(write_managed_files "$theme" "$variant" "$persist")" || return 1
    IFS=$'\t' read -r X_CURSOR_SIZE CURSOR_SIZE <<<"$sizes"
    apply_live_settings "$theme"
}

set_variant() {
    local variant="$1"
    variant_theme "$variant" >/dev/null || {
        printf 'quickshell_cursor_theme.sh: invalid cursor variant: %s\n' "$variant" >&2
        return 2
    }
    [[ -f "$STATE_SCRIPT" && ! -L "$STATE_SCRIPT" ]] || {
        printf 'quickshell_cursor_theme.sh: state writer is unavailable: %s\n' "$STATE_SCRIPT" >&2
        return 1
    }
    apply_variant "$variant" 1
}

reapply_saved() {
    local variant="" configured candidate
    if [[ -e "$STATE_FILE" || -L "$STATE_FILE" ]]; then
        [[ -f "$STATE_FILE" && ! -L "$STATE_FILE" ]] || return 1
        variant="$(jq -r 'if type == "object" then .cursor_variant // empty else error("Invalid state") end' "$STATE_FILE")" || return 1
    fi
    if [[ -z "$variant" ]]; then
        # No explicit preference: retain a user's native custom cursor.
        configured="$(python3 - "$HYPR_CONFIG" <<'PY'
import re
import sys
from pathlib import Path

values = re.findall(r'^hl\.env\("XCURSOR_THEME",\s*"([^"]+)"\)$',
                    Path(sys.argv[1]).read_text(), re.MULTILINE)
if len(values) == 1:
    print(values[0])
PY
)" || return 1
        for candidate in ice classic amber ice-sharp classic-sharp amber-sharp \
                         ice-right classic-right amber-right \
                         ice-sharp-right classic-sharp-right amber-sharp-right; do
            if [[ "$(variant_theme "$candidate")" == "$configured" ]]; then
                variant="$candidate"
                break
            fi
        done
        [[ -n "$variant" ]] || return 0
    fi
    apply_variant "$variant" 0
}

case "${1:-status}" in
    status)
        saved_variant
        ;;
    set)
        [[ -n ${HYPRLAND_INSTANCE_SIGNATURE:-} ]] || {
            printf 'Cursor changes require an active Hyprland session.\n' >&2
            exit 1
        }
        [[ -n ${2:-} ]] || {
            printf 'usage: %s set <variant>\n' "${0##*/}" >&2
            exit 2
        }
        set_variant "$2"
        ;;
    reapply)
        reapply_saved
        ;;
    *)
        printf 'usage: %s {status|set <variant>|reapply}\n' "${0##*/}" >&2
        exit 2
        ;;
esac
