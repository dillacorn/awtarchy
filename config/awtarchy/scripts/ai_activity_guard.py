#!/usr/bin/env python3
"""Issue #80: AI inference activity guard for automatic idle suspend.

Protects active local LLM work from automatic idle suspend on Hyprland, Sway
and Umbriel without keeping the machine awake merely because an inference
server is installed, running, listening, or model-resident. Display timeout,
session lock, the four-hour safety safeguard and explicit user sleep/shutdown
decisions stay independent: this guard never takes a logind inhibitor lock and
is only consulted by the automatic suspend decision path.

There is deliberately no resident daemon. The compositor idle guards call
`check` at the suspend decision point and their existing retry loops
(Hyprland suspend-watch, the Sway/Umbriel deferred-suspend recheck) re-evaluate
after work completes. A crashed or missing probe therefore cannot leave a
stale lock behind; an errored guard fails closed at the call site.

Backend activity policy (evaluated individually; residency, GPU load and
listening sockets are never equated with inference activity, and no artificial
inference requests are ever sent):

  Strata      native `strata launch --status --output json` discovery plus the
              engine's native /status busy/queued signal. Without the CLI, a
              bounded /proc scan finds current-user `serve.server` processes.
              A key-gated server is retried once with the launch config's key
              held in memory only (never logged, printed or persisted), and
              only toward a verified loopback endpoint: a non-local address is
              reported unknown and the key is never read or sent.
  llama.cpp   verified user units (ExecStart executable basename
              llama-server) with the native Prometheus /metrics
              requests_processing gauge, but only when the unit itself enables
              --metrics/LLAMA_ARG_ENDPOINT_METRICS. Units without metrics are
              explicitly unsupported, never silently treated as idle.
  Ollama      supported versions expose no native activity signal; a running
              service is explicitly unsupported.
  Basalt      detection and guidance only; no observable activity signal.

Verdict protocol for `check` (matches the shared media-guard convention):
  exit 0 + one reason line  defer automatic suspend (active work, or an
                            unverifiable probe state; fail closed)
  exit 1                    clear (idle, no backends, disabled, or only
                            unsupported backends running)
  exit >= 2                 guard error; callers must fail closed

State (owned solely by this guard; never inference output or credentials):
  $XDG_STATE_HOME/awtarchy/ai-sleep-guard                 on|off preference
  $XDG_STATE_HOME/awtarchy/ai-sleep-guard-probe-failures  consecutive
                                                          failed-probe count

Test/operation overrides (read-only; they never change verdict logic):
  AI_GUARD_STATE_DIR, AI_GUARD_PROC_DIR, AI_GUARD_SYSTEMCTL_BIN,
  AI_GUARD_STRATA_BIN, AI_GUARD_JOURNAL=0, AI_GUARD_BUDGET_SECONDS,
  AI_GUARD_TIMEOUT_CLI_SECONDS, AI_GUARD_TIMEOUT_HTTP_SECONDS,
  AI_GUARD_TIMEOUT_SYSTEMCTL_SECONDS
"""

import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

PROG = "ai_activity_guard.py"

DEFAULT_BUDGET_SECONDS = 10.0
DEFAULT_TIMEOUT_CLI_SECONDS = 3.0
DEFAULT_TIMEOUT_HTTP_SECONDS = 2.5
DEFAULT_TIMEOUT_SYSTEMCTL_SECONDS = 2.5
MAX_RESPONSE_BYTES = 262144
MAX_BACKENDS_REPORTED = 8
ESCALATION_INTERVAL = 10
# Bounded verification windows for Strata discovery. Exceeding either window
# means the launch inventory is incomplete: unverified backends may be
# serving, so the caller must never report a clear verdict on the truncated
# set (fail closed instead of silently dropping backends).
MAX_STRATA_RUNNING_REPORTED = 8
MAX_STRATA_LAUNCHES_PROBED = 4


def env_number(name, default, minimum, maximum):
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError:
        return default
    if value != value or value in (float("inf"), float("-inf")):
        return default
    return max(minimum, min(maximum, value))


BUDGET_SECONDS = env_number("AI_GUARD_BUDGET_SECONDS", DEFAULT_BUDGET_SECONDS, 0.5, 120.0)
TIMEOUT_CLI_SECONDS = env_number("AI_GUARD_TIMEOUT_CLI_SECONDS", DEFAULT_TIMEOUT_CLI_SECONDS, 0.2, 60.0)
TIMEOUT_HTTP_SECONDS = env_number("AI_GUARD_TIMEOUT_HTTP_SECONDS", DEFAULT_TIMEOUT_HTTP_SECONDS, 0.2, 60.0)
TIMEOUT_SYSTEMCTL_SECONDS = env_number("AI_GUARD_TIMEOUT_SYSTEMCTL_SECONDS", DEFAULT_TIMEOUT_SYSTEMCTL_SECONDS, 0.2, 60.0)
PROC_DIR = os.environ.get("AI_GUARD_PROC_DIR") or "/proc"
SYSTEMCTL_BIN = os.environ.get("AI_GUARD_SYSTEMCTL_BIN") or "systemctl"
JOURNAL_ENABLED = os.environ.get("AI_GUARD_JOURNAL", "1") != "0"


def state_dir():
    override = os.environ.get("AI_GUARD_STATE_DIR")
    if override:
        return override
    base = os.environ.get("XDG_STATE_HOME")
    if not base:
        base = os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "awtarchy")


PREFERENCE_FILE = "ai-sleep-guard"
FAILURE_FILE = "ai-sleep-guard-probe-failures"


def read_preference():
    """Only an explicit `off` disables the guard. Missing or malformed state
    keeps the protection enabled (fail-safe toward the issue's goal)."""
    try:
        with open(os.path.join(state_dir(), PREFERENCE_FILE), encoding="utf-8") as handle:
            return handle.read().strip() != "off"
    except OSError:
        return True


def write_preference(value):
    directory = state_dir()
    os.makedirs(directory, exist_ok=True)
    temporary = os.path.join(directory, PREFERENCE_FILE + ".tmp." + str(os.getpid()))
    with open(temporary, "w", encoding="utf-8") as handle:
        handle.write(value + "\n")
    os.replace(temporary, os.path.join(directory, PREFERENCE_FILE))


def read_failures():
    try:
        with open(os.path.join(state_dir(), FAILURE_FILE), encoding="utf-8") as handle:
            value = int(handle.read().strip())
    except (OSError, ValueError):
        return 0
    return value if value >= 0 else 0


def write_failures(count):
    directory = state_dir()
    try:
        os.makedirs(directory, exist_ok=True)
        temporary = os.path.join(directory, FAILURE_FILE + ".tmp." + str(os.getpid()))
        with open(temporary, "w", encoding="utf-8") as handle:
            handle.write(str(count) + "\n")
        os.replace(temporary, os.path.join(directory, FAILURE_FILE))
    except OSError:
        # Failure bookkeeping must never change a guard verdict.
        pass


def journal(message):
    """Best-effort timestamped forensics; logging never changes a verdict."""
    if not JOURNAL_ENABLED or not message:
        return
    try:
        subprocess.run(
            ["systemd-cat", "--identifier=awtarchy-idle"],
            input=message.encode("utf-8"),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        pass


class Deadline:
    def __init__(self, seconds):
        self.end = time.monotonic() + seconds

    def remaining(self):
        return self.end - time.monotonic()

    def timed(self, timeout):
        """Return the smaller of the per-probe timeout and remaining budget,
        or None when the budget is exhausted."""
        remaining = self.remaining()
        if remaining <= 0:
            return None
        return min(timeout, remaining)


def valid_url(url):
    if not isinstance(url, str) or not url:
        return False
    if any(character.isspace() or ord(character) < 32 for character in url):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return False
    if parts.username or parts.password:
        return False
    return True


def endpoint_url(host, port):
    """Build a probe URL from a command-line host/port pair.

    Bare IPv6 literals (for example `--host ::1`) must be bracketed inside
    a URL: `http://::1:8080` is unparseable by the guard's own validators
    and urllib mis-handles it at connect time, which would leave a
    probeable loopback backend permanently unverifiable. Returns None when
    the host cannot form a usable URL, so callers keep the existing "no
    probeable endpoint" unknown verdict instead of inventing one.
    """
    if not host:
        return None
    if ":" in host and not (host.startswith("[") and host.endswith("]")):
        host = "[" + host + "]"
    url = "http://%s:%s" % (host, port)
    return url if valid_url(url) else None


def loopback_url(url):
    """True only for a literal loopback/localhost endpoint.

    The Strata API key is withheld from every non-loopback address, so a
    misconfigured, tampered or spoofed launch record can never exfiltrate
    credentials to a remote host. The check is deliberately literal (no DNS
    resolution): anything that is not exactly localhost, ::1 or a dotted
    127.0.0.0/8 IPv4 quad is treated as unverified. `127.0.0.1.evil.com`
    therefore fails closed instead of passing a naive prefix match.
    """
    if not isinstance(url, str) or not url:
        return False
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return False
    host = parts.hostname
    if not host:
        return False
    host = host.lower()
    if host in ("localhost", "::1"):
        return True
    octets = host.split(".")
    if len(octets) == 4:
        try:
            values = [int(part) for part in octets]
        except ValueError:
            return False
        if values[0] == 127 and all(0 <= value <= 255 for value in values):
            return True
    return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Status endpoints must answer directly; never follow an unexpected
        # redirect (including to a non-HTTP scheme) from a local probe.
        # Refusing redirects also keeps the one in-memory Bearer retry from
        # being forwarded to an unintended origin by a spoofed 3xx.
        return None


# Probes are loopback-only and may carry an in-memory Bearer key. The default
# ProxyHandler would pick up http_proxy/https_proxy environment variables and
# route those credentialed requests through the configured proxy host, so the
# probe opener installs an explicit empty ProxyHandler instead: loopback
# probes always connect directly and credentials can never reach a proxy or
# another origin.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}),
                                      NoRedirect)


class TruncatedResponse(ValueError):
    """A probe response exceeded MAX_RESPONSE_BYTES.

    A partial body could silently lack the activity signal (for example a
    requests_processing gauge past the truncation point), so it must never
    be decoded into a verdict. Subclasses ValueError so the existing probe
    failure handlers classify the backend as unknown (fail closed).
    """


def http_get(url, timeout, bearer=""):
    headers = {
        "User-Agent": "awtarchy-ai-activity-guard",
        "Accept": "application/json, text/plain",
    }
    if bearer:
        headers["Authorization"] = "Bearer " + bearer
    request = urllib.request.Request(url, headers=headers)
    with _OPENER.open(request, timeout=timeout) as response:
        # Read one byte beyond the cap so truncation is detectable instead
        # of silently parsing a partial body: a busy gauge past the cut
        # would otherwise clear suspend while inference runs.
        body = response.read(MAX_RESPONSE_BYTES + 1)
    if len(body) > MAX_RESPONSE_BYTES:
        raise TruncatedResponse(
            "response exceeded the %d-byte cap; a partial body could hide "
            "the activity signal" % MAX_RESPONSE_BYTES)
    return body.decode("utf-8", "replace")


def backend(name, state, detail, identifier=""):
    return {"name": name, "id": identifier, "state": state, "detail": detail}


def parse_first_json_object(text):
    """The Strata CLI may print the JSON object followed by a human-readable
    line on stdout. Accept the first line that parses as a JSON object,
    tolerating trailing data on the same line."""
    decoder = json.JSONDecoder()
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            value, _end = decoder.raw_decode(line)
        except ValueError:
            continue
        if isinstance(value, dict):
            return value
    return None


def run_command(argv, timeout):
    return subprocess.run(argv, capture_output=True, text=True,
                          timeout=timeout, check=False)


# --------------------------------------------------------------------------
# Strata
# --------------------------------------------------------------------------

def strata_discovery(deadline):
    """Return (launches, cli_available, incomplete). Each launch is
    (name, url-or-None, config-path-or-None). `incomplete` is True when the
    launch inventory exceeded the bounded verification window, so unverified
    backends may exist and evaluate() must not report a clear verdict. The
    native CLI is the documented discovery path; a bounded /proc scan of
    current-user `serve.server` processes is the fallback when the CLI is
    absent or fails."""
    cli = os.environ.get("AI_GUARD_STRATA_BIN") or shutil.which("strata")
    if cli:
        timeout = deadline.timed(TIMEOUT_CLI_SECONDS)
        if timeout is not None:
            try:
                result = run_command(
                    [cli, "launch", "--status", "--output", "json"], timeout)
                if result.returncode == 0:
                    data = parse_first_json_object(result.stdout)
                    if (isinstance(data, dict)
                            and data.get("schema_version") == 1
                            and data.get("ok") is True
                            and isinstance(data.get("running"), list)):
                        running = data["running"]
                        incomplete = len(running) > MAX_STRATA_RUNNING_REPORTED
                        launches = []
                        for item in running[:MAX_STRATA_RUNNING_REPORTED]:
                            if not isinstance(item, dict):
                                continue
                            state = item.get("state")
                            url = item.get("url")
                            name = item.get("name")
                            config = item.get("config")
                            if state not in ("ready", "starting"):
                                continue
                            if not valid_url(url):
                                # A running backend whose recorded endpoint
                                # cannot be probed is unverifiable, not idle:
                                # silently skipping it would let evaluate()
                                # see zero backends and clear suspend while
                                # inference may be active.
                                url = None
                            if not (isinstance(config, str)
                                    and config.startswith("/")):
                                config = None
                            launches.append((
                                name if isinstance(name, str) and name else "strata",
                                url,
                                config,
                            ))
                        if len(launches) > MAX_STRATA_LAUNCHES_PROBED:
                            # More serving backends than the bounded probe
                            # window covers: report the inventory as
                            # incomplete so evaluate() fails closed instead
                            # of clearing on the truncated set.
                            launches = launches[:MAX_STRATA_LAUNCHES_PROBED]
                            incomplete = True
                        return launches, True, incomplete
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
    launches, incomplete = strata_proc_scan()
    return launches, False, incomplete


def strata_proc_scan():
    """Return (launches, incomplete). `incomplete` is True when more serving
    processes were found than the bounded verification window covers."""
    launches = []
    incomplete = False
    try:
        entries = sorted((entry for entry in os.listdir(PROC_DIR)
                          if entry.isdigit()), key=int)
    except OSError:
        return launches, incomplete
    uid = os.getuid()
    for pid in entries:
        try:
            with open(os.path.join(PROC_DIR, pid, "cmdline"), "rb") as handle:
                raw = handle.read()
            arguments = [part.decode("utf-8", "replace")
                         for part in raw.split(b"\0") if part]
            with open(os.path.join(PROC_DIR, pid, "status"),
                      encoding="utf-8", errors="replace") as handle:
                status_text = handle.read()
            match = re.search(r"^Uid:\s+(\d+)", status_text, re.MULTILINE)
            if not match or int(match.group(1)) != uid:
                continue
            matched = any(
                arguments[index] == "-m"
                and index + 1 < len(arguments)
                and arguments[index + 1] == "serve.server"
                for index in range(len(arguments) - 1)
            )
            if not matched:
                continue
            host = port = None
            for index, token in enumerate(arguments):
                if token == "--host" and index + 1 < len(arguments):
                    host = arguments[index + 1]
                elif token.startswith("--host="):
                    host = token.split("=", 1)[1]
                elif token == "--port" and index + 1 < len(arguments):
                    port = arguments[index + 1]
                elif token.startswith("--port="):
                    port = token.split("=", 1)[1]
            if host in (None, "", "0.0.0.0", "::", "[::]", "*"):
                host = "127.0.0.1"
            url = None
            if host and port is not None and port.isdigit() \
                    and 1 <= int(port) <= 65535:
                url = endpoint_url(host, port)
            if url is not None:
                if len(launches) >= MAX_STRATA_LAUNCHES_PROBED:
                    # More serving processes than the bounded verification
                    # window covers: the inventory is incomplete and the
                    # caller must not report a clear verdict on the truncated
                    # set.
                    incomplete = True
                    break
                launches.append(("proc-" + pid, url, None))
            else:
                # A serving-looking process without a probeable endpoint is
                # unverifiable, not idle.
                if len(launches) >= MAX_STRATA_LAUNCHES_PROBED:
                    incomplete = True
                    break
                launches.append(("proc-" + pid, None, None))
        except OSError:
            continue
    return launches, incomplete


def strata_config_key(config_path):
    """Read the launch config's API key for an in-memory Bearer retry. The
    key is never logged, printed, persisted or passed on argv; a missing or
    unreadable key simply leaves the unauthenticated probe result in place."""
    if not config_path:
        return ""
    try:
        with open(config_path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    key = data.get("key")
    return key if isinstance(key, str) and key else ""


def probe_strata(name, url, config_path, deadline):
    identifier = "strata:" + str(name)
    if url is None:
        return backend("strata", "unknown",
                       "serving process found without a probeable endpoint",
                       identifier)
    timeout = deadline.timed(TIMEOUT_HTTP_SECONDS)
    if timeout is None:
        return backend("strata", "unknown",
                       "probe budget exhausted before the status endpoint",
                       identifier)
    status_url = url.rstrip("/") + "/status"
    try:
        body = http_get(status_url, timeout)
    except urllib.error.HTTPError as error:
        # A key-gated Strata server answers /status with 401. The launch
        # config's API key is used for at most one in-memory Bearer retry, and
        # only toward a verified loopback endpoint: a non-local address is
        # reported unknown (fail closed) and the key is never read or sent, so
        # credentials cannot leave the machine through a spoofed launch record.
        if error.code != 401:
            return backend("strata", "unknown",
                           "native status probe failed (HTTP %d); state unverified"
                           % error.code, identifier)
        if not loopback_url(url):
            return backend("strata", "unknown",
                           "native status requires authentication, but the "
                           "endpoint is not a verified local address; no "
                           "credentials were sent", identifier)
        key = strata_config_key(config_path)
        if not key:
            return backend("strata", "unknown",
                           "native status requires an API key this guard does "
                           "not have; state unverified", identifier)
        timeout = deadline.timed(TIMEOUT_HTTP_SECONDS)
        if timeout is None:
            return backend("strata", "unknown",
                           "probe budget exhausted before the keyed status "
                           "endpoint", identifier)
        try:
            body = http_get(status_url, timeout, bearer=key)
        except TruncatedResponse:
            return backend("strata", "unknown",
                           "keyed native status response exceeded the "
                           "%d-byte cap; state unverified"
                           % MAX_RESPONSE_BYTES, identifier)
        except (OSError, ValueError, urllib.error.URLError,
                subprocess.SubprocessError):
            return backend("strata", "unknown",
                           "keyed native status probe failed; state unverified",
                           identifier)
    except TruncatedResponse:
        return backend("strata", "unknown",
                       "native status response exceeded the %d-byte cap; "
                       "state unverified" % MAX_RESPONSE_BYTES, identifier)
    except (OSError, ValueError, urllib.error.URLError,
            subprocess.SubprocessError):
        return backend("strata", "unknown",
                       "native status probe failed; state unverified",
                       identifier)
    try:
        data = json.loads(body)
    except ValueError:
        return backend("strata", "unknown",
                       "native status returned unreadable data", identifier)
    if not isinstance(data, dict):
        return backend("strata", "unknown",
                       "native status returned unexpected data", identifier)
    busy = data.get("busy")
    queued = data.get("queued")
    if not (isinstance(busy, bool)
            and isinstance(queued, int) and not isinstance(queued, bool)
            and queued >= 0):
        # The native activity signals are absent, malformed or invalid (a
        # negative queue count is not a meaningful workload signal). That is
        # unverifiable, not idle: defaulting missing fields to "not busy"
        # would report idle and clear automatic suspend while inference may
        # be running behind a changed or degraded status contract.
        return backend("strata", "unknown",
                       "native status lacks verifiable busy/queued activity "
                       "fields; state unverified", identifier)
    if busy or queued > 0:
        detail = "busy=%s queued=%d" % (
            "true" if busy else "false", queued)
        phase = data.get("phase")
        if isinstance(phase, str) and phase:
            detail += " phase=" + phase[:80]
        return backend("strata", "busy", detail, identifier)
    return backend("strata", "idle", "no active request", identifier)


# --------------------------------------------------------------------------
# llama.cpp
# --------------------------------------------------------------------------

LLAMA_UNIT_NAME = re.compile(
    r"[A-Za-z0-9_.:@+\\-]+\.service")

# LoadState values that legitimately describe a unit without an inference
# server behind it. Anything else (missing or unrecognized) is malformed or
# truncated metadata and fails discovery closed instead of reporting "no
# backends".
LLAMA_INERT_LOAD_STATES = frozenset({
    "not-found", "masked", "static", "indirect", "generated", "transient",
    "alias",
})


def llama_discovery(deadline):
    """Return (units, available). Units are dicts with id, active_state,
    exec_start and environment text, mirroring the read-only detection used by
    AI Management: ExecStart executable basename must be exactly llama-server.
    """
    if not shutil.which(SYSTEMCTL_BIN):
        return [], False
    names = []
    seen = set()
    for arguments in (
            ["list-units", "--all", "--type=service", "--plain", "--no-legend"],
            ["list-unit-files", "--type=service", "--plain", "--no-legend"]):
        timeout = deadline.timed(TIMEOUT_SYSTEMCTL_SECONDS)
        if timeout is None:
            return [], False
        try:
            result = run_command(
                [SYSTEMCTL_BIN, "--user"] + arguments, timeout)
        except (OSError, subprocess.SubprocessError):
            return [], False
        if result.returncode != 0:
            return [], False
        for line in result.stdout.splitlines():
            fields = line.split()
            if not fields:
                continue
            name = fields[0]
            if (LLAMA_UNIT_NAME.fullmatch(name)
                    and not name.startswith("-")
                    and not name.endswith("@.service")
                    and name not in seen):
                seen.add(name)
                names.append(name)
    if not names:
        return [], True
    properties = ["--all", "--property=Id", "--property=Names",
                  "--property=LoadState", "--property=ActiveState",
                  "--property=UnitFileState", "--property=ExecStart",
                  "--property=Environment"]
    timeout = deadline.timed(TIMEOUT_SYSTEMCTL_SECONDS)
    if timeout is None:
        return [], False
    try:
        result = run_command(
            [SYSTEMCTL_BIN, "--user", "show"] + properties + names, timeout)
    except (OSError, subprocess.SubprocessError):
        return [], False
    if result.returncode != 0:
        # The unit metadata query failed. Discovery is unverifiable, not
        # empty: returning "no units available" here would let evaluate()
        # see zero llama.cpp backends and clear automatic suspend while a
        # serving unit may exist.
        return [], False
    units = []
    current = {}
    blocks = []

    def flush():
        if current:
            blocks.append(dict(current))
            current.clear()

    for line in result.stdout.splitlines():
        if not line.strip() or (line.startswith("Id=") and current):
            flush()
        if "=" in line:
            key, _, value = line.partition("=")
            current[key] = value
    flush()
    seen_ids = {block.get("Id") for block in blocks}
    if any(name not in seen_ids for name in names):
        # Incomplete output: one or more requested units produced no
        # property block at all. The inventory cannot be trusted to be
        # complete, so discovery reports unavailable (fail closed) instead
        # of an empty list that evaluate() would read as "no backends".
        return [], False
    for block in blocks:
        load_state = block.get("LoadState")
        if load_state == "loaded":
            # Validate the full property set below.
            pass
        elif load_state in LLAMA_INERT_LOAD_STATES:
            # Legitimately inert unit (absent/not-found, masked, static,
            # indirect, generated, transient or an alias): nothing serves
            # inference behind it, so it is safely excluded.
            continue
        else:
            # Missing or unrecognized LoadState: the metadata block is
            # malformed or truncated. A serving unit may exist behind it, so
            # discovery is unverifiable (fail closed) instead of silently
            # reporting "no backends" that evaluate() would read as idle.
            return [], False
        if (not block.get("ActiveState") or not block.get("UnitFileState")
                or "ExecStart" not in block):
            # A loaded unit that omits or empties core properties cannot be
            # trusted to report its executable; fail closed for the same
            # reason as a malformed LoadState.
            return [], False
        exec_start = block.get("ExecStart", "")
        if not exec_start.startswith("{"):
            continue
        body = exec_start[1:]
        if body.endswith("}"):
            body = body[:-1]
        fields = {}
        for part in body.split(" ; "):
            key, _, value = part.partition("=")
            fields[key.strip()] = value.strip()
        path = fields.get("path", "")
        if not path.startswith("/") or path.rsplit("/", 1)[-1] != "llama-server":
            continue
        units.append({
            "id": block.get("Id", ""),
            "active_state": block.get("ActiveState", ""),
            "exec_argv": fields.get("argv[]", "").split(),
            "environment": block.get("Environment", ""),
        })
    return units, True


def llama_metrics_enabled(unit):
    for token in unit["exec_argv"]:
        if token == "--metrics" or token.startswith("--metrics="):
            return True
    for line in unit["environment"].splitlines():
        for entry in line.split():
            if "=" not in entry:
                continue
            key, _, value = entry.partition("=")
            if key == "LLAMA_ARG_ENDPOINT_METRICS" \
                    and value.lower() in ("1", "true", "yes", "on"):
                return True
    return False


def llama_endpoint(unit):
    host = port = None
    arguments = unit["exec_argv"]
    for index, token in enumerate(arguments):
        if token == "--host" and index + 1 < len(arguments):
            host = arguments[index + 1]
        elif token.startswith("--host="):
            host = token.split("=", 1)[1]
        elif token == "--port" and index + 1 < len(arguments):
            port = arguments[index + 1]
        elif token.startswith("--port="):
            port = token.split("=", 1)[1]
    if host in (None, "", "0.0.0.0", "::", "[::]", "*"):
        host = "127.0.0.1"
    if port is None or not port.isdigit() or not 1 <= int(port) <= 65535:
        port = "8080"
    return endpoint_url(host, port)


def parse_requests_processing(body):
    """Sum the native Prometheus gauge across label sets. Returns None when
    the reachable metrics endpoint does not expose the gauge at all."""
    total = None
    for line in body.splitlines():
        if not line or line.startswith("#"):
            continue
        match = re.match(
            r"^(?:llamacpp|llama):requests_processing"
            r"(?:\{[^}\n]*\})?[ \t]+(-?\d+(?:\.\d+)?)", line)
        if match:
            value = float(match.group(1))
            total = value if total is None else total + value
    return total


def probe_llama(unit, deadline):
    identifier = "llama:" + (unit["id"] or "unit")
    if unit["active_state"] != "active":
        return backend("llama.cpp", "absent",
                       "service unit is " + (unit["active_state"] or "unknown"),
                       identifier)
    if not llama_metrics_enabled(unit):
        return backend("llama.cpp", "unsupported",
                       "unit does not enable the native metrics endpoint; "
                       "activity is not observable", identifier)
    timeout = deadline.timed(TIMEOUT_HTTP_SECONDS)
    if timeout is None:
        return backend("llama.cpp", "unknown",
                       "probe budget exhausted before the metrics endpoint",
                       identifier)
    endpoint = llama_endpoint(unit)
    if endpoint is None:
        return backend("llama.cpp", "unknown",
                       "unit host cannot form a probeable endpoint; "
                       "state unverified", identifier)
    try:
        body = http_get(endpoint.rstrip("/") + "/metrics", timeout)
    except TruncatedResponse:
        return backend("llama.cpp", "unknown",
                       "native metrics response exceeded the %d-byte cap; "
                       "state unverified" % MAX_RESPONSE_BYTES, identifier)
    except (OSError, ValueError, urllib.error.URLError,
            subprocess.SubprocessError):
        return backend("llama.cpp", "unknown",
                       "native metrics probe failed; state unverified",
                       identifier)
    processing = parse_requests_processing(body)
    if processing is None:
        return backend("llama.cpp", "unsupported",
                       "metrics endpoint lacks the requests_processing gauge",
                       identifier)
    if processing > 0:
        return backend("llama.cpp", "busy",
                       "requests_processing=%g" % processing, identifier)
    return backend("llama.cpp", "idle", "no requests processing", identifier)


# --------------------------------------------------------------------------
# Ollama and Basalt
# --------------------------------------------------------------------------

def probe_ollama(deadline):
    if not shutil.which(SYSTEMCTL_BIN):
        return backend("ollama", "unknown",
                       "service state unverifiable without systemctl")
    timeout = deadline.timed(TIMEOUT_SYSTEMCTL_SECONDS)
    if timeout is None:
        return backend("ollama", "unknown",
                       "probe budget exhausted before the service state")
    try:
        result = run_command(
            [SYSTEMCTL_BIN, "is-active", "ollama.service"], timeout)
    except (OSError, subprocess.SubprocessError):
        return backend("ollama", "unknown",
                       "service state query failed; state unverified")
    state = result.stdout.strip()
    if state != "active":
        return None
    return backend("ollama", "unsupported",
                   "service running; supported Ollama versions expose no "
                   "native activity signal (residency is not activity)")


def probe_basalt():
    command = shutil.which("basalt-inference") or shutil.which("basalt")
    if not command:
        return None
    return backend("basalt", "unsupported",
                   "command installed; Awtarchy has no observable activity "
                   "signal for Basalt")


# --------------------------------------------------------------------------
# Verdicts
# --------------------------------------------------------------------------

def evaluate():
    """Probe every supported backend once within the budget. Returns
    (verdict, reason, backends, budget_exhausted) where verdict is
    'defer-active', 'defer-unknown' or 'clear'."""
    deadline = Deadline(BUDGET_SECONDS)
    backends = []
    budget_exhausted = False

    launches, _cli_available, discovery_incomplete = strata_discovery(deadline)
    if discovery_incomplete:
        # The launch inventory exceeded the bounded verification window:
        # unverified Strata backends may be serving. Fail closed instead of
        # reporting a clear verdict on the truncated set.
        backends.append(backend(
            "strata", "unknown",
            "launch inventory exceeded the verification limit; unverified "
            "backends may be serving", "strata:truncated-inventory"))
    for name, url, config_path in launches:
        backends.append(probe_strata(name, url, config_path, deadline))
        if deadline.remaining() <= 0:
            budget_exhausted = True

    units, available = llama_discovery(deadline)
    if not available:
        backends.append(backend("llama.cpp", "unknown",
                                "user systemd unit metadata unavailable"))
    for unit in units:
        backends.append(probe_llama(unit, deadline))

    ollama = probe_ollama(deadline)
    if ollama is not None:
        backends.append(ollama)

    basalt = probe_basalt()
    if basalt is not None:
        backends.append(basalt)

    if deadline.remaining() <= 0 and not any(
            item["state"] in ("busy", "unknown") for item in backends):
        budget_exhausted = True

    active = [item for item in backends if item["state"] == "busy"]
    unknown = [item for item in backends if item["state"] == "unknown"]

    def summarize(items):
        return "; ".join(
            "%s %s: %s" % (item["name"], item["id"] or "-", item["detail"])
            for item in items[:2])

    if active:
        return "defer-active", "AI processing active (" + summarize(
            active) + ")", backends, budget_exhausted
    if unknown:
        return "defer-unknown", "AI activity unknown (" + summarize(
            unknown) + "); suspend stays deferred until verified", \
            backends, budget_exhausted
    if budget_exhausted:
        return "defer-unknown", "AI activity unknown (probe budget " \
            "exhausted; not all backends were reached)", backends, True
    return "clear", "", backends, budget_exhausted


def record_outcome(verdict, backends):
    """Bounded recovery bookkeeping for failed/stale probes. The counter only
    tracks the authoritative `check` path; escalation journals at the first
    failure and every ESCALATION_INTERVAL failures so long outages stay
    visible without journal spam."""
    if verdict == "defer-unknown":
        failures = read_failures() + 1
        write_failures(failures)
        if failures == 1 or failures % ESCALATION_INTERVAL == 0:
            journal(
                "ai sleep guard: %d consecutive unverifiable AI probe state(s); "
                "automatic suspend stays deferred (fail closed)" % failures)
        return
    if read_failures() != 0:
        write_failures(0)


def command_check():
    if not read_preference():
        # Disabled protection: automatic suspend proceeds normally. The
        # authoritative decision point must not probe at all.
        return 1
    verdict, reason, _backends, _exhausted = evaluate()
    record_outcome(verdict, _backends)
    if verdict == "clear":
        return 1
    print(reason)
    return 0


def command_status():
    enabled = read_preference()
    verdict, reason, backends, exhausted = evaluate()
    if not enabled:
        state = "disabled"
    elif verdict == "defer-active":
        state = "processing"
    elif verdict == "defer-unknown":
        state = "unknown"
    elif any(item["state"] == "idle" for item in backends):
        state = "idle"
    elif any(item["state"] == "unsupported" for item in backends):
        state = "unsupported"
    else:
        state = "idle"
    print(json.dumps({
        "enabled": enabled,
        "state": state,
        "reason": reason,
        "probeFailures": read_failures(),
        "backends": backends[:MAX_BACKENDS_REPORTED],
    }, separators=(",", ":")))
    return 0


def command_enabled():
    print("on" if read_preference() else "off")
    return 0


def command_set_enabled(value):
    if value not in ("on", "off"):
        print("usage: " + PROG + " set-enabled {on|off}", file=sys.stderr)
        return 2
    write_preference(value)
    if value == "on":
        write_failures(0)
    print("AI sleep guard " + value)
    return 0


def command_diagnose():
    enabled = read_preference()
    verdict, reason, backends, exhausted = evaluate()
    print("preference=" + ("on" if enabled else "off"))
    print("verdict=" + verdict)
    print("reason=" + (reason or "none"))
    print("probe_failures=%d" % read_failures())
    print("budget_seconds=%g" % BUDGET_SECONDS)
    print("proc_dir=" + PROC_DIR)
    print("systemctl=" + SYSTEMCTL_BIN)
    print("strata_cli=" + (os.environ.get("AI_GUARD_STRATA_BIN")
                           or shutil.which("strata") or "absent"))
    print("budget_exhausted=" + ("yes" if exhausted else "no"))
    print("backends:")
    if not backends:
        print("  none")
    for item in backends:
        print("  %s %s: %s (%s)" % (item["name"], item["id"] or "-",
                                    item["state"], item["detail"]))
    return 0


USAGE = ("usage: " + PROG +
         " check|status|enabled|set-enabled {on|off}|diagnose\n")


def main(argv):
    command = argv[1] if len(argv) > 1 else "check"
    if command == "check":
        if len(argv) != 2:
            print(USAGE, file=sys.stderr)
            return 2
        return command_check()
    if command == "status":
        if len(argv) != 2:
            print(USAGE, file=sys.stderr)
            return 2
        return command_status()
    if command == "enabled":
        if len(argv) != 2:
            print(USAGE, file=sys.stderr)
            return 2
        return command_enabled()
    if command == "set-enabled":
        if len(argv) != 3:
            print(USAGE, file=sys.stderr)
            return 2
        return command_set_enabled(argv[2])
    if command == "diagnose":
        if len(argv) != 2:
            print(USAGE, file=sys.stderr)
            return 2
        return command_diagnose()
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Exception as error:  # noqa: BLE001 - callers fail closed on rc>=2
        print("%s: %s" % (PROG, error), file=sys.stderr)
        sys.exit(2)