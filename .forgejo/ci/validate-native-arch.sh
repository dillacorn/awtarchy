#!/usr/bin/env bash
set -euo pipefail
[[ -f /.dockerenv && ! -S /var/run/docker.sock && ! -e /etc/gitea-runner && $EUID -eq 0 ]]
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT
mkdir "$work/repo" "$work/home" "$work/runtime"
chmod 0700 "$work/runtime"
git archive HEAD | tar -xf - -C "$work/repo"
chown -R nobody: "$work"
runuser -u nobody -- env HOME="$work/home" XDG_RUNTIME_DIR="$work/runtime" WLR_BACKENDS=headless WLR_RENDERER=pixman bash -euo pipefail "$work/repo/.forgejo/ci/native-parsers.sh" "$work/repo"
