#!/usr/bin/env bash
set -Eeuo pipefail
IFS=$'\n\t'

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
KEYMAP="$ROOT/config/yazi/keymap.toml"
PACKAGE="$ROOT/config/yazi/package.toml"
YAZI_CONFIG="$ROOT/config/yazi/yazi.toml"
YAZI_THEME="$ROOT/config/yazi/theme.toml"
YAZI_INIT="$ROOT/config/yazi/init.lua"
YAZI_RECENT="$ROOT/config/yazi/plugins/recent-files.yazi/main.lua"
YAZI_BOOKMARKS="$ROOT/config/yazi/plugins/bookmarks.yazi/main.lua"
YAZI_PREVIEW_REFIT="$ROOT/config/yazi/plugins/preview-refit.yazi/main.lua"
YAZI_VFS="$ROOT/config/yazi/vfs.toml"
YAZI_MOUNTS="$ROOT/config/yazi/plugins/mounts.yazi/main.lua"
YAZI_GIT="$ROOT/config/yazi/plugins/git.yazi/main.lua"
YAZI_DRAG="$ROOT/config/yazi/plugins/drag.yazi/main.lua"
MIMEAPPS="$ROOT/config/mimeapps.list"
RUNTIME="$ROOT/local/share/awtarchy/awtarchy-runtime.sh"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

grep -Fq 'wl-copy -t text/uri-list' "$KEYMAP" \
  || fail 'Yazi system clipboard copy is not using wl-copy text/uri-list'
grep -Fq 'for path in %s' "$KEYMAP" \
  || fail 'Yazi system clipboard copy does not preserve multi-file selection'
if grep -Fq 'plugin clipboard' "$KEYMAP"; then
  fail 'Yazi keymap still invokes the deprecated custom clipboard plugin name'
fi
python3 - "$KEYMAP" <<'PY_KEYMAP' || fail 'Yazi manager keybindings do not preserve native g/G behavior and wraparound movement'
import sys
import tomllib

with open(sys.argv[1], "rb") as handle:
    config = tomllib.load(handle)

bindings = config.get("mgr", {}).get("prepend_keymap", [])
if not isinstance(bindings, list):
    raise SystemExit(1)

by_keys = {}
for binding in bindings:
    if not isinstance(binding, dict):
        continue
    keys = binding.get("on")
    if isinstance(keys, str):
        keys = [keys]
    if isinstance(keys, list):
        if tuple(keys) in by_keys:
            raise SystemExit(f"Duplicate Yazi manager key: {keys!r}")
        by_keys[tuple(keys)] = binding

for keys in [("g",), ("g", "B"), ("a",), ("/",), ("n",), ("N",)]:
    if keys in by_keys:
        raise SystemExit(1)

expected = {
    ("<Right>",): 'lua "AwtarchyYaziRight()"',
    ("<Left>",): 'lua "AwtarchyYaziLeft()"',
    ("<Up>",): 'lua "AwtarchyYaziArrow(-1)"',
    ("<Down>",): 'lua "AwtarchyYaziArrow(1)"',
    ("k",): 'lua "AwtarchyYaziArrow(-1)"',
    ("j",): 'lua "AwtarchyYaziArrow(1)"',
    ("g", "g"): "arrow top",
    ("G",): "arrow bot",
    ("<Enter>",): 'lua "AwtarchyYaziSmartEnter()"',
    ("b",): 'lua "AwtarchyYaziBookmarkHovered()"',
    ("B",): 'lua "AwtarchyYaziToggleBookmarks()"',
    ("r",): 'lua "AwtarchyYaziRename(false)"',
    ("R",): 'lua "AwtarchyYaziToggleRecents()"',
    ("g", "r"): 'lua "AwtarchyYaziGoRecents()"',
    ("g", "b"): 'lua "AwtarchyYaziGoBookmarks()"',
    ("g", "m"): "plugin mounts",
    ("<C-f>",): 'lua "AwtarchyYaziSearchMenu()"',
    ("<Esc>",): 'lua "AwtarchyYaziEscape()"',
    ("o",): 'lua "AwtarchyYaziOpen(false)"',
    ("O",): 'lua "AwtarchyYaziOpen(true)"',
    ("<S-Enter>",): 'lua "AwtarchyYaziOpen(true)"',
    ("d", "g"): "plugin drag",
    ("d", "p"): 'lua "AwtarchyYaziDropToParent()"',
    ("<F2>",): 'lua "AwtarchyYaziRename(false)"',
    ("q",): 'lua "AwtarchyYaziQuitOrQuickMark()"',
    ("Q",): 'lua "AwtarchyYaziToggleQuickMark()"',
    ("<C-w>",): 'lua "AwtarchyYaziCloseTab()"',
    ("<C-t>",): 'lua "AwtarchyYaziCreateCurrentTab()"',
    ("<C-1>",): "tab_switch 0",
    ("<C-2>",): "tab_switch 1",
    ("<C-3>",): "tab_switch 2",
    ("<C-4>",): "tab_switch 3",
    ("<C-5>",): "tab_switch 4",
    ("<C-6>",): "tab_switch 5",
    ("<C-7>",): "tab_switch 6",
    ("<C-8>",): "tab_switch 7",
    ("<C-9>",): "tab_switch 8",
    ("<C-a>",): "toggle_all",
    ("i",): "spot",
    ("<Space>",): 'lua "AwtarchyYaziSpace()"',
    ("<C-Space>",): "toggle",
    ("<S-Up>",): 'lua "AwtarchyYaziShiftArrow(-1)"',
    ("<S-Down>",): 'lua "AwtarchyYaziShiftArrow(1)"',
    ("<Delete>",): 'lua "AwtarchyYaziRemoveMenu()"',
    ("d", "d"): 'lua "AwtarchyYaziRemoveMenu()"',
    ("y",): 'lua "AwtarchyYaziYank()"',
    ("D",): 'lua "AwtarchyYaziPermanentDelete()"',
    ("<C-x>",): "yank --cut",
    ("<C-v>",): "paste",
    ("c", "z"): 'lua "AwtarchyYaziCompressSelection()"',
    ("e", "h"): 'lua "AwtarchyYaziExtractZipHere()"',
    ("e", "f"): 'lua "AwtarchyYaziExtractZipFolder()"',
    ("t", "e"): 'shell --orphan -- "$HOME/.config/awtarchy/scripts/default_terminal.sh" -- bash',
    ("t", "n"): 'lua "AwtarchyYaziOpenHoveredTab()"',
    ("t", "t"): 'lua "AwtarchyYaziCreateCurrentTab()"',
    ("t", "g"): 'lua "AwtarchyYaziGoTabGroups()"',
    ("t", "s"): 'lua "AwtarchyYaziSaveTabGroup()"',
    ("t", "p"): 'lua "AwtarchyYaziToggleTabPin()"',
    ("t", "r"): 'lua "AwtarchyYaziRenameTab()"',
    ("T",): 'lua "AwtarchyYaziToggleTabGroups()"',
    ("g", "q"): 'lua "AwtarchyYaziGoQuickMark()"',
    ("g", "Q"): 'lua "AwtarchyYaziConfirmQuit(true)"',
    ("m", "t"): 'lua "AwtarchyYaziToggleTimeFormat()"',
    ("m", "v"): 'lua "AwtarchyYaziTogglePreview()"',
    ("m", "x"): 'lua "AwtarchyYaziTogglePreviewMax()"',
    ("m", "c"): 'lua "AwtarchyYaziSelectPreviewText()"',
    ("?",): "help",
}
for keys, run in expected.items():
    if by_keys.get(keys, {}).get("run") != run:
        raise SystemExit(1)

ctrl_copy = by_keys.get(("<C-c>",), {}).get("run")
if (
    not isinstance(ctrl_copy, list)
    or "yank" not in ctrl_copy
    or not any("wl-copy -t text/uri-list" in action for action in ctrl_copy if isinstance(action, str))
):
    raise SystemExit(1)

if by_keys.get(("<C-a>",), {}).get("desc") != "Select all / invert selection":
    raise SystemExit(1)
if by_keys.get(("i",), {}).get("desc") != "Toggle file information":
    raise SystemExit(1)
spot = config.get("spot", {}).get("prepend_keymap", [])
if not any(
    isinstance(binding, dict)
    and binding.get("on") == ["i"]
    and binding.get("run") == "close"
    for binding in spot
):
    raise SystemExit(1)
if by_keys.get(("m", "t"), {}).get("desc") != "Toggle modified time 24h/12h":
    raise SystemExit(1)
if by_keys.get(("b",), {}).get("desc") != "Bookmark/unbookmark highlighted item":
    raise SystemExit(1)
if by_keys.get(("B",), {}).get("desc") != "Toggle bookmarks / previous directory":
    raise SystemExit(1)
if by_keys.get(("r",), {}).get("desc") != "Rename":
    raise SystemExit(1)
if by_keys.get(("R",), {}).get("desc") != "Toggle recently opened / previous directory":
    raise SystemExit(1)

# Rename input must restore mouse capture regardless of Insert/Normal mode.
input_bindings = config.get("input", {}).get("prepend_keymap", [])
input_by_keys = {
    tuple(binding["on"]): binding["run"]
    for binding in input_bindings
    if isinstance(binding, dict) and isinstance(binding.get("on"), list)
}
expected_input = {
    ("<Esc>",): ['app:lua "AwtarchyYaziRenameRestoreMouse()"', "close"],
    ("<Enter>",): ['app:lua "AwtarchyYaziRenameRestoreMouse()"', "close --submit"],
    ("<C-[>",): ['app:lua "AwtarchyYaziRenameRestoreMouse()"', "escape"],
    ("<C-a>",): ["insert", "move eol", "visual", "move bol"],
    ("<Backspace>",): ["backspace", "delete --insert", "insert"],
    ("<Delete>",): ["backspace --under", "delete --insert", "insert"],
    ("<C-z>",): ["escape", "undo", "insert --append"],
    ("<Left>",): ["insert", "move -1"],
    ("<Right>",): ["insert", "move 1"],
    ("<C-Left>",): ["insert", "backward lean"],
    ("<C-Right>",): ["insert", "forward lean --end-of-word"],
    ("<Home>",): ["insert", "move bol"],
    ("<End>",): ["insert", "move eol"],
    ("<S-Left>",): ["visual", "move -1"],
    ("<S-Right>",): ["visual", "move 1"],
    ("<C-S-Left>",): ["visual", "backward lean"],
    ("<C-S-Right>",): ["move 1", "visual", "forward lean --end-of-word"],
    ("<C-c>",): ["yank", "insert"],
    ("<C-v>",): ["paste", "insert"],
}
for keys, run in expected_input.items():
    if input_by_keys.get(keys) != run:
        raise SystemExit(f"Broken rename input binding {keys}: {input_by_keys.get(keys)!r}")
for key in ("<C-S-Left>", "<C-S-Right>"):
    assert "move bol" not in input_by_keys[(key,)]
    assert "move eol" not in input_by_keys[(key,)]

# Input Ctrl+Z must not affect manager-level file operations.
if ("<C-z>",) in by_keys:
    raise SystemExit("Ctrl+Z text undo unexpectedly bound in manager layer")
for key in ("<Left>", "<Right>", "<C-Left>", "<C-Right>", "<Home>", "<End>"):
    if input_by_keys[(key,)][0] != "insert":
        raise SystemExit(f"Unmodified cursor movement does not cancel selection: {key}")

if by_keys.get(("t", "e"), {}).get("desc") != "Open terminal here":
    raise SystemExit(1)
PY_KEYMAP
grep -Fq 'desc = "Go to recently opened folder"' "$KEYMAP" \
  || fail 'Yazi g r help does not describe the virtual recent-files folder'

grep -Fq 'desc = "Drag selected file(s) out"' "$KEYMAP" \
  || fail 'Yazi d g outbound drag binding is not documented'
grep -Fq 'desc = "Copy files + system clipboard"' "$KEYMAP" \
  || fail 'Yazi Ctrl+C system-clipboard copy binding is not documented'
grep -Fq 'on = ["<C-Space>"]' "$KEYMAP" \
  || fail 'Yazi Ctrl+Space individual-selection binding is missing'
grep -Fq 'on = ["<S-Up>"]' "$KEYMAP" \
  || fail 'Yazi Shift+Up range-selection binding is missing'
grep -Fq 'on = ["<S-Down>"]' "$KEYMAP" \
  || fail 'Yazi Shift+Down range-selection binding is missing'
grep -Fq 'AwtarchyYaziQuitOrQuickMark()' "$KEYMAP" \
  || fail 'Yazi q quit or Quick Mark chooser is missing'
grep -Fq 'AwtarchyYaziConfirmQuit(true)' "$KEYMAP" \
  || fail 'Yazi g Q quit-without-cwd confirmation binding is missing'
grep -Fq 'AwtarchyYaziCloseTab()' "$KEYMAP" \
  || fail 'Yazi Ctrl+W tab-close replacement is missing'
python3 - "$YAZI_INIT" <<'PY_TAB_NAME' || fail 'Yazi Ctrl+T tab naming helper does not preserve automatic tab names'
import re
import sys

text = open(sys.argv[1], encoding="utf-8").read()
match = re.search(r"(?ms)^function AwtarchyYaziCreateCurrentTab\(\).*?^end", text)
if not match:
    raise SystemExit("Missing current-folder tab creation helper")
body = match.group(0)
if 'ya.emit("tab_create", { tostring(current.cwd), raw = true })' not in body:
    raise SystemExit("New tabs must be created from an explicit current-folder target")
if any(forbidden in body for forbidden in ('tab_rename', 'pref.name', 'os.execute', 'Command(')):
    raise SystemExit("Tab naming helper must not rename existing tabs or invoke a process")
PY_TAB_NAME
if ! grep -Fq '[confirm]' "$KEYMAP" \
  || ! grep -Fq '{ on = ["<Space>"], run = "close --submit", desc = "Confirm" }' "$KEYMAP"; then
  fail 'Yazi quit confirmation does not accept Space'
fi
grep -Fq 'desc = "Cut selected files"' "$KEYMAP" \
  || fail 'Yazi Ctrl+X cut binding is not documented'
grep -Fq 'desc = "Paste copied/cut files"' "$KEYMAP" \
  || fail 'Yazi Ctrl+V paste binding is not documented'
grep -Fq 'on = ["<F2>"]' "$KEYMAP" \
  || fail 'Yazi F2 rename binding is missing'
grep -Fq 'step < 0 and "prev" or "next"' "$YAZI_INIT" \
  || fail 'Yazi Up/Down wrapper no longer uses native wraparound prev/next'
grep -Fq 'ya.emit("arrow", { direction })' "$YAZI_INIT" \
  || fail 'Yazi Up/Down wrapper no longer dispatches native wraparound direction'
if grep -Fq 'XYenon/clipboard' "$PACKAGE"; then
  fail 'Yazi package lock still installs the deprecated clipboard plugin'
fi

if grep -Eq '^[[:space:]]*#' "$YAZI_INIT"; then
  fail 'Yazi init.lua contains shell-style hash comments instead of Lua comments'
fi
if command -v luac >/dev/null 2>&1; then
  luac -p "$YAZI_INIT" || fail 'Yazi init.lua does not parse as Lua'
  luac -p "$YAZI_RECENT" || fail 'Yazi recent-files plugin does not parse as Lua'
  luac -p "$YAZI_BOOKMARKS" || fail 'Yazi bookmarks plugin does not parse as Lua'
  luac -p "$ROOT/config/yazi/plugins/tab-workspaces.yazi/main.lua" || fail 'Yazi tab workspaces plugin does not parse as Lua'
  luac -p "$YAZI_PREVIEW_REFIT" || fail 'Yazi preview-refit plugin does not parse as Lua'
  luac -p "$YAZI_MOUNTS" || fail 'Yazi mounts plugin does not parse as Lua'
  luac -p "$YAZI_GIT" || fail 'Yazi git plugin does not parse as Lua'
elif command -v luac5.4 >/dev/null 2>&1; then
  luac5.4 -p "$YAZI_INIT" || fail 'Yazi init.lua does not parse as Lua'
  luac5.4 -p "$YAZI_RECENT" || fail 'Yazi recent-files plugin does not parse as Lua'
  luac5.4 -p "$YAZI_BOOKMARKS" || fail 'Yazi bookmarks plugin does not parse as Lua'
  luac5.4 -p "$ROOT/config/yazi/plugins/tab-workspaces.yazi/main.lua" || fail 'Yazi tab workspaces plugin does not parse as Lua'
  luac5.4 -p "$YAZI_PREVIEW_REFIT" || fail 'Yazi preview-refit plugin does not parse as Lua'
  luac5.4 -p "$YAZI_MOUNTS" || fail 'Yazi mounts plugin does not parse as Lua'
  luac5.4 -p "$YAZI_GIT" || fail 'Yazi git plugin does not parse as Lua'
else
  fail 'No Lua compiler is available to validate Yazi Lua'
fi
grep -Fq 'function Linemode:size_and_mtime()' "$YAZI_INIT" \
  || fail 'Yazi combined size/date linemode is not defined'
grep -Fq 'require("recent-files")' "$YAZI_INIT" \
  || fail 'Yazi init does not load the managed recent-files plugin'
grep -Fq 'require("recent-files"):setup()' "$YAZI_INIT" \
  || fail 'Yazi recent-files DDS state is not initialized at startup'
grep -Fq 'tostring(file.url)' "$YAZI_INIT" \
  || fail 'Yazi recents are not recorded from the File.url API'
grep -Fq 'require("bookmarks"):setup()' "$YAZI_INIT" \
  || fail 'Yazi bookmarks DDS state is not initialized at startup'
grep -Fq 'require("git"):setup { order = 1500 }' "$YAZI_INIT" \
  || fail 'Yazi git status signs are not attached to the linemode'
grep -Fq 'function AwtarchyYaziSearchMenu()' "$YAZI_INIT" \
  || fail 'Yazi recursive search menu is missing'
grep -Fq 'ya.emit("search", { via = "fd" })' "$YAZI_INIT" \
  || fail 'Yazi recursive filename search does not use native fd search'
grep -Fq 'ya.emit("search", { via = "rg" })' "$YAZI_INIT" \
  || fail 'Yazi recursive content search does not use native rg search'
grep -Fq '{ on = "n", desc = "Name search" }' "$YAZI_INIT" \
  || fail 'Yazi recursive search chooser label is too verbose or changed'
grep -Fq '{ on = "c", desc = "Content search" }' "$YAZI_INIT" \
  || fail 'Yazi content search chooser label is too verbose or changed'
grep -Fq 'function AwtarchyYaziApplyFolderSort()' "$YAZI_INIT" \
  || fail 'Yazi File Explorer-like folder sort helper is missing'
grep -Fq 'cwd == home .. "/Downloads"' "$YAZI_INIT" \
  || fail 'Yazi Downloads-specific sort rule is missing'
grep -Fq 'ya.emit("sort", { "mtime", reverse = true, dir_first = true })' "$YAZI_INIT" \
  || fail 'Yazi Downloads does not default to newest modified files first'
grep -Fq 'ya.emit("sort", { "natural", reverse = false, dir_first = true })' "$YAZI_INIT" \
  || fail 'Yazi ordinary folders do not return to natural folders-first sorting'
grep -Fq 'function AwtarchyYaziToggleBookmarks()' "$YAZI_INIT" \
  || fail 'Yazi one-key bookmarks toggle helper is missing'
grep -Fq 'function AwtarchyYaziToggleRecents()' "$YAZI_INIT" \
  || fail 'Yazi one-key recents toggle helper is missing'
grep -Fq 'local tab_key = tostring(cx.active.id.value)' "$YAZI_INIT" \
  || fail 'Yazi collection return targets are not scoped per tab'
grep -Fq 'state[kind] = tostring(cx.active.current.cwd)' "$YAZI_INIT" \
  || fail 'Yazi collection toggles do not remember the exact source directory'
grep -Fq 'ya.emit("cd", { Url(target), raw = true })' "$YAZI_INIT" \
  || fail 'Yazi collection toggles do not return to the remembered source directory'
grep -Fq 'function AwtarchyYaziBookmarkHovered()' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item bookmark helper is missing'
grep -Fq 'AwtarchyYaziBookmarkTarget(tostring(hovered.url), hovered.cha.is_dir)' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item bookmarking does not target the hovered file or folder'
grep -Fq 'AwtarchyYaziBookmarkTarget(tostring(cx.active.current.cwd), true)' "$YAZI_INIT" \
  || fail 'Yazi blank-space context menu cannot bookmark the current directory'
grep -Fq '/collections/Bookmarks' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmarks do not materialize into a real local collection folder'
grep -Fq 'fs.create("dir_all", Url(root))' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmarks do not create the real collection folder'
grep -Fq '.awtarchy-target' "$YAZI_BOOKMARKS" \
  || fail 'Yazi directory bookmark markers do not retain their real target'
if grep -Fq 'function M:provide(' "$YAZI_BOOKMARKS"; then
  fail 'Yazi bookmarks still depend on a custom VFS provider'
fi
grep -Fq 'ya.emit("cd", { Url(collection_dir()), raw = true })' "$YAZI_BOOKMARKS" \
  || fail 'Yazi g b does not enter the real bookmark folder'
grep -Fq 'function AwtarchyYaziOpenHoveredTab()' "$YAZI_INIT" \
  || fail 'Yazi keyboard open-folder-in-new-tab helper is missing'
grep -Fq '{ label = "Open in new tab", action = "open_new_tab" }' "$YAZI_INIT" \
  || fail 'Yazi directory context menu lacks new-tab opening'
grep -Fq 'function AwtarchyYaziTogglePreview()' "$YAZI_INIT" \
  || fail 'Yazi preview pane toggle is missing'
grep -Fq 'function AwtarchyYaziTogglePreviewMax()' "$YAZI_INIT" \
  || fail 'Yazi preview maximize toggle is missing'
grep -Fq 'AwtarchyYaziPreviewButton = {' "$YAZI_INIT" \
  || fail 'Yazi preview pane lacks the clickable maximize/restore button'
grep -Fq 'AwtarchyYaziPreviewToggleButton = {' "$YAZI_INIT" \
  || fail 'Yazi current pane lacks the clickable preview visibility toggle'
grep -Fq 'local label = visible and " 󰞔 [m v] " or " 󰞓 [m v] "' "$YAZI_INIT" \
  || fail 'Yazi preview visibility toggle no longer teaches the m v shortcut'
grep -Fq 'x = area.x + area.w - preview_toggle_width' "$YAZI_INIT" \
  || fail 'Yazi preview visibility toggle is not at the current-pane right edge'
grep -Fq 'local label = AwtarchyYaziPreviewMaximized and " 󰘕 [m x] " or " 󰹶 [m x] "' "$YAZI_INIT" \
  || fail 'Yazi preview button no longer teaches the m x shortcut'
grep -Fq 'w = preview_button_width' "$YAZI_INIT" \
  || fail 'Yazi preview button does not reserve its widened shortcut click target'
grep -Fq 'h = area.h - 1' "$YAZI_INIT" \
  || fail 'Yazi preview control does not reserve a non-overlapping bottom row'
grep -Fq 'AwtarchyYaziTogglePreviewMax()' "$YAZI_INIT" \
  || fail 'Yazi preview button is not wired to the maximize/restore action'
grep -Fq 'function AwtarchyYaziEscape()' "$YAZI_INIT" \
  || fail 'Yazi conditional Esc preview restore is missing'
grep -Fq 'ya.emit("escape", {})' "$YAZI_INIT" \
  || fail 'Yazi Esc no longer falls through to native manager escape'
grep -Fq 'function Header:cwd()' "$YAZI_INIT" \
  || fail 'Yazi clickable breadcrumb renderer is missing'
grep -Fq 'AwtarchyYaziBreadcrumbTarget' "$YAZI_INIT" \
  || fail 'Yazi breadcrumb forward trail state is missing'
grep -Fq 'local segments = AwtarchyYaziBreadcrumbSegments(cwd) or {}' "$YAZI_INIT" \
  || fail 'Yazi breadcrumb click handling does not recompute live hit regions'
grep -Fq 'ui.Style():dim()' "$YAZI_INIT" \
  || fail 'Yazi breadcrumb forward trail is not visually dimmed'
grep -Fq 'function Status:task_summary()' "$YAZI_INIT" \
  || fail 'Yazi task summary status is missing'
grep -Fq 'ya.emit("tasks:show", {})' "$YAZI_INIT" \
  || fail 'Yazi active task status is not clickable'
grep -Fq 'action = "bulk_rename"' "$YAZI_INIT" \
  || fail 'Yazi multi-selection context menu lacks bulk rename'
grep -Fq 'function AwtarchyYaziRename(hovered_only)' "$YAZI_INIT" \
  || fail 'Yazi native rename selection entrypoint missing'
grep -Fq 'function AwtarchyYaziRenameRestoreMouse()' "$YAZI_INIT" \
  || fail 'Yazi rename mouse-capture restoration missing'
grep -Fq '"\27[?1000l\27[?1002l\27[?1015l\27[?1006l"' "$YAZI_INIT" \
  || fail 'Yazi rename does not temporarily release native mouse capture'
grep -Fq '"\27[?1000h\27[?1002h\27[?1015h\27[?1006h"' "$YAZI_INIT" \
  || fail 'Yazi rename does not restore Yazi mouse tracking modes'
grep -Fq 'AwtarchyYaziRename(true)' "$YAZI_INIT" \
  || fail 'Yazi context menu does not use native single-file rename wrapper'
grep -Fq 'if not hovered_only and #cx.active.selected > 0 then' "$YAZI_INIT" \
  || fail 'Yazi bulk rename must not release terminal mouse capture'
grep -Fq 'local function AwtarchyYaziOpenFiles(interactive, hovered_only)' "$YAZI_INIT" \
  || fail 'Yazi central file-open recorder is missing'
grep -Fq 'if file and not file.cha.is_dir then' "$YAZI_INIT" \
  || fail 'Yazi recent history does not exclude hovered directories'
grep -Fq 'if not file.cha.is_dir then' "$YAZI_INIT" \
  || fail 'Yazi recent history does not exclude selected directories'
grep -Fq 'AwtarchyYaziPluginArgs("record", recent)' "$YAZI_INIT" \
  || fail 'Yazi opened files are not routed through the recent-files plugin argument payload'
grep -Fq 'function AwtarchyYaziSmartEnter()' "$YAZI_INIT" \
  || fail 'Yazi smart Enter helper is missing'
grep -Fq 'if hovered and hovered.cha.is_dir then' "$YAZI_INIT" \
  || fail 'Yazi smart Enter no longer distinguishes directories from files'
grep -Fq 'AwtarchyYaziOpenFiles(false, false)' "$YAZI_INIT" \
  || fail 'Yazi smart Enter does not record and open files'
grep -Fq 'function AwtarchyYaziShiftArrow(step)' "$YAZI_INIT" \
  || fail 'Yazi Shift+Arrow range-selection helper is missing'
grep -Fq 'local AwtarchyYaziRangePreview = nil' "$YAZI_INIT" \
  || fail 'Yazi Shift+Arrow lacks a transient preview distinct from native selection'
grep -Fq 'function AwtarchyYaziSpace()' "$YAZI_INIT" \
  || fail 'Yazi Space does not confirm Shift range and preserve normal toggle behavior'
grep -Fq 'if AwtarchyYaziRangeDiscard() then return end' "$YAZI_INIT" \
  || fail 'Yazi Esc does not cancel transient range without changing selected files'
grep -Fq 'function AwtarchyYaziArrow(step)' "$YAZI_INIT" \
  || fail 'Yazi plain-arrow range commit helper is missing'
grep -Fq 'ya.emit("escape", { visual = true })' "$YAZI_INIT" \
  || fail 'Yazi Space no longer commits the previewed Shift+Arrow range through native visual mode'
grep -Fq 'function AwtarchyYaziConfirmQuit(no_cwd_file)' "$YAZI_INIT" \
  || fail 'Yazi quit confirmation helper is missing'
grep -Fq 'function AwtarchyYaziCloseTab()' "$YAZI_INIT" \
  || fail 'Yazi tab-close helper is missing'
grep -Fq 'if #cx.tabs <= 1 then' "$YAZI_INIT" \
  || fail 'Yazi Ctrl+W does not distinguish tab close from last-tab quit'
grep -Fq 'function Tabs:drag(event)' "$YAZI_INIT" \
  || fail 'Yazi tab bar does not accept native mouse drag events'
grep -Fq 'function AwtarchyYaziMoveActiveTabTo(current, target)' "$YAZI_INIT" \
  || fail 'Yazi live tab drag reorder helper is missing'
grep -Fq 'function AwtarchyYaziTabMidpoint' "$YAZI_INIT" \
  || fail 'Yazi live tab drag has no neighboring tab midpoint geometry'
grep -Fq 'AwtarchyYaziMoveActiveTabTo(drag.target, target)' "$YAZI_INIT" \
  || fail 'Yazi tab positions only update on Mouse1 release instead of live movement'
grep -Fq 'for _ = 1, math.abs(target - current) do' "$YAZI_INIT" \
  || fail 'Yazi tab drag does not shift across intervening tabs'
grep -Fq 'ya.emit("tab_swap", { step })' "$YAZI_INIT" \
  || fail 'Yazi tab drag does not use native tab_swap'
grep -Fq 'if event.is_middle or event.is_right then' "$YAZI_INIT" \
  || fail 'Yazi middle-click pin/right-click rename tab routing is missing'
grep -Fq 'local action = event.is_middle and "pin" or "rename-tab"' "$YAZI_INIT" \
  || fail 'Yazi tab mouse buttons do not map to pin and rename'
grep -Fq 'AwtarchyYaziPluginArgs(action, { tostring(tab.id.value) })' "$YAZI_INIT" \
  || fail 'Yazi hovered tab actions do not preserve the stable native ID'
# WGDot parity: pin styling remains monochrome and tab geometry includes the icon.
grep -Fq 'AwtarchyYaziPinnedTabIds[tostring(tab.id.value)] and " 󰐃 " or " "' "$YAZI_INIT" \
  || fail 'Yazi pin glyph is not using the monochrome Nerd Font at the stable native tab ID'
grep -Fq 'local available = max_width - ui.width(prefix) - ui.width(suffix)' "$YAZI_INIT" \
  || fail 'Yazi pin width is not reserved before truncating tab names'
grep -Fq 'function Tabs.height()' "$YAZI_INIT" \
  || fail 'Yazi pinned single-tab bar is not visible'
grep -Fq 'local name = AwtarchyYaziTabLabel(index, max)' "$YAZI_INIT" \
  || fail 'Yazi live-drag tab hitboxes do not account for rendered pin width'
if grep -Fq '📌' "$YAZI_INIT"; then
  fail 'Yazi tab pins must never use color emoji'
fi
python3 - "$YAZI_INIT" <<'PY_TAB_CLICK' || fail 'Middle/right-click tab actions must not change focus'
import sys
source = open(sys.argv[1], encoding="utf-8").read()
start = source.index("function Tabs:click(event, up)")
end = source.index("local function AwtarchyYaziTabMidpoint", start)
mouse = source[start:end]
buttons = mouse.split("if event.is_middle or event.is_right then", 1)[1].split("elseif not event.is_left then", 1)[0]
if 'ya.emit("tab_switch"' in buttons or 'ya.emit("tab_rename"' in buttons:
    raise SystemExit("Middle/right-click must not switch focus or bypass the stable-ID plugin")
if 'local action = event.is_middle and "pin" or "rename-tab"' not in buttons:
    raise SystemExit("Middle/right-click action mapping changed")
if 'AwtarchyYaziPluginArgs(action, { tostring(tab.id.value) })' not in buttons:
    raise SystemExit("Mouse tab action did not forward hovered native ID")
PY_TAB_CLICK
grep -Fq 'title = "Quit Yazi?"' "$YAZI_INIT" \
  || fail 'Yazi quit confirmation prompt is missing'
grep -Fq 'Yes: Y / Enter / Space' "$YAZI_INIT" \
  || fail 'Yazi quit confirmation does not document affirmative keys'
grep -Fq 'No:  N / Esc' "$YAZI_INIT" \
  || fail 'Yazi quit confirmation does not document cancel keys'
grep -Fq 'ya.emit("quit", { no_cwd_file = no_cwd_file == true })' "$YAZI_INIT" \
  || fail 'Yazi quit confirmation does not preserve q/Q cwd-file semantics'
grep -Fq 'AwtarchyYaziContextMenu = {' "$YAZI_INIT" \
  || fail 'Yazi mouse context action state is missing'
grep -Fq 'Modal:children_add(AwtarchyYaziContextMenu, 20)' "$YAZI_INIT" \
  || fail 'Yazi custom context menu is not registered as a Modal child'
grep -Fq 'function AwtarchyYaziContextMenu:click(event, up)' "$YAZI_INIT" \
  || fail 'Yazi custom context menu has no direct click handler'
grep -Fq 'local row = event.y - self._list_area.y + 1' "$YAZI_INIT" \
  || fail 'Yazi custom context menu does not use the proven direct row hit test'
grep -Fq 'local action = self:actions()[row]' "$YAZI_INIT" \
  || fail 'Yazi custom context menu does not map rows directly to actions'
grep -Fq 'self:run(action.action)' "$YAZI_INIT" \
  || fail 'Yazi custom context menu does not directly dispatch clicked actions'
if grep -Fq 'function AwtarchyYaziContextMenu:footer()' "$YAZI_INIT"; then
  fail 'Yazi custom context menu still renders the clipping-prone shortcut footer'
fi
grep -Fq 'local width = math.min(56, area.w)' "$YAZI_INIT" \
  || fail 'Yazi custom context menu does not keep the proven stable width'
grep -Fq 'local height = math.min(#actions + 2, area.h)' "$YAZI_INIT" \
  || fail 'Yazi custom context menu does not size only for actions and its border'
python3 - "$YAZI_INIT" <<'PY_CONTEXT_ACTIONS' || fail 'Yazi context menu still renders redundant shortcut metadata'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text()
start = text.index("function AwtarchyYaziContextMenu:redraw()")
end = text.index("function AwtarchyYaziContextMenu:run(action)", start)
if "action.shortcut" in text[start:end]:
    raise SystemExit(1)
PY_CONTEXT_ACTIONS
grep -Fq ':title(ui.Line(self:title()):align(ui.Align.CENTER))' "$YAZI_INIT" \
  || fail 'Yazi custom context menu does not keep the proven centered title'
grep -Fq 'function AwtarchyYaziContextMenu:move(event)' "$YAZI_INIT" \
  || fail 'Yazi custom context menu does not support hover highlighting'
grep -Fq 'function Root:move(event)' "$YAZI_INIT" \
  || fail 'Yazi Root does not forward mouse movement to the open custom menu'
if grep -Fq 'local AwtarchyYaziDefaultRootClick = Root.click' "$YAZI_INIT" \
  || grep -Fq 'function Root:click(event, up)' "$YAZI_INIT"; then
  fail 'Yazi custom context menu must rely on upstream Root click routing'
fi
if grep -Fq 'function Root:redraw()' "$YAZI_INIT" \
  || grep -Fq 'function Root:layout()' "$YAZI_INIT" \
  || grep -Fq 'function Root:reflow()' "$YAZI_INIT"; then
  fail 'Yazi custom context menu must not replace Root drawing or layout'
fi
if grep -Fq 'AwtarchyYaziPluginArgs("show", values)' "$YAZI_INIT"; then
  fail 'Yazi custom context menu must not depend on the async Which chooser'
fi
grep -Fq 'on = ["c", "z"]' "$KEYMAP" \
  || fail 'Yazi Help no longer exposes the c z ZIP binding'
grep -Fq 'on = ["d", "d"]' "$KEYMAP" \
  || fail 'Yazi Help no longer exposes the d d trash binding'
grep -Fq '{ label = "Rename", action = "rename" }' "$YAZI_INIT" \
  || fail 'Yazi item context menu lacks Rename'
grep -Fq '{ label = "Open PCManFM-Qt here", action = "file_manager_here" }' "$YAZI_INIT" \
  || fail 'Yazi context menu lacks Open PCManFM-Qt here'
grep -Fq '{ label = "Help", action = "help" }' "$YAZI_INIT" \
  || fail 'Yazi context menu lacks Help'
grep -Fq 'ya.emit("shell", { "pcmanfm-qt .", orphan = true })' "$YAZI_INIT" \
  || fail 'Yazi PCManFM-Qt context action does not open the current directory'
grep -Fq 'ya.emit("help", {})' "$YAZI_INIT" \
  || fail 'Yazi context Help action does not open native Help'
grep -Fq 'function Root:scroll(event, step)' "$YAZI_INIT" \
  || fail 'Yazi lacks layer-aware mouse-wheel routing'
grep -Fq 'ya.emit("help:arrow", { step })' "$YAZI_INIT" \
  || fail 'Yazi mouse wheel does not scroll native Help'
grep -Fq 'label = "Bookmark / unbookmark"' "$YAZI_INIT" \
  || fail 'Yazi folder context actions do not expose bookmark toggle behavior'
grep -Fq 'ya.emit("create", { dir = true })' "$YAZI_INIT" \
  || fail 'Yazi New folder does not use the stable native create dir flag'
if grep -Fq 'ya.sync(' "$YAZI_INIT"; then
  fail 'Yazi init.lua still uses plugin-only ya.sync'
fi
grep -Fq 'local function AwtarchyYaziArchiveSnapshot()' "$YAZI_INIT" \
  || fail 'Yazi archive snapshot helper is not plain synchronous init.lua code'
python3 - "$YAZI_INIT" <<'PY_RUNTIME_BOUNDARY' || fail 'Yazi archive snapshot is not captured before async work'
from pathlib import Path
import sys

text = Path(sys.argv[1]).read_text()
start = text.index("function AwtarchyYaziCompressSelection()")
end = text.index("function AwtarchyYaziExtractZipHere()", start)
block = text[start:end]
if block.index("local snapshot = AwtarchyYaziArchiveSnapshot()") > block.index("ya.async(function()"):
    raise SystemExit(1)
PY_RUNTIME_BOUNDARY
grep -Fq 'local function AwtarchyYaziPluginHex(value)' "$YAZI_INIT" \
  || fail 'Yazi plugin argument encoder is missing'
grep -Fq 'AwtarchyYaziPluginArgs("record", recent)' "$YAZI_INIT" \
  || fail 'Yazi recents do not pass opened file paths through the plugin argument payload'
grep -Fq 'function AwtarchyYaziBookmarkHovered()' "$YAZI_INIT" \
  || fail 'Yazi Shift+B highlighted-item bookmark helper is missing'
grep -Fq 'AwtarchyYaziBookmarkTarget(tostring(hovered.url), hovered.cha.is_dir)' "$YAZI_INIT" \
  || fail 'Yazi context menu cannot bookmark a precise hovered file/folder'
grep -Fq 'local function decode_arg(value)' "$YAZI_RECENT" \
  || fail 'Yazi recents cannot decode managed path arguments'
grep -Fq 'paths[#paths + 1] = decode_arg(job.args[i])' "$YAZI_RECENT" \
  || fail 'Yazi recents do not decode recorded file paths'
grep -Fq 'local path = job.args[3] and decode_arg(job.args[3]) or decode_arg(job.args[2])' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmarks do not decode typed managed path arguments'
grep -Fq 'local kind, path = value:match("^([DFU])\t(.*)$")' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmarks do not preserve legacy untyped entries without filesystem I/O'
if awk '/local function parse_entry\(value\)/,/^end$/' "$YAZI_BOOKMARKS" | grep -Fq 'fs.cha('; then
  fail 'Yazi bookmark parser performs yielding filesystem I/O inside synchronized state callbacks'
fi

grep -Fq 'function AwtarchyYaziCompressSelection()' "$YAZI_INIT" \
  || fail 'Yazi ZIP compression helper is missing'
grep -Fq 'function AwtarchyYaziExtractZipHere()' "$YAZI_INIT" \
  || fail 'Yazi extract-here helper is missing'
grep -Fq 'function AwtarchyYaziExtractZipFolder()' "$YAZI_INIT" \
  || fail 'Yazi extract-to-folder helper is missing'
grep -Fq 'Compress to ZIP...' "$YAZI_INIT" \
  || fail 'Yazi context menu does not expose ZIP compression'
grep -Fq 'Extract here' "$YAZI_INIT" \
  || fail 'Yazi context menu does not expose extract-here'
grep -Fq 'Extract to folder' "$YAZI_INIT" \
  || fail 'Yazi context menu does not expose extract-to-folder'
grep -Fq '7zz' "$YAZI_INIT" \
  || fail 'Yazi archive helper does not support the upstream 7zz command name'
grep -Fq '7z' "$YAZI_INIT" \
  || fail 'Yazi archive helper does not support the Arch 7z command name'
grep -Fq 'string.format("%s (%d).zip", stem, index)' "$YAZI_INIT" \
  || fail 'Yazi ZIP creation does not protect existing archive names'
grep -Fq '"-aou"' "$YAZI_INIT" \
  || fail 'Yazi extract-here does not auto-rename colliding files'
if ! grep -Fq '"Terminal Apps:' "$RUNTIME" \
  || ! grep -Fq ' 7zip ' "$RUNTIME"; then
  fail 'Awtarchy does not install 7zip for Yazi archive actions'
fi
# This assertion intentionally searches for the literal managed $HOME path.
# shellcheck disable=SC2016
grep -Fq '"$HOME/.config/awtarchy/scripts/default_terminal.sh" -- bash' "$YAZI_INIT" \
  || fail 'Yazi Terminal here does not use Awtarchy default terminal resolution'
grep -Fq 'function Entity:click(event, up)' "$YAZI_INIT" \
  || fail 'Yazi custom entity click handler is missing'
grep -Fq 'local was_hovered = self._file.is_hovered' "$YAZI_INIT" \
  || fail 'Yazi click handler does not preserve pre-click highlighted state'
grep -Fq 'ya.emit("reveal", { self._file.url })' "$YAZI_INIT" \
  || fail 'Yazi click handler no longer selects newly clicked rows'
grep -Fq 'AwtarchyYaziPendingClick = {' "$YAZI_INIT" \
  || fail 'Yazi second-click action is not deferred until Mouse1 release'
grep -Fq 'pending.was_hovered' "$YAZI_INIT" \
  || fail 'Yazi release-open does not require the item to have been highlighted on Mouse1 down'
grep -Fq 'function Current:drag(event)' "$YAZI_INIT" \
  || fail 'Yazi internal drag gesture handling is missing at the current-pane layer'
grep -Fq 'AwtarchyYaziPendingClick = nil' "$YAZI_INIT" \
  || fail 'Yazi drag does not cancel pending click-open'
grep -Fq 'AwtarchyYaziOpenFiles(false, true)' "$YAZI_INIT" \
  || fail 'Yazi second-click file opening no longer records recents'
grep -Fq 'event.is_middle' "$YAZI_INIT" \
  || fail 'Yazi middle-click directory handling is missing'
grep -Fq 'ya.emit("tab_create", { tostring(self._file.url), raw = true })' "$YAZI_INIT" \
  || fail 'Yazi middle-click does not open directories in a new tab'
grep -Fq 'self._selection_count > 1' "$YAZI_INIT" \
  || fail 'Yazi context menu does not expose multi-selection count'
grep -Fq 'function Root:move(event)' "$YAZI_INIT" \
  || fail 'Yazi cursor context popup does not receive mouse-move events'
grep -Fq 'return AwtarchyYaziDefaultRootMove(self, event)' "$YAZI_INIT" \
  || fail 'Yazi cursor context popup does not preserve default Root mouse-move behavior when hidden'
grep -Fq 'row:style(th.help.hovered)' "$YAZI_INIT" \
  || fail 'Yazi context menu does not highlight the hovered action'
grep -Fq 'AwtarchyYaziContextMenu:show_drop' "$YAZI_INIT" \
  || fail 'Yazi drag release over a directory does not open Copy/Move choices'
grep -Fq 'function Parent:click(event, up)' "$YAZI_INIT" \
  || fail 'Yazi has no parent-pane drop handler'
grep -Fq 'function AwtarchyYaziParentDropTarget(parent, event)' "$YAZI_INIT" \
  || fail 'Yazi parent-pane file rows do not target their containing directory'
grep -Fq 'AwtarchyYaziDragGhostRedraw' "$YAZI_INIT" \
  || fail 'Yazi file drag lacks terminal-native ghost and cleanup'
grep -Fq 'function AwtarchyYaziDropToParent()' "$YAZI_INIT" \
  || fail 'Yazi d p Copy/Move-to-parent action is missing'
grep -Fq 'function AwtarchyYaziContextMenu:move_keyboard(step)' "$YAZI_INIT" \
  || fail 'Yazi Copy/Move modal cannot navigate with Up/Down'
grep -Fq 'function AwtarchyYaziContextMenu:choose()' "$YAZI_INIT" \
  || fail 'Yazi Copy/Move modal cannot submit with Enter'
grep -Fq 'AwtarchyYaziDropInto("copy"' "$YAZI_INIT" \
  || fail 'Yazi internal drag cannot copy selected items into a folder'
grep -Fq 'AwtarchyYaziDropInto("move"' "$YAZI_INIT" \
  || fail 'Yazi internal drag cannot move selected items into a folder'
if grep -Fq 'wgdotw.exe' "$YAZI_INIT" || grep -Fq 'Command("ripdrag")' "$YAZI_INIT"; then
  fail 'Awtarchy Yazi internal drag directly depends on an external outbound-drag helper'
fi
grep -Fq '{ label = "Drag out...", action = "drag_out" }' "$YAZI_INIT" \
  || fail 'Yazi context menu does not expose outbound drag'
grep -Fq 'ya.emit("plugin", { "drag" })' "$YAZI_INIT" \
  || fail 'Yazi context-menu outbound drag does not dispatch the managed drag plugin'
grep -Fq 'ya.readable_size(size)' "$YAZI_INIT" \
  || fail 'Yazi combined linemode does not use native readable file sizes'
grep -Fq 'self._file.cha.mtime' "$YAZI_INIT" \
  || fail 'Yazi combined linemode does not use the current stable Yazi mtime API'
if grep -Fq 'self._file.stat.mtime' "$YAZI_INIT"; then
  fail 'Yazi combined linemode uses the incompatible nightly stat.mtime API'
fi
grep -Fq '"%d/%d/%02d"' "$YAZI_INIT" \
  || fail 'Yazi combined linemode does not use compact M/D/YY dates'
grep -Fq '"%9s  %8s"' "$YAZI_INIT" \
  || fail 'Yazi combined linemode lost size/date alignment'
grep -Fq 'function Status:selected_count()' "$YAZI_INIT" \
  || fail 'Yazi multi-selection count status is missing'
grep -Fq 'local count = #cx.active.selected' "$YAZI_INIT" \
  || fail 'Yazi multi-selection status does not use the cheap selected-item count'
grep -Fq 'if count < 2 then' "$YAZI_INIT" \
  || fail 'Yazi selection count should stay hidden for zero/one selected item'
grep -Fq '" %d selected "' "$YAZI_INIT" \
  || fail 'Yazi multi-selection status text changed'
grep -Fq 'function Status:modified_time()' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item modified timestamp is not defined'
grep -Fq 'hovered.cha.mtime' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item timestamp does not use stable hovered cha.mtime metadata'
if grep -Fq '.stat.mtime' "$YAZI_INIT"; then
  fail 'Yazi modified timestamp uses the incompatible development stat.mtime API'
fi
grep -Fq 'AwtarchyYaziTimeFormat = "24h"' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item time does not default to 24-hour format'
grep -Fq 'ps.sub("@awtarchy-yazi-time-format"' "$YAZI_INIT" \
  || fail 'Yazi time-format preference is not restored through retained DDS state'
grep -Fq 'ps.pub("@awtarchy-yazi-time-format", next_format)' "$YAZI_INIT" \
  || fail 'Yazi time-format toggle is not persisted through retained DDS state'
grep -Fq 'function AwtarchyYaziToggleTimeFormat()' "$YAZI_INIT" \
  || fail 'Yazi time-format toggle function is missing'
grep -Fq 'Modified: %d/%d/%02d %02d:%02d' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item timestamp lacks 24-hour modified time'
grep -Fq 'Modified: %d/%d/%02d %d:%02d %s' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item timestamp lacks 12-hour modified time'
grep -Fq 'parts.hour % 12' "$YAZI_INIT" \
  || fail 'Yazi 12-hour mode does not convert midnight/noon correctly'
grep -Fq '"AM" or "PM"' "$YAZI_INIT" \
  || fail 'Yazi 12-hour mode does not label AM/PM'
grep -Fq 'Status:children_add(function(self)' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item timestamp is not attached to the status component'
grep -Fq '500, Status.RIGHT' "$YAZI_INIT" \
  || fail 'Yazi highlighted-item timestamp is not placed on the right side of status'

python3 - "$YAZI_CONFIG" "$YAZI_THEME" <<'PY' || fail 'Yazi edit opener, metadata linemode, or theme override is not configured correctly'
import sys
import tomllib

with open(sys.argv[1], "rb") as handle:
    config = tomllib.load(handle)
with open(sys.argv[2], "rb") as handle:
    theme = tomllib.load(handle)

if config.get("mgr", {}).get("linemode") != "size_and_mtime":
    raise SystemExit(1)

if config.get("mgr", {}).get("sort_by") != "natural":
    raise SystemExit(1)
if config.get("mgr", {}).get("sort_reverse") is not False:
    raise SystemExit(1)
if config.get("mgr", {}).get("sort_dir_first") is not True:
    raise SystemExit(1)

if config.get("mgr", {}).get("mouse_events") != ["click", "scroll", "drag", "move"]:
    raise SystemExit(1)

if theme.get("tabs", {}).get("sep_inner") != {"open": "", "close": ""}:
    raise SystemExit(1)
if theme.get("status", {}).get("sep_left") != {"open": "", "close": ""}:
    raise SystemExit(1)
if theme.get("indicator", {}).get("padding") != {"open": " ", "close": " "}:
    raise SystemExit(1)

fetchers = config.get("plugin", {}).get("prepend_fetchers", [])
expected_fetchers = {
    ("*", "git", "git"),
    ("*/", "git", "git"),
}
actual_fetchers = {
    (entry.get("url"), entry.get("run"), entry.get("group"))
    for entry in fetchers
    if isinstance(entry, dict)
}
if not expected_fetchers.issubset(actual_fetchers):
    raise SystemExit(1)

rules = config.get("opener", {}).get("edit", [])
if not isinstance(rules, list):
    raise SystemExit(1)

if not any(
    isinstance(rule, dict)
    and rule.get("run") == "/usr/bin/xdg-open %s"
    and rule.get("for") == "unix"
    for rule in rules
):
    raise SystemExit(1)

for rule in rules:
    if not isinstance(rule, dict):
        continue
    run = str(rule.get("run", ""))
    if "micro" in run.lower() or "$EDITOR" in run or "${EDITOR" in run:
        raise SystemExit(1)
PY

grep -Fq 'text/plain=micro.desktop' "$MIMEAPPS" \
  || fail 'Awtarchy default text/plain association is no longer Micro'
grep -Fq 'repair_v373_yazi_default_editor_target()' "$RUNTIME" \
  || fail 'runtime has no v3.7.3 Yazi default-editor delivery repair'
# These assertions intentionally search for literal shell variables in runtime source.
# shellcheck disable=SC2016
grep -Fq '[[ "$tag" == "v3.7.3" ]] || return 0' "$RUNTIME" \
  || fail 'v3.7.3 Yazi default-editor repair is not tag scoped'
# shellcheck disable=SC2016
grep -Fq 'repair_v373_yazi_default_editor_target "$target_home" "$tag"' "$RUNTIME" \
  || fail 'stable update path does not apply the v3.7.3 Yazi default-editor repair'
grep -Fq '{ run = "/usr/bin/xdg-open %s", for = "unix", desc = "Open with default editor" }' "$RUNTIME" \
  || fail 'v3.7.3 stable repair does not install the default-editor Yazi opener'
# shellcheck disable=SC2016
build_line="$(grep -nF 'build_target_home "$repo_dir" "$target_home"' "$RUNTIME" | tail -n1 | cut -d: -f1)"
# shellcheck disable=SC2016
repair_line="$(grep -nF 'repair_v373_yazi_default_editor_target "$target_home" "$tag"' "$RUNTIME" | tail -n1 | cut -d: -f1)"
[[ "$build_line" =~ ^[0-9]+$ && "$repair_line" =~ ^[0-9]+$ && "$repair_line" -gt "$build_line" ]] \
  || fail 'v3.7.3 Yazi default-editor repair does not run after the stable target is built'
grep -Fq ' xdg-utils ' "$RUNTIME" \
  || fail 'xdg-utils is no longer part of the managed package catalog'
grep -Fq ' git fd ripgrep ' "$RUNTIME" \
  || fail 'fd/ripgrep are not managed for Yazi recursive search'
grep -Fq 'pacman_install_one fd || die "Failed to install required Yazi filename-search dependency: fd"' "$RUNTIME" \
  || fail 'fresh install does not guarantee the required fd dependency'
grep -Fq 'pacman_install_one 7zip || die "Failed to install required Yazi archive dependency: 7zip"' "$RUNTIME" \
  || fail 'fresh install does not guarantee the required 7zip dependency'
grep -Fq 'ensure_yazi_fd_dependency_for_target() {' "$RUNTIME" \
  || fail 'updater has no target-aware fd dependency gate'
grep -Fq 'pacman_bin="/usr/bin/pacman"' "$RUNTIME" \
  || fail 'updater does not keep the production fd package path pinned to /usr/bin/pacman'
# shellcheck disable=SC2016
grep -Fq 'update_pacman_install_with_404_recovery root "$pacman_bin" fd' "$RUNTIME" \
  || fail 'updater does not install missing fd before managed Yazi config is applied'
grep -Fq 'AWTARCHY_TEST_PACMAN_BIN' "$RUNTIME" \
  || fail 'updater dependency gates are not testable through the guarded integration override'
grep -Fq 'ensure_yazi_7zip_dependency_for_target() {' "$RUNTIME" \
  || fail 'updater has no target-aware 7zip dependency gate'
# shellcheck disable=SC2016
grep -Fq 'update_pacman_install_with_404_recovery root "$pacman_bin" 7zip' "$RUNTIME" \
  || fail 'updater does not install missing 7zip before managed Yazi archive config is applied'
# shellcheck disable=SC2016
grep -Fq '${AWTARCHY_MANAGED_PACKAGES_FILE} == /tmp/*' "$RUNTIME" \
  || fail 'managed-package ownership test override is not restricted to temporary paths'
# shellcheck disable=SC2016
grep -Fq 'ensure_yazi_fd_dependency_for_target "$target_home"' "$RUNTIME" \
  || fail 'stable/Git updater does not enforce fd before applying managed Yazi config'
# shellcheck disable=SC2016
grep -Fq 'ensure_yazi_7zip_dependency_for_target "$target_home"' "$RUNTIME" \
  || fail 'stable/Git updater does not enforce 7zip before applying managed Yazi archive config'
grep -Fq ' udisks2 ' "$RUNTIME" \
  || fail 'udisks2 is not managed for Yazi mount actions'
grep -Fq '"Window Management:hyprland hyprpaper hypridle hyprpicker hyprsunset quickshell qt6-multimedia qt6-multimedia-ffmpeg grim satty slurp wl-clipboard ' "$RUNTIME" \
  || fail 'wl-clipboard is no longer part of the managed Window Management package set'
grep -Fq 'is_legacy_yazi_clipboard_plugin()' "$RUNTIME" \
  || fail 'runtime has no guarded migration for the old Awtarchy clipboard plugin'
grep -Fq -- '---@class ClipboardJobArgs' "$RUNTIME" \
  || fail 'legacy plugin migration does not identify the old plugin specifically'
grep -Fq -- 'function M:path_to_file_uri' "$RUNTIME" \
  || fail 'legacy plugin migration lacks a second upstream identity marker'
grep -Fq 'A custom Yazi clipboard.yazi plugin remains' "$RUNTIME" \
  || fail 'runtime does not preserve unrelated user clipboard.yazi plugins'

# These assertions intentionally search for literal shell variables in runtime source.
# shellcheck disable=SC2016
install_count="$(grep -Fc 'run_as_target rm -rf -- "$legacy_yazi_clipboard"' "$RUNTIME" || true)"
# shellcheck disable=SC2016
update_count="$(grep -Fc 'run_target rm -rf -- "$legacy_yazi_clipboard"' "$RUNTIME" || true)"
(( install_count == 1 )) || fail 'installer does not remove exactly one recognized legacy clipboard plugin'
(( update_count == 1 )) || fail 'updater does not remove exactly one recognized legacy clipboard plugin'

[[ -f "$YAZI_DRAG" ]] || fail 'managed outbound drag plugin is missing'
grep -Fq 'Command("ripdrag")' "$YAZI_DRAG" \
  || fail 'Yazi outbound drag plugin does not launch ripdrag'
grep -Fq '"--all-compact"' "$YAZI_DRAG" \
  || fail 'Yazi outbound drag does not use one compact multi-selection drag surface'
grep -Fq '"--and-exit"' "$YAZI_DRAG" \
  || fail 'Yazi outbound drag surface does not close after the first successful drop'
grep -Fq '"--no-click"' "$YAZI_DRAG" \
  || fail 'Yazi outbound drag surface can accidentally open files on click'
grep -Fq 'for _, file in pairs(tab.selected)' "$YAZI_DRAG" \
  || fail 'Yazi outbound drag plugin does not include the current multi-selection'
grep -Fq 'tab.current.hovered' "$YAZI_DRAG" \
  || fail 'Yazi outbound drag plugin does not fall back to the hovered item'
grep -Fq 'declare -a REQUIRED_AUR_PACKAGES=(' "$RUNTIME" \
  || fail 'runtime has no required AUR feature dependency catalog'
grep -Eq '^[[:space:]]+ripdrag[[:space:]]*$' "$RUNTIME" \
  || fail 'stable ripdrag is not a required AUR dependency for Yazi outbound drag'
# shellcheck disable=SC2016
grep -Fq 'packages_to_install+=("${REQUIRED_AUR_PACKAGES[@]}")' "$RUNTIME" \
  || fail 'fresh install does not force required AUR feature dependencies'
grep -Fq "if [[ \"\$pkg\" == \"ripdrag\" ]]; then" "$RUNTIME" \
  || fail 'fresh install does not special-case ripdrag prerequisites'
grep -Fq 'pacman_install_one rust' "$RUNTIME" \
  || fail 'fresh install does not ensure Rust/Cargo before ripdrag'
grep -Fq 'pacman_install_one gtk4' "$RUNTIME" \
  || fail 'fresh install does not ensure GTK4 before ripdrag'
grep -Fq "if array_contains ripdrag \"\${selected_aur[@]}\"; then" "$ROOT/local/share/awtarchy/awtarchy-package-reconcile.sh" \
  || fail 'package reconciler does not add ripdrag prerequisites to the Arch phase'
grep -Fq 'runtime_array_lines REQUIRED_AUR_PACKAGES' "$ROOT/local/share/awtarchy/awtarchy-package-reconcile.sh" \
  || fail 'package reconciler does not load required AUR feature dependencies'
grep -Fq 'MISSING_REQUIRED_AUR' "$ROOT/local/share/awtarchy/awtarchy-package-reconcile.sh" \
  || fail 'package reconciler does not track missing required AUR dependencies'

grep -Fq 'repair_v380_yazi_drag_target()' "$RUNTIME" \
  || fail 'runtime has no v3.8.0 Yazi outbound-drag post-release repair'
# shellcheck disable=SC2016
grep -Fq '[[ "$tag" == "v3.8.0" ]] || return 0' "$RUNTIME" \
  || fail 'v3.8.0 Yazi outbound-drag repair is not tag scoped'
# shellcheck disable=SC2016
grep -Fq 'repair_v380_yazi_drag_target "$target_home" "$tag"' "$RUNTIME" \
  || fail 'stable update path does not apply the v3.8.0 Yazi outbound-drag repair'
# shellcheck disable=SC2016
grep -Fq 'ensure_yazi_ripdrag_dependency_for_target "$target_home"' "$RUNTIME" \
  || fail 'stable/Git updater does not install ripdrag before applying a Yazi drag target'
grep -Fq 'start_update_aur_sudo_keepalive' "$RUNTIME" \
  || fail 'stable/Git updater does not keep the approved sudo timestamp alive during long AUR builds'
grep -Fq 'run_target /usr/bin/sudo -n -v' "$RUNTIME" \
  || fail 'stable/Git updater sudo keepalive does not refresh credentials noninteractively'
grep -Fq 'stop_update_aur_sudo_keepalive' "$RUNTIME" \
  || fail 'stable/Git updater does not stop its AUR sudo keepalive after the dependency install'
grep -Fq 'Command("ripdrag")' "$RUNTIME" \
  || fail 'v3.8.0 post-release Yazi plugin repair does not launch ripdrag'
grep -Fq 'run = "plugin drag"' "$RUNTIME" \
  || fail 'v3.8.0 post-release Yazi repair does not add the drag key action'
[[ -f "$YAZI_RECENT" ]] || fail 'managed recent-files plugin is missing'
[[ -f "$YAZI_BOOKMARKS" ]] || fail 'managed bookmarks plugin is missing'
[[ -f "$YAZI_MOUNTS" ]] || fail 'managed mounts plugin is missing'
[[ -f "$YAZI_GIT" ]] || fail 'managed git status plugin is missing'
grep -Fq 'local KIND = "@awtarchy-yazi-bookmarks"' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmarks do not use retained DDS static state'
grep -Fq 'local MAX_BOOKMARKS = 1000' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmark history is not bounded at the managed collection limit'
grep -Fq 'ps.sub_remote(KIND' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmarks are not shared across sessions'
grep -Fq 'local function delete_markers(markers)' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmark collection cannot delete marker entries safely'
grep -Fq 'AwtarchyYaziDeleteCollectionSelection' "$YAZI_INIT" \
  || fail 'Yazi collection deletion is not intercepted before real-file deletion'
grep -Fq 'Command("udisksctl")' "$YAZI_MOUNTS" \
  || fail 'Yazi mount manager does not use udisksctl'
if grep -Fq 'sudo' "$YAZI_MOUNTS"; then
  fail 'Yazi mount manager invokes sudo instead of system PolicyKit'
fi
grep -Fq 'Linemode:children_add' "$YAZI_GIT" \
  || fail 'Yazi git signs do not augment the existing linemode'
grep -Fq 'local KIND = "@dillacorn-yazi-recent-files"' "$YAZI_RECENT" \
  || fail 'Yazi recents do not use retained DDS static state'
grep -Fq 'local MAX_RECENTS = 1000' "$YAZI_RECENT" \
  || fail 'Yazi recent history is not bounded at the managed collection limit'
grep -Fq 'local snapshot = ya.sync' "$YAZI_RECENT" \
  || fail 'Yazi recents do not keep state behind the plugin sync boundary'
grep -Fq 'local record = ya.sync' "$YAZI_RECENT" \
  || fail 'Yazi recents do not record through plugin sync context'
grep -Fq 'ps.sub_remote(KIND' "$YAZI_RECENT" \
  || fail 'Yazi recents are not subscribed across sessions'
grep -Fq 'ps.pub_to(0, KIND, self.recents)' "$YAZI_RECENT" \
  || fail 'Yazi recents are not published across sessions'
grep -Fq '/collections/Recently Opened' "$YAZI_RECENT" \
  || fail 'Yazi recents do not materialize into a real local collection folder'
grep -Fq 'fs.write(Url(marker), path)' "$YAZI_RECENT" \
  || fail 'Yazi recents do not materialize local marker files'
if grep -Fq 'function M:provide(' "$YAZI_RECENT"; then
  fail 'Yazi recents still depend on a custom VFS provider'
fi
grep -Fq 'ya.emit("cd", { Url(collection_dir()), raw = true })' "$YAZI_RECENT" \
  || fail 'Yazi g r does not enter the real recent-files folder'
grep -Fq 'awtarchy-recent-files.txt' "$YAZI_RECENT" \
  || fail 'Yazi recents lack deterministic restart-safe state'
grep -Fq 'awtarchy-bookmarks.txt' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmarks lack deterministic restart-safe state'
grep -Fq 'ensure_state_dir()' "$YAZI_RECENT" \
  || fail 'Yazi recents do not create their state directory before first write'
grep -Fq 'ensure_state_dir()' "$YAZI_BOOKMARKS" \
  || fail 'Yazi bookmarks do not create their state directory before first write'

grep -Fq 'elseif not AwtarchyYaziPreviewMaximized and rt.mgr.ratio[3] > 0 then' "$YAZI_INIT" \
  || fail 'Yazi Right Arrow does not use the live preview ratio without the late-local scoping bug'
grep -Fq 'ya.emit("app:resize", {})' "$YAZI_INIT" \
  || fail 'Yazi preview ratio changes do not dispatch stable app-layer resize/reflow'
if grep -Fq 'AwtarchyYaziQueuePreviewRefit' "$YAZI_INIT"; then
  fail 'Yazi preview resize still schedules a redundant second re-peek'
fi
grep -Fq 'function AwtarchyYaziSelectPreviewText()' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode is missing'
grep -Fq 'AwtarchyYaziTextSelectButton = {' "$YAZI_INIT" \
  || fail 'Yazi maximized text preview lacks a clickable Select text control'
grep -Fq 'copy with Ctrl+Shift+C' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not document Alacritty copy behavior'
grep -Fq 'press Enter or Esc to return to Yazi' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not document both return keys'
# shellcheck disable=SC2016
grep -Fq 'awtarchy_stty=$(stty -g) || exit 1' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not preserve terminal state before single-key reading'
grep -Fq 'stty -echo -icanon min 1 time 0' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not enter POSIX-compatible single-byte input mode'
# shellcheck disable=SC2016
grep -Fq 'key=$(dd bs=1 count=1 2>/dev/null)' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not read one byte through POSIX sh'
grep -Fq 'printf '\''\\033'\''' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not recognize Escape'
# shellcheck disable=SC2016
grep -Fq 'trap '\''stty \"$awtarchy_stty\"'\'' EXIT HUP INT TERM' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not restore terminal state on interruption'
grep -Fq 'block = true' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not suspend Yazi for terminal selection'
grep -Fq 'ya.emit("shell", { run = command, block = true })' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode does not pass its command through the stable shell run field'
grep -Fq 'AwtarchyYaziTextExtensions' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode lacks the text-extension fallback'
grep -Fq 'The highlighted item is not recognized as a text file.' "$YAZI_INIT" \
  || fail 'Yazi selectable text mode still fails silently on unsupported files'
grep -Fq 'Select text [m c]' "$YAZI_INIT" \
  || fail 'Yazi selectable text control does not teach the m c shortcut'
grep -Fq 'local label = visible and " 󰞔 [m v] " or " 󰞓 [m v] "' "$YAZI_INIT" \
  || fail 'Yazi preview visibility control does not teach the m v shortcut'
grep -Fq 'local label = AwtarchyYaziPreviewMaximized and " 󰘕 [m x] " or " 󰹶 [m x] "' "$YAZI_INIT" \
  || fail 'Yazi preview maximize control does not teach the m x shortcut'
if grep -Fq 'ya.emit("shell", { command, block = true })' "$YAZI_INIT"; then
  fail 'Yazi selectable text mode still uses the ignored positional variable form'
fi
grep -Fq 'ui.render()' "$YAZI_INIT" \
  || fail 'Yazi time-format toggle does not request an immediate UI redraw'
grep -Fq 'ui.Span(flags):style(th.mgr.find_keyword)' "$YAZI_INIT" \
  || fail 'Yazi header filter/search/find suffix does not use a distinct command color'
if grep -Fq 'Entity:children_add(function()' "$YAZI_INIT"; then
  fail 'Yazi still adds the rejected global row/icon padding'
fi
python3 - "$YAZI_INIT" "$YAZI_CONFIG" <<'PY_PREVIEW' || fail 'Yazi preview layout usability contract is not configured correctly'
from pathlib import Path
import sys
import tomllib

init = Path(sys.argv[1]).read_text()
with open(sys.argv[2], "rb") as handle:
    config = tomllib.load(handle)

current_start = init.index("function Current:new(area, tab)")
current_end = init.index("function Current:reflow()", current_start)
current_block = init[current_start:current_end]
if "local preview_toggle_width = math.min(10, area.w)" not in current_block:
    raise SystemExit(1)
if "x = area.x + area.w - preview_toggle_width" not in current_block:
    raise SystemExit(1)
if "w = preview_toggle_width" not in current_block:
    raise SystemExit(1)
if "me._awtarchy_terminal_button = AwtarchyYaziTerminalButton:new" not in current_block:
    raise SystemExit("Current pane lacks bottom-left t e terminal button")

preview_start = init.index("function Preview:new(area, tab)")
preview_end = init.index("function Preview:reflow()", preview_start)
preview_block = init[preview_start:preview_end]
for required in (
    "local preview_button_width = math.min(10, area.w)",
    "w = math.min(19, math.max(0, area.w - preview_button_width - terminal_button_width))",
    "x = area.x + terminal_button_width",
    "local terminal_button_width = AwtarchyYaziPreviewMaximized and area.w >= 20 and 10 or 0",
    "me._awtarchy_terminal_button = AwtarchyYaziTerminalButton:new",
    "x = area.x + area.w - preview_button_width",
    "w = preview_button_width",
):
    if required not in preview_block:
        raise SystemExit(1)

preview = config.get("preview", {})
if preview.get("max_width") != 2000 or preview.get("max_height") != 2000:
    raise SystemExit(1)
if preview.get("wrap") != "yes":
    raise SystemExit(1)
PY_PREVIEW

if grep -Eq '^[[:space:]]*\[' "$YAZI_VFS"; then
  fail 'Yazi custom VFS services are still configured for bookmark/recent collections'
fi
grep -Fq 'AwtarchyYaziDeleteMenu = {' "$YAZI_INIT" \
  || fail 'Yazi trash/permanent-delete modal is missing'
grep -Fq 'function AwtarchyYaziDeleteMenu:move(step)' "$YAZI_INIT" \
  || fail 'Yazi delete modal does not support arrow navigation'
grep -Fq 'function AwtarchyYaziDeleteMenu:submit(choice)' "$YAZI_INIT" \
  || fail 'Yazi delete modal does not submit the highlighted choice'
grep -Fq 'local actions = {' "$YAZI_INIT" \
  || fail 'Yazi delete modal does not render explicit choices'
grep -Fq '{ label = "Move to trash", shortcut = "y / Enter" }' "$YAZI_INIT" \
  || fail 'Yazi delete modal does not default to the trash choice'
grep -Fq '{ label = "Permanently delete...", shortcut = "D" }' "$YAZI_INIT" \
  || fail 'Yazi delete modal does not expose permanent deletion'
grep -Fq 'ya.emit("remove", { force = true })' "$YAZI_INIT" \
  || fail 'Yazi delete modal trash choice does not submit directly'
grep -Fq 'ya.emit("remove", { permanently = true })' "$YAZI_INIT" \
  || fail 'Yazi delete modal permanent choice does not use native permanent deletion'
grep -Fq 'AwtarchyYaziNavigateCollection' "$YAZI_INIT" \
  || fail 'Yazi collection rows do not navigate to their real targets'

grep -Fq 'plan_changes_yazi() {' "$RUNTIME" \
  || fail 'Awtarchy updater lacks a Yazi managed-plan detector'
grep -Fq '.config/yazi/*) return 0 ;;' "$RUNTIME" \
  || fail 'Awtarchy updater Yazi change detection is not scoped to managed Yazi config'
grep -Fq 'yazi_config_changed=0' "$RUNTIME" \
  || fail 'Awtarchy updater does not track planned Yazi configuration changes'
grep -Fq 'yazi_config_changed=1' "$RUNTIME" \
  || fail 'Awtarchy updater does not mark planned Yazi configuration changes'
grep -Fq 'Yazi configuration was updated. Restart any open Yazi sessions to load the new configuration.' "$RUNTIME" \
  || fail 'Awtarchy updater does not tell users to restart Yazi after managed config changes'
if grep -Fq 'guard_yazi_before_managed_apply' "$RUNTIME" \
  || grep -Fq 'running_yazi_pids() {' "$RUNTIME" \
  || grep -Fq 'Close Yazi and continue?' "$RUNTIME"; then
  fail 'Awtarchy updater still requires Yazi to close before managed config updates'
fi
python3 - "$RUNTIME" <<'PY_YAZI_UPDATE_NOTICE' || fail 'Awtarchy Yazi restart notice is not tied to the managed update flow'
from pathlib import Path
import sys

runtime = Path(sys.argv[1]).read_text()
build = runtime.index('build_plan "$target_home" "$plan_file"')
mark = runtime.index('yazi_config_changed=1', build)
apply_plan = runtime.index('apply_plan "$plan_file"', mark)
notice = runtime.index('Yazi configuration was updated. Restart any open Yazi sessions to load the new configuration.', apply_plan)
if not build < mark < apply_plan < notice:
    raise SystemExit(1)
PY_YAZI_UPDATE_NOTICE


# WGDot -> Awtarchy UI migration contract: Linux semantics must stay native.
python3 - "$YAZI_INIT" "$KEYMAP" <<'PY_PARITY' || fail 'Yazi Linux parity/mouse and preview contracts regressed'
from pathlib import Path
import sys
import tomllib

init = Path(sys.argv[1]).read_text()
with open(sys.argv[2], "rb") as stream:
    keymap = tomllib.load(stream)

needles = [
    "local AwtarchyYaziRangePreview = nil",
    "range.tab == cx.tabs.idx",
    "for _, file in ipairs(folder.files) do",
    "function AwtarchyYaziShiftArrow(step)",
    "function AwtarchyYaziSpace()",
    "function AwtarchyYaziTabMidpoint",
    "AwtarchyYaziMoveActiveTabTo(drag.target, target)",
    "function Parent:redraw()",
    "function Parent:click(event, up)",
    "function AwtarchyYaziParentDropTarget(parent, event)",
    "function AwtarchyYaziDropToParent()",
    "ui.Clear(previous)",
    "AwtarchyYaziContextMenu:show_drop",
    'label = "Copy to " .. label',
    'label = "Move to " .. label',
    'label = "Copy current directory path"',
    'ya.clipboard(cwd)',
    "function Preview:click(event, up)",
    'label = "Open in Micro"',
    'label = "Copy text contents"',
    'or "Copy file to clipboard"',
    'self._preview_is_dir and "Copy folder to clipboard"',
    'label = "Details", action = "preview_details"',
    "AwtarchyYaziPreviewClipboard(preview_target, false)",
    "AwtarchyYaziPreviewClipboard(preview_target, true)",
    "self._preview_target = path",
    "self._preview_details = table.concat",
    "local preview_is_dir = self._preview_is_dir",
    "function AwtarchyYaziTerminalHere()",
    "AwtarchyYaziTerminalButton =",
    "function AwtarchyYaziTerminalButton:click(event, up)",
    'ui.Line("  [t e] ")',
    "AwtarchyYaziTerminalHere()",
    'me._awtarchy_terminal_button = AwtarchyYaziTerminalButton:new',
    'ui.redraw(self._awtarchy_terminal_button)',
    'components[#components + 1] = self._awtarchy_terminal_button',
    'if self._preview_is_dir then',
    '{ label = "Open terminal here", action = "preview_terminal" }',
    'action == "preview_terminal" and preview_target and preview_is_dir',
    'cd " .. AwtarchyYaziShellQuote(preview_target)',
    '&& "$HOME/.config/awtarchy/scripts/default_terminal.sh" -- bash',
    "function AwtarchyYaziDragOut()",
    'ya.emit("plugin", { "drag" })',
    'run = "micro " .. AwtarchyYaziShellQuote(preview_target)',
    'run = "pcmanfm-qt " .. AwtarchyYaziShellQuote(directory)',
    "pcmanfm-qt .",
    'wl-copy -t text/uri-list',
    'wl-copy -t text/plain',
]
for needle in needles:
    if needle not in init:
        raise SystemExit(f"missing parity contract: {needle}")


if init.count('me._awtarchy_terminal_button = AwtarchyYaziTerminalButton:new') != 2:
    raise SystemExit("terminal button must exist in both normal and maximized footers")
if init.count('ui.redraw(self._awtarchy_terminal_button)') != 2:
    raise SystemExit("normal and maximized preview must render terminal button")
if init.count('components[#components + 1] = self._awtarchy_terminal_button') != 2:
    raise SystemExit("both terminal buttons must support mouse child routing")
if init.count('label = "Open terminal here", action = "preview_terminal"') != 1:
    raise SystemExit("preview folder terminal action is missing or duplicated")
if 'elseif action == "terminal" then\n        AwtarchyYaziTerminalHere()' not in init:
    raise SystemExit("normal terminal action no longer reuses t e shortcut helper")

for forbidden in ("powershell.exe", "wgdotw.exe", "explorer.exe", "LOCALAPPDATA",
                  "System.Windows.Forms", "AwtarchyYaziPowerShellQuote", "function Root:click("):
    if forbidden in init:
        raise SystemExit(f"Windows-only/unsafe reference: {forbidden}")

def block(start, end):
    return init[init.index(start):init.index(end, init.index(start))]

shift = block("function AwtarchyYaziShiftArrow(step)", "function AwtarchyYaziSpace()")
if 'ya.emit("visual_mode", {})' in shift:
    raise SystemExit("Shift preview prematurely commits Yazi selections")
space = block("function AwtarchyYaziSpace()", "function AwtarchyYaziArrow(step)")
if 'ya.emit("visual_mode", {})' not in space or 'ya.emit("toggle", {})' not in space:
    raise SystemExit("Space does not confirm range / toggle normal selection")
preview = block("function Preview:click(event, up)", "AwtarchyYaziPreviewToggleButton")
if "Wgdot" in preview or "Entity:new(" in preview:
    raise SystemExit("Preview right-click changes hovered selection or uses Windows handler")
if "if event.is_left and AwtarchyYaziContextMenu._visible then" not in preview:
    raise SystemExit("Preview left-click does not dismiss existing modal")

manager = keymap["mgr"]["prepend_keymap"]
keys = {tuple(b["on"]): b["run"] for b in manager}
assert keys[("<Space>",)] == 'lua "AwtarchyYaziSpace()"'
assert keys[("d","p")] == 'lua "AwtarchyYaziDropToParent()"'
assert keys[("d","g")] == "plugin drag"
assert keys[("g","m")] == "plugin mounts"
assert keys[("<C-Space>",)] == "toggle"
for ctrl in (("<C-c>",), ("c","y")):
    assert "wl-copy -t text/uri-list" in repr(keys[ctrl])
input_keys = {tuple(b["on"]): b["run"] for b in keymap["input"]["prepend_keymap"]}
assert keys[("<C-t>",)] == 'lua "AwtarchyYaziCreateCurrentTab()"'
assert input_keys[("<C-a>",)] == ["insert", "move eol", "visual", "move bol"]
assert input_keys[("<Backspace>",)] == ["backspace", "delete --insert", "insert"]
assert input_keys[("<Delete>",)] == ["backspace --under", "delete --insert", "insert"]
assert input_keys[("<C-z>",)] == ["escape", "undo", "insert --append"]
assert input_keys[("<C-c>",)] == ["yank","insert"]
assert input_keys[("<Esc>",)] == ['app:lua "AwtarchyYaziRenameRestoreMouse()"',"close"]
assert input_keys[("<Enter>",)] == ['app:lua "AwtarchyYaziRenameRestoreMouse()"',"close --submit"]
assert input_keys[("<C-S-Left>",)] == ["visual","backward lean"]
assert input_keys[("<C-S-Right>",)] == ["move 1","visual","forward lean --end-of-word"]
PY_PARITY

printf '%s\n' 'PASS: Yazi preserves compact size/date rows and native create/find/navigation, supports tab drag/reorder and right-click rename, keeps context menus action-only with Help and PCManFM-Qt-here actions, supports Help wheel scrolling and Enter/Esc text-view return, provides explicit outbound drag through the managed ripdrag surface while keeping internal drag native, preserves clipboard/default-editor behavior, updates managed Yazi config without terminating running sessions, tells users to restart Yazi afterward, and migrates only the deprecated Awtarchy plugin.'
