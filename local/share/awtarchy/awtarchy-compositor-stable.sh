#!/usr/bin/env bash
# Stable compositor source comes from the user's exact published config release.
set -euo pipefail
umask 077
[[ $EUID -ne 0 ]] || { printf 'Run as your normal user.\n' >&2; false; }
[[ $# -eq 3 ]] || { printf 'Invalid compositor manager invocation.\n' >&2; false; }
operation="$1"
mode="$2"
remove_deps="$3"
case "$operation" in
    status|install-sway|install-hyprland|install-umbriel|remove-sway|remove-hyprland|remove-umbriel|update-sway) ;;
    *) printf 'Unknown compositor operation.\n' >&2; false ;;
esac
[[ $mode == plan || $mode == apply ]] || { printf 'Invalid mode.\n' >&2; false; }
[[ $remove_deps == yes || $remove_deps == no ]] || { printf 'Invalid dependencies choice.\n' >&2; false; }
here="$(cd -- "$(dirname -- "$0")" && pwd -P)"
core="$here/awtarchy-compositor-core.sh"
[[ -f $core && ! -L $core && -O $core ]] || {
    printf 'Stable compositor helper missing; run awtarchy self-update.\n' >&2
    false
}
bash -n "$core"
if [[ $operation == status ]]; then
    bash "$core" status plan no
    exit $?
fi
# Serialize public compositor operations with the primary updater across
# sessions. Keep the descriptor in this wrapper, not in launched daemons.
state_dir="$HOME/.local/state/awtarchy"
lock="$state_dir/awtarchy-update.lock"
[[ -d "$state_dir" && ! -L "$state_dir" && -O "$state_dir" && ! -L "$lock" ]] ||
    { printf 'Unsafe Awtarchy update lock path.\n' >&2; false; }
if [[ -e "$lock" ]]; then
    [[ -f "$lock" && -O "$lock" && "$(stat -c %h -- "$lock")" == 1 ]] ||
        { printf 'Unsafe Awtarchy update lock file.\n' >&2; false; }
fi
touch -- "$lock"
exec 9>>"$lock"
flock -n 9 || { printf 'Another Awtarchy update or compositor operation is already running.\n' >&2; false; }
version_file="$state_dir/config-version"
[[ -f $version_file && ! -L $version_file && -O $version_file ]] || {
    printf 'Missing stable config version. Run awtarchy update.\n' >&2
    false
}
tag="$(sed -n 's/^tag=//p' "$version_file" | head -n1)"
[[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || {
    printf 'Install a stable Awtarchy release first via awtarchy update.\n' >&2
    false
}
for cmd in curl python3 tar mktemp; do
    command -v "$cmd" >/dev/null 2>&1 || { printf 'Missing %s\n' "$cmd" >&2; false; }
done
tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
# AWTARCHY_EXPLICIT_GITEA_V2
private_helper="$here/awtarchy-source.py"
private_mode=0
[[ -f "$private_helper" && ! -L "$private_helper" && -O "$private_helper" ]] || {
    printf 'Missing or unsafe source helper; run awtarchy self-update.\n' >&2
    false
}
if [[ ${AWTARCHY_REQUIRE_GITEA:-0} == 1 ]]; then
    private_mode=1
    [[ -f "$private_helper" && ! -L "$private_helper" && -O "$private_helper" ]] || {
        printf 'Missing or unsafe private source helper.\n' >&2
        false
    }
    sha="$(/usr/bin/python3 -I -B "$private_helper" release-commit "$tag")"
else
api='https://api.github.com/repos/dillacorn/awtarchy'
curl_args=(-fLsS --connect-timeout 8 --max-time 45 --retry 2 --retry-all-errors
           -H 'Accept: application/vnd.github+json'
           -H 'User-Agent: awtarchy-compositor')
if [[ -n ${GITHUB_TOKEN:-} ]]; then
    curl_args+=(-H "Authorization: Bearer $GITHUB_TOKEN")
fi
curl "${curl_args[@]}" "$api/releases/tags/$tag" -o "$tmp/release.json"
python3 - "$tmp/release.json" "$tag" <<'PY'
import json, sys
from pathlib import Path
j = json.loads(Path(sys.argv[1]).read_text())
if j.get("tag_name") != sys.argv[2] or j.get("draft") is not False or not j.get("published_at"):
    raise SystemExit("Expected exact published stable release")
PY
curl "${curl_args[@]}" "$api/git/ref/tags/$tag" -o "$tmp/ref.json"
revision="$(python3 - "$tmp/ref.json" <<'PY'
import json, re, sys
from pathlib import Path
o = json.loads(Path(sys.argv[1]).read_text()).get("object") or {}
kind, sha = o.get("type"), o.get("sha", "")
if kind not in ("commit", "tag") or not re.fullmatch(r"[0-9a-f]{40}", sha):
    raise SystemExit("Unexpected tag reference")
print(kind, sha)
PY
)"
read -r kind sha <<< "$revision"
for depth in 1 2 3 4 5 6 7 8; do
    [[ "$kind" == tag ]] || break
    curl "${curl_args[@]}" "$api/git/tags/$sha" -o "$tmp/ref.json"
    revision="$(python3 - "$tmp/ref.json" <<'PY'
import json, re, sys
from pathlib import Path
o = json.loads(Path(sys.argv[1]).read_text()).get("object") or {}
kind, sha = o.get("type"), o.get("sha", "")
if kind not in ("commit", "tag") or not re.fullmatch(r"[0-9a-f]{40}", sha):
    raise SystemExit("Unexpected annotated tag object")
print(kind, sha)
PY
)"
    read -r kind sha <<< "$revision"
done
[[ $kind == commit ]] || { printf 'Cannot resolve immutable release commit.\n' >&2; false; }
fi
recorded_revision="$(sed -n 's/^revision=//p' "$version_file" | head -n1)"
if [[ -n "$recorded_revision" && "$recorded_revision" != "$sha" ]]; then
    printf 'Installed config revision differs from the published tag; run Update configs first.\n' >&2
    false
fi
printf 'Using Awtarchy %s at %.12s.\n' "$tag" "$sha"
if (( private_mode )); then
    /usr/bin/python3 -I -B "$private_helper" archive "$sha" "$tmp/source.tar.gz"
else
    /usr/bin/python3 -I -B "$private_helper" github-archive "$sha" "$tmp/source.tar.gz"
fi
python3 - "$tmp/source.tar.gz" "awtarchy-$sha" <<'PY'
from pathlib import PurePosixPath
import sys, tarfile
archive, root = sys.argv[1:]
total, seen = 0, set()
with tarfile.open(archive, "r:gz") as reader:
    for member in reader:
        p = PurePosixPath(member.name)
        if (not p.parts or p.parts[0] != root or p.is_absolute()
                or len(p.parts) > 30 or any(x in ("", ".", "..") for x in p.parts)
                or member.name in seen or not (member.isfile() or member.isdir())):
            raise SystemExit("Unsafe release archive")
        seen.add(member.name)
        total += member.size
        if total > 300 * 1024 * 1024 or len(seen) > 30000:
            raise SystemExit("Release archive size limit")
PY
tar -xzf "$tmp/source.tar.gz" -C "$tmp"
source="$tmp/awtarchy-$sha"
[[ -f "$source/compositors/sway/setup.sh" && -f "$source/config/hypr/hyprland.lua" ]] || {
    printf 'Release %s does not contain stable Sway support. Run awtarchy update first.\n' "$tag" >&2
    false
}
# Recover only via the verified source before any new package or config
# mutations. A preview never modifies an interrupted journal.
if [[ -e "$state_dir/compositor-transaction" || -L "$state_dir/compositor-transaction" ]]; then
    [[ "$mode" == apply && -f "$source/compositors/update_transaction.py" &&
       ! -L "$source/compositors/update_transaction.py" ]] ||
        { printf 'Interrupted compositor transaction; run Update configs to recover first.\n' >&2; false; }
    python3 "$source/compositors/update_transaction.py" recover 9>&-
fi

record_component() {
    local component="$1" phase="$2" dest tmp previous_label="" previous_revision=""
    dest="$state_dir/$component-component-update"
    [[ ! -L "$dest" ]] || return 1
    if [[ -e "$dest" ]]; then
        [[ -f "$dest" && -O "$dest" && "$(stat -c %h -- "$dest")" == 1 ]] || return 1
        previous_label="$(sed -n 's/^applied=//p' "$dest" | head -n1)"
        previous_revision="$(sed -n 's/^applied_revision=//p' "$dest" | head -n1)"
        if [[ ! "$previous_revision" =~ ^[0-9a-f]{40}$ ]]; then
            previous_label=""
            previous_revision=""
        fi
    fi
    if [[ "$phase" == current ]]; then
        previous_label="$tag"
        previous_revision="$sha"
    fi
    tmp="$(mktemp "${dest}.tmp.XXXXXX")" || return 1
    if ! printf 'state=%s\nattempted=%s\nattempted_revision=%s\napplied=%s\napplied_revision=%s\n' \
        "$phase" "$tag" "$sha" "$previous_label" "$previous_revision" >"$tmp" ||
       ! mv -Tf -- "$tmp" "$dest"; then
        rm -f -- "$tmp"
        return 1
    fi
}

component=""
already_staged=0
if [[ "$mode" == apply ]]; then
    case "$operation" in
        install-sway|update-sway) component=sway ;;
        install-umbriel) component=umbriel ;;
    esac
    if [[ "$operation" == install-sway &&
          -e "$state_dir/sway-managed-baseline.json" ]]; then
        already_staged=1
    fi
fi
if [[ -n "$component" ]]; then
    record_component "$component" pending ||
        { printf 'Cannot record compositor attempt; no new changes applied.\n' >&2; false; }
fi
rc=0
AWTARCHY_COMPOSITOR_RELEASE_SOURCE="$source" bash "$core" "$operation" "$mode" "$remove_deps" 9>&- || rc=$?
if [[ -n "$component" ]]; then
    phase=review-required
    # Reinstalling Sway with a pre-existing baseline does not run sync.py
    # apply. Do not invent a successful revision for that old profile.
    if (( rc == 0 && already_staged == 0 )) &&
       [[ -f "$state_dir/$component-managed-baseline.json" &&
          ! -L "$state_dir/$component-managed-baseline.json" ]]; then
        phase=current
    fi
    record_component "$component" "$phase" ||
        { printf 'Could not finalize compositor update status; review required.\n' >&2; false; }
    if [[ "$phase" == review-required && "$rc" == 0 ]]; then
        printf 'Existing compositor profile requires Update configs to verify its revision.\n'
    fi
fi
exit "$rc"
