#!/usr/bin/env python3
"""Regression coverage for issue #100: a clipboard detail decode that
finishes after the detail view was closed (or replaced) must never
repopulate detailText with content the user explicitly dismissed.

The detailProcess callbacks previously assigned root.detailText /
detailError unconditionally, so a slow `cliphist decode` that completed
after closeDetail (or after openDetail switched entries) wrote stale
content back into the dismissed view. The shipped fix never overlaps
decodes on the shared process: opening another entry queues it and
invalidates the running decode's session, and the queued entry starts
when the running decode exits. This test drives the real extracted QML
logic with Node.
"""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
CLIPBOARD = ROOT / "config/quickshell/awtarchy/ClipboardMenu.qml"
source = CLIPBOARD.read_text(encoding="utf-8")

# --- static contracts --------------------------------------------------------
assert "property int detailSession: 0" in source
assert "property int detailProcessSession: 0" in source
assert "property var detailPendingEntry: null" in source

open_detail = re.search(r"function openDetail\(entry\) \{.*?\n    \}",
                        source, re.DOTALL).group(0)
close_detail = re.search(r"function closeDetail\(\) \{.*?\n    \}",
                        source, re.DOTALL).group(0)
assert "detailSession += 1;" in open_detail
assert "detailProcessSession = detailSession;" in open_detail
# The direct-start path must record the new session before exec.
assert open_detail.index("detailProcessSession = detailSession;") \
    < open_detail.index("detailProcess.exec(")
# The replacement path queues instead of overlapping decodes.
assert "if (detailProcess.running)" in open_detail
assert "detailPendingEntry = entry;" in open_detail
assert "detailSession += 1;" in close_detail
assert "detailPendingEntry = null;" in close_detail

detail_process = source[source.index("id: detailProcess"):]
handlers = re.findall(r"onStreamFinished: \{(.*?)\n            \}",
                      detail_process, re.DOTALL)
assert len(handlers) == 2, "expected stdout and stderr stream handlers"
for body in handlers:
    assert "root.detailProcessSession !== root.detailSession" in body, \
        "stream handler lost its session guard"
process_exit = re.search(r"\n        onExited: \{(.*?)\n        \}",
                         detail_process, re.DOTALL)
assert process_exit, "detailProcess lost its exit handler"
assert "root.detailProcessSession !== root.detailSession" \
    in process_exit.group(1), "process exit handler lost its session guard"
assert "root.detailPendingEntry" in process_exit.group(1), \
    "process exit handler does not start the queued entry"

qmlformat = Path("/usr/lib/qt6/bin/qmlformat")
if qmlformat.is_file():
    subprocess.run([str(qmlformat), str(CLIPBOARD)],
                   capture_output=True, check=True, timeout=30)

# --- behavioral coverage of the shipped QML logic ---------------------------
assert shutil.which("node"), "Node.js is required for the detail-session regression"

stdout_handler, stderr_handler = handlers
exit_handler = process_exit.group(1)

with tempfile.TemporaryDirectory(prefix="awtarchy-detail-session-") as tmp:
    snippet_dir = Path(tmp)

    def write_snippet(name: str, text: str) -> str:
        path = snippet_dir / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    paths = {
        "open": write_snippet("open.js", open_detail),
        "close": write_snippet("close.js", close_detail),
        "stdout": write_snippet("stdout.js", stdout_handler),
        "stderr": write_snippet("stderr.js", stderr_handler),
        "exit": write_snippet("exit.js", exit_handler),
    }

    js = """
const fs = require("fs");
const state = {
    detailEntry: null, detailText: "", detailError: "",
    detailLoading: false, detailOpen: false,
    detailSession: 0, detailProcessSession: 0, detailPendingEntry: null,
    settingsOpen: true, settingsMessage: "stale",
    backend: "/bin/cliphist",
    actionReady: () => true,
    settingsPanel: { resetCopySelection() {} },
    detailProcess: {
        running: false,
        execs: [],
        exec(args) { this.execs.push(args); this.running = true; },
    },
    clipboardWindow: { visible: false },
    search: { focused: 0, forceActiveFocus() { this.focused += 1; } },
    detailTextArea: { focused: 0, forceActiveFocus() { this.focused += 1; } },
    Qt: { callLater(fn) { fn(); } },
};
state.root = state;
let failures = 0;
function check(ok, description) {
    if (!ok) { failures += 1; console.error("FAIL: " + description); }
}
// eval inside `with` keeps the QML root-property scope for bare identifiers
// while `root.*` references resolve through state.root.
function bindFile(path) {
    const src = fs.readFileSync(path, "utf8");
    let fn;
    with (state) {
        fn = eval("(" + src.replace(/^function \\w+/, "function") + ")");
    }
    return fn;
}
function bindBodyFile(path, param) {
    const body = fs.readFileSync(path, "utf8");
    let fn;
    with (state) {
        fn = eval("(function(" + param + ") {" + body + "})");
    }
    return fn;
}
const openDetail = bindFile(%s);
const closeDetail = bindFile(%s);
const onStdout = bindBodyFile(%s, "text");
const onStderr = bindBodyFile(%s, "text");
const onExited = bindBodyFile(%s, "");
function reset() {
    state.detailEntry = null; state.detailText = ""; state.detailError = "";
    state.detailLoading = false; state.detailOpen = false;
    state.detailSession = 0; state.detailProcessSession = 0;
    state.detailPendingEntry = null;
    state.detailProcess.running = false; state.detailProcess.execs = [];
    state.detailTextArea.focused = 0;
}
const entryA = { key: "200", binary: false };
const entryB = { key: "199", binary: false };

// 1. Fresh decode: matching session applies stdout, exit, and focus.
reset();
openDetail(entryA);
check(state.detailOpen && state.detailLoading && state.detailProcess.running,
    "openDetail did not start the decode");
check(state.detailProcessSession === state.detailSession && state.detailSession === 1,
    "openDetail did not record the new session");
check(state.detailProcess.execs.length === 1 && state.detailProcess.execs[0][2] === "200",
    "openDetail did not exec decode with the entry key");
onStdout("decoded text");
check(state.detailText === "decoded text" && !state.detailLoading,
    "matching stdout was not applied");
check(state.detailTextArea.focused === 1, "matching stdout did not focus the view");
onExited();
check(state.detailError === "", "successful decode produced an error");

// 2. Close while decoding: late stdout/exit must be discarded.
reset();
openDetail(entryA);
closeDetail();
check(!state.detailOpen && state.detailText === "", "closeDetail did not clear");
check(state.detailProcessSession !== state.detailSession,
    "closeDetail did not invalidate the in-flight decode");
onStdout("late decoded text");
check(state.detailText === "", "late stdout repopulated the dismissed view");
check(state.detailTextArea.focused === 0, "late stdout refocused a closed view");
onExited();
check(state.detailError === "" && !state.detailLoading,
    "late exit produced state on the dismissed view");

// 3. Replace while decoding: the running decode is not killed; the newest
//    entry is queued, its output is the only one that may apply, and the
//    queued decode starts when the running one exits.
reset();
openDetail(entryA);
openDetail(entryB);
check(state.detailEntry === entryB && state.detailSession === 2
        && state.detailPendingEntry === entryB,
    "second openDetail did not queue the newest entry");
check(state.detailProcess.execs.length === 1,
    "replacement started an overlapping decode");
onStdout("stale entry A text");
check(state.detailText === "", "stale stdout from the replaced entry applied");
state.detailProcess.running = false;
onExited();
check(state.detailProcess.execs.length === 2
        && state.detailProcess.execs[1][2] === "199",
    "queued entry was not started when the running decode exited");
onStdout("fresh entry B text");
check(state.detailText === "fresh entry B text",
    "newest entry stdout was discarded");
onExited();
check(state.detailError === "", "replaced-entry exit produced an error");

// 4. A queued entry is dropped when the view closes before the running
//    decode exits.
reset();
openDetail(entryA);
openDetail(entryB);
closeDetail();
check(state.detailPendingEntry === null,
    "closeDetail did not drop the queued entry");
state.detailProcess.running = false;
onExited();
check(state.detailProcess.execs.length === 1,
    "closed view started the queued decode");
check(state.detailText === "" && !state.detailOpen,
    "closed view received late state");

// 5. stderr error on the matching session applies; stale stderr is dropped.
reset();
openDetail(entryA);
onStderr("decode failed\\nsecond line");
check(state.detailError === "decode failed", "matching stderr was not applied");
reset();
openDetail(entryA);
closeDetail();
onStderr("late failure");
check(state.detailError === "", "stale stderr wrote to the dismissed view");

// 6. Empty successful decode surfaces the established empty-content error.
reset();
openDetail(entryA);
onStdout("");
onExited();
check(state.detailError === "Clipboard text is empty or unavailable",
    "empty decode lost its empty-content error");

if (failures > 0) process.exit(1);
""" % tuple(repr(p) for p in (paths["open"], paths["close"],
                              paths["stdout"], paths["stderr"], paths["exit"]))

    result = subprocess.run(["node", "-e", js], capture_output=True, text=True,
                            timeout=30)
    assert result.returncode == 0, result.stderr

print("PASS: clipboard detail decodes are session-guarded and serialized; "
      "closed or replaced views never receive late content, valid decodes "
      "are unchanged")