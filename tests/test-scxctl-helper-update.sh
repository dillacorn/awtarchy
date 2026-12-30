#!/usr/bin/env bash
set -Eeuo pipefail

runtime="local/share/awtarchy/awtarchy-runtime.sh"
helper="local/libexec/awtarchy/scxctl-helper"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

require_literal() {
  local needle="$1"
  grep -Fq -- "$needle" "$runtime" || fail "missing updater helper repair contract: $needle"
}

require_literal 'repair_scxctl_update_helper()'
require_literal 'repair_update_privileged_helpers()'
require_literal 'trusted_update_system_directory()'
require_literal 'activate_update_system_file()'
# shellcheck disable=SC2016
require_literal 'repair_scxctl_update_helper "$repo_dir"'
# shellcheck disable=SC2016
require_literal 'repair_update_privileged_helpers "$repo_dir"'

# Exercise the actual updater staging functions with a simulated sudo boundary.
# Only this temporary copy changes the root of the directory walk.
staging_root="$(mktemp -d)"
trap 'rm -rf -- "$staging_root"' EXIT
export staging_root
# Keep these variables literal in the copied shell function, not in this shell.
# shellcheck disable=SC2016
awk '/^trusted_update_system_directory\(\)/{copy=1} /^repair_scxctl_update_helper\(\)/{copy=0} copy' "$runtime" |
  sed 's|\[\[ $directory != / \]\]|[[ $directory != "$staging_root" ]]|' >"$staging_root/functions.sh"
# shellcheck disable=SC1091
source "$staging_root/functions.sh"
# shellcheck disable=SC2317
sudo() {
  local path
  case "$1" in
    /usr/bin/stat)
      path="${!#}"
      printf '0:0:%s\n' "$(/usr/bin/stat -c %a -- "$path")"
      ;;
    /usr/bin/tee)
      /usr/bin/tee "${@:2}"
      if [[ ${TAMPER_STAGE:-0} == 1 ]]; then
        printf 'tampered\n' >>"${@: -1}"
      fi
      ;;
    /usr/bin/visudo) [[ ${FAIL_VISUDO:-0} == 0 ]] ;;
    *) "$@" ;;
  esac
}
mkdir -m 0755 "$staging_root/system" "$staging_root/system/helpers"
source_file="$staging_root/source"
destination="$staging_root/system/helpers/helper"
printf '#!/usr/bin/bash -p\nprintf new\n' >"$source_file"
printf 'old\n' >"$destination"
chmod 0755 "$destination"
TAMPER_STAGE=1 activate_update_system_file "$source_file" "$destination" bash 755 &&
  fail 'tampered staged bytes were promoted'
grep -Fxq old "$destination" || fail 'failed staging replaced the existing helper'
printf '#!/usr/bin/bash -p\nif\n' >"$source_file"
activate_update_system_file "$source_file" "$destination" bash 755 2>/dev/null &&
  fail 'invalid Bash source was promoted'
grep -Fxq old "$destination" || fail 'syntax failure replaced the existing helper'
printf '#!/usr/bin/bash -p\nprintf new\n' >"$source_file"
chmod 0777 "$staging_root/system"
activate_update_system_file "$source_file" "$destination" bash 755 &&
  fail 'writable helper ancestor was accepted'
chmod 0755 "$staging_root/system"
ln -s "$staging_root/system" "$staging_root/alias"
activate_update_system_file "$source_file" "$staging_root/alias/helpers/helper" bash 755 &&
  fail 'symlinked helper ancestor was accepted'
activate_update_system_file "$source_file" "$destination" bash 755 ||
  fail 'valid helper activation failed'
cmp -s "$source_file" "$destination" || fail 'activated bytes differ'
policy="$staging_root/system/helpers/policy"
printf 'old policy\n' >"$policy"
chmod 440 "$policy"
printf 'new policy\n' >"$source_file"
FAIL_VISUDO=1 activate_update_system_file "$source_file" "$policy" sudoers 440 &&
  fail 'invalid sudoers policy was promoted'
grep -Fxq 'old policy' "$policy" || fail 'invalid policy replaced existing policy'
activate_update_system_file "$source_file" "$policy" sudoers 440 ||
  fail 'valid policy activation failed'
[[ $(/usr/bin/stat -c %a "$policy") == 440 ]] || fail 'policy mode mismatch'
! find "$staging_root/system/helpers" -name '.*' -print -quit | grep -q . ||
  fail 'temporary privileged staging file was left behind'
rm -rf -- "$staging_root"
unset -f sudo

# scxctl 1.1+ parses scheduler options such as --performance and -f as
# scxctl options unless the scheduler argument string is attached to --args.
# The trusted helper accepts the UI's structured five-field form, validates it,
# then must normalize only the final scxctl argv to --args=VALUE.
tmpd="$(mktemp -d)"
trap 'rm -rf -- "$tmpd"' EXIT
fixture="${tmpd}/scxctl-helper"
fake_scxctl="${tmpd}/scxctl"
log="${tmpd}/argv.log"

sed "s|^SCXCTL=.*|SCXCTL=\"${fake_scxctl}\"|" "$helper" >"$fixture"
cat >"$fake_scxctl" <<'EOF_SCXCTL'
#!/usr/bin/env bash
set -Eeuo pipefail
printf '%s\n' "$@" >"${AWTARCHY_TEST_SCXCTL_LOG:?}"
EOF_SCXCTL
chmod 0755 "$fixture" "$fake_scxctl"

AWTARCHY_TEST_SCXCTL_LOG="$log" "$fixture" \
  switch --sched lavd --args --performance
printf '%s\n' switch --sched lavd '--args=--performance' >"${tmpd}/expected-lavd.log"
cmp -s "$log" "${tmpd}/expected-lavd.log" \
  || fail 'trusted helper did not attach LAVD scheduler arguments to --args'

AWTARCHY_TEST_SCXCTL_LOG="$log" "$fixture" \
  start --sched tickless --args '-f,5000,-s,5000'
printf '%s\n' start --sched tickless '--args=-f,5000,-s,5000' >"${tmpd}/expected-tickless.log"
cmp -s "$log" "${tmpd}/expected-tickless.log" \
  || fail 'trusted helper did not attach Tickless scheduler arguments to --args'

printf 'PASS: normal updater provisions the trusted scxctl helper and preserves scheduler arguments.\n'
