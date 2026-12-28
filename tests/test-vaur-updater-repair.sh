#!/usr/bin/env bash
# Reproduce the v4.8.4 -> VAUR-aware updater handoff without any real network.
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf -- "$TMP"' EXIT
export HOME="$TMP/home"
export USER="$(id -un)"
unset XDG_DATA_HOME XDG_STATE_HOME XDG_CONFIG_HOME AWTARCHY_REQUIRE_GITEA AWTARCHY_SKIP_UPDATE_CHECK
export XDG_DATA_HOME="$HOME/data"
export XDG_STATE_HOME="$HOME/state"
mkdir -p "$HOME/.local/bin" "$XDG_DATA_HOME/awtarchy" "$XDG_STATE_HOME/awtarchy" "$HOME/.local/state/awtarchy"
data="$XDG_DATA_HOME/awtarchy"
state="$XDG_STATE_HOME/awtarchy/command-version"
helper="$data/awtarchy-vaur.py"
commit=aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
archive_root="$TMP/awtarchy-$commit"
mkdir -p "$archive_root/local/bin" "$archive_root/local/share/awtarchy"
for name in awtarchy-runtime.sh awtarchy-package-reconcile.sh awtarchy-compositor-stable.sh awtarchy-compositor-manager.sh; do
  printf '#!/bin/bash\n: # fixture\n' > "$archive_root/local/share/awtarchy/$name"
done
cat > "$archive_root/local/bin/awtarchy" <<'LAUNCHER'
#!/bin/bash
# AWTARCHY_VAUR_HELPER_V1
printf 'Re-executed repaired command\n'
LAUNCHER
cp "$ROOT/local/share/awtarchy/awtarchy-vaur.py" "$archive_root/local/share/awtarchy/"
tar -czf "$TMP/good.tar.gz" -C "$TMP" "awtarchy-$commit"
# Advertised feature with missing payload must be rejected before any writes.
rm "$archive_root/local/share/awtarchy/awtarchy-vaur.py"
printf 'print("new source helper")\n' > "$archive_root/local/share/awtarchy/awtarchy-source.py"
tar -czf "$TMP/bad.tar.gz" -C "$TMP" "awtarchy-$commit"
# Source actual launcher functions without executing its main command.
sed '$d' "$ROOT/local/bin/awtarchy" > "$TMP/launcher.sh"
# shellcheck source=/dev/null
source "$TMP/launcher.sh"
init_target
updater_branch_head() { printf '%s\n' "$commit"; }
selected_update_provider() { printf 'github\n'; }
download_source_archive() {
  printf 'download\n' >> "$TMP/download.log"
  cp -- "${ARCHIVE_FIXTURE:-$TMP/good.tar.gz}" "$2"
}
for name in awtarchy-runtime.sh awtarchy-package-reconcile.sh awtarchy-compositor-stable.sh awtarchy-compositor-core.sh; do
  printf '#!/bin/bash\n: # old installed helper\n' > "$data/$name"
  chmod 0755 "$data/$name"
done
cp "$ROOT/local/bin/awtarchy" "$HOME/.local/bin/awtarchy"
printf 'tag=main\nrevision=%s\n' "$commit" > "$state"
printf 'on\n' > "$HOME/.local/state/awtarchy/vaur-advisory.enabled"
test ! -e "$helper"
# The old launcher had copied the command and stamped its exact revision,
# but did not know about the newly introduced helper.
self_update "$commit"
cmp "$helper" "$ROOT/local/share/awtarchy/awtarchy-vaur.py"
test "$(wc -l < "$TMP/download.log")" -eq 1
test "$(cat "$HOME/.local/state/awtarchy/vaur-advisory.enabled")" = on
# A healthy same-revision updater performs no second download.
self_update "$commit"
test "$(wc -l < "$TMP/download.log")" -eq 1
# A healthy same-revision menu and ordinary command must also avoid a download
# or replacement launcher execution. The replacement launcher prints a marker.
test -z "$(ensure_latest_updater git update --branch main)"
test -z "$(refresh_menu_updater_if_available)"
test "$(wc -l < "$TMP/download.log")" -eq 1
# A subsequent ordinary update must repair the missing helper and re-exec.
rm "$helper"
output="$(ensure_latest_updater git update --branch main)"
grep -Fq 'Re-executed repaired command' <<< "$output"
cmp "$helper" "$ROOT/local/share/awtarchy/awtarchy-vaur.py"
test "$(wc -l < "$TMP/download.log")" -eq 2
# The normal maintenance menu must also repair an empty helper.
: > "$helper"
output="$(refresh_menu_updater_if_available)"
grep -Fq 'Re-executed repaired command' <<< "$output"
cmp "$helper" "$ROOT/local/share/awtarchy/awtarchy-vaur.py"
test "$(wc -l < "$TMP/download.log")" -eq 3
# A symlink at the helper path is replaced atomically, not followed.
rm "$helper"
printf 'untouched\n' > "$TMP/unrelated"
ln -s "$TMP/unrelated" "$helper"
self_update "$commit"
test ! -L "$helper"
cmp "$helper" "$ROOT/local/share/awtarchy/awtarchy-vaur.py"
test "$(cat "$TMP/unrelated")" = untouched
# Missing advertised source must not replace any other installed payload.
rm "$helper"
printf 'print("old source helper")\n' > "$data/awtarchy-source.py"
cp "$state" "$TMP/old-state"
cp "$HOME/.local/bin/awtarchy" "$TMP/old-launcher"
if (ARCHIVE_FIXTURE="$TMP/bad.tar.gz" self_update "$commit"); then
  printf 'FAIL: updater with missing required VAUR source succeeded.\n' >&2
  false
fi
cmp "$state" "$TMP/old-state"
cmp "$HOME/.local/bin/awtarchy" "$TMP/old-launcher"
grep -Fxq 'print("old source helper")' "$data/awtarchy-source.py"
test ! -e "$helper"
test "$(cat "$HOME/.local/state/awtarchy/vaur-advisory.enabled")" = on
printf 'PASS: same-revision VAUR helper migration/repair, ordinary update/menu, no-op, safe symlink replacement and missing source rejection.\n'
