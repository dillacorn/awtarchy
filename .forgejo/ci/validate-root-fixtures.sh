#!/usr/bin/env bash
# These fixtures require root transitions INSIDE the disposable job container.
# Never execute on the OMV host or with a production Docker socket.
set -euo pipefail
[[ -f /.dockerenv && ! -S /var/run/docker.sock && ! -e /etc/gitea-runner && $EUID -eq 0 ]]
[[ -z "${JOB_TOKEN:-}" && -z "${GITEA_TOKEN:-}" ]]
work="$(mktemp -d)"
policy=/etc/sudoers.d/awtarchy-ci-fixture
fixture=/usr/bin/aur-scan
[[ ! -e "$policy" && ! -L "$policy" && ! -e "$fixture" && ! -L "$fixture" ]]
cleanup() {
    rm -f -- "$policy" "$fixture"
    rm -rf -- "$work"
}
trap cleanup EXIT
mkdir "$work/repo" "$work/home"
git archive HEAD | tar -xf - -C "$work/repo"
cp -a .git "$work/repo/.git"
chown -R nobody:nogroup "$work"
# Arbitrary test scripts require real sudo in this isolated, nonprivileged
# container. No credential-bearing step runs while this policy exists.
printf '%s\n' 'nobody ALL=(root) NOPASSWD: ALL' >"$policy"
chmod 0440 "$policy"
visudo -cf "$policy"
install -m 0755 tests/fixtures/aur-scan-version-only.sh "$fixture"
cd "$work/repo"
bash tests/test-installer-version-state-permissions.sh
bash tests/test-battery-care-control.sh
for test in tests/test-battery-status-helper.sh tests/test-power-profile-helper-update.sh tests/test-usb-refresh-security.sh tests/test-quickshell-updater-migration.sh tests/test-update-package-download-recovery.sh; do
    printf '\n=== %s ===\n' "$test"
    runuser -u nobody -- env HOME="$work/home" USER=nobody LOGNAME=nobody PYTHONDONTWRITEBYTECODE=1 bash "$test" </dev/null
done
printf 'PASS: seven isolated root/migration invocations\n'
