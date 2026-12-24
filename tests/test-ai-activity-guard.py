#!/usr/bin/env python3
"""Issue #80: AI inference activity guard verdicts, fail-closed recovery,
preference handling, backend discovery and compositor/runtime integration.

Exercises the real shared guard as a subprocess against loopback-only mock
backends, fake systemctl output and a fake /proc tree. No real inference, no
real suspend, no user state is touched.
"""
import http.server
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.parse

ROOT = Path(__file__).resolve().parents[1]
HELPER = ROOT / "config/awtarchy/scripts/ai_activity_guard.py"
assert HELPER.is_file(), HELPER

spec = importlib.util.spec_from_file_location("ai_activity_guard", HELPER)
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)

# ---------------------------------------------------------------------------
# Pure parsing units
# ---------------------------------------------------------------------------

assert guard.valid_url("http://127.0.0.1:8083")
assert guard.valid_url("https://localhost:9999/x")
assert not guard.valid_url("")
assert not guard.valid_url(None)
assert not guard.valid_url("ftp://127.0.0.1")
assert not guard.valid_url("http://user:pass@127.0.0.1")
assert not guard.valid_url("http://127.0.0.1 with space")
assert not guard.valid_url("not a url")

# Credential-gating classifier: only literal loopback/localhost endpoints may
# ever receive a Strata API key. The check is literal (no DNS) and rejects
# prefix-spoofing such as 127.0.0.1.evil.com.
assert guard.loopback_url("http://127.0.0.1:8083")
assert guard.loopback_url("http://127.0.1.55:80")
assert guard.loopback_url("http://localhost:11434")
assert guard.loopback_url("http://[::1]:8083")
assert not guard.loopback_url("http://192.0.2.5:8080")
assert not guard.loopback_url("http://10.0.0.1:8080")
assert not guard.loopback_url("http://172.16.0.1:8080")
assert not guard.loopback_url("http://example.com:8080")
assert not guard.loopback_url("http://127.0.0.1.evil.com:8080")
assert not guard.loopback_url("http://not-localhost:80")
assert not guard.loopback_url("http://127:80")
assert not guard.loopback_url("")
assert not guard.loopback_url(None)

# The Strata CLI prints the JSON object followed by a human-readable line.
parsed = guard.parse_first_json_object(
    '{"schema_version": 1, "ok": true, "running": []}\nqwen4: ready at http://x\n')
assert parsed == {"schema_version": 1, "ok": True, "running": []}
assert guard.parse_first_json_object("no json here\n") is None
assert guard.parse_first_json_object("{broken\n") is None

assert guard.parse_requests_processing(
    "# HELP llamacpp:requests_processing Requests running\n"
    "# TYPE llamacpp:requests_processing gauge\n"
    "llamacpp:requests_processing 0\n") == 0.0
assert guard.parse_requests_processing(
    'llamacpp:requests_processing{slot="0"} 1\n'
    'llamacpp:requests_processing{slot="1"} 2\n') == 3.0
assert guard.parse_requests_processing("llama:requests_processing 4\n") == 4.0
assert guard.parse_requests_processing(
    "llamacpp:tokens_predicted_total 99\n") is None

def unit(argv=(), environment=""):
    return {"exec_argv": list(argv), "environment": environment}

assert guard.llama_metrics_enabled(unit(["/usr/bin/llama-server", "--metrics"]))
assert guard.llama_metrics_enabled(unit(["--metrics=true"]))
assert guard.llama_metrics_enabled(unit(environment="LLAMA_ARG_ENDPOINT_METRICS=1"))
assert guard.llama_metrics_enabled(unit(environment="FOO=bar LLAMA_ARG_ENDPOINT_METRICS=true"))
assert not guard.llama_metrics_enabled(unit(environment="LLAMA_ARG_ENDPOINT_METRICS=0"))
assert not guard.llama_metrics_enabled(unit(["/usr/bin/llama-server", "--port", "8080"]))

assert guard.llama_endpoint(unit(["--host", "0.0.0.0", "--port", "9090"])) \
    == "http://127.0.0.1:9090"
assert guard.llama_endpoint(unit(["--port=8081"])) == "http://127.0.0.1:8081"
assert guard.llama_endpoint(unit([])) == "http://127.0.0.1:8080"
assert guard.llama_endpoint(unit(["--port", "not-a-port"])) == "http://127.0.0.1:8080"

# Bare IPv6 loopback hosts must be bracketed: http://::1:8080 is
# unparseable at connect time and would leave a probeable backend
# permanently unknown (false permanent suspend deferral).
assert guard.endpoint_url("::1", "8083") == "http://[::1]:8083"
assert guard.endpoint_url("[::1]", "8083") == "http://[::1]:8083"
assert guard.endpoint_url("127.0.0.1", "8080") == "http://127.0.0.1:8080"
assert guard.endpoint_url("localhost", "80") == "http://localhost:80"
assert guard.endpoint_url("", "8080") is None
assert guard.endpoint_url(None, "8080") is None
assert guard.endpoint_url("bad host", "8080") is None
_split = urllib.parse.urlsplit(guard.endpoint_url("::1", "8083"))
assert _split.hostname == "::1" and _split.port == 8083
assert guard.llama_endpoint(
    unit(["/usr/bin/llama-server", "--host", "::1", "--port", "8083"])) \
    == "http://[::1]:8083"
assert guard.llama_endpoint(
    unit(["/usr/bin/llama-server", "--host=[::1]", "--port=8083"])) \
    == "http://[::1]:8083"
assert guard.llama_endpoint(
    unit(["/usr/bin/llama-server", "--host", "bad host"])) is None

# ---------------------------------------------------------------------------
# Subprocess harness against fake backends
# ---------------------------------------------------------------------------

class Fixture(http.server.BaseHTTPRequestHandler):
    """Loopback stand-in for a Strata engine or llama-server metrics endpoint."""

    state = {"status_body": b"{}", "require_auth": None, "seen": []}

    def do_GET(self):
        auth = self.headers.get("Authorization", "")
        self.state["seen"].append((self.path, auth))
        if self.state["require_auth"] and auth != "Bearer " + self.state["require_auth"]:
            body = b'{"error": {"message": "missing or wrong API key"}}'
            self.send_response(401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if self.path == "/status":
            body = self.state["status_body"]
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
        elif self.path == "/metrics":
            body = self.state["status_body"]
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
        else:
            self.send_error(404)
            return
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def reset_fixture(status_body, require_auth=None):
    Fixture.state = {"status_body": status_body, "require_auth": require_auth,
                     "seen": []}


with tempfile.TemporaryDirectory(prefix="awtarchy-ai-guard-") as temporary:
    home = Path(temporary)
    bin_dir = home / "bin"
    bin_dir.mkdir()
    state_dir = home / "state"
    proc_dir = home / "proc"
    proc_dir.mkdir()

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fixture)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    endpoint = "http://127.0.0.1:%d" % server.server_port
    llama_server = None
    llama_thread = None

    # Fake Strata CLI: prints the JSON payload from a file plus the same
    # trailing human line the real CLI prints.
    strata_json = home / "strata-status.json"
    strata_cli = bin_dir / "strata"
    strata_cli.write_text(
        '#!/usr/bin/env bash\n'
        '[[ "${1:-}" == launch ]] || exit 1\n'
        '[[ "${2:-}" == --status ]] || exit 1\n'
        '[[ "${AWTARCHY_TEST_STRATA_FAIL:-0}" == 1 ]] && exit 1\n'
        'cat "%s"\n'
        'echo "qwen4: ready"\n' % strata_json)
    strata_cli.chmod(0o755)

    # Fake systemctl for llama.cpp unit discovery and Ollama service state.
    units_file = home / "units.txt"
    show_file = home / "show.txt"
    ollama_file = home / "ollama-state.txt"
    systemctl = bin_dir / "systemctl"
    systemctl.write_text(
        '#!/usr/bin/env bash\n'
        'if [[ "${1:-}" == is-active ]]; then\n'
        '  [[ -f "$AWTARCHY_TEST_OLLAMA_FILE" ]] && cat "$AWTARCHY_TEST_OLLAMA_FILE" || printf "inactive\\n"\n'
        '  exit 0\n'
        'fi\n'
        'if [[ "${2:-}" == list-units || "${2:-}" == list-unit-files ]]; then\n'
        '  [[ -f "$AWTARCHY_TEST_UNITS_FILE" ]] && cat "$AWTARCHY_TEST_UNITS_FILE" || true\n'
        '  exit 0\n'
        'fi\n'
        'if [[ "${2:-}" == show ]]; then\n'
        '  [[ "${AWTARCHY_TEST_SHOW_FAIL:-0}" == 1 ]] && exit 1\n'
        '  [[ -f "$AWTARCHY_TEST_SHOW_FILE" ]] && cat "$AWTARCHY_TEST_SHOW_FILE" || true\n'
        '  exit 0\n'
        'fi\n'
        'exit 0\n')
    systemctl.chmod(0o755)
    units_file.write_text("")
    show_file.write_text("")
    ollama_file.write_text("inactive\n")

    base_env = {
        "PATH": "/usr/bin:/bin",
        "HOME": str(home),
        "USER": "tester", "LOGNAME": "tester",
        "XDG_STATE_HOME": str(state_dir),
        "LANG": "C.UTF-8",
        "AI_GUARD_STATE_DIR": str(state_dir / "awtarchy"),
        "AI_GUARD_PROC_DIR": str(proc_dir),
        "AI_GUARD_SYSTEMCTL_BIN": str(systemctl),
        "AI_GUARD_STRATA_BIN": str(strata_cli),
        "AI_GUARD_JOURNAL": "0",
        "AI_GUARD_BUDGET_SECONDS": "6",
        "AI_GUARD_TIMEOUT_CLI_SECONDS": "2",
        "AI_GUARD_TIMEOUT_HTTP_SECONDS": "2",
        "AI_GUARD_TIMEOUT_SYSTEMCTL_SECONDS": "2",
        "AWTARCHY_TEST_UNITS_FILE": str(units_file),
        "AWTARCHY_TEST_SHOW_FILE": str(show_file),
        "AWTARCHY_TEST_OLLAMA_FILE": str(ollama_file),
    }

    def run_guard(*args, env=None, timeout=30):
        result = subprocess.run(
            [sys.executable, str(HELPER), *args],
            env={**base_env, **(env or {})}, cwd=home,
            capture_output=True, text=True, timeout=timeout)
        return result

    def write_launches(running):
        strata_json.write_text(json.dumps({
            "schema_version": 1, "ok": True, "running": running}))

    def clear_state():
        for name in ("ai-sleep-guard", "ai-sleep-guard-probe-failures"):
            path = state_dir / "awtarchy" / name
            if path.exists():
                path.unlink()

    def failures():
        path = state_dir / "awtarchy" / "ai-sleep-guard-probe-failures"
        if not path.exists():
            return 0
        return int(path.read_text().strip())

    try:
        # --- Strata busy/queued defers automatic suspend -------------------
        clear_state()
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": endpoint, "config": None}])
        reset_fixture(json.dumps({"busy": True, "queued": 0,
                                  "phase": "thinking"}).encode())
        result = run_guard("check")
        assert result.returncode == 0, result
        assert "AI processing active" in result.stdout, result.stdout
        assert "busy=true" in result.stdout

        reset_fixture(json.dumps({"busy": False, "queued": 2,
                                  "phase": "waiting"}).encode())
        result = run_guard("check")
        assert result.returncode == 0, result
        assert "queued=2" in result.stdout

        # --- Strata idle clears --------------------------------------------
        reset_fixture(json.dumps({"busy": False, "queued": 0,
                                  "phase": "idle"}).encode())
        result = run_guard("check")
        assert result.returncode == 1, (result.returncode, result.stdout)
        assert result.stdout == ""

        # --- Strata unreachable: fail closed, never silently idle ----------
        dead = "http://127.0.0.1:1"
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": dead, "config": None}])
        result = run_guard("check")
        assert result.returncode == 0, result
        assert "unknown" in result.stdout.lower(), result.stdout
        assert failures() == 1, failures()

        # A clear verdict resets the bounded-recovery counter.
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": endpoint, "config": None}])
        reset_fixture(json.dumps({"busy": False, "queued": 0}).encode())
        assert run_guard("check").returncode == 1
        assert failures() == 0, failures()

        # --- Key-gated /status: in-memory Bearer retry, key never leaks ----
        config_path = home / "launch-qwen4.json"
        config_path.write_text(json.dumps({"key": "synthetic-probe-key"}))
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": endpoint, "config": str(config_path)}])
        reset_fixture(json.dumps({"busy": False, "queued": 0}).encode(),
                      require_auth="synthetic-probe-key")
        result = run_guard("check")
        assert result.returncode == 1, (result.returncode, result.stdout)
        assert any(auth == "Bearer synthetic-probe-key"
                   for _, auth in Fixture.state["seen"]), Fixture.state["seen"]
        assert "synthetic-probe-key" not in result.stdout + result.stderr
        status = run_guard("status")
        assert "synthetic-probe-key" not in status.stdout, status.stdout

        # 401 without any available key stays unknown and defers.
        config_path.write_text(json.dumps({}))
        result = run_guard("check")
        assert result.returncode == 0, result
        assert "API key" in result.stdout, result.stdout

        # --- Credential gating: keys are only ever sent to loopback --------
        # Exercise probe_strata's 401 retry directly with a stubbed HTTP layer
        # (no real network). A non-loopback endpoint must never receive the
        # key; a loopback endpoint receives it exactly once, in memory.
        cred_config = home / "cred-launch.json"
        cred_config.write_text(json.dumps({"key": "synthetic-cred-key"}))
        real_http_get = guard.http_get
        try:
            seen = []

            def _remote_401(url, timeout, bearer=""):
                seen.append(bearer)
                raise urllib.error.HTTPError(
                    url, 401, "Unauthorized", {}, io.BytesIO(b""))

            guard.http_get = _remote_401
            verdict = guard.probe_strata(
                "remote", "http://192.0.2.5:8080", str(cred_config),
                guard.Deadline(10))
            assert verdict["state"] == "unknown", verdict
            assert seen == [""], seen  # the key was never attached
            assert "verified local address" in verdict["detail"], verdict

            seen_keyed = []

            def _loopback_401(url, timeout, bearer=""):
                seen_keyed.append(bearer)
                if bearer == "":
                    raise urllib.error.HTTPError(
                        url, 401, "Unauthorized", {}, io.BytesIO(b""))
                return json.dumps({"busy": False, "queued": 0})

            guard.http_get = _loopback_401
            verdict_keyed = guard.probe_strata(
                "local", endpoint, str(cred_config), guard.Deadline(10))
            assert verdict_keyed["state"] == "idle", verdict_keyed
            assert seen_keyed == ["", "synthetic-cred-key"], seen_keyed
        finally:
            guard.http_get = real_http_get

        # --- Malformed status payload is unknown, not idle -----------------
        config_path.write_text(json.dumps({"key": ""}))
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": endpoint, "config": None}])
        reset_fixture(b"not json at all")
        result = run_guard("check")
        assert result.returncode == 0, result

        # --- Starting-state launches are probed like ready ones ------------
        write_launches([{"name": "cold", "state": "starting",
                         "url": endpoint, "config": None},
                        {"name": "stopped", "state": "stopped",
                         "url": endpoint, "config": None}])
        reset_fixture(json.dumps({"busy": False, "queued": 0}).encode())
        result = run_guard("check")
        assert result.returncode == 1, result
        names = [item["id"] for item in
                 json.loads(run_guard("status").stdout)["backends"]]
        assert "strata:cold" in names and not any(
            n.startswith("strata:stopped") for n in names), names

        # --- CLI failure falls back to the bounded /proc scan --------------
        write_launches([])
        pid_dir = proc_dir / "4321"
        pid_dir.mkdir()
        (pid_dir / "cmdline").write_bytes(
            b"/usr/bin/python3\0-m\0serve.server\0--host\0127.0.0.1\0--port\0"
            + str(server.server_port).encode() + b"\0")
        (pid_dir / "status").write_text(
            "Name:\tpython3\nUid:\t%d\nGid:\t%d\n" % (os.getuid(), os.getuid()))
        result = run_guard("check", env={"AWTARCHY_TEST_STRATA_FAIL": "1"})
        # Strata CLI fails, /proc finds the live server, idle endpoint clears.
        assert result.returncode == 1, (result.returncode, result.stdout)

        reset_fixture(json.dumps({"busy": True, "queued": 0}).encode())
        result = run_guard("check", env={"AWTARCHY_TEST_STRATA_FAIL": "1"})
        assert result.returncode == 0, result
        assert "strata:proc-4321" in result.stdout, result.stdout

        # A serving process without a probeable endpoint is unknown.
        (pid_dir / "cmdline").write_bytes(
            b"/usr/bin/python3\0-m\0serve.server\0")
        result = run_guard("check", env={"AWTARCHY_TEST_STRATA_FAIL": "1"})
        assert result.returncode == 0, result
        assert "probeable endpoint" in result.stdout, result.stdout
        (pid_dir / "cmdline").unlink()
        (pid_dir / "status").unlink()
        pid_dir.rmdir()

        # --- llama.cpp: metrics gauge drives the verdict --------------------
        write_launches([])
        llama_fixture_state = {"status_body": b"", "require_auth": None,
                               "seen": []}

        class LlamaFixture(Fixture):
            state = llama_fixture_state

        llama_server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), LlamaFixture)
        llama_thread = threading.Thread(target=llama_server.serve_forever,
                                        daemon=True)
        llama_thread.start()
        llama_port = llama_server.server_port
        units_file.write_text("llama-server.service\nother.service\n")
        show_file.write_text(
            "Id=llama-server.service\n"
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "UnitFileState=enabled\n"
            "ExecStart={ path=/usr/bin/llama-server ; argv[]=/usr/bin/llama-server"
            " --host 127.0.0.1 --port %d --metrics ; files[]=/usr/bin/llama-server }\n"
            "Environment=\n"
            "\n"
            "Id=other.service\n"
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "UnitFileState=enabled\n"
            "ExecStart={ path=/usr/bin/other-binary ; argv[]=/usr/bin/other-binary }\n"
            "Environment=\n" % llama_port)

        llama_fixture_state["status_body"] = (
            b"# HELP llamacpp:requests_processing Requests running\n"
            b"# TYPE llamacpp:requests_processing gauge\n"
            b"llamacpp:requests_processing 1\n")
        result = run_guard("check")
        assert result.returncode == 0, result
        assert "requests_processing=1" in result.stdout, result.stdout

        llama_fixture_state["status_body"] = (
            b"llamacpp:requests_processing 0\n")
        result = run_guard("check")
        assert result.returncode == 1, (result.returncode, result.stdout)

        # Metrics without the gauge is explicitly unsupported, never idle.
        llama_fixture_state["status_body"] = b"llamacpp:tokens_predicted_total 5\n"
        result = run_guard("status")
        assert result.returncode == 0, result
        payload = json.loads(result.stdout)
        llama_rows = [item for item in payload["backends"]
                      if item["name"] == "llama.cpp"]
        assert llama_rows and llama_rows[0]["state"] == "unsupported", payload
        assert run_guard("check").returncode == 1

        # --- #83: a truncated metrics body is unknown, never a partial parse
        # The busy gauge sits beyond the response cap; parsing the truncated
        # prefix would miss it, classify the backend unsupported, and clear
        # suspend while inference runs (the guard's only fail-open edge).
        llama_fixture_state["status_body"] = (
            b"# awtarchy truncation fixture padding line\n" * 9000 +
            b"llamacpp:requests_processing 5\n")
        result = run_guard("check")
        assert result.returncode == 0, result  # defer, never clear
        payload = json.loads(run_guard("status").stdout)
        llama_rows = [item for item in payload["backends"]
                      if item["name"] == "llama.cpp"]
        assert llama_rows and llama_rows[0]["state"] == "unknown", payload

        # The cap read extends one byte past the limit so truncation is
        # detectable; an exactly-sized body still decodes normally.
        try:
            reset_fixture(b"x" * (guard.MAX_RESPONSE_BYTES + 1))
            guard.http_get(endpoint + "/status", 5)
        except guard.TruncatedResponse:
            pass
        else:
            raise AssertionError("oversized body must raise TruncatedResponse")
        reset_fixture(b"x" * guard.MAX_RESPONSE_BYTES)
        assert len(guard.http_get(endpoint + "/status", 5)) \
            == guard.MAX_RESPONSE_BYTES
        reset_fixture(b"{}")

        # A unit without --metrics is unsupported, not probed.
        show_file.write_text(
            "Id=llama-server.service\n"
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "UnitFileState=enabled\n"
            "ExecStart={ path=/usr/bin/llama-server ; argv[]=/usr/bin/llama-server"
            " --port %d }\n"
            "Environment=\n"
            "Id=other.service\n"
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "UnitFileState=enabled\n"
            "ExecStart={ path=/usr/bin/other-binary ; argv[]=/usr/bin/other-binary }\n"
            "Environment=\n" % llama_port)
        payload = json.loads(run_guard("status").stdout)
        llama_rows = [item for item in payload["backends"]
                      if item["name"] == "llama.cpp"]
        assert llama_rows and llama_rows[0]["state"] == "unsupported", payload

        # Inactive llama unit never defers.
        show_file.write_text(
            "Id=llama-server.service\n"
            "LoadState=loaded\n"
            "ActiveState=inactive\n"
            "UnitFileState=disabled\n"
            "ExecStart={ path=/usr/bin/llama-server ; argv[]=/usr/bin/llama-server }\n"
            "Environment=\n"
            "Id=other.service\n"
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "UnitFileState=enabled\n"
            "ExecStart={ path=/usr/bin/other-binary ; argv[]=/usr/bin/other-binary }\n"
            "Environment=\n")
        units_file.write_text("")
        show_file.write_text("")
        assert run_guard("check").returncode == 1

        # --- #82: a running record with an unprobeable URL stays unknown ----
        # Silently skipping it would let evaluate() see zero backends and
        # clear suspend while inference may be active.
        os.environ["AI_GUARD_STRATA_BIN"] = str(strata_cli)
        try:
            write_launches([{"name": "qwen4", "state": "ready",
                             "url": "not-a-url", "config": None}])
            launches, cli_available, discovery_incomplete = \
                guard.strata_discovery(guard.Deadline(10))
            assert cli_available is True
            assert launches == [("qwen4", None, None)], launches
            assert discovery_incomplete is False, launches
        finally:
            del os.environ["AI_GUARD_STRATA_BIN"]

        # The /proc fallback brackets bare IPv6 hosts instead of emitting
        # the unparseable http://::1:port form.
        scan_proc = home / "proc-scan"
        pid_dir = scan_proc / "4242"
        pid_dir.mkdir(parents=True)
        (pid_dir / "cmdline").write_bytes(
            b"strata\x00-m\x00serve.server\x00--host\x00::1\x00--port\x008083\x00")
        (pid_dir / "status").write_text("Uid:\t%d\n" % os.getuid())
        real_proc_dir = guard.PROC_DIR
        guard.PROC_DIR = str(scan_proc)
        try:
            launches, proc_incomplete = guard.strata_proc_scan()
        finally:
            guard.PROC_DIR = real_proc_dir
        assert launches == [("proc-4242", "http://[::1]:8083", None)], launches
        assert proc_incomplete is False, launches

        # --- Ollama: running service is unsupported, not active -------------
        write_launches([])
        ollama_file.write_text("active\n")
        payload = json.loads(run_guard("status").stdout)
        ollama_rows = [item for item in payload["backends"]
                       if item["name"] == "ollama"]
        assert ollama_rows and ollama_rows[0]["state"] == "unsupported", payload
        assert payload["state"] == "unsupported", payload
        # Residency/running alone must never defer automatic suspend.
        assert run_guard("check").returncode == 1

        # --- Preference: only explicit off disables, malformed stays on -----
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": endpoint, "config": None}])
        reset_fixture(json.dumps({"busy": True, "queued": 0}).encode())
        assert run_guard("check").returncode == 0
        preference = state_dir / "awtarchy" / "ai-sleep-guard"
        preference.parent.mkdir(parents=True, exist_ok=True)
        preference.write_text("banana\n")
        assert run_guard("check").returncode == 0  # malformed -> on
        assert run_guard("enabled").stdout.strip() == "on"
        assert run_guard("set-enabled", "off").returncode == 0
        assert run_guard("enabled").stdout.strip() == "off"
        # Disabled: even a busy backend must clear the suspend decision.
        assert run_guard("check").returncode == 1
        payload = json.loads(run_guard("status").stdout)
        assert payload["state"] == "disabled", payload
        assert run_guard("set-enabled", "on").returncode == 0
        assert failures() == 0  # re-enabling resets bounded-recovery bookkeeping
        assert run_guard("set-enabled", "banana").returncode == 2

        # --- status/diagnose shapes -----------------------------------------
        reset_fixture(json.dumps({"busy": False, "queued": 0}).encode())
        payload = json.loads(run_guard("status").stdout)
        assert payload["enabled"] is True
        assert payload["state"] == "idle", payload
        assert isinstance(payload["probeFailures"], int)
        assert isinstance(payload["backends"], list)
        diagnose = run_guard("diagnose")
        assert diagnose.returncode == 0, diagnose
        for needle in ("preference=on", "verdict=", "reason=",
                       "probe_failures=", "budget_seconds=", "backends:"):
            assert needle in diagnose.stdout, (needle, diagnose.stdout)

        # --- Usage errors fail closed (rc 2 => callers defer) ---------------
        assert run_guard("check", "extra").returncode == 2
        assert run_guard("nonsense").returncode == 2

        # --- Budget exhaustion fails closed ---------------------------------
        slow_cli = bin_dir / "slow-strata"
        slow_cli.write_text('#!/usr/bin/env bash\nsleep 30\n')
        slow_cli.chmod(0o755)
        result = run_guard("check", env={
            "AI_GUARD_STRATA_BIN": str(slow_cli),
            "AI_GUARD_BUDGET_SECONDS": "1",
            "AI_GUARD_TIMEOUT_CLI_SECONDS": "30",
        }, timeout=20)
        assert result.returncode == 0, result  # defer, not clear

        # --- #97 journal escalation: first failure, then every 10th ---------
        # The escalation counter is bounded-recovery bookkeeping from #80;
        # pin it end-to-end with a capturable systemd-cat shim.
        journal_log = home / "journal-capture.log"
        journal_shim = bin_dir / "systemd-cat"
        journal_shim.write_text(
            '#!/usr/bin/env bash\n'
            'cat >> "%s"\n'
            'echo >> "%s"\n' % (journal_log, journal_log))
        journal_shim.chmod(0o755)
        journal_env = {
            "AI_GUARD_JOURNAL": "1",
            "PATH": str(bin_dir) + os.pathsep + "/usr/bin:/bin",
        }

        def journal_count():
            if not journal_log.exists():
                return 0
            return journal_log.read_text(encoding="utf-8").count(
                "consecutive unverifiable")

        unknown_launch = [{"name": "qwen4", "state": "ready",
                           "url": "http://127.0.0.1:1", "config": None}]
        clear_state()
        write_launches(unknown_launch)
        for attempt in range(1, 13):
            result = run_guard("check", env=journal_env)
            assert result.returncode == 0, (attempt, result)
            # The counter persists across separate invocations.
            assert failures() == attempt, (attempt, failures())
            # First failure journals; failures 2-9 stay silent; the 10th
            # journals again.
            assert journal_count() == (1 if attempt < 10 else 2), \
                (attempt, journal_count())

        # A verified verdict resets the counter without journaling.
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": endpoint, "config": None}])
        reset_fixture(json.dumps({"busy": False, "queued": 0}).encode())
        result = run_guard("check", env=journal_env)
        assert result.returncode == 1, result
        assert failures() == 0
        assert journal_count() == 2

        # A new failure streak journals on its first failure again, and a
        # verified-active verdict also resets the bounded-recovery counter.
        write_launches(unknown_launch)
        for _ in range(3):
            assert run_guard("check", env=journal_env).returncode == 0
        assert failures() == 3
        assert journal_count() == 3
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": endpoint, "config": None}])
        reset_fixture(json.dumps({"busy": True, "queued": 0}).encode())
        result = run_guard("check", env=journal_env)
        assert result.returncode == 0  # defer-active
        assert failures() == 0
        assert journal_count() == 3

        # --- Review finding 3: loopback probes never route through env
        # proxies. The default urllib ProxyHandler picks up
        # http_proxy/https_proxy and would forward the credentialed status
        # probe through the proxy host; the probe opener installs an
        # explicit empty ProxyHandler instead, so probes always connect
        # directly and credentials can never reach a proxy or other origin.
        proxy_hits = home / "proxy-hits.log"
        proxy_hits.write_text("")

        class ProxyFixture(http.server.BaseHTTPRequestHandler):
            def _record(self):
                with open(proxy_hits, "a", encoding="utf-8") as handle:
                    handle.write("%s %s\n" % (self.command, self.path))

            def do_GET(self):
                self._record()
                self.send_error(502)

            def do_CONNECT(self):
                self._record()
                self.send_error(502)

            def log_message(self, *_):
                pass

        proxy_server = http.server.ThreadingHTTPServer(
            ("127.0.0.1", 0), ProxyFixture)
        proxy_thread = threading.Thread(target=proxy_server.serve_forever,
                                        daemon=True)
        proxy_thread.start()
        proxy_env = {
            "http_proxy": "http://127.0.0.1:%d" % proxy_server.server_port,
            "https_proxy": "http://127.0.0.1:%d" % proxy_server.server_port,
            "HTTP_PROXY": "http://127.0.0.1:%d" % proxy_server.server_port,
            "HTTPS_PROXY": "http://127.0.0.1:%d" % proxy_server.server_port,
        }
        try:
            clear_state()
            write_launches([{"name": "qwen4", "state": "ready",
                             "url": endpoint, "config": None}])
            reset_fixture(json.dumps({"busy": False, "queued": 0}).encode())
            result = run_guard("check", env=proxy_env)
            assert result.returncode == 1, (result.returncode, result.stdout)
            assert proxy_hits.read_text() == "", proxy_hits.read_text()

            # The same holds for the single in-memory Bearer retry: the key
            # stays loopback-bound and never reaches the proxy host.
            proxy_cfg = home / "launch.json"
            proxy_cfg.write_text(json.dumps({"key": "dummy-proxy-test-key"}))
            write_launches([{"name": "qwen4", "state": "ready",
                             "url": endpoint, "config": str(proxy_cfg)}])
            reset_fixture(json.dumps({"busy": False, "queued": 0}).encode(),
                          require_auth="dummy-proxy-test-key")
            result = run_guard("check", env=proxy_env)
            assert result.returncode == 1, (result.returncode, result.stdout)
            assert proxy_hits.read_text() == "", proxy_hits.read_text()
        finally:
            proxy_server.shutdown()
            proxy_thread.join(timeout=5)

        # --- Review finding 4: a status payload whose native activity
        # signals are missing or malformed is unverifiable, not idle.
        # Defaulting missing fields to "not busy" would report idle and
        # clear automatic suspend while inference may be running.
        clear_state()
        write_launches([{"name": "qwen4", "state": "ready",
                         "url": endpoint, "config": None}])
        for body in (b"{}",
                     json.dumps({"busy": "false", "queued": 0}).encode(),
                     json.dumps({"busy": False}).encode(),
                     json.dumps({"busy": False, "queued": True}).encode(),
                     json.dumps({"busy": False, "queued": "0"}).encode()):
            reset_fixture(body)
            result = run_guard("check")
            assert result.returncode == 0, (body, result.stdout)
        payload = json.loads(run_guard("status").stdout)
        rows = [item for item in payload["backends"] if item["name"] == "strata"]
        assert rows and rows[0]["state"] == "unknown", payload
        # A positive busy signal with a malformed queue count still defers
        # (as unknown, never as a fabricated idle verdict).
        reset_fixture(json.dumps({"busy": True, "queued": "0"}).encode())
        assert run_guard("check").returncode == 0
        payload = json.loads(run_guard("status").stdout)
        rows = [item for item in payload["backends"] if item["name"] == "strata"]
        assert rows and rows[0]["state"] == "unknown", payload

        # --- Round 2 review finding 5: a negative queue count is invalid
        # evidence, never idle. The reviewer reproduced
        # probe_strata({"busy": false, "queued": -1}) returning idle through
        # evaluate(); that would clear automatic suspend behind a degraded
        # status contract.
        reset_fixture(json.dumps({"busy": False, "queued": -1}).encode())
        result = run_guard("check")
        assert result.returncode == 0, (result.returncode, result.stdout)
        payload = json.loads(run_guard("status").stdout)
        rows = [item for item in payload["backends"] if item["name"] == "strata"]
        assert rows and rows[0]["state"] == "unknown", payload

        # --- Review finding 5: a failed or incomplete `systemctl show` is
        # unverifiable, not "no units". Treating it as an empty inventory
        # would let evaluate() see zero llama.cpp backends and clear
        # suspend while a serving unit may exist.
        write_launches([])
        units_file.write_text("llama-server.service\n")
        show_file.write_text(
            "Id=llama-server.service\n"
            "LoadState=loaded\n"
            "ActiveState=active\n"
            "UnitFileState=enabled\n"
            "ExecStart={ path=/usr/bin/llama-server ; argv[]=/usr/bin/llama-server"
            " --port %d --metrics ; files[]=/usr/bin/llama-server }\n"
            "Environment=\n" % llama_port)
        llama_fixture_state["status_body"] = b"llamacpp:requests_processing 0\n"
        # Verified idle llama unit clears on the healthy path.
        assert run_guard("check").returncode == 1
        # A failed show query: the backend is unknown, never "absent".
        result = run_guard("check", env={"AWTARCHY_TEST_SHOW_FAIL": "1"})
        assert result.returncode == 0, result
        payload = json.loads(run_guard(
            "status", env={"AWTARCHY_TEST_SHOW_FAIL": "1"}).stdout)
        rows = [item for item in payload["backends"] if item["name"] == "llama.cpp"]
        assert rows and rows[0]["state"] == "unknown", payload
        # Incomplete output (one of two requested units produced no block)
        # is unverifiable the same way.
        units_file.write_text("llama-server.service\nother.service\n")
        result = run_guard("check")
        assert result.returncode == 0, result
        payload = json.loads(run_guard("status").stdout)
        rows = [item for item in payload["backends"] if item["name"] == "llama.cpp"]
        assert rows and rows[0]["state"] == "unknown", payload
        units_file.write_text("")
        show_file.write_text("")

        # --- Round 2 review finding 5: a loaded unit whose property block
        # is missing required metadata is unverifiable, not "no units". The
        # per-name check must validate meaningful properties, not just the
        # presence of Id, or evaluate() clears protection behind a malformed
        # show response.
        write_launches([])
        units_file.write_text("llama.service\n")
        # The reviewer's exact repro: rc=0 show output containing only the
        # Id line for a unit both list calls reported.
        show_file.write_text("Id=llama.service\n")
        result = run_guard("check")
        assert result.returncode == 0, (result.returncode, result.stdout)
        payload = json.loads(run_guard("status").stdout)
        rows = [item for item in payload["backends"] if item["name"] == "llama.cpp"]
        assert rows and rows[0]["state"] == "unknown", payload
        # A loaded block that omits the remaining core properties fails
        # closed the same way.
        show_file.write_text(
            "Id=llama.service\n"
            "LoadState=loaded\n")
        assert run_guard("check").returncode == 0
        # Even a llama-server-looking ExecStart cannot be trusted when the
        # block omits ActiveState.
        show_file.write_text(
            "Id=llama.service\n"
            "LoadState=loaded\n"
            "UnitFileState=enabled\n"
            "ExecStart={ path=/usr/bin/llama-server ; argv[]=/usr/bin/llama-server }\n"
            "Environment=\n")
        assert run_guard("check").returncode == 0
        # A legitimately not-found unit is excluded from discovery instead
        # of failing it: absent units never serve inference.
        show_file.write_text(
            "Id=llama.service\n"
            "LoadState=not-found\n")
        assert run_guard("check").returncode == 1
        units_file.write_text("")
        show_file.write_text("")

        # --- Review finding 6: a truncated launch inventory fails closed.
        # More serving backends than the bounded verification window may
        # not be silently dropped: unverified backends may be active.
        clear_state()
        reset_fixture(json.dumps({"busy": False, "queued": 0}).encode())
        write_launches([{"name": "b%d" % i, "state": "ready", "url": endpoint,
                         "config": None} for i in range(5)])
        result = run_guard("check")
        assert result.returncode == 0, result  # defer: truncated inventory
        assert "verification limit" in result.stdout, result.stdout
        payload = json.loads(run_guard("status").stdout)
        rows = [item for item in payload["backends"]
                if item["id"] == "strata:truncated-inventory"]
        assert rows and rows[0]["state"] == "unknown", payload
        # More running entries than the CLI report window (8) is the same.
        write_launches([{"name": "b%d" % i, "state": "ready", "url": endpoint,
                         "config": None} for i in range(9)])
        result = run_guard("check")
        assert result.returncode == 0, result
        # Exactly the window size stays complete and clears on idle.
        write_launches([{"name": "b%d" % i, "state": "ready", "url": endpoint,
                         "config": None} for i in range(4)])
        result = run_guard("check")
        assert result.returncode == 1, result
        # The /proc fallback reports truncation the same way.
        write_launches([])
        extra_pid_dirs = []
        for pid in (5001, 5002, 5003, 5004, 5005):
            pid_dir = proc_dir / str(pid)
            pid_dir.mkdir()
            (pid_dir / "cmdline").write_bytes(
                b"/usr/bin/python3\0-m\0serve.server\0--host\0127.0.0.1\0--port\0"
                + str(server.server_port).encode() + b"\0")
            (pid_dir / "status").write_text(
                "Name:\tpython3\nUid:\t%d\nGid:\t%d\n" % (os.getuid(), os.getuid()))
            extra_pid_dirs.append(pid_dir)
        try:
            result = run_guard("check", env={"AWTARCHY_TEST_STRATA_FAIL": "1"})
            assert result.returncode == 0, result
            assert "verification limit" in result.stdout, result.stdout
        finally:
            for pid_dir in extra_pid_dirs:
                (pid_dir / "cmdline").unlink()
                (pid_dir / "status").unlink()
                pid_dir.rmdir()
    finally:
        if llama_server is not None:
            llama_server.shutdown()
            if llama_thread is not None:
                llama_thread.join(timeout=5)
        server.shutdown()
        thread.join(timeout=5)

# ---------------------------------------------------------------------------
# Hyprland suspend-watch integration: the real action script consults the
# shared AI guard only on the automatic suspend decision path, fails closed
# on guard errors, and keeps timeout actions independent.
# ---------------------------------------------------------------------------

HYPR_ACTION = ROOT / "config/hypr/scripts/hypridle_action.sh"


def hyprland_case(tmp, ai_guard_exit, ai_guard_reason="AI processing active (fixture)"):
    case = Path(tmp)
    case.mkdir(exist_ok=True)
    stubs = case / "stubs"
    stubs.mkdir(exist_ok=True)
    clients_file = case / "clients.json"
    clients_file.write_text("[]")
    dispatch_log = case / "hyprctl.log"
    dispatch_log.write_text("")
    actions_log = case / "actions.log"
    actions_log.write_text("")
    obs_log = case / "obs.log"
    obs_log.write_text("no active outputs\n")

    hyprctl = stubs / "hyprctl"
    hyprctl.write_text('''#!/usr/bin/env bash
case "${1:-}" in
    clients) cat "${AWTARCHY_HYPRCTL_CLIENTS:?}" ;;
    monitors) printf '[]\\n' ;;
    activeworkspace) printf '{"id":1}\\n' ;;
    dispatch) printf 'hyprctl %s\\n' "$*" >>"${HYPRCTL_LOG:?}" ;;
    *) printf 'unexpected hyprctl: %s\\n' "$*" >&2; exit 2 ;;
esac
''')
    inhibitor = stubs / "inhibitor"
    inhibitor.write_text('''#!/usr/bin/env bash
case "${1:-}" in
    guard-state) printf 'off\\n' ;;
    is-active) exit 1 ;;
    off) exit 0 ;;
    *) exit 2 ;;
esac
''')
    ai_guard = stubs / "ai_activity_guard.py"
    ai_guard.write_text(
        '#!/usr/bin/env python3\n'
        'import sys\n'
        'print(%r)\n'
        'sys.exit(%d)\n' % (ai_guard_reason, ai_guard_exit))
    lock_manager = stubs / "lock-manager"
    lock_manager.write_text('#!/usr/bin/env bash\nprintf \'lock-manager\\n\'\n')
    systemd_inhibit = stubs / "systemd-inhibit"
    systemd_inhibit.write_text('#!/usr/bin/env bash\nexit 0\n')
    busctl = stubs / "busctl"
    busctl.write_text('#!/usr/bin/env bash\nexit 1\n')
    ps = stubs / "ps"
    # A plausible non-productive process list: productive_jobs() treats an
    # empty list as a ps failure, which would abort the set -e diagnose.
    ps.write_text('#!/usr/bin/env bash\nprintf \'1 100000 S idle-stub\\n\'\n')
    systemctl = stubs / "systemctl"
    systemctl.write_text('#!/usr/bin/env bash\nexit 1\n')
    for item in (hyprctl, inhibitor, ai_guard, lock_manager, systemd_inhibit,
                 busctl, ps, systemctl):
        item.chmod(0o755)

    env = dict(os.environ,
               HOME=str(case / "home"),
               XDG_CONFIG_HOME=str(case / "config"),
               XDG_CACHE_HOME=str(case / "cache"),
               HYPRCTL_BIN=str(hyprctl),
               INHIBITOR_SH=str(inhibitor),
               AI_ACTIVITY_GUARD=str(ai_guard),
               LOCK_MANAGER=str(lock_manager),
               HYPRCTL_LOG=str(dispatch_log),
               HYPRIDLE_ACTION_LOG=str(actions_log),
               PLAYERCTL_BIN=str(case / "absent-playerctl"),
               SYSTEMD_INHIBIT_BIN=str(systemd_inhibit),
               BUSCTL_BIN=str(busctl),
               PS_BIN=str(ps),
               SYSTEMCTL_BIN=str(systemctl),
               OBS_LOG_FILE_OVERRIDE=str(obs_log),
               OBS_PROCESS_REQUIRED="0",
               AWTARCHY_HYPRCTL_CLIENTS=str(clients_file),
               # An unreadable stat file keeps the sustained-activity sample
               # "unavailable" instead of sleeping through real intervals.
               PROC_STAT_FILE=str(case / "absent-proc-stat"),
               SUSPEND_ACTIVITY_SAMPLE_SECONDS="1")
    return env


with tempfile.TemporaryDirectory(prefix="awtarchy-ai-guard-hypr-") as tmp:
    case = Path(tmp) / "case"

    # Active AI work defers the automatic suspend watch and is diagnosed.
    env = hyprland_case(case, 0)
    result = subprocess.run(["bash", str(HYPR_ACTION), "suspend-guard-active"],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result
    result = subprocess.run(["bash", str(HYPR_ACTION), "suspend-guard-diagnose"],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "ai_sleep_guard=AI sleep guard: AI processing active" in result.stdout, \
        result.stdout

    # Idle AI work clears the guard chain; nothing else is active either.
    env = hyprland_case(case / "clear", 1, "clear")
    result = subprocess.run(["bash", str(HYPR_ACTION), "suspend-guard-active"],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 1, (result.returncode, result.stdout, result.stderr)
    result = subprocess.run(["bash", str(HYPR_ACTION), "suspend-guard-diagnose"],
                            env=env, capture_output=True, text=True, timeout=30)
    assert "ai_sleep_guard=clear" in result.stdout, result.stdout

    # A guard error fails closed: suspend stays deferred, never cleared.
    env = hyprland_case(case / "error", 3, "boom")
    result = subprocess.run(["bash", str(HYPR_ACTION), "suspend-guard-active"],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result
    result = subprocess.run(["bash", str(HYPR_ACTION), "suspend-guard-diagnose"],
                            env=env, capture_output=True, text=True, timeout=30)
    assert "ai_sleep_guard=AI sleep guard unavailable" in result.stdout, \
        result.stdout

    # An unstaged guard (older install) leaves normal idle policy intact.
    env = hyprland_case(case / "unstaged", 1)
    env["AI_ACTIVITY_GUARD"] = str(case / "unstaged" / "missing-guard.py")
    result = subprocess.run(["bash", str(HYPR_ACTION), "suspend-guard-active"],
                            env=env, capture_output=True, text=True, timeout=30)
    assert result.returncode == 1, (result.returncode, result.stdout, result.stderr)

# ---------------------------------------------------------------------------
# Compositor, CLI and runtime integration (static contracts)
# ---------------------------------------------------------------------------

sway = (ROOT / "compositors/sway/idle-action.sh").read_text()
umbriel = (ROOT / "compositors/umbriel/idle-action.sh").read_text()
hyprland = (ROOT / "config/hypr/scripts/hypridle_action.sh").read_text()

for source, guard_var in ((sway, "AWTARCHY_SWAY_AI_GUARD"),
                          (umbriel, "AWTARCHY_UMBRIEL_AI_GUARD")):
    assert guard_var in source
    assert "ai_activity_guard.py" in source
    assert "ai_guard_reason()" in source
    assert "suspend_guard_reason()" in source
    # The suspend-only guard composes the existing media/OBS guards.
    assert "other_guard_reason && return 0\n    ai_guard_reason" in source
    # Suspend paths consult the composed guard; display/lock paths do not,
    # so display timeout and session lock stay independent of AI work.
    assert source.count('reason="$(suspend_guard_reason)"') == 2
    assert "suspend_guard_reason" not in source.split("dpms-off)", 1)[1].split("suspend|retry-suspend)", 1)[0]

assert "AI sleep guard unavailable" in sway and "AI sleep guard unavailable" in umbriel
assert "AI_ACTIVITY_GUARD" in hyprland
assert "ai_sleep_guard_reason()" in hyprland
watch = hyprland.split("suspend_watch_reason()", 1)[1].split("\n}", 1)[0]
assert "ai_sleep_guard_reason" in watch
assert "ai_sleep_guard=" in hyprland  # diagnose output

cli = (ROOT / "local/bin/awtarchy").read_text()
assert "ai sleep-guard" in cli or "sleep-guard)" in cli
assert "sleep-guard) ai_sleep_guard_cli" in cli
assert "ai_sleep_guard_menu" in cli
assert "AI_BAR_SLEEP_GUARD" in cli
assert "ai_sleep_guard_snapshot" in cli

runtime = (ROOT / "local/share/awtarchy/awtarchy-runtime.sh").read_text()
assert runtime.count("ai_activity_guard.py") >= 3  # install + chmod + preserve

ai_state = (ROOT / "config/quickshell/awtarchy/AiState.qml").read_text()
assert "sleep_guard" in ai_state
assert "Sleep prevented: AI processing" in ai_state
assert "validSleepGuard" in ai_state

print("PASS: AI activity guard verdicts, fail-closed recovery, backends and integrations")
