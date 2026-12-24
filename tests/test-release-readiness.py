#!/usr/bin/env python3
"""Offline release publication gate and retired publisher regression tests."""
from __future__ import annotations

import importlib.util
import http.server
import json
import os
from pathlib import Path
import tempfile
import threading
import urllib.error
import urllib.request
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "tests/release-tools/check-release-readiness.py"
spec = importlib.util.spec_from_file_location("awtarchy_release_readiness", PATH)
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


class Response:
    def __init__(self, value):
        self.value = json.dumps(value).encode()

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        pass

    def read(self, limit):
        return self.value[:limit]


def issue(number, *, pr=False, state="open"):
    value = {"number": number, "state": state}
    if pr:
        value["pull_request"] = {"url": "https://api.github.com/example"}
    return value


assert gate.ALLOWED_OPEN_ISSUES == frozenset({229, 295})
assert gate.classify([issue(229), issue(295)]) == ([], [])
assert gate.classify([issue(229, pr=True), issue(295), issue(355),
                      issue(374, pr=True), issue(386)]) == (
    [355, 386], [229, 374])
assert gate.classify([]) == ([], [])

# Historical approved v4.4.0/v4.4.1 exceptions and a separate *proposed*
# v4.4.2-only carry-forward set requiring final exact-version approval.
# Default/no-version and any later release still fail closed. The stale
# v4.4.7/v4.4.8 "Proposed" keys and the unrecorded v4.4.9 approval were
# removed (#94): published versions inherit nothing.
deferred = frozenset({347, 348, 349, 352, 354, 355,
                      383, 384, 386, 389, 396, 397})
proposed_v441 = frozenset({383, 386, 397})
assert gate.VERSION_DEFERRED_ISSUES == {
    "v4.4.0": deferred,
    "v4.4.1": proposed_v441,
    "v4.4.2": proposed_v441,
    "v4.4.3": frozenset({397}),
    "v4.4.4": frozenset({397}),
    "v4.4.5": frozenset({397}),
    "v4.4.6": frozenset({397}),
}

# Governance contract (#94): every version-specific deferral key must have a
# matching release-governance record, so an approval can never exist only in
# code. The historical audit trail was relocated from AGENTS.md to
# docs/RELEASE_DEFERRALS.md in the v4.8.3 cycle; the durable authorization
# model stays in AGENTS.md and this coupling now reads the deferral document.
# A missing document raises (fail closed), exactly as a missing AGENTS.md did.
deferral_headings = [line for line in
                     (ROOT / "docs/RELEASE_DEFERRALS.md")
                     .read_text(encoding="utf-8").splitlines()
                     if line.startswith("### ")]
for version in gate.VERSION_DEFERRED_ISSUES:
    assert any(version in heading for heading in deferral_headings), (
        f"VERSION_DEFERRED_ISSUES[{version!r}] has no docs/RELEASE_DEFERRALS.md record")
assert gate.classify([issue(n) for n in sorted(deferred)],
                     version="v4.4.0") == ([], [])
assert gate.classify([issue(n) for n in sorted(deferred)],
                     version="v4.4.1") == (sorted(deferred - proposed_v441), [])
assert gate.classify([issue(n) for n in sorted(proposed_v441)],
                     version="v4.4.1") == ([], [])
assert gate.classify([issue(n) for n in sorted(deferred)],
                     version="v4.4.2") == (sorted(deferred - proposed_v441), [])
assert gate.classify([issue(n) for n in sorted(proposed_v441)],
                     version="v4.4.2") == ([], [])
assert gate.classify([issue(n) for n in sorted(deferred)],
                     version="v4.4.3") == (sorted(deferred - {397}), [])
assert gate.classify([issue(229), issue(295), issue(397)], version="v4.4.3") == ([], [])
assert gate.classify([issue(397), issue(420, pr=True), issue(383)],
                     version="v4.4.3") == ([383], [420])
assert gate.classify([issue(397, pr=True)], version="v4.4.3") == ([], [397])
assert gate.classify([issue(229), issue(295), issue(397)], version="v4.4.4") == ([], [])
assert gate.classify([issue(397), issue(421, pr=True), issue(383)],
                     version="v4.4.4") == ([383], [421])
assert gate.classify([issue(397, pr=True)], version="v4.4.4") == ([], [397])
assert gate.classify([issue(229), issue(295), issue(397)], version="v4.4.5") == ([], [])
assert gate.classify([issue(397), issue(422, pr=True), issue(383)],
                     version="v4.4.5") == ([383], [422])
assert gate.classify([issue(397, pr=True)], version="v4.4.5") == ([], [397])
assert gate.classify([issue(229), issue(295), issue(397)], version="v4.4.6") == ([], [])
assert gate.classify([issue(397), issue(423), issue(424, pr=True)],
                     version="v4.4.6") == ([423], [424])
assert gate.classify([issue(397, pr=True)], version="v4.4.6") == ([], [397])
# The removed v4.4.7/v4.4.8/v4.4.9 keys fail closed like any unnamed
# version: their former deferral sets block again (#94).
assert gate.classify([issue(229), issue(295), issue(397), issue(432), issue(433)],
                     version="v4.4.7") == ([397, 432, 433], [])
assert gate.classify([issue(229), issue(295)], version="v4.4.7") == ([], [])
assert gate.classify([issue(397), issue(432), issue(433), issue(428),
                      issue(435, pr=True)], version="v4.4.8") == (
                          [397, 428, 432, 433], [435])
assert gate.classify([issue(432)], version="v4.4.9") == ([432], [])
assert gate.classify([issue(432, pr=True)], version="v4.4.9") == ([], [432])
assert gate.classify([issue(432)], version="v4.4.10") == ([432], [])
assert gate.classify([issue(383), issue(386), issue(397),
                      issue(400), issue(418, pr=True)],
                     version="v4.4.2") == ([400], [418])
assert gate.classify([issue(n) for n in sorted(deferred)]) == (sorted(deferred), [])
assert gate.classify([issue(397), issue(398), issue(392, pr=True),
                      issue(229), issue(295)], version="v4.4.0") == ([398], [392])
assert gate.classify([issue(397, pr=True)], version="v4.4.0") == ([], [397])
assert gate.classify([issue(397), issue(400, pr=True)], version="v4.4.0") == ([], [400])
assert gate.classify([issue(383), issue(386), issue(397),
                      issue(398), issue(417, pr=True)],
                     version="v4.4.1") == ([398], [417])
assert gate.classify([issue(383), issue(386), issue(397),
                      issue(398), issue(417, pr=True)]) == (
    [383, 386, 397, 398], [417])

calls = []
pages = [
    [issue(n) for n in range(1, 101)],
    [issue(374, pr=True), issue(229, pr=True)],
]
def opener(request, timeout):
    calls.append((request.full_url, request.get_header("Authorization"), timeout))
    return Response(pages[len(calls) - 1])

fetched = gate.fetch_open_items("dillacorn/awtarchy", "fake-test-token", opener)
assert len(fetched) == 102
assert len(calls) == 2
assert all(value[1] == "Bearer fake-test-token" and value[2] == 20
           for value in calls)
assert calls[1][0].endswith("page=2")

for malformed in ({"message": "API failure"}, [issue(1, state="closed")],
                  [{"number": "386", "state": "open"}],
                  [{"number": 0, "state": "open"}]):
    try:
        gate.fetch_open_items("dillacorn/awtarchy", "token",
                              lambda request, timeout: Response(malformed))
    except ValueError:
        pass
    else:
        raise AssertionError("Malformed GitHub response was accepted")

try:
    gate.fetch_open_items("dillacorn/awtarchy", "", opener)
except ValueError:
    pass
else:
    raise AssertionError("Unauthenticated release readiness allowed")

# --- Review finding 7: the default opener never forwards the GitHub token to
# an unintended origin. Environment proxies are excluded, and cross-origin
# redirects are refused instead of leaking the Bearer header.
class RedirectTarget(http.server.BaseHTTPRequestHandler):
    received = []

    def do_GET(self):
        RedirectTarget.received.append(
            (self.path, self.headers.get("Authorization")))
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"[]")

    def log_message(self, *_):
        pass


class RedirectSource(http.server.BaseHTTPRequestHandler):
    target = None
    trigger = None

    def do_GET(self):
        if self.target is None or self.path != self.trigger:
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            self.wfile.write(b"[]")
            return
        self.send_response(302)
        self.send_header("Location", self.target)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


target_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RedirectTarget)
source_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), RedirectSource)
threading.Thread(target=target_server.serve_forever, daemon=True).start()
threading.Thread(target=source_server.serve_forever, daemon=True).start()
try:
    # A cross-origin redirect is refused and the target never sees the token.
    RedirectSource.target = "http://127.0.0.1:%d/leak" % target_server.server_port
    RedirectSource.trigger = "/issues"
    RedirectTarget.received = []
    request = urllib.request.Request(
        "http://127.0.0.1:%d/issues" % source_server.server_port,
        headers={"Authorization": "Bearer dummy-secret"})
    try:
        gate.safe_urlopen(request, 5)
    except urllib.error.URLError:
        pass
    else:
        raise AssertionError("Cross-origin redirect was followed")
    assert RedirectTarget.received == [], RedirectTarget.received

    # Same-origin redirects keep working (existing behavior preserved).
    RedirectSource.target = "/moved"
    RedirectSource.trigger = "/start"
    request = urllib.request.Request(
        "http://127.0.0.1:%d/start" % source_server.server_port,
        headers={"Authorization": "Bearer dummy-secret"})
    with gate.safe_urlopen(request, 5) as response:
        assert response.read() == b"[]"

    # Environment proxies are never used for the credentialed probe: with
    # http_proxy pointed at the target server, a direct connection leaves the
    # target untouched (a proxy-routed request would have recorded it).
    RedirectSource.target = None
    RedirectSource.trigger = None
    RedirectTarget.received = []
    os.environ["http_proxy"] = "http://127.0.0.1:%d" % target_server.server_port
    try:
        request = urllib.request.Request(
            "http://127.0.0.1:%d/issues" % source_server.server_port,
            headers={"Authorization": "Bearer dummy-secret"})
        with gate.safe_urlopen(request, 5) as response:
            assert response.read() == b"[]"
    finally:
        os.environ.pop("http_proxy", None)
    assert RedirectTarget.received == [], RedirectTarget.received
finally:
    RedirectSource.target = None
    RedirectSource.trigger = None
    target_server.shutdown()
    source_server.shutdown()

# Release publishers are retired. Manual publication still requires the
# fail-closed readiness check above and explicit maintainer authorization.
assert not (ROOT / ".github/workflows").exists(), "GitHub Actions were restored"
assert not (ROOT / ".gitea").exists(), "Retired Gitea CI was restored"
for workflow in (ROOT / ".forgejo/workflows").glob("*.yml"):
    text = workflow.read_text(encoding="utf-8")
    assert "gh release create " not in text, workflow

print("PASS: release-readiness API, pagination, exceptions, PRs, and retired publishers")
