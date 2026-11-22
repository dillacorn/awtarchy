#!/usr/bin/env bash
# Umbriel VPN privacy preflight: only a dedicated, pre-protected XDG toplevel.
# Quickshell layer-shell surfaces cannot be excluded from capture on Umbriel.
set -euo pipefail

if [[ $# -ne 2 || "$1" != network || ( "$2" != lock && "$2" != unlock ) ]]; then
    printf 'Usage: sensitive-capture.sh network lock|unlock\n' >&2
    exit 2
fi

desktop="${XDG_CURRENT_DESKTOP:-}"
if [[ "${desktop,,}" != umbriel || -z "${WAYLAND_DISPLAY:-}" ]]; then
    printf 'Umbriel VPN privacy gate requires an active Umbriel Wayland session.\n' >&2
    exit 1
fi

if [[ "$2" == unlock ]]; then
    # The compositor rule is permanent. Do not remove it when closing VPN.
    exit 0
fi

# VPN data stays unmapped until this preflight succeeds. An installed config
# or shell which was edited, redirected, or replaced must not gain authority
# to expose private information. Never print their contents.
command -v python3 >/dev/null 2>&1 && command -v umbriel >/dev/null 2>&1 || {
    printf 'Umbriel VPN: privacy preflight prerequisites missing.\n' >&2
    exit 1
}

python3 - <<'PY'
import os
from pathlib import Path
import sys
import tomllib
import re

home = Path(os.environ["HOME"])
config = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
entry = config / "umbriel/config.toml"
managed = config / "umbriel/awtarchy/config/config.toml"
shell = config / "quickshell/awtarchy-umbriel/shell.qml"
network = config / "quickshell/awtarchy-umbriel/NetworkMenu.qml"
appid = "^awtarchy-umbriel-quickshell$"

def refuse(reason):
    raise ValueError("VPN capture exclusion cannot be verified: " + reason)

try:
    for path in (entry, managed, shell, network):
        if not path.is_file() or path.is_symlink() or path.stat().st_uid != os.getuid():
            refuse("missing or unsafe managed file")
        for parent in (path.parent, path.parent.parent):
            if parent.is_symlink() or not parent.is_dir():
                refuse("unsafe managed directory")
    root = tomllib.loads(entry.read_text(encoding="utf-8"))
    include_files = root.get("include", {}).get("files", [])
    if not isinstance(include_files, list) or "awtarchy/config/config.toml" not in include_files:
        refuse("active Umbriel entry does not include Awtarchy rules")
    # A later included user rule can override an earlier block_capture rule.
    # Reject unsafe or uninspectable overrides from the effective include stack.
    # This is deliberately conservative: private VPN content must not map if
    # capture protection could be revoked by an unrelated customization.
    root_dir = config / "umbriel"
    includes = include_files + root.get("include", {}).get("optional", {}).get("files", [])
    if not isinstance(includes, list) or any(not isinstance(x, str) for x in includes):
        refuse("invalid native include list")
    for name in includes:
        included = root_dir / name
        if not included.is_relative_to(root_dir) or ".." in Path(name).parts:
            refuse("unsafe native include path")
        if not included.exists():
            if name in include_files:
                refuse("required native include is missing")
            continue
        if (not included.is_file() or included.is_symlink()
                or included.stat().st_uid != os.getuid()):
            refuse("unsafe native include")
        include_rules = tomllib.loads(included.read_text(encoding="utf-8")).get("window_rule", [])
        if included != managed and any(rule.get("block_capture") is False for rule in include_rules):
            refuse("later native include may revoke VPN capture exclusion")
    if any(rule.get("block_capture") is False for rule in root.get("window_rule", [])):
        refuse("native entry may override VPN capture exclusion")
    parsed = tomllib.loads(managed.read_text(encoding="utf-8"))
    rules = parsed.get("window_rule", [])
    matching = [r for r in rules if r.get("match", {}).get("app_id") == appid]
    if len(matching) != 1 or matching[0].get("block_capture") is not True:
        refuse("native Quickshell app-id block_capture rule missing")
    if matching[0].get("default_floating") is not True:
        refuse("protected VPN window floating rule missing")
    for candidate in rules:
        if candidate.get("block_capture") is not False:
            continue
        match = candidate.get("match", {})
        pattern = match.get("app_id")
        patterns = pattern if isinstance(pattern, list) else [pattern]
        for expression in patterns:
            if not isinstance(expression, str):
                refuse("uninspectable capture override")
            try:
                if re.search(expression, "awtarchy-umbriel-quickshell"):
                    refuse("native rule overrides VPN capture exclusion")
            except re.error:
                refuse("invalid native capture override")
    source = shell.read_text(encoding="utf-8")
    if "//@ pragma AppId awtarchy-umbriel-quickshell\n" not in source:
        refuse("Quickshell XDG app id is not pinned")
    network_qml = network.read_text(encoding="utf-8")
    if ('FloatingWindow {\n        id: protectedVpnWindow' not in network_qml
            or 'visible: root.vpnOpen && !root.vpnPrivacyOpening' not in network_qml
            or 'visible: root.vpnOpen && root.vpnLayerCaptureSupported' not in network_qml
            or 'readonly property bool vpnLayerCaptureSupported: false' not in network_qml):
        refuse("protected VPN window or layer-shell exclusion changed")
except (OSError, ValueError, KeyError, TypeError, UnicodeError) as exc:
    print("Umbriel VPN: " + str(exc), file=sys.stderr)
    sys.exit(1)
PY

# Umbriel's CLI validates the complete include graph without a running
# compositor. A warning or error can keep the old effective configuration,
# so do not expose VPN data unless the installed entry validates cleanly.
entry="${XDG_CONFIG_HOME:-$HOME/.config}/umbriel/config.toml"
if ! umbriel config validate -c "$entry" --json >/dev/null; then
    printf 'Umbriel VPN: native configuration validation failed; panel stays closed.\n' >&2
    exit 1
fi

# Unlike raw socket replies, 'umbriel msg <action>' unwraps the IPC response:
# a successful action returns status 0 and NO stdout. Do not parse an 'ok'
# object from the CLI; that incorrectly rejected successful config reloads.
# An acknowledged reload never establishes screenshot safety on its own:
# the physical capture path still requires runtime verification.
if ! umbriel msg config-reload >/dev/null; then
    printf 'Umbriel VPN: native capture-rule reload failed; panel stays closed.\n' >&2
    exit 1
fi
