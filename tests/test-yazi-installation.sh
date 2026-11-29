#!/usr/bin/env bash
# Required Yazi package is installed on fresh Arch and repaired on Git/stable updates.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
RUNTIME="$ROOT/local/share/awtarchy/awtarchy-runtime.sh"
RECONCILER="$ROOT/local/share/awtarchy/awtarchy-package-reconcile.sh"
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
fail() { printf 'FAIL: %s\n' "$*" >&2; return 1; }

grep -Fq 'Terminal Apps:foot nano micro yazi ' "$RUNTIME" || fail 'Yazi is not selected by default'
grep -Fq 'pacman_install_one yazi || die' "$RUNTIME" || fail 'fresh install does not install Yazi before plugin setup'
grep -Eq '^[[:space:]]+yazi$' "$RECONCILER" || fail 'Yazi absent from package reconciliation requirements'
# Verify the literal runtime variable reference.
# shellcheck disable=SC2016
grep -Fq 'ensure_yazi_application_for_target "$target_home"' "$RUNTIME" || fail 'update preflight omits Yazi'

# Exercise the actual preflight functions using an isolated fake pacman.
awk '/^target_requires_yazi_application\(\) \{/ { show=1 } show { print } show && /^}$/ { show=0 }' "$RUNTIME" >"$tmp/functions.sh"
awk '/^ensure_yazi_application_for_target\(\) \{/ { show=1 } show { print } show && /^}$/ { show=0 }' "$RUNTIME" >>"$tmp/functions.sh"
bash -n "$tmp/functions.sh"
# shellcheck source=/dev/null
source "$tmp/functions.sh"
log() { :; }
die() { printf 'FAIL: %s\n' "$*" >&2; return 1; }
record_managed_packages() { printf '%s\n' "$*" >>"$tmp/ledger"; }
update_pacman_install_with_404_recovery() {
  [[ $1 == root && $3 == yazi ]] || return 1
  "$2" -S --needed --noconfirm yazi
}
cat >"$tmp/pacman" <<'PACMAN'
#!/usr/bin/env bash
set -euo pipefail
if [[ $1 == -Qq && ${2:-} == yazi ]]; then
  [[ -f $AWTARCHY_YAZI_TEST_INSTALLED ]]
elif [[ $1 == -S && $* == *yazi* ]]; then
  printf 'installed\n' >"$AWTARCHY_YAZI_TEST_INSTALLED"
  printf 'install\n' >>"$AWTARCHY_YAZI_TEST_CALLS"
else
  printf 'Unexpected pacman arguments: %s\n' "$*" >&2
  exit 1
fi
PACMAN
chmod +x "$tmp/pacman"
export AWTARCHY_YAZI_TEST_INSTALLED="$tmp/installed"
export AWTARCHY_YAZI_TEST_CALLS="$tmp/calls"
export AWTARCHY_TEST_PACMAN_BIN="$tmp/pacman"
export AWTARCHY_TEST_TARGET_HOME="$tmp/home"
export AWTARCHY_TEST_ARCHIVE="$tmp/archive"
mkdir -p "$tmp/home/.config/yazi"
printf 'require("bookmarks"):setup()\n' >"$tmp/home/.config/yazi/init.lua"
ensure_yazi_application_for_target "$tmp/home" || fail 'missing Yazi could not be repaired'
[[ -f $tmp/installed ]] || fail 'Yazi missing after repair'
[[ $(wc -l <"$tmp/calls") == 1 ]] || fail 'expected one installation'
ensure_yazi_application_for_target "$tmp/home" || fail 'installed Yazi failed preflight'
[[ $(wc -l <"$tmp/calls") == 1 ]] || fail 'installed Yazi was installed twice'
rm -f "$tmp/installed"
mv "$tmp/home/.config/yazi/init.lua" "$tmp/home/.config/yazi/init.lua.disabled"
ensure_yazi_application_for_target "$tmp/home" || fail 'unmanaged target should skip'
[[ $(wc -l <"$tmp/calls") == 1 ]] || fail 'unmanaged target should not install Yazi'
printf '%s\n' 'PASS: fresh install/default catalog and existing Git/stable update Yazi repair.'

# The source custom.lua is a one-time starter, excluded from release baselines.
# shellcheck disable=SC2016 # literal pattern must not expand in this test
grep -Fq '[[ "${yazi_source##*/}" == custom.lua ]] && continue' "$RUNTIME" ||
  fail 'fresh install must exclude custom.lua from bulk managed copy'
# shellcheck disable=SC2016 # literal source-code contract
grep -Fq 'rm -f -- "${target_home}/.config/yazi/custom.lua"' "$RUNTIME" ||
  fail 'managed release target must exclude custom.lua'
awk '/^seed_user_yazi_custom_lua\(\) \{/ { show=1 } show { print } show && /^}$/ { show=0 }' \
  "$RUNTIME" >"$tmp/seed-yazi.sh"
[[ -s "$tmp/seed-yazi.sh" ]] || fail 'Missing Yazi starter seeding helper'
bash -n "$tmp/seed-yazi.sh"
(
  # shellcheck source=/dev/null
  source "$tmp/seed-yazi.sh"
  HOME_DIR="$tmp/starter-home"
  mkdir -p -- "$HOME_DIR/.config/yazi"
  # shellcheck disable=SC2317,SC2329 # called indirectly by the extracted helper
  run_as_target() { "$@"; }
  template="$ROOT/config/yazi/custom.lua"
  live="$HOME_DIR/.config/yazi/custom.lua"
  seed_user_yazi_custom_lua "$template" || fail 'First install did not create starter'
  cmp -s -- "$template" "$live" || fail 'First install starter differs from source'
  printf '%s\n' '-- user modifications survive install and update' >"$live"
  seed_user_yazi_custom_lua "$template" || fail 'Repeat install failed'
  grep -Fqx -- '-- user modifications survive install and update' "$live" ||
    fail 'Repeat install overwrote personalized starter'
  mv -- "$live" "$tmp/user-owned-custom"
  ln -s -- "$tmp/user-owned-custom" "$live"
  seed_user_yazi_custom_lua "$template" || fail 'Linked personal starter must be preserved'
  [[ -L "$live" ]] || fail 'Starter seeding replaced a personal symlink'
  grep -Fqx -- '-- user modifications survive install and update' "$tmp/user-owned-custom" ||
    fail 'Starter seeding modified linked personal code'
)
printf '%s\n' 'PASS: Yazi custom.lua first-install seeding, no-clobber and symlink preservation.'

# #396: exercise the real apply_plan function against disposable managed
# Yazi files. A backup is not enough: personalized live code must survive.
awk '/^apply_plan\(\) \{/ { show=1 } show { print } show && /^}$/ { show=0 }' \
    "$RUNTIME" >"$tmp/apply-plan.sh"
[[ -s "$tmp/apply-plan.sh" ]] || fail 'Missing update apply_plan'
bash -n "$tmp/apply-plan.sh"
(
  # shellcheck source=/dev/null
  source "$tmp/apply-plan.sh"
  HOME_DIR="$tmp/yazi-home"
  TMPD="$tmp/yazi-temp"
  UPDATE_MODE=preserve
  mkdir -p -- "$HOME_DIR" "$TMPD"
  PRESERVED=()
  CHANGED=()
  # shellcheck disable=SC2034 # consumed by sourced update function
  FAILED=()
  # shellcheck disable=SC2034 # consumed by sourced update function
  ROLLBACK_PATHS=()
  # shellcheck disable=SC2034 # consumed by sourced update function
  REMOVED=()
  # shellcheck disable=SC2034 # consumed by sourced update function
  MERGED=()
  # shellcheck disable=SC2317,SC2329 # called by dynamically sourced apply_plan
  validate_plan_row() { [[ "$1" =~ ^(NEW|OUTDATED|USER|LEGACY|BOTH|ORPHANED)$ ]]; }
  # shellcheck disable=SC2317,SC2329 # called by dynamically sourced apply_plan
  warn() { printf '%s\n' "$*" >>"$tmp/yazi-warnings"; }
  # shellcheck disable=SC2317,SC2329 # called by dynamically sourced apply_plan
  install_live_file() {
    local rel="$1" source="$2" dest="$3"
    [[ -f "$source" ]] || return 1
    mkdir -p -- "$(dirname -- "$dest")"
    cp -- "$source" "$dest"
    CHANGED+=("$rel")
  }
  # shellcheck disable=SC2317,SC2329 # called by dynamically sourced apply_plan
  remove_live_file() {
    local rel="$1" dest="$2"
    rm -f -- "$dest"
    CHANGED+=("$rel")
  }
  plan="$tmp/yazi-plan"
  : >"$plan"
  cases=(
    "USER .config/yazi/init.lua"
    "LEGACY .config/yazi/keymap.toml"
    "BOTH .config/yazi/plugins/my-plugin.yazi/main.lua"
    "ORPHANED .config/yazi/theme.toml"
    "OUTDATED .config/yazi/yazi.toml"
    "NEW .config/yazi/vfs.toml"
    "USER .config/foot/foot.ini"
  )
  for item in "${cases[@]}"; do
    read -r class rel <<<"$item"
    local_file="$HOME_DIR/$rel"
    target_file="$tmp/yazi-release/$rel"
    baseline_file="$tmp/yazi-baseline/$rel"
    mkdir -p -- "$(dirname -- "$local_file")" "$(dirname -- "$target_file")"
    if [[ "$class" != NEW ]]; then
      printf 'local:%s\n' "$rel" >"$local_file"
    fi
    if [[ "$class" != ORPHANED ]]; then
      printf 'release:%s\n' "$rel" >"$target_file"
    fi
    printf '%s\t%s\t%s\t%s\t%s\n' \
      "$class" "$rel" "$local_file" "$target_file" "$baseline_file" >>"$plan"
  done
  # User-owned Lua and plugins are intentionally absent from the managed
  # manifest. Validate that nearby stock updates cannot damage them.
  custom="$HOME_DIR/.config/yazi/custom.lua"
  custom_module="$HOME_DIR/.config/yazi/custom/plugins.lua"
  user_plugin="$HOME_DIR/.config/yazi/plugins/private-custom.yazi/main.lua"
  mkdir -p -- "$(dirname -- "$user_plugin")" "$(dirname -- "$custom_module")"
  printf '%s\n' '-- personal Yazi code, never a managed file' >"$custom"
  printf '%s\n' '-- personal module, never a managed file' >"$custom_module"
  printf '%s\n' '-- private plugin, never a managed file' >"$user_plugin"
  cp -- "$custom" "$tmp/personal-custom-expected"
  cp -- "$custom_module" "$tmp/personal-custom-module-expected"
  cp -- "$user_plugin" "$tmp/personal-plugin-expected"
  apply_plan "$plan" || fail 'Yazi preserve-mode apply_plan failed'
  for rel in \
    .config/yazi/init.lua \
    .config/yazi/keymap.toml \
    .config/yazi/plugins/my-plugin.yazi/main.lua \
    .config/yazi/theme.toml
  do
    grep -Fqx "local:$rel" "$HOME_DIR/$rel" ||
      fail "Personalized Yazi code overwritten or removed: $rel"
    printf '%s\n' "${PRESERVED[@]}" | grep -Fqx -- "$rel" ||
      fail "Yazi file was not reported as preserved: $rel"
  done
  for rel in .config/yazi/yazi.toml .config/yazi/vfs.toml .config/foot/foot.ini; do
    grep -Fqx "release:$rel" "$HOME_DIR/$rel" ||
      fail "Unmodified/new/unrelated managed file did not update: $rel"
  done

  cmp -s -- "$tmp/personal-custom-expected" "$custom" ||
    fail "Unmanaged Yazi custom.lua was altered by preserve update"
  cmp -s -- "$tmp/personal-custom-module-expected" "$custom_module" ||
    fail "Unmanaged Yazi custom/plugins.lua was altered by preserve update"
  cmp -s -- "$tmp/personal-plugin-expected" "$user_plugin" ||
    fail "Unmanaged Yazi private plugin was altered by preserve update"

  # A later release can reclassify personalized files after advancing the
  # managed baseline. They must still survive that second preserve update.
  second_plan="$tmp/yazi-second-plan"
  : >"$second_plan"
  for item in \
    "LEGACY .config/yazi/init.lua" \
    "BOTH .config/yazi/keymap.toml" \
    "ORPHANED .config/yazi/plugins/my-plugin.yazi/main.lua"
  do
    read -r class rel <<<"$item"
    printf '%s\t%s\t%s\t%s\t%s\n' \
      "$class" "$rel" "$HOME_DIR/$rel" \
      "$tmp/yazi-release/$rel" "$tmp/yazi-baseline/$rel" >>"$second_plan"
  done
  new_plugin_rel=.config/yazi/plugins/stock-added.yazi/main.lua
  new_plugin="$HOME_DIR/$new_plugin_rel"
  release_plugin="$tmp/yazi-release/$new_plugin_rel"
  mkdir -p -- "$(dirname -- "$release_plugin")"
  printf 'release:%s\n' "$new_plugin_rel" >"$release_plugin"
  printf 'NEW\t%s\t%s\t%s\t%s\n' \
    "$new_plugin_rel" "$new_plugin" "$release_plugin" \
    "$tmp/yazi-baseline/$new_plugin_rel" >>"$second_plan"
  apply_plan "$second_plan" || fail 'Repeated Yazi preserve-mode update failed'
  for rel in .config/yazi/init.lua .config/yazi/keymap.toml \
    .config/yazi/plugins/my-plugin.yazi/main.lua; do
    grep -Fqx "local:$rel" "$HOME_DIR/$rel" ||
      fail "Repeated update replaced customized Yazi file: $rel"
  done
  grep -Fqx "release:$new_plugin_rel" "$new_plugin" ||
    fail 'Repeated update did not install a new stock Yazi plugin'
  cmp -s -- "$tmp/personal-custom-expected" "$custom" ||
    fail "Repeated update altered untracked Yazi custom.lua"
  cmp -s -- "$tmp/personal-custom-module-expected" "$custom_module" ||
    fail "Repeated update altered untracked Yazi custom/plugins.lua"
  cmp -s -- "$tmp/personal-plugin-expected" "$user_plugin" ||
    fail "Repeated update altered untracked Yazi private plugin"

  # Deliberately selecting clean mode must still permit replacing Yazi.
  # shellcheck disable=SC2034 # observed by dynamically sourced apply_plan
  UPDATE_MODE=clean
  printf 'USER\t.config/yazi/init.lua\t%s\t%s\t%s\n' \
    "$HOME_DIR/.config/yazi/init.lua" "$tmp/yazi-release/.config/yazi/init.lua" \
    "$tmp/yazi-baseline/.config/yazi/init.lua" >"$plan"
  apply_plan "$plan" || fail 'Yazi clean-mode apply_plan failed'
  grep -Fqx 'release:.config/yazi/init.lua' "$HOME_DIR/.config/yazi/init.lua" ||
    fail 'Yazi clean mode did not apply the explicitly chosen release'
  cmp -s -- "$tmp/personal-custom-expected" "$custom" ||
    fail 'Clean reset altered user-owned custom.lua'
  cmp -s -- "$tmp/personal-custom-module-expected" "$custom_module" ||
    fail 'Clean reset altered user-owned Lua module'
)
printf '%s\n' 'PASS: Yazi customized Lua, plugin, theme and keymap preservation; stock updates and explicit clean mode.'
