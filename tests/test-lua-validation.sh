#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME_SOURCE="${ROOT}/local/share/awtarchy/awtarchy-runtime.sh"
HYPRLAND_CONFIG="${ROOT}/config/hypr/hyprland.lua"
QT5CT_CONFIG="${ROOT}/config/qt5ct/qt5ct.conf"
QT6CT_CONFIG="${ROOT}/config/qt6ct/qt6ct.conf"
PORTAL_FIXUP="${ROOT}/config/hypr/scripts/portal_fixup.sh"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

command -v lua >/dev/null 2>&1 || fail "lua is required for this test"

if grep -Fq 'gnome-keyring-daemon --start' "$HYPRLAND_CONFIG"; then
  fail "Hyprland still starts GNOME Keyring manually instead of leaving startup to the login/session integration"
fi

if grep -Fq 'hl.env("QT_STYLE_OVERRIDE"' "$HYPRLAND_CONFIG"; then
  fail "Hyprland globally forces QT_STYLE_OVERRIDE, which breaks Qt Quick/Kirigami applications"
fi

if grep -Fq 'hl.env("QT_QUICK_CONTROLS_STYLE"' "$HYPRLAND_CONFIG"; then
  fail "Hyprland globally forces QT_QUICK_CONTROLS_STYLE, which can override application-supported Qt Quick styles"
fi

grep -Fq 'style=kvantum-dark' "$QT5CT_CONFIG" \
  || fail "Qt5 configuration no longer selects the Awtarchy Kvantum style"
grep -Fq 'style=kvantum-dark' "$QT6CT_CONFIG" \
  || fail "Qt6 configuration no longer selects the Awtarchy Kvantum style"
grep -Fq 'gsettings set org.gnome.desktop.interface color-scheme prefer-dark' "$PORTAL_FIXUP" \
  || fail "portal setup does not advertise the Awtarchy prefer-dark desktop color scheme"

if grep -Fq "lua -e 'assert(loadfile(arg[1]))'" "$RUNTIME_SOURCE"; then
  fail "runtime still validates Lua through arg[1] and standard input"
fi

awk '
  /^validate_candidate\(\) \{/ { capture=1 }
  capture { print }
  capture && /^}$/ { exit }
' "$RUNTIME_SOURCE" > "$TMP/validate_candidate.sh"

# shellcheck disable=SC2016
grep -Fq 'AWTARCHY_LUA_VALIDATE_FILE="$file" lua -e' "$TMP/validate_candidate.sh" \
  || fail "validate_candidate does not pass the Lua path explicitly"

# shellcheck source=/dev/null
source "$TMP/validate_candidate.sh"

valid_lua="$TMP/valid config.lua"
invalid_lua="$TMP/invalid config.lua"
execution_marker="$TMP/lua-config-executed"

printf '%s\n' \
  'local marker = os.getenv("AWTARCHY_LUA_EXECUTION_MARKER")' \
  'if marker then' \
  '  local output = assert(io.open(marker, "w"))' \
  '  output:write("executed\\n")' \
  '  output:close()' \
  'end' \
  'return true' >"$valid_lua"
printf '%s\n' 'local broken =' >"$invalid_lua"

export AWTARCHY_LUA_EXECUTION_MARKER="$execution_marker"

validate_candidate "$valid_lua" '.config/hypr/valid config.lua' </dev/null \
  || fail "valid Lua failed validation with closed standard input"
[[ ! -e $execution_marker ]] \
  || fail "Lua validation executed the config instead of only compiling it"

printf '/terminal input must not be parsed as Lua\n' \
  | validate_candidate "$valid_lua" '.config/hypr/valid config.lua' \
  || fail "Lua validation consumed terminal input"
[[ ! -e $execution_marker ]] \
  || fail "Lua validation executed the config while terminal input was present"

if validate_candidate "$invalid_lua" '.config/hypr/invalid config.lua' </dev/null; then
  fail "invalid Lua passed validation"
fi

grep -Fq '{ leaf = "workspaces", enabled = 0,' "$HYPRLAND_CONFIG" \
  || fail "regular workspace transition animation is enabled by default"
grep -Fq '{ leaf = "workspacesIn", enabled = 0,' "$HYPRLAND_CONFIG" \
  || fail "workspace-in transition animation is enabled by default"
grep -Fq '{ leaf = "workspacesOut", enabled = 0,' "$HYPRLAND_CONFIG" \
  || fail "workspace-out transition animation is enabled by default"
grep -Fq '{ leaf = "specialWorkspace", enabled = 1,' "$HYPRLAND_CONFIG" \
  || fail "special workspace animation default changed unexpectedly"

# NoAlt must not capture an Alt-only chord, including window cycling.
python3 - "$HYPRLAND_CONFIG" <<'PY'
import re
import sys
from pathlib import Path
source = Path(sys.argv[1]).read_text()
block = source.split('hl.define_submap("noalt", function()', 1)[1].split('\nend)', 1)[0]
assert not re.search(r'^\s*(?:\{\s*|hl\.bind\()?\s*"ALT \+', block, re.M)
for chord in ("SUPER + TAB", "SUPER + SHIFT + TAB", "SUPER + mouse:272",
              "SUPER + mouse:273", "SUPER + ALT + N"):
    assert '"' + chord + '"' in block, chord
for chord in ("ALT + TAB", "ALT + mouse:272", "ALT + mouse:273"):
    assert '"' + chord + '"' in source.split('hl.define_submap("noalt", function()', 1)[0], chord
PY

bash "$ROOT/tests/test-color-adjustment-keybinds.sh"

printf 'Lua validation tests passed.\n'