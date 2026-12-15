#!/usr/bin/env bash
# ~/.config/hypr/scripts/launch_handler.sh
# Ultra-light Hyprland Lua toggle for FLOATING utility windows (no tiles touched).
# - If a matching floating client exists on the focused workspace: close one (the most recent).
# - Else if a matching floating client exists on another workspace: close all remote, then launch here.
# - Else launch here.
# Matching: class/initialClass/title (case-insensitive).
# Fallback to process name ONLY if no class/title is defined for this app.
#
# Usage:
#   launch_handler.sh <logical-name> "<launch command>"
# Examples:
#   launch_handler.sh wiremix  "foot --app-id wiremix wiremix"
#   launch_handler.sh maccel   "foot --app-id maccel awtarchy mouse shortcut"
#
# Optional overrides:
#   APP_CLASS_OVERRIDE="ExactClass" APP_TITLE_OVERRIDE="ExactTitle" APP_PROC_OVERRIDE="binaryname" launch_handler.sh name "cmd ..."
#   APP_NO_LAUNCH_IF_TILED=1 launch_handler.sh name "cmd ..."
#     Leave matching tiled windows untouched and suppress a duplicate floating launch.

set -euo pipefail

# -------- args --------
if [[ $# -lt 2 ]]; then
  echo "Usage: $0 <logical-name> \"<launch command>\"" >&2
  exit 1
fi
APP_NAME="$1"
LAUNCH_STR="$2"

# Recognize the exact previously shipped command in preserved Hyprland
# configurations. Do not replace customized launch commands.
if [[ $APP_NAME == maccel && $LAUNCH_STR == 'foot --app-id maccel maccel' ]]; then
  LAUNCH_STR='foot --app-id maccel awtarchy mouse shortcut'
fi

# -------- match hints --------
APP_CLASS="${APP_CLASS_OVERRIDE:-$APP_NAME}"
APP_TITLE="${APP_TITLE_OVERRIDE:-$APP_NAME}"
APP_NO_LAUNCH_IF_TILED="${APP_NO_LAUNCH_IF_TILED:-0}"
read -r __cmd_first __rest <<<"$LAUNCH_STR" || true
__cmd_first="${__cmd_first:-}"
APP_PROC_DEFAULT="${__cmd_first##*/}"
APP_PROC="${APP_PROC_OVERRIDE:-$APP_PROC_DEFAULT}"

HAS_CLASS_OR_TITLE=0
if [[ -n "$APP_CLASS" || -n "$APP_TITLE" ]]; then
  HAS_CLASS_OR_TITLE=1
fi

# -------- deps / IPC --------
for c in hyprctl jq; do
  command -v "$c" >/dev/null 2>&1 || { echo "Missing: $c" >&2; exit 1; }
done
hyprctl activeworkspace -j >/dev/null 2>&1 || { echo "Hyprland IPC not available" >&2; exit 1; }

# The dedicated OpenCode and smtty-O identities need exact IPC targeting.
# Recent Hyprland versions omit numeric IDs for named workspaces and expose
# an address instead. Normalize both IPC schemas before any window action.
if [[ $APP_NAME == awtarchy-opencode-float || $APP_NAME == smtty-O ]]; then
  WS_SELECTOR_JQ='
    def ws_selector:
      if (.id | type) == "number" and .id > 0 and .id == (.id | floor) then
        (.id | tostring)
      elif ((.address // .name // "") | type) == "string" then
        (.address // .name // "") as $name |
        if ($name | length) == 0 or ($name | test("[[:cntrl:]]")) then null
        elif ($name | startswith("special:") or startswith("name:")) then $name
        else "name:" + $name end
      else null end;
  '
  ws_snapshot="$(hyprctl activeworkspace -j)"
  ws_rule="$(jq -er "$WS_SELECTOR_JQ"' ws_selector | select(. != null and (startswith("special:") | not))' <<<"$ws_snapshot")"
  ws_arg="$ws_rule"
  if [[ ! $ws_rule =~ ^[1-9][0-9]*$ ]]; then
    ws_arg="$(jq -Rn --arg workspace "$ws_rule" '$workspace')"
  fi
  # Existing tiled OpenCode clients belong to the user, not the floating
  # toggle. Snapshot their addresses before launch so a new tiled mapping
  # can still be identified and floated without touching existing tiles.
  ignored_tiled='[]'
  utility_clients() {
    hyprctl clients -j | jq -ce --arg app "$APP_NAME" --argjson ignored "$ignored_tiled" '
      if type != "array" then error("Invalid clients") else
        [.[] | select(.mapped == true and (.class == $app or .initialClass == $app))
          | select(.address as $addr | ($ignored | index($addr)) == null)]
      end'
  }
  utility_here() {
    jq -e --arg ws "$ws_rule" "$WS_SELECTOR_JQ"'
      .[0] | (.workspace | ws_selector) == $ws and .hidden == false
    ' <<<"$clients" >/dev/null
  }
  utility_dispatch() {
    local reply
    reply="$(hyprctl dispatch "$1")" || return 1
    if [[ $reply != ok ]]; then
      printf 'Hyprland rejected utility action: %s\n' "$reply" >&2
      return 1
    fi
  }
  utility_close() {
    local addr="$1" action
    clients="$(utility_clients)" || return 1
    jq -e --arg addr "$addr" 'length == 1 and (.[0] | .address == $addr and .floating == true)' <<<"$clients" >/dev/null || return 1
    printf -v action 'hl.dsp.window.close({ window = "address:%s" })' "$addr"
    utility_dispatch "$action" || return 1
    for (( attempt=0; attempt<30; attempt++ )); do
      clients="$(utility_clients)" || return 1
      if jq -e --arg addr "$addr" 'all(.[]; .address != $addr)' <<<"$clients" >/dev/null; then
        return 0
      fi
      sleep 0.1
    done
    printf '%s\n' 'Utility window did not close; refusing a duplicate launch.' >&2
    return 1
  }
  shared_service_enabled() {
    local setting
    setting="$(timeout 3s opencode service get disabled 2>/dev/null)" || return 1
    [[ $setting == false ]]
  }

  clients="$(utility_clients)"
  if [[ $APP_NAME == awtarchy-opencode-float ]]; then
    ignored_tiled="$(jq -ce '[.[] | select(.floating == false) | .address | select(type == "string" and test("^0x[0-9a-fA-F]+$"))]' <<<"$clients")"
    clients="$(jq -ce '[.[] | select(.floating != false)]' <<<"$clients")"
  fi
  count="$(jq -r length <<<"$clients")"
  fresh=0
  if [[ $count != 0 ]]; then
    if [[ $count != 1 ]]; then
      printf '%s\n' 'Multiple matching utility windows; refusing ambiguous toggle.' >&2
      exit 1
    fi
    # Do not close or move an independently tiled instance.
    jq -e '.[0].floating == true' <<<"$clients" >/dev/null || exit 0
    addr="$(jq -er '.[0].address | select(type == "string" and test("^0x[0-9a-fA-F]+$"))' <<<"$clients")"
    if [[ $APP_NAME == smtty-O ]]; then
      here=0
      if utility_here; then here=1; fi
      utility_close "$addr"
      if (( here )); then exit 0; fi
      # Preserve smtty's existing close-remote/relaunch-here behavior.
      clients="$(utility_clients)"
      count="$(jq -r length <<<"$clients")"
      [[ $count == 0 ]] || exit 1
    elif utility_here; then
      if shared_service_enabled; then
        # The default shared OpenCode service survives closing its TUI.
        # Never stop that service or kill an unrelated process.
        utility_close "$addr"
      else
        # Older/standalone or unknown service configuration: keep work alive.
        printf -v action 'hl.dsp.window.move({ window = "address:%s", workspace = "special:awtarchy-opencode", follow = false })' "$addr"
        utility_dispatch "$action"
      fi
      exit 0
    fi
  fi
  if [[ $count == 0 ]]; then
    fresh=1
    # Use the native launcher, then inspect the mapped window. Avoid
    # version-sensitive per-exec workspace rules and stale launch context.
    launch_lua="$(jq -Rn --arg command "$LAUNCH_STR" '$command')"
    printf -v action 'hl.dsp.exec_cmd(%s, { float = true })' "$launch_lua"
    utility_dispatch "$action"
    for (( attempt=0; attempt<60; attempt++ )); do
      clients="$(utility_clients)"
      count="$(jq -r length <<<"$clients")"
      [[ $count == 0 ]] || break
      sleep 0.1
    done
    if [[ $count != 1 ]]; then
      printf '%s\n' 'Expected one mapped utility window after launch.' >&2
      exit 1
    fi
  fi
  addr="$(jq -er '.[0].address | select(type == "string" and test("^0x[0-9a-fA-F]+$"))' <<<"$clients")"
  if ! jq -e '.[0].floating == true' <<<"$clients" >/dev/null; then
    # Only a newly launched exact utility may be made floating.
    (( fresh )) || exit 0
    printf -v action 'hl.dsp.window.float({ window = "address:%s", action = "enable" })' "$addr"
    utility_dispatch "$action"
    for (( attempt=0; attempt<20; attempt++ )); do
      clients="$(utility_clients)"
      if jq -e --arg addr "$addr" 'length == 1 and (.[0] | .address == $addr and .floating == true)' <<<"$clients" >/dev/null; then
        break
      fi
      sleep 0.1
    done
    jq -e --arg addr "$addr" 'length == 1 and (.[0] | .address == $addr and .floating == true)' <<<"$clients" >/dev/null || exit 1
  fi
  if ! utility_here; then
    clients="$(utility_clients)" || exit 1
    jq -e --arg addr "$addr" 'length == 1 and (.[0] | .address == $addr and .floating == true)' <<<"$clients" >/dev/null || exit 1
    printf -v action 'hl.dsp.window.move({ window = "address:%s", workspace = %s, follow = false })' "$addr" "$ws_arg"
    utility_dispatch "$action"
  fi
  for (( attempt=0; attempt<20; attempt++ )); do
    clients="$(utility_clients)"
    if jq -e --arg addr "$addr" 'length == 1 and (.[0] | .address == $addr and .floating == true)' <<<"$clients" >/dev/null && utility_here; then
      printf -v action 'hl.dsp.focus({ window = "address:%s" })' "$addr"
      utility_dispatch "$action"
      exit 0
    fi
    sleep 0.1
  done
  printf '%s\n' 'Utility did not reach the requested workspace; focus left unchanged.' >&2
  exit 1
fi

# -------- cache hypr state (single pass) --------
WS_ID="$(hyprctl activeworkspace -j | jq -r '.id // 0')"
CLIENTS_JSON="$(hyprctl clients -j 2>/dev/null || echo '[]')"
jq -e . >/dev/null 2>&1 <<<"$CLIENTS_JSON" || CLIENTS_JSON='[]'

# Floating truthy (bool/int/string)
FLOATING_TRUTHY_JQ='
  (.floating==true) or (.floating==1) or
  ((.floating|type=="string") and ((.floating|ascii_downcase)=="true" or (.floating|ascii_downcase)=="yes" or (.floating|ascii_downcase)=="on"))
'

# Dump candidate clients as TSV: ws_id  pid  address  floating  class  initialClass  title
# Only mapped, visible clients are considered. This is the only jq over clients.
readarray -t CANDIDATES < <(
  printf '%s' "$CLIENTS_JSON" | jq -r '
    (. // [])[]? |
    select(.mapped==true and .hidden==false) |
    [
      ( .workspace.id // 0 ),
      ( .pid           // 0 ),
      ( .address       // "" ),
      ( if ('"$FLOATING_TRUTHY_JQ"') then "1" else "0" end ),
      ( .class         // "" ),
      ( .initialClass  // "" ),
      ( .title         // "" )
    ] | @tsv
  ' 2>/dev/null
)

# -------- helpers --------
to_lc() { awk '{print tolower($0)}'; }

class_or_title_match() {
  # $1 class $2 initialClass $3 title
  local lc_c="$APP_CLASS" lc_t="$APP_TITLE"
  [[ -n "$1" && "$(printf %s "$1" | to_lc)" == "$(printf %s "$lc_c" | to_lc)" ]] && return 0
  [[ -n "$2" && "$(printf %s "$2" | to_lc)" == "$(printf %s "$lc_c" | to_lc)" ]] && return 0
  [[ -n "$3" && "$(printf %s "$3" | to_lc)" == "$(printf %s "$lc_t" | to_lc)" ]] && return 0
  return 1
}

proc_match_pid() {
  # $1 pid -> 0 if /proc name matches APP_PROC (case-insensitive)
  local pid="$1" want
  want="$(printf %s "$APP_PROC" | to_lc)"
  [[ -z "$pid" || "$pid" == "0" ]] && return 1
  if [[ -r "/proc/$pid/comm" ]]; then
    local comm
    comm="$(tr -d '\n' <"/proc/$pid/comm" 2>/dev/null || true)"
    [[ "$(printf %s "$comm" | to_lc)" == "$want" ]] && return 0
  fi
  if [[ -r "/proc/$pid/cmdline" ]]; then
    local cmd first
    cmd="$(tr '\0' ' ' <"/proc/$pid/cmdline" 2>/dev/null || true)"
    read -r first _ <<<"$cmd"
    first="${first##*/}"
    [[ "$(printf %s "$first" | to_lc)" == "$want" ]] && return 0
    printf ' %s ' "$cmd" | to_lc | grep -q " $want " && return 0
  fi
  return 1
}

close_addr() {
  local a="$1" lua_expr
  [[ -n "$a" ]] || return 0

  # Hyprland 0.55+ Lua dispatcher replacement for:
  #   hyprctl dispatch closewindow address:$a
  # close(window?) accepts a selector such as address:0x...
  printf -v lua_expr 'hl.dsp.window.close({ window = "address:%s" })' "$a"
  hyprctl dispatch "$lua_expr" >/dev/null 2>&1 || true
}

# -------- classify matches (single pass over candidates) --------
HERE_ADDRS=()
OTHER_ADDRS=()
TILED_MATCH=0

for line in "${CANDIDATES[@]}"; do
  IFS=$'\t' read -r _ws _pid _addr _floating _class _init _title <<<"$line"
  [[ -z "${_addr:-}" ]] && continue

  match=0
  if class_or_title_match "$_class" "$_init" "$_title"; then
    match=1
  elif [[ $HAS_CLASS_OR_TITLE -eq 0 && -n "$APP_PROC" ]] && proc_match_pid "$_pid"; then
    # Fallback to process name ONLY if no class/title is configured for this app
    match=1
  fi

  [[ $match -eq 0 ]] && continue

  if [[ "${_floating:-0}" != "1" ]]; then
    TILED_MATCH=1
    continue
  fi

  if [[ "${_ws}" == "${WS_ID}" ]]; then
    HERE_ADDRS+=("$_addr")
  else
    OTHER_ADDRS+=("$_addr")
  fi
done

# An opted-in utility can be manually tiled. Never control that tiled instance,
# and do not create another floating copy while it exists.
if [[ "$APP_NO_LAUNCH_IF_TILED" == "1" && $TILED_MATCH -eq 1 ]]; then
  exit 0
fi

# -------- actions --------
# 1) Close one local floating match (toggle off here)
if [[ ${#HERE_ADDRS[@]} -gt 0 ]]; then
  close_addr "${HERE_ADDRS[-1]}"
  exit 0
fi

# 2) Close all remote floating matches, then launch here
if [[ ${#OTHER_ADDRS[@]} -gt 0 ]]; then
  for a in "${OTHER_ADDRS[@]}"; do
    close_addr "$a"
  done
  # tiny gap to let compositor remove the old surfaces
  usleep() { perl -e "select(undef,undef,undef,$1)"; }
  usleep 0.05
  eval "$LAUNCH_STR" >/dev/null 2>&1 &
  exit 0
fi

# 3) Nothing active -> launch here
eval "$LAUNCH_STR" >/dev/null 2>&1 &
