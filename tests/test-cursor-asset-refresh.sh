#!/usr/bin/env bash
# The updater cursor-asset refresh preserves saved cursor preferences: it
# refreshes only the packaged Bibata user-icon assets and never rewrites the
# user's default cursor alias, custom icon directories, or Flatpak override.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/local/share/awtarchy/awtarchy-runtime.sh"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; exit 1; }

# Exercise the actual production function with isolated fixtures.
awk '/^refresh_cursor_assets\(\) \{/ { show=1 } show { print } show && /^\}$/ { show=0 }' \
  "$RUNTIME" >"$tmp/functions.sh"
[[ -s "$tmp/functions.sh" ]] || fail 'refresh_cursor_assets() not found in runtime'
bash -n "$tmp/functions.sh"
# shellcheck source=/dev/null
source "$tmp/functions.sh"

# Packaged Bibata theme fixtures in an overrideable icon root.
icon_root="$tmp/icons-root"
for theme in Bibata-Modern-Classic Bibata-Modern-Ice; do
  mkdir -p -- "$icon_root/$theme/cursors"
  printf 'packaged %s\n' "$theme" >"$icon_root/$theme/cursors/$theme.marker"
done

home_dir="$tmp/home"
user_icons="$home_dir/.local/share/icons"
mkdir -p -- "$user_icons/default" "$user_icons/MyCustomCursor"
# A personalized default alias and a custom cursor theme must survive refresh.
printf '[Icon Theme]\nInherits=MyCustomCursor\n' >"$user_icons/default/index.theme"
printf 'custom\n' >"$user_icons/MyCustomCursor/marker"

# Record any Flatpak invocation so override rewrites would be detected.
fakebin="$tmp/fakebin"
mkdir -p -- "$fakebin"
cat >"$fakebin/flatpak" <<'FLATPAK'
#!/usr/bin/env bash
set -Eeuo pipefail
printf '%s\n' "$*" >>"${AWTARCHY_TEST_FLATPAK_LOG:?}"
FLATPAK
chmod +x "$fakebin/flatpak"

HOME_DIR="$home_dir"
AWTARCHY_CURSOR_ICON_ROOT="$icon_root"
AWTARCHY_TEST_FLATPAK_LOG="$tmp/flatpak.log"
export HOME_DIR AWTARCHY_CURSOR_ICON_ROOT AWTARCHY_TEST_FLATPAK_LOG
PATH="$fakebin:$PATH"
export PATH

refresh_cursor_assets

for theme in Bibata-Modern-Classic Bibata-Modern-Ice; do
  [[ -f "$user_icons/$theme/cursors/$theme.marker" ]] \
    || fail "packaged $theme was not refreshed into the user icon directory"
done
grep -q 'Inherits=MyCustomCursor' "$user_icons/default/index.theme" \
  || fail 'refresh overwrote the personalized default cursor alias'
[[ -f "$user_icons/MyCustomCursor/marker" ]] \
  || fail 'refresh removed a user custom cursor directory'
[[ ! -s "$tmp/flatpak.log" ]] \
  || fail "refresh rewrote the Flatpak cursor override: $(cat "$tmp/flatpak.log")"

# Repeat refresh stays idempotent and still preserves preferences.
refresh_cursor_assets
[[ -f "$user_icons/Bibata-Modern-Ice/cursors/Bibata-Modern-Ice.marker" ]] \
  || fail 'repeat refresh lost packaged Ice assets'
grep -q 'Inherits=MyCustomCursor' "$user_icons/default/index.theme" \
  || fail 'repeat refresh overwrote the personalized default cursor alias'
[[ ! -s "$tmp/flatpak.log" ]] \
  || fail 'repeat refresh rewrote the Flatpak cursor override'

# A partial icon root must not fail the refresh or remove the other theme.
partial_root="$tmp/icons-root-partial"
mkdir -p -- "$partial_root/Bibata-Modern-Classic/cursors"
printf 'partial\n' >"$partial_root/Bibata-Modern-Classic/cursors/partial.marker"
partial_home="$tmp/home-partial"
export HOME_DIR="$partial_home"
export AWTARCHY_CURSOR_ICON_ROOT="$partial_root"
refresh_cursor_assets
[[ -f "$partial_home/.local/share/icons/Bibata-Modern-Classic/cursors/partial.marker" ]] \
  || fail 'partial refresh did not copy the available theme'
[[ -d "$partial_home/.local/share/icons/Bibata-Modern-Ice" ]] \
  || fail 'partial refresh did not create the missing theme directory'

# The updater-migration skip guard must leave the icon directory untouched.
skip_home="$tmp/home-skip"
export HOME_DIR="$skip_home"
export AWTARCHY_CURSOR_ICON_ROOT="$icon_root"
export AWTARCHY_TEST_SKIP_CURSOR_REFRESH=1
refresh_cursor_assets
[[ ! -e "$skip_home/.local/share/icons/Bibata-Modern-Classic" ]] \
  || fail 'skip guard still refreshed cursor assets'
unset AWTARCHY_TEST_SKIP_CURSOR_REFRESH

printf 'PASS: cursor asset refresh preserves cursor preferences\n'