#!/usr/bin/env python3
"""Offline test of actual advisory parser, cache, budget, and opt-in policy."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import time
from unittest.mock import Mock, patch
from contextlib import redirect_stdout, redirect_stderr

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "vaur", ROOT / "local/share/awtarchy/awtarchy-vaur.py")
vaur = importlib.util.module_from_spec(spec)
spec.loader.exec_module(vaur)


def page(name, version="1.0-1", status="Safe", severity="3 Low", base=None):
    # Semantic subset observed on public VAUR package detail pages.
    return f"""<html><h1>{name}</h1><section aria-label="Review">
    <dl><div><dt>Status</dt><dd>{status}</dd></div>
    <div><dt>Severity</dt><dd>{severity}</dd></div></dl>
    <p id="review-label">Reviewed by</p><ul aria-labelledby="review-label">
    <li>Mythos 5.2 xhigh</li><li>6.3 Astra xhigh</li></ul></section>
    <dl><div><dt>Package Base</dt><dd>{base or name}</dd></div>
    <div><dt>Version</dt><dd>{version}</dd></div></dl>
    <script>document.write("Unsafe")</script></html>"""


assert vaur.parse_report(page("smtty"), "smtty") == {
    "name": "smtty", "base": "smtty", "version": "1.0-1", "status": "Safe",
    "severity": "3 Low", "models": ["Mythos 5.2 xhigh", "6.3 Astra xhigh"],
}
for invalid in (page("wrong"), page("smtty", status="Unknown"),
                page("smtty").replace("<dt>Status</dt>", "<dt>Security</dt>"),
                page("smtty").replace("6.3 Astra xhigh", "\x1b[31munsafe"),
                page("smtty").replace("<dt>Severity</dt>", "<dt>Status</dt>"),
                page("smtty").replace('aria-labelledby="review-label"', 'aria-labelledby="wrong"')):
    try:
        vaur.parse_report(invalid, "smtty")
        raise AssertionError("invalid report accepted")
    except ValueError:
        pass

with tempfile.TemporaryDirectory(prefix="awtarchy-vaur-test-") as directory:
    root = Path(directory)
    vaur.STATE = root / "state/vaur-advisory.enabled"
    vaur.CACHE = root / "cache"
    calls = []
    current = {"smtty": "1.0-1", "awtwall": "3.1.1-1"}
    reports = {"smtty": page("smtty"), "awtwall": page("awtwall", "3.1.1-1")}

    def fetch(url, deadline):
        calls.append(url)
        assert 0 < deadline - time.monotonic() <= vaur.BUDGET
        if url.startswith(vaur.AUR):
            return json.dumps({"type": "multiinfo", "results": [
                {"Name": name, "PackageBase": name, "Version": version}
                for name, version in current.items() if name in url]})
        name = url.removeprefix(vaur.VAUR)
        result = reports[name]
        if isinstance(result, Exception):
            raise result
        return result

    def invoke(*args):
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            status = vaur.main(list(args))
        return status, output.getvalue()

    with patch.object(vaur, "fetch", fetch), patch.object(vaur.os, "geteuid", return_value=1000):
        assert invoke("status") == (0, "VAUR advisory: Disabled\n")
        assert invoke("gate", "smtty", "awtwall")[0] == 0 and not calls
        declined = vaur.declined_path()
        # No automatic consent in unattended setup, even with an available tty.
        tty = Mock()
        tty.isatty.return_value = True
        with patch.object(vaur.sys, "stdin", tty):
            with patch.object(vaur, "ask", return_value="") as ask:
                assert invoke("offer-fresh", "--noninteractive")[0] == 0
                ask.assert_not_called()
                assert not vaur.STATE.exists() and not declined.exists()
                assert invoke("offer-fresh")[0] == 0
                assert vaur.STATE.read_bytes() == b"on\n"
                assert "[Y/n]" in ask.call_args.args[0]
                assert invoke("offer-existing")[0] == 0  # already decided
                ask.assert_called_once()
            assert invoke("disable")[0] == 0
            assert not vaur.STATE.exists() and declined.read_bytes() == b"off\n"
            with patch.object(vaur, "ask", return_value="yes") as ask:
                assert invoke("offer-fresh")[0] == 0
                ask.assert_not_called()  # honor explicit opt-out on reinstall
            declined.unlink()
            with patch.object(vaur, "ask", return_value=None) as ask:
                assert invoke("offer-existing")[0] == 0
                assert not vaur.STATE.exists() and not declined.exists()
                assert "[y/N]" in ask.call_args.args[0]
            with patch.object(vaur, "ask", side_effect=KeyboardInterrupt):
                rc, output = invoke("offer-existing")
                assert rc == 130 and "canceled" in output and "Traceback" not in output
                assert not vaur.STATE.exists() and not declined.exists()
            with patch.object(vaur, "ask", return_value=""):
                assert invoke("offer-existing")[0] == 0
                assert declined.read_bytes() == b"off\n" and not vaur.STATE.exists()
        assert not calls  # choosing the preference never contacts VAUR
        assert invoke("enable")[0] == 0 and vaur.STATE.read_bytes() == b"on\n"
        assert not declined.exists()
        assert not calls
        rc, output = invoke("gate", "smtty", "awtwall", "smtty", "--noninteractive")
        assert rc == 0 and len(calls) == 3, (rc, output, calls)
        assert "Mythos 5.2 xhigh" in output and "6.3 Astra xhigh" in output
        assert "not exact Git revision" in output
        assert invoke("gate", "smtty", "awtwall")[0] == 0 and len(calls) == 4
        # Version change invalidates the package cache; another package stays cached.
        current["smtty"] = "1.1-1"
        rc, output = invoke("gate", "smtty", "awtwall", "--noninteractive")
        assert rc == 1 and len(calls) == 6 and "different version reviewed" in output
        with patch.object(vaur, "confirm_local", return_value=True) as confirm:
            assert invoke("gate", "smtty")[0] == 0
            confirm.assert_called_once()
            assert invoke("gate", "smtty", "--noninteractive")[0] == 1
        with patch.object(vaur, "ask", side_effect=KeyboardInterrupt):
            rc, output = invoke("gate", "smtty")
            assert rc == 130 and "canceled" in output and "Traceback" not in output
        current["smtty"] = "1.2-1"
        reports["smtty"] = page("smtty", "1.2-1", "Unsafe", "8 High")
        with patch.object(vaur, "confirm_local", return_value=True) as confirm:
            assert invoke("gate", "smtty")[0] == 1
            confirm.assert_not_called()
        # A manual report refreshes even a cached result, without authorizing a build.
        reports["smtty"] = page("smtty", "1.2-1", "Unsafe", "4 Low")
        count = len(calls)
        rc, output = invoke("report", "smtty")
        assert rc == 1 and len(calls) == count + 2 and "4 Low" in output
        # Current low/medium Unsafe: exactly three explicit confirmations,
        # re-required every transaction; omitted entirely when unattended.
        with patch.object(vaur, "ask", side_effect=["yes", "smtty", "y"]) as ask:
            assert invoke("gate", "smtty")[0] == 0
            assert ask.call_count == 3
        for answers in ([KeyboardInterrupt], ["yes", KeyboardInterrupt],
                        ["yes", "smtty", KeyboardInterrupt]):
            with patch.object(vaur, "ask", side_effect=answers):
                rc, output = invoke("gate", "smtty")
                assert rc == 130 and "canceled" in output and "Traceback" not in output
            assert all(f"{i}/3" in call.args[0] for i, call in enumerate(ask.call_args_list, 1))
        for answers in ([""], ["y", "SMTTY"], ["y", "smtty", "no"], ["y", "smtty", None]):
            with patch.object(vaur, "ask", side_effect=answers):
                assert invoke("gate", "smtty")[0] == 1
        with patch.object(vaur, "ask", return_value="y") as ask:
            assert invoke("gate", "smtty", "--noninteractive")[0] == 1
            ask.assert_not_called()
        current["smtty"] = "1.3-1"
        reports["smtty"] = page("smtty", "1.2-1", "Unsafe", "9 Critical")
        # A high-risk older report is not a verdict about the newer package.
        # Proven older only: triple confirmation, rather than an indefinite block.
        with patch.object(vaur, "definitely_newer", return_value=True), patch.object(vaur, "ask", side_effect=["y", "smtty", "y"]) as ask:
            rc, output = invoke("gate", "smtty")
            assert rc == 0 and "unsafe report is for an older version" in output
            assert ask.call_count == 3
        with patch.object(vaur, "definitely_newer", return_value=False), patch.object(vaur, "ask", return_value="y") as ask:
            assert invoke("gate", "smtty")[0] == 1
            ask.assert_not_called()
        with patch.object(vaur, "current_versions", side_effect=TimeoutError), patch.object(vaur, "ask", return_value="y") as ask:
            assert invoke("gate", "smtty")[0] == 1
            ask.assert_not_called()
        current["smtty"] = "1.4-1"
        reports["smtty"] = page("smtty", "1.4-1", "Unsafe", "5 Medium")
        current["awtwall"] = "3.1.2-1"
        reports["awtwall"] = page("awtwall", "3.1.2-1", "Unsafe", "6 Medium")
        with patch.object(vaur, "ask", side_effect=["y", "smtty", "awtwall", "y"]) as ask:
            assert invoke("gate", "smtty", "awtwall")[0] == 0
            assert ask.call_count == 4  # same three stages; every unsafe name typed
        current["awtwall"] = "3.1.3-1"
        reports["awtwall"] = page("awtwall", "3.1.3-1", "Unsafe", "10 Critical")
        with patch.object(vaur, "ask", return_value="y") as ask:
            assert invoke("gate", "smtty", "awtwall")[0] == 1
            ask.assert_not_called()  # hard block wins over other overridable roots
        current["smtty"] = "1.5-1"
        reports["smtty"] = page("smtty", "1.5-1", "Unsafe", "10 Low")
        with patch.object(vaur, "ask", return_value="y") as ask:
            assert invoke("gate", "smtty")[0] == 1
            ask.assert_not_called()  # contradictory severity is not overridable
        current["smtty"] = "1.6-1"
        reports["smtty"] = "<html>unrecognized page</html>"
        with patch.object(vaur, "confirm_local", return_value=True) as confirm:
            assert invoke("gate", "smtty")[0] == 1
            confirm.assert_not_called()
        reports["smtty"] = TimeoutError("network")
        rc, output = invoke("gate", "smtty", "--noninteractive")
        assert rc == 1 and "lookup unavailable" in output
        with patch.object(vaur, "confirm_local", return_value=True):
            assert invoke("gate", "smtty")[0] == 0
        # No use of cache if official AUR lookup fails; no matching-version claim.
        reports["smtty"] = page("smtty", "1.6-1")
        with patch.object(vaur, "current_versions", side_effect=TimeoutError):
            rc, output = invoke("gate", "smtty", "--noninteractive")
            assert rc == 1 and "current AUR version unavailable" in output
        assert invoke("disable")[0] == 0
        count = len(calls)
        assert invoke("gate", "smtty")[0] == 0 and len(calls) == count
        assert invoke("report", "smtty")[0] == 0  # explicit lookup while disabled
        assert len(calls) == count + 2
        # Bad local preference is an error, never an implicit opt out.
        vaur.STATE.write_bytes(b"invalid")
        assert invoke("gate", "smtty")[0] == 1
        vaur.STATE.unlink()
        vaur.STATE.symlink_to(root / "missing")
        assert invoke("gate", "smtty")[0] == 1

# Retry only a fast transient transport failure, within the original budget.
with patch.object(vaur, "report", return_value=(None, "fixture unavailable")):
    with patch.object(vaur, "current_versions", side_effect=[
            subprocess.CalledProcessError(7, ["curl"]), {"smtty": ("1.0-1", "smtty")}]) as current:
        assert vaur.lookup(["smtty"])[0][1] == ("1.0-1", "smtty")
        assert current.call_count == 2
        assert current.call_args_list[0].args[1] == current.call_args_list[1].args[1]
    with patch.object(vaur, "current_versions", side_effect=subprocess.CalledProcessError(22, ["curl"])) as current:
        with redirect_stdout(io.StringIO()) as output:
            assert vaur.lookup(["smtty"])[0][1] is None
        assert current.call_count == 1 and "version lookup unavailable" in output.getvalue()

# Check curl's actual bounded invocation without connecting externally.
with patch.object(vaur.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, b"{}", b"")) as call:
    assert vaur.fetch(vaur.AUR, time.monotonic() + 0.5) == "{}"
    args = call.call_args.args[0]
    assert args[:2] == ["/usr/bin/curl", "-q"] and "--max-time" in args
    assert float(args[args.index("--max-time") + 1]) <= 0.5
    assert "--max-filesize" in args and "--location" not in args
    assert call.call_args.kwargs["timeout"] <= 0.65
    try:
        vaur.fetch(vaur.AUR, time.monotonic() - 1)
        raise AssertionError("exhausted budget contacted network")
    except TimeoutError:
        pass
    assert call.call_count == 1

with patch.object(vaur.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "1\n", "")) as call:
    assert vaur.definitely_newer("2:1.0-1", "1:9.0-1")
    assert call.call_args.args[0] == ["/usr/bin/vercmp", "2:1.0-1", "1:9.0-1"]
with patch.object(vaur.subprocess, "run", side_effect=OSError):
    assert not vaur.definitely_newer("2:1.0-1", "1:9.0-1")
print("PASS: VAUR setup consent, remembered opt-out, current report, cached advice, triple confirmation, high-risk block, and older-version policy.")
