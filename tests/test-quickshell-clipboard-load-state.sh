#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
HELPER="${ROOT}/config/quickshell/awtarchy/ClipboardLoadState.js"
QML="${ROOT}/config/quickshell/awtarchy/ClipboardMenu.qml"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

require_source() {
  local expected="$1" description="$2"
  grep -Fq -- "$expected" "$QML" || fail "$description"
}

node - "$HELPER" <<'NODE'
const fs = require("fs");
const assert = require("assert");
const helperPath = process.argv[2];

assert.ok(fs.existsSync(helperPath), "clipboard progressive-load state helper is missing");
const helper = require(helperPath);

let entries = [];
entries = helper.appendRecord(entries,
  '{"index":0,"label":"newest","thumb":"","binary":false}');
entries = helper.appendRecord(entries,
  '{"index":1,"label":"older image","thumb":"","binary":true}');

assert.deepStrictEqual(entries.map(entry => entry.label), ["newest", "older image"],
  "streamed clipboard records did not retain newest-first arrival order");
assert.notStrictEqual(entries, helper.appendRecord(entries, "not json"),
  "malformed records should return an independently owned list");
assert.deepStrictEqual(helper.appendRecord(entries, "not json"), entries,
  "malformed clipboard records changed the current model");

const withThumbnail = helper.updateThumbnail(entries, 1, "/tmp/cached.png");
assert.deepStrictEqual(withThumbnail.map(entry => entry.index), [0, 1],
  "thumbnail update changed the model identity or order");
assert.strictEqual(withThumbnail[0].thumb, "",
  "thumbnail update changed the wrong clipboard entry");
assert.strictEqual(withThumbnail[1].thumb, "/tmp/cached.png",
  "thumbnail update did not target the requested clipboard entry");
assert.strictEqual(entries[1].thumb, "",
  "thumbnail update mutated the prior model in place");

const afterDelete = helper.removeRecord(withThumbnail, 1);
assert.deepStrictEqual(afterDelete.map(entry => entry.index), [0],
  "in-place clipboard deletion did not remove exactly the requested stable entry");
assert.deepStrictEqual(withThumbnail.map(entry => entry.index), [0, 1],
  "in-place clipboard deletion mutated the prior model");
assert.notStrictEqual(afterDelete, withThumbnail,
  "in-place clipboard deletion did not return an independently owned list");
assert.deepStrictEqual(helper.removeRecord(withThumbnail, 99), withThumbnail,
  "deleting an absent clipboard index changed the model");

let queueState = helper.enqueueThumbnail([], {}, 1);
assert.deepStrictEqual(queueState.queue, [1],
  "binary clipboard entry was not queued for lazy thumbnail loading");
queueState = helper.enqueueThumbnail(queueState.queue, queueState.known, 1);
assert.deepStrictEqual(queueState.queue, [1],
  "duplicate thumbnail request was queued twice");
queueState = helper.enqueueThumbnail(queueState.queue, queueState.known, -1);
assert.deepStrictEqual(queueState.queue, [1],
  "invalid thumbnail index was accepted");

assert.strictEqual(helper.globMatch("awtarchy-text", "awtarchy*"), true,
  "trailing wildcard did not match a clipboard label prefix");
assert.strictEqual(helper.globMatch("prefix-awtarchy-text", "awtarchy*"), false,
  "trailing wildcard ignored the requested prefix anchor");
assert.strictEqual(helper.globMatch("text-awtarchy", "*awtarchy"), true,
  "leading wildcard did not match a clipboard label suffix");
assert.strictEqual(helper.globMatch("text-awtarchy-suffix", "*awtarchy"), false,
  "leading wildcard ignored the requested suffix anchor");
assert.strictEqual(helper.globMatch("before-awtarchy-after", "*awtarchy*"), true,
  "leading and trailing wildcards did not match text containing the query");
assert.strictEqual(helper.globMatch("awtZZZarchy", "awt*archy"), true,
  "middle wildcard did not match arbitrary text");
assert.strictEqual(helper.globMatch("AWTARCHY-TEXT", "awtarchy*"), true,
  "wildcard matching was not case-insensitive");
assert.strictEqual(helper.globMatch("awtarchy[1]-text", "awtarchy[1]*"), true,
  "wildcard search treated regex metacharacters as executable syntax");
assert.strictEqual(helper.globMatch("anything at all", "*"), true,
  "a wildcard-only query did not match all clipboard labels");

let transition = helper.requestListLoad(false, false);
assert.deepStrictEqual(transition, {
  startNow: true,
  stopNow: false,
  restartPending: false
}, "idle clipboard list did not start immediately");

transition = helper.requestListLoad(true, false);
assert.deepStrictEqual(transition, {
  startNow: false,
  stopNow: true,
  restartPending: true
}, "active clipboard list was restarted before its old process exited");

transition = helper.requestListLoad(false, true);
assert.deepStrictEqual(transition, {
  startNow: false,
  stopNow: false,
  restartPending: true
}, "clipboard reopen did not wait for the stopping process to exit");

assert.deepStrictEqual(helper.finishListLoad(true, true), {
  startNext: true,
  keepLoading: true
}, "pending clipboard restart was not continued after process exit");
assert.deepStrictEqual(helper.finishListLoad(true, false), {
  startNext: false,
  keepLoading: false
}, "closed clipboard restarted a stale list process");

const stableImageKey = "id:299:" + "a".repeat(40);
const stableTextKey = "id:300:-";
const stableImage = helper.parseRecord(JSON.stringify({index:1,key:stableImageKey,label:"image",thumb:"",binary:true}));
const stableText = helper.parseRecord(JSON.stringify({index:0,key:stableTextKey,label:"text",thumb:"",binary:false}));
assert.ok(stableImage && stableText, "native clipboard identity was rejected");
assert.strictEqual(helper.parseRecord(JSON.stringify({index:0,key:"id:300:bad",label:"bad",thumb:"",binary:false})), null);
assert.strictEqual(helper.parseRecord(JSON.stringify({index:0,key:"id:300:-",label:"bad",thumb:"",binary:true})), null);
const snapshot = [stableText, stableImage];
assert.strictEqual(helper.reconcileSnapshot(snapshot, snapshot.map(entry => Object.assign({}, entry))), snapshot,
  "unchanged warm refresh replaced the visible model");
const thumbSnapshot = helper.updateThumbnail(snapshot, stableImageKey, "/tmp/image.png");
const newText = helper.parseRecord(JSON.stringify({index:0,key:"id:301:-",label:"new",thumb:"",binary:false}));
const shifted = helper.reconcileSnapshot(thumbSnapshot, [
  newText, Object.assign({}, stableText, {index:1}), Object.assign({}, stableImage, {index:2})
]);
assert.deepStrictEqual(shifted.map(entry => entry.key), ["id:301:-", stableTextKey, stableImageKey],
  "inserting a new copy changed existing native identities");
assert.strictEqual(shifted[2].thumb, "/tmp/image.png", "thumbnail was lost after positional indexes shifted");
assert.strictEqual(shifted[1].thumb, "", "thumbnail attached to a different clipboard entry");
assert.deepStrictEqual(helper.removeRecord(shifted, stableTextKey).map(entry => entry.key), ["id:301:-", stableImageKey]);
const stableQueue = helper.enqueueThumbnail([], {}, stableImageKey);
assert.deepStrictEqual(helper.enqueueThumbnail(stableQueue.queue, stableQueue.known, stableImageKey).queue, [stableImageKey]);
assert.deepStrictEqual(helper.reconcileSnapshot(snapshot, []), [], "confirmed empty history retained stale rows");

console.log("PASS: progressive clipboard model preserves native identities, snapshots, in-place deletion, wildcard matching, and restart ordering.");
NODE

require_source 'import "ClipboardLoadState.js" as ClipboardLoadState' \
  'Clipboard menu does not use the tested progressive-load model'
require_source 'stdout: SplitParser {' \
  'Clipboard list still waits for the complete process output'
require_source 'onRead: line => root.appendClipboardRecord(line)' \
  'Clipboard list does not append records as they arrive'
require_source 'property var incomingEntries: []' \
  'Clipboard refresh has no retained-row staging model'
require_source 'incomingEntries = [];' \
  'Clipboard refresh does not reset the incoming model'
require_source 'ClipboardLoadState.reconcileSnapshot(entries, incomingEntries)' \
  'Clipboard does not reconcile the visible model without replacing unchanged rows'
require_source 'if (retainingSnapshot)' \
  'Warm clipboard refresh still progressively discards retained rows'
require_source 'clipboardPublishBatch.start();' \
  'Cold clipboard refresh does not coalesce later records'
require_source 'id: clipboardPublishBatch' \
  'Clipboard has no frame-batched progressive publisher'
require_source 'id: clipboardListRefresh' \
  'Clipboard refresh is not deferred until after the popup maps'
require_source 'interval: 120' \
  'Clipboard first-frame refresh delay changed unexpectedly'
require_source 'ClipboardLoadState.requestListLoad(' \
  'Clipboard list does not use the tested stop-before-restart lifecycle'
require_source 'ClipboardLoadState.enqueueThumbnail(' \
  'Clipboard menu does not deduplicate lazy thumbnail requests'
require_source 'ClipboardLoadState.globMatch(' \
  'Clipboard wildcard searches do not use the tested glob matcher'
require_source 'query.indexOf("*") >= 0' \
  'Clipboard search does not switch to glob semantics when a wildcard is present'
require_source '[root.backend, "thumb", root.activeThumbnailKey]' \
  'Clipboard menu does not request thumbnails through the lazy backend action'
require_source 'reuseItems: true' \
  'Clipboard list does not recycle delegates while scrolling'
require_source 'cacheBuffer: 0' \
  'Clipboard list eagerly instantiates rows outside the visible viewport'
require_source 'objectProp: "key"' \
  'Clipboard list has no stable key for in-place thumbnail updates'
require_source 'visible: root.listLoading && root.entries.length === 0' \
  'Clipboard menu has no initial loading state'
require_source 'text: "Loading clipboard history…"' \
  'Clipboard loading state has no user-visible label'
require_source 'visible: !root.listLoading && root.entries.length === 0' \
  'Clipboard menu has no empty-history state'
require_source 'text: "No clipboard matches"' \
  'Clipboard menu leaves an empty search result blank'
require_source 'height: binaryRow' \
  'Binary clipboard rows do not reserve their final geometry'
require_source 'Layout.preferredWidth: row.binaryRow ? row.thumbnailSize : 0' \
  'Thumbnail arrival still shifts the row text horizontally'
require_source 'ListView.onReused: queueThumbnailIfNeeded()' \
  'Recycled clipboard delegates do not request needed thumbnails'
require_source '|| (legacySnapshotValid && !listLoading));' \
  'Legacy positional records may act on a changing raw list'
require_source 'legacySnapshotValid = exitCode === 0;' \
  'Failed refresh can leave stale legacy positional records actionable'
require_source '|| (wasStopping && clipboardWindow.visible && clipboardListRefresh.running);' \
  'Cancelled refresh can flash an empty state during rapid reopen'
require_source 'id: clipboardContent' \
  'Clipboard list and status/detail surfaces do not share one layout cell container'
require_source 'id: clipboardStatus' \
  'Clipboard status overlay is not inside the shared clipboard content container'
require_source 'id: clipboardDetail' \
  'Clipboard detail surface is not inside the shared clipboard content container'
require_source 'function deleteEntry(entry)' \
  'Clipboard menu has no per-entry delete action'
require_source 'deletingEntryKey = entry.key;' \
  'Clipboard delete action does not remember the stable backend row index'
require_source 'deleteViewportY = clipboardList.contentY;' \
  'Clipboard delete action does not capture the current viewport'
require_source 'deleteProcess.exec([backend, "delete", entry.key]);' \
  'Clipboard delete action does not target the stable backend row index'
require_source 'ClipboardLoadState.removeRecord(entries, deletedKey)' \
  'Successful clipboard deletion does not remove only the deleted live row'
require_source 'clipboardList.contentY = Math.max(minY, Math.min(maxY, savedY));' \
  'Clipboard deletion does not restore the prior viewport after the model update'
require_source 'id: deleteProcess' \
  'Clipboard deletion does not use a dedicated process lifecycle'
require_source 'onExited: (exitCode, exitStatus) => root.finishDelete(exitCode)' \
  'Clipboard deletion does not use the in-place completion path'
require_source 'id: deleteButton' \
  'Clipboard rows have no permanent-delete control'
require_source 'root.deleteEntry(row.modelData);' \
  'Clipboard row delete control is not wired to the selected model entry'

python3 - "$QML" <<'PY'
from pathlib import Path
import re
import sys

text = Path(sys.argv[1]).read_text()
match = re.search(r'Process \{\n\s+id: deleteProcess(?P<body>.*?)\n\s+\}', text, re.S)
if not match:
    raise SystemExit('FAIL: could not isolate clipboard delete process')
if 'beginListLoad' in match.group('body'):
    raise SystemExit('FAIL: clipboard deletion still reloads the full list and resets the viewport')

finish = re.search(r'function finishDelete\(exitCode\) \{(?P<body>.*?)\n    \}', text, re.S)
if not finish:
    raise SystemExit('FAIL: clipboard menu has no in-place delete completion function')
if 'beginListLoad' in finish.group('body'):
    raise SystemExit('FAIL: in-place clipboard delete completion still performs a full list reload')

open_block = re.search(r'function finishPreparedOpen\([^)]*\) \{(?P<body>.*?)\n    \}', text, re.S)
if not open_block or 'clipboardList.positionViewAtBeginning();' not in open_block.group('body'):
    raise SystemExit('FAIL: normal clipboard opening no longer starts at the configured edge')
if 'clipboardListRefresh.restart();' not in open_block.group('body'):
    raise SystemExit('FAIL: clipboard opening does not defer the backend refresh behind first paint')

start_load = re.search(r'function startListLoadNow\(\) \{(?P<body>.*?)\n    \}', text, re.S)
if not start_load:
    raise SystemExit('FAIL: clipboard menu has no startListLoadNow() function')
if 'entries = [];' in start_load.group('body'):
    raise SystemExit('FAIL: clipboard refresh still blanks retained rows before fresh data arrives')
if 'incomingEntries = [];' not in start_load.group('body'):
    raise SystemExit('FAIL: clipboard refresh does not reset the incoming staging model')

delegate = text.split("delegate: Rectangle {", 1)[1].split("id: clipboardScrollBar", 1)[0]
assert "Behavior on opacity" not in delegate and "opacity: 0" not in delegate, \
    "Clipboard rows still flash or stagger independently"
assert "ClipboardLoadState.removeRecord(incomingEntries, deletedKey)" in finish.group("body"), \
    "An in-flight snapshot can resurrect a deleted row"
assert "deletedDuringRefresh[record.key] === true" in text, \
    "An incoming record can resurrect a deleted row"
assert "listLoading = true;\n        panelPresented = true;" in open_block.group("body"), \
    "Clipboard can briefly show an empty state before the initial refresh begins"
print('PASS: stable viewport, coherent warm snapshots, immediate cold loading, and no per-row fades.')
PY

# Keep the list, status and detail surfaces in one layout cell. The new
# presentation deliberately removes per-delegate opacity animations.
if grep -A5 -F 'id: clipboardList' "$QML" | grep -Fq 'Layout.row:'; then
  fail 'Clipboard ListView still participates directly in the outer GridLayout'
fi
if grep -A5 -F 'id: clipboardStatus' "$QML" | grep -Fq 'Layout.row:'; then
  fail 'Clipboard status overlay still participates directly in the outer GridLayout'
fi
if grep -A5 -F 'id: clipboardDetail' "$QML" | grep -Fq 'Layout.row:'; then
  fail 'Clipboard detail surface still participates directly in the outer GridLayout'
fi

printf '%s\n' 'Clipboard progressive-load regression test passed.'
