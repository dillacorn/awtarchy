#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

home="${TMP}/home"
mkdir -p \
  "$home/.local/bin" \
  "$home/.local/share/awtarchy" \
  "$home/.local/share/awtarchy-quickshell" \
  "$home/.local/state/awtarchy-quickshell"

cp "$ROOT/local/bin/awtarchy" "$home/.local/bin/awtarchy"
chmod 0755 "$home/.local/bin/awtarchy"

cat >"$home/.local/share/awtarchy/awtarchy-runtime.sh" <<'EOF'
#!/usr/bin/env bash
exit 0
EOF
chmod 0755 "$home/.local/share/awtarchy/awtarchy-runtime.sh"

cat >"$home/.local/bin/awtarchy-quickshell" <<'EOF'
#!/usr/bin/env bash
# Temporary branch-only maintenance command for the Quickshell migration.
exit 0
EOF
chmod 0755 "$home/.local/bin/awtarchy-quickshell"

printf '%s\n' legacy-runtime >"$home/.local/share/awtarchy-quickshell/marker"
printf '%s\n' 'tag=quickshell-conversion-testing' >"$home/.local/state/awtarchy-quickshell/command-version"
printf '%s\n' '{"disableNumlockAtSessionStart":true}' >"$home/.local/state/awtarchy-quickshell/quick-settings-tweaks.json"

first_output="$(
  HOME="$home" USER="$(id -un)" AWTARCHY_SKIP_UPDATE_CHECK=1 \
    "$home/.local/bin/awtarchy" clean-backups
)"

grep -Fq 'Removed obsolete awtarchy-quickshell testing command state.' <<<"$first_output" \
  || fail 'first cleanup did not report removal'
[[ ! -e "$home/.local/bin/awtarchy-quickshell" ]] \
  || fail 'retired launcher was not removed'
[[ ! -e "$home/.local/share/awtarchy-quickshell" ]] \
  || fail 'retired runtime data was not removed'
[[ ! -e "$home/.local/state/awtarchy-quickshell/command-version" ]] \
  || fail 'retired command-version state was not removed'
[[ -f "$home/.local/state/awtarchy-quickshell/quick-settings-tweaks.json" ]] \
  || fail 'production Quickshell state was incorrectly removed'

second_output="$(
  HOME="$home" USER="$(id -un)" AWTARCHY_SKIP_UPDATE_CHECK=1 \
    "$home/.local/bin/awtarchy" clean-backups
)"

! grep -Fq 'Removed obsolete awtarchy-quickshell testing command state.' <<<"$second_output" \
  || fail 'cleanup reported removal again after obsolete state was already gone'
[[ -f "$home/.local/state/awtarchy-quickshell/quick-settings-tweaks.json" ]] \
  || fail 'production Quickshell state disappeared on the second run'

printf 'Awtarchy legacy cleanup test passed.\n'


# Exercise the real cleaner with a disposable home, not the stub above.
clean_home="$TMP/clean-home"
runtime="$ROOT/local/share/awtarchy/awtarchy-runtime.sh"
stamp=20261122-200624-916607
matches=(
  ".bashrc.backup"
  ".config/hypr/hyprland.lua.backup.20261122-200624"
  ".config/umbriel/config.toml.backup-$stamp"
  ".config/umbriel/awtarchy-trial/config.toml.backup-$stamp"
  ".config/sway/awtarchy/config/config.backup-$stamp"
  ".config/quickshell/awtarchy-sway/Bar.qml.backup-$stamp"
  ".config/quickshell/awtarchy-umbriel/Bar.qml.backup-$stamp"
  ".config/xdg-desktop-portal-wlr/sway.backup-$stamp"
  ".local/state/awtarchy/umbriel-managed-baseline.json.backup-$stamp"
  ".local/state/awtarchy/sway-managed-baseline.json.backup-$stamp"
  ".local/state/awtarchy/manual.backup"
)
protected=(
  ".config/umbriel/config.toml"
  ".config/umbriel/awtarchy-trial/config.toml"
  ".config/umbriel/awtarchy/config/config.toml"
  ".config/umbriel/awtarchy/scripts/session.sh"
  ".config/umbriel/config.toml.backup-20261122-200624-91660"
  ".config/umbriel/config.toml.backup-$stamp.extra"
  ".config/unrelated/file.backup-$stamp"
  ".local/bin/smtty.backup.20260803-223010"
  ".local/state/awtarchy/umbriel-managed-baseline.json"
  ".local/state/awtarchy/baseline/home/file.backup"
  ".local/state/awtarchy/compositor-transaction/file.backup-$stamp"
  ".local/state/awtarchy/test-backups/file.backup"
)
for rel in "${matches[@]}" "${protected[@]}"; do
  mkdir -p -- "$(dirname -- "$clean_home/$rel")"
  printf 'fixture\n' >"$clean_home/$rel"
done
mkdir -p "$clean_home/.config/umbriel/directory.backup-$stamp"
ln -s "$clean_home/.config/umbriel/config.toml" "$clean_home/.config/umbriel/link.backup-$stamp"
# A newline in a candidate must not turn part of its name into another target.
odd="$clean_home/.config/umbriel/"$'odd\nname'".backup-$stamp"
printf 'fixture\n' >"$odd"
run_cleaner() {
  HOME="$clean_home" bash "$runtime" clean-backups "$@"
}
preview="$(run_cleaner --dry-run)"
grep -Fq 'Matches: 11' <<<"$preview" || fail 'wrong backup match count'
for rel in "${matches[@]}"; do
  grep -Fq "$clean_home/$rel" <<<"$preview" || fail "missing backup: $rel"
  [[ -f "$clean_home/$rel" ]] || fail "dry-run deleted $rel"
done
for rel in "${protected[@]}"; do
  # Compare whole paths because an active filename can prefix a backup.
  if grep -Fqx "$clean_home/$rel" <<<"$(sed -n 's/^  \[[0-9][0-9]*\] //p' <<<"$preview")"; then
    fail "protected path matched: $rel"
  fi
done
older="${matches[2]}"
touch -d '10 days ago' "$clean_home/$older"
aged="$(run_cleaner --dry-run --older-than 2)"
grep -Fq 'Matches: 1' <<<"$aged" || fail 'age filter failed'
grep -Fq "$clean_home/$older" <<<"$aged" || fail 'old compositor backup missing'
archive="$TMP/cleaned.tar.gz"
run_cleaner --yes --archive "$archive"
archive_listing="$(tar -tzf "$archive")"
for rel in "${matches[@]}"; do
  [[ ! -e "$clean_home/$rel" ]] || fail "backup not deleted: $rel"
  grep -Fxq "$rel" <<<"$archive_listing" || fail "backup missing from archive: $rel"
done
for rel in "${protected[@]}"; do
  [[ -f "$clean_home/$rel" ]] || fail "protected file deleted: $rel"
done
[[ -f "$odd" && -L "$clean_home/.config/umbriel/link.backup-$stamp" &&
   -d "$clean_home/.config/umbriel/directory.backup-$stamp" ]] || fail 'unsafe path removed'
empty="$(run_cleaner --dry-run)"
grep -Fq 'No backup files found' <<<"$empty" || fail 'cleanup not idempotent'

# Explicit additional roots must never traverse a symlinked ancestor.
linked_home="$TMP/linked-home"
mkdir -p "$linked_home/.config" "$linked_home/.local"
outside="$TMP/outside"
mkdir -p "$outside/quickshell/awtarchy-sway" "$outside/state/awtarchy"
printf 'fixture\n' >"$outside/quickshell/awtarchy-sway/Bar.qml.backup-$stamp"
printf 'fixture\n' >"$outside/state/awtarchy/manifest.backup-$stamp"
ln -s "$outside/quickshell" "$linked_home/.config/quickshell"
ln -s "$outside/state" "$linked_home/.local/state"
linked="$(HOME="$linked_home" bash "$runtime" clean-backups --dry-run)"
grep -Fq 'No backup files found' <<<"$linked" || fail 'followed a symlinked ancestor'
printf 'Awtarchy compositor backup cleaner test passed.\n'
