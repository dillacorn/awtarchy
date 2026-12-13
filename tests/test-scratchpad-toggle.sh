#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
HYPR="${ROOT}/config/hypr/hyprland.lua"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

grep -Fq '    binds = {' "$HYPR" \
  || fail 'Hyprland config has no binds option section'
grep -Fq '        hide_special_on_workspace_change = true' "$HYPR" \
  || fail 'normal workspace changes do not hide the visible special workspace'
if grep -A10 -F '    general = {' "$HYPR" | grep -Fq 'hide_special_on_workspace_change'; then
  fail 'hide_special_on_workspace_change is incorrectly placed under general'
fi

grep -Fq 'local scratchpad_origins = {}' "$HYPR" \
  || fail 'scratchpad origin state is not kept in Hyprland Lua'
grep -Fq 'local function scratchpad_toggle_active_window()' "$HYPR" \
  || fail 'native scratchpad toggle function is missing'
grep -Fq 'local function scratchpad_move_active_to_workspace(workspace)' "$HYPR" \
  || fail 'scratchpad-aware native numbered move function is missing'
grep -Fq 'hl.get_active_window()' "$HYPR" \
  || fail 'scratchpad handling does not use the native active-window API'
grep -Fq 'workspace = "special:magic"' "$HYPR" \
  || fail 'native scratchpad toggle does not target special:magic'
grep -Fq 'follow = true' "$HYPR" \
  || fail 'scratchpad restore/send does not follow the active app when appropriate'
grep -Fq 'window.workspace.id' "$HYPR" \
  || fail 'scratchpad send does not record the prior workspace'
grep -Fq 'x = window.at.x' "$HYPR" \
  || fail 'scratchpad send does not record the prior floating position'
grep -Fq 'width = window.size.x' "$HYPR" \
  || fail 'scratchpad send does not record the prior floating size'
grep -Fq 'scratchpad_restore_geometry(window, origin)' "$HYPR" \
  || fail 'scratchpad restore does not attempt to restore saved geometry'
grep -Fq 'action = "enable", window = window' "$HYPR" \
  || fail 'floating scratchpad restore does not explicitly enable floating state'
grep -Fq 'action = "disable", window = window' "$HYPR" \
  || fail 'tiled scratchpad restore does not explicitly disable floating state'
if grep -Eq 'action = "(set|unset)", window = window' "$HYPR"; then
  fail 'scratchpad restore uses invalid set/unset toggle-action names'
fi
grep -Fq 'scratchpad_hide_if_empty()' "$HYPR" \
  || fail 'numbered moves do not close an empty visible scratchpad'
grep -Fq 'hl.bind("SUPER + CTRL + X", scratchpad_toggle_active_window, {})' "$HYPR" \
  || fail 'SUPER+CTRL+X is not bound directly to native scratchpad Lua'

if grep -Fq 'hl.dsp.exec_cmd(scratchpad_toggle_window' "$HYPR"; then
  fail 'scratchpad/window-number binds still depend on the external helper process'
fi

python3 - "$HYPR" <<'PY' || fail 'workspace-number scratchpad bindings are incomplete'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text(encoding="utf-8")

required = [
    'hl.bind("ALT + SHIFT + " .. key, function()',
    'hl.bind("SUPER + SHIFT + " .. key, function()',
    'hl.bind("SUPER + SHIFT + " .. bind[1], function()',
    'hl.bind("SUPER + ALT + SHIFT + " .. bind[1], function()',
]
for needle in required:
    if needle not in text:
        raise SystemExit(f"missing native numbered move binding: {needle}")

if text.count("scratchpad_move_active_to_workspace(workspace)") < 4:
    raise SystemExit("not all numbered move families dispatch through native scratchpad handling")
PY

printf '%s\n' 'PASS: scratchpad and numbered workspace moves use native Hyprland Lua, remember origin geometry, and hide an empty scratchpad.'

# Exercise the actual preserve-mode migrator against older stock-like configs,
# partial geometry and a custom conflicting shortcut.
python3 - "$ROOT" <<'PY'
from pathlib import Path
import subprocess
import sys
import tempfile

root = Path(sys.argv[1])
stock = root / "config/hypr/hyprland.lua"
migrator = root / "local/share/awtarchy/migrate-opencode-hyprland.py"
target = stock.read_text()
old = "".join(line for line in target.splitlines(keepends=True)
              if "opencode_float" not in line and "awtarchy-opencode-float" not in line)
old = old.replace("--hold --no-profile -- smtty -O", "--hold -- smtty -O")
old += "\n-- preserved personal preference\n"
with tempfile.TemporaryDirectory() as tmp:
    live = Path(tmp) / "live.lua"
    out = Path(tmp) / "candidate.lua"

    def migrate(source):
        live.write_text(source)
        if out.exists():
            out.unlink()
        subprocess.run([sys.executable, str(migrator), str(live), str(stock), str(out)], check=True)
        assert live.read_text() == source
        return out.read_text() if out.exists() else source

    # Preserve-mode migration restores the OpenCode geometry at the historical
    # btop anchor. The distinct Management window rules may follow it in a
    # migrated config; stock ordering between these app IDs is immaterial.
    # Compare the complete text, including all Management and personal rules.
    geometry = "".join(line for line in target.splitlines(keepends=True)
                       if line.startswith('hl.window_rule({ match = { class = "^(awtarchy-opencode-float)$"'))
    anchor = 'hl.window_rule({ match = { class = "^(btop)$" }, center = true })\n'
    assert len(geometry.splitlines()) == 3
    assert target.count(geometry) == 1 and target.count(anchor) == 1
    expected = target.replace(geometry, "", 1).replace(anchor, anchor + geometry, 1)
    expected += "\n-- preserved personal preference\n"
    assert migrate(old) == expected
    assert migrate(expected) == expected
    assert migrate(target) == target
    missing_size = next(line for line in target.splitlines(keepends=True)
                        if "awtarchy-opencode-float" in line and ", size =" in line)
    result = migrate(target.replace(missing_size, ""))
    assert missing_size in result and result.count(missing_size) == 1
    custom = old + '\nhl.bind("SUPER + O", hl.dsp.exec_cmd("custom"), {})\n'
    result = migrate(custom)
    assert 'hl.bind("SUPER + O", hl.dsp.exec_cmd("custom"), {})' in result
    assert "opencode_float" not in result
    custom_size = target.replace(missing_size, missing_size.replace("0.80", "0.60"))
    assert migrate(custom_size) == custom_size
print("PASS: preserved Hyprland OpenCode bindings, geometry, custom shortcut and idempotence.")
PY

# Verify exact IPC targeting through the real Hyprland utility helper.
fixture="$(mktemp -d)"
trap 'rm -rf -- "$fixture"' EXIT
mkdir "$fixture/bin"
cat > "$fixture/bin/hyprctl" <<'MOCK'
#!/usr/bin/env bash
case "$1" in
  activeworkspace)
    if [[ -f "$FIXTURE/workspace.json" ]]; then cat "$FIXTURE/workspace.json"; else printf '%s\n' '{"id":1}'; fi ;;
  clients) cat "$FIXTURE/clients.json" ;;
  dispatch)
    printf '%s\n' "$2" >> "$FIXTURE/actions"
    case "$2" in
      *hl.dsp.exec_cmd*) cp "$FIXTURE/new-window.json" "$FIXTURE/clients.json" ;;
      *'hl.dsp.window.close('*)
        if [[ ! -f "$FIXTURE/reject-close" ]]; then
          address="$(sed -n 's/.*address:\(0x[0-9a-fA-F]*\)".*/\1/p' <<<"$2")"
          jq --arg address "$address" 'map(select(.address != $address))' "$FIXTURE/clients.json" > "$FIXTURE/closed.json"
          mv "$FIXTURE/closed.json" "$FIXTURE/clients.json"
        fi ;;
      *'workspace = "name:work", follow = false'*)
        jq 'map(if .address == "0x22" then .workspace = {"address":"work","type":"normal","name":"Work"} | .hidden = false else . end)' "$FIXTURE/clients.json" > "$FIXTURE/moved.json"
        mv "$FIXTURE/moved.json" "$FIXTURE/clients.json" ;;
      *'workspace = 1, follow = false'*)
        if [[ ! -f "$FIXTURE/reject-move" ]]; then
          jq 'map(if .address == "0x22" then .workspace.id = 1 | .hidden = false else . end)' "$FIXTURE/clients.json" > "$FIXTURE/moved.json"
          mv "$FIXTURE/moved.json" "$FIXTURE/clients.json"
        fi ;;
    esac
    printf 'ok\n' ;;
  *) exit 1 ;;
esac
MOCK
cat > "$fixture/bin/opencode" <<'MOCK'
#!/usr/bin/env bash
[[ "$*" == "service get disabled" ]] || exit 1
[[ -f "$FIXTURE/shared-service" ]] || exit 1
cat "$FIXTURE/shared-service"
MOCK
chmod +x "$fixture/bin/hyprctl" "$fixture/bin/opencode"
export FIXTURE="$fixture"
export PATH="$fixture/bin:$PATH"
helper="$ROOT/config/hypr/scripts/launch_handler.sh"
cat > "$fixture/clients.json" <<'JSON'
[{"class":"opencode","initialClass":"opencode","address":"0x11","mapped":true,"floating":false,"hidden":false,"workspace":{"id":1}},{"class":"awtarchy-opencode-float","initialClass":"awtarchy-opencode-float","address":"0x22","mapped":true,"floating":true,"hidden":false,"workspace":{"id":1}}]
JSON
bash "$helper" awtarchy-opencode-float false
grep -Fxq 'hl.dsp.window.move({ window = "address:0x22", workspace = "special:awtarchy-opencode", follow = false })' "$fixture/actions"
jq '.[1].workspace.id = -99 | .[1].hidden = true' "$fixture/clients.json" > "$fixture/hidden.json"
mv "$fixture/hidden.json" "$fixture/clients.json"
: > "$fixture/actions"
bash "$helper" awtarchy-opencode-float false
grep -Fxq 'hl.dsp.window.move({ window = "address:0x22", workspace = 1, follow = false })' "$fixture/actions"
grep -Fxq 'hl.dsp.focus({ window = "address:0x22" })' "$fixture/actions"
if grep -Eq '0x11|close|kill' "$fixture/actions"; then
  fail 'OpenCode toggle affected an unrelated window or destroyed the live terminal'
fi
printf '%s\n' 'PASS: OpenCode Hyprland utility hides/restores the same floating terminal.'

# A new terminal that maps on another output/workspace must move to the
# captured workspace before focus, never be hidden by the initial toggle.
jq '.[1].workspace.id = 7 | .[1].hidden = false' "$fixture/clients.json" > "$fixture/new-window.json"
jq '[.[0]]' "$fixture/clients.json" > "$fixture/no-ai.json"
mv "$fixture/no-ai.json" "$fixture/clients.json"
: > "$fixture/actions"
bash "$helper" awtarchy-opencode-float 'foot --app-id awtarchy-opencode-float awtarchy ai launch --continue'
grep -Fq 'hl.dsp.exec_cmd("foot --app-id awtarchy-opencode-float awtarchy ai launch --continue", { float = true })' "$fixture/actions"
grep -Fxq 'hl.dsp.window.move({ window = "address:0x22", workspace = 1, follow = false })' "$fixture/actions"
grep -Fxq 'hl.dsp.focus({ window = "address:0x22" })' "$fixture/actions"
jq -e '.[1].workspace.id == 1 and .[1].hidden == false' "$fixture/clients.json" >/dev/null
# A rejected/no-op move must never switch focus to the remote terminal.
cp "$fixture/new-window.json" "$fixture/clients.json"
touch "$fixture/reject-move"
: > "$fixture/actions"
if bash "$helper" awtarchy-opencode-float false; then
  fail 'Unverified remote OpenCode move reported success'
fi
if grep -Fq 'hl.dsp.focus' "$fixture/actions"; then
  fail 'OpenCode focused a remote window after an unverified move'
fi
printf '%s\n' 'PASS: fresh OpenCode launch relocates before focusing; failed relocation does not focus remotely.'
rm -f "$fixture/reject-move"
# Hyprland 0.57+ named workspace IPC has no numeric id.
printf '%s\n' '{"address":"work","type":"normal","name":"Work"}' > "$fixture/workspace.json"
jq '.[1].workspace = {"address":"other","type":"normal","name":"Other"}' "$fixture/new-window.json" > "$fixture/named.json"
cp "$fixture/named.json" "$fixture/clients.json"
: > "$fixture/actions"
bash "$helper" awtarchy-opencode-float false
grep -Fxq 'hl.dsp.window.move({ window = "address:0x22", workspace = "name:work", follow = false })' "$fixture/actions"
printf '%s\n' false > "$fixture/shared-service"
: > "$fixture/actions"
bash "$helper" awtarchy-opencode-float false
grep -Fxq 'hl.dsp.window.close({ window = "address:0x22" })' "$fixture/actions"
jq -e 'length == 1 and .[0].address == "0x11"' "$fixture/clients.json" >/dev/null
# A manually tiled dedicated OpenCode client must not prevent a new float.
jq '.[1].class = "awtarchy-opencode-float" | .[1].initialClass = "awtarchy-opencode-float" | .[1].floating = false | .[1].address = "0x33"' "$fixture/named.json" > "$fixture/tiled.json"
cp "$fixture/tiled.json" "$fixture/clients.json"
jq -s '.[0] + [.[1][1] | .workspace = {"address":"work","type":"normal","name":"Work"}]' "$fixture/tiled.json" "$fixture/named.json" > "$fixture/new-window.json"
: > "$fixture/actions"
bash "$helper" awtarchy-opencode-float false
grep -Fq 'hl.dsp.exec_cmd' "$fixture/actions"
grep -Fxq 'hl.dsp.focus({ window = "address:0x22" })' "$fixture/actions"
if grep -Fq 'address:0x33' "$fixture/actions"; then fail 'Tiled OpenCode client was controlled'; fi
: > "$fixture/actions"
bash "$helper" awtarchy-opencode-float false
grep -Fxq 'hl.dsp.window.close({ window = "address:0x22" })' "$fixture/actions"
jq -e 'any(.[]; .address == "0x33" and .floating == false) and all(.[]; .address != "0x22")' "$fixture/clients.json" >/dev/null
printf '%s\n' 'PASS: tiled OpenCode clients do not block or receive floating actions.'
# Same identity and workspace, smtty title need not equal the app ID.
jq '.[1].class = "smtty-O" | .[1].initialClass = "smtty-O" | .[1].title = "bash" | .[1].workspace = {"address":"work","type":"normal","name":"Work"}' "$fixture/named.json" > "$fixture/smtty.json"
cp "$fixture/smtty.json" "$fixture/clients.json"
: > "$fixture/actions"
bash "$helper" smtty-O false
grep -Fxq 'hl.dsp.window.close({ window = "address:0x22" })' "$fixture/actions"
jq -e 'length == 1 and .[0].address == "0x11"' "$fixture/clients.json" >/dev/null
cp "$fixture/smtty.json" "$fixture/clients.json"
touch "$fixture/reject-close"
: > "$fixture/actions"
if bash "$helper" smtty-O false; then fail 'Rejected smtty close reported success'; fi
if grep -Fq 'hl.dsp.exec_cmd' "$fixture/actions"; then fail 'Duplicate launch after failed smtty close'; fi
printf '%s\n' 'PASS: named workspace placement, shared-service OpenCode close and exact smtty toggle.'
# Exact shipped helper checksum must be recognized by preserve-mode updates.
digest="$(sha256sum "$helper" | awk '{print $1}')"
grep -Fxq "$digest"$'\t''.config/hypr/scripts/launch_handler.sh' "$ROOT/local/share/awtarchy/quickshell-managed-history.sha256" || fail 'OpenCode helper stock checksum is missing'
digest="$(sha256sum "$HYPR" | awk '{print $1}')"
grep -Fxq "$digest"$'\t''.config/hypr/hyprland.lua' "$ROOT/local/share/awtarchy/quickshell-managed-history.sha256" || fail 'Hyprland stock config checksum is missing'
for digest in 76e45513e482c29a2562ef57ae90b80f71eaa523ad99c4fafdfdb1106e4d92b9 08a57410a149ba4b83f2fa8793a57ffeac8680bee53ef76d455728597415658b; do
  grep -Fxq "$digest"$'\t''.config/hypr/hyprland.lua' "$ROOT/local/share/awtarchy/quickshell-managed-history.sha256" || fail 'Historical Hyprland config checksum is missing'
done

