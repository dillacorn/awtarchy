#!/usr/bin/env python3
"""Sender-verification contract for the headless PolicyKit agent (#84).

agent.py imports PyGObject at module load, which is not guaranteed in the
unit-test environment. This test injects minimal ``gi`` stubs so the pure
sender-verification logic (root-owned D-Bus connection required, fail
closed) can be exercised deterministically without a system bus.
"""
from __future__ import annotations

import importlib.util
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENT_PATH = ROOT / "config/hypr/scripts/awtarchy-polkit-agent/agent.py"


class _StubError(Exception):
    pass


class _StubVariant:
    def __init__(self, type_string: str, value=None) -> None:
        self.type_string = type_string
        self._value = value

    def unpack(self):
        return self._value


class _StubVariantType:
    def __init__(self, type_string: str) -> None:
        self.type_string = type_string


class _StubGio:
    class DBusCallFlags:
        NONE = 0

    class DBusConnection:
        pass

    class DBusMethodInvocation:
        pass


class _StubGLib:
    Error = _StubError
    Variant = _StubVariant
    VariantType = _StubVariantType
    SOURCE_REMOVE = 0
    PRIORITY_DEFAULT = 0

    class MainLoop:
        def run(self):
            raise AssertionError("main loop must not run in unit tests")

    @staticmethod
    def unix_signal_add(*args, **kwargs):
        raise AssertionError("signals must not be registered in unit tests")

    class IOChannel:
        @staticmethod
        def unix_new(fd):
            raise AssertionError("no frontend IO in unit tests")


class _StubPolkit:
    pass


class _StubPolkitAgent:
    pass


def _install_gi_stubs() -> None:
    if "gi" in sys.modules:
        return
    gi = types.ModuleType("gi")
    gi.require_version = lambda name, version: None
    repository = types.ModuleType("gi.repository")
    repository.Gio = _StubGio
    repository.GLib = _StubGLib
    repository.Polkit = _StubPolkit
    repository.PolkitAgent = _StubPolkitAgent
    gi.repository = repository
    sys.modules["gi"] = gi
    sys.modules["gi.repository"] = repository


_install_gi_stubs()

_spec = importlib.util.spec_from_file_location("awtarchy_polkit_agent_sender", AGENT_PATH)
if _spec is None or _spec.loader is None:
    raise SystemExit("could not load PolicyKit agent module")
agent_module = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = agent_module
_spec.loader.exec_module(agent_module)

# journal_message shells out to systemd-cat; keep tests offline and silent.
agent_module.journal_message = lambda priority, message: None


class _FakeConnection:
    def __init__(self, result=None, error=None) -> None:
        self.result = result
        self.error = error
        self.calls: list[tuple] = []

    def call_sync(self, *args, **kwargs):
        self.calls.append(args)
        if self.error is not None:
            raise self.error
        return self.result


class _FakeInvocation:
    def __init__(self) -> None:
        self.errors: list[tuple[str, str]] = []

    def return_dbus_error(self, name: str, message: str) -> None:
        self.errors.append((name, message))


def _make_agent() -> agent_module.AwtarchyPolkitAgent:
    return agent_module.AwtarchyPolkitAgent.__new__(agent_module.AwtarchyPolkitAgent)


def test_root_sender_is_verified_via_dbus_query() -> None:
    agent = _make_agent()
    conn = _FakeConnection(result=_StubVariant("(u)", (0,)))
    assert agent._verify_caller(conn, ":1.42") is True
    assert len(conn.calls) == 1
    call = conn.calls[0]
    assert call[0] == "org.freedesktop.DBus"
    assert call[2] == "org.freedesktop.DBus"
    assert call[3] == "GetConnectionUnixUser"
    assert call[4].unpack() == (":1.42",)


def test_non_root_sender_is_rejected() -> None:
    agent = _make_agent()
    conn = _FakeConnection(result=_StubVariant("(u)", (1000,)))
    assert agent._verify_caller(conn, ":1.42") is False


def test_bus_error_fails_closed() -> None:
    agent = _make_agent()
    conn = _FakeConnection(error=_StubError("bus is gone"))
    assert agent._verify_caller(conn, ":1.42") is False


def test_malformed_reply_fails_closed() -> None:
    agent = _make_agent()
    for reply in (object(), _StubVariant("(u)", ()), _StubVariant("(u)", ("not-a-uid",))):
        conn = _FakeConnection(result=reply)
        assert agent._verify_caller(conn, ":1.42") is False


def test_method_call_rejects_unverified_sender_with_dbus_error() -> None:
    agent = _make_agent()
    conn = _FakeConnection(result=_StubVariant("(u)", (1000,)))
    invocation = _FakeInvocation()
    agent._on_method_call(
        conn,
        ":1.7",
        agent_module.OBJECT_PATH,
        agent_module.INTERFACE_NAME,
        "BeginAuthentication",
        None,
        invocation,
    )
    assert len(invocation.errors) == 1
    name, message = invocation.errors[0]
    assert name == agent_module.ERROR_FAILED
    assert "unverified" in message.lower()


def test_verified_root_sender_dispatches_begin_authentication() -> None:
    agent = _make_agent()
    seen: list[str] = []
    agent._begin_authentication = lambda parameters, invocation: seen.append("begin")
    conn = _FakeConnection(result=_StubVariant("(u)", (0,)))
    invocation = _FakeInvocation()
    agent._on_method_call(
        conn,
        ":1.7",
        agent_module.OBJECT_PATH,
        agent_module.INTERFACE_NAME,
        "BeginAuthentication",
        _StubVariant("(...)", None),
        invocation,
    )
    assert seen == ["begin"]
    assert invocation.errors == []


def test_verified_root_sender_dispatches_cancel_authentication() -> None:
    agent = _make_agent()
    seen: list[str] = []
    agent._cancel_authentication = lambda parameters, invocation: seen.append("cancel")
    conn = _FakeConnection(result=_StubVariant("(u)", (0,)))
    agent._on_method_call(
        conn,
        ":1.7",
        agent_module.OBJECT_PATH,
        agent_module.INTERFACE_NAME,
        "CancelAuthentication",
        None,
        _FakeInvocation(),
    )
    assert seen == ["cancel"]


def test_unsupported_interface_rejected_without_bus_query() -> None:
    agent = _make_agent()
    conn = _FakeConnection()
    invocation = _FakeInvocation()
    agent._on_method_call(
        conn,
        ":1.7",
        agent_module.OBJECT_PATH,
        "org.freedesktop.Wrong.Interface",
        "BeginAuthentication",
        None,
        invocation,
    )
    assert conn.calls == []
    assert invocation.errors and invocation.errors[0][0] == agent_module.ERROR_FAILED


def test_unsupported_method_rejected_for_verified_sender() -> None:
    agent = _make_agent()
    conn = _FakeConnection(result=_StubVariant("(u)", (0,)))
    invocation = _FakeInvocation()
    agent._on_method_call(
        conn,
        ":1.7",
        agent_module.OBJECT_PATH,
        agent_module.INTERFACE_NAME,
        "BogusMethod",
        None,
        invocation,
    )
    assert len(invocation.errors) == 1
    assert invocation.errors[0][0] == agent_module.ERROR_FAILED


def test_unverified_sender_cannot_reach_any_method() -> None:
    # Both protocol methods must be gated; a non-root sender gets the same
    # rejection regardless of method name.
    for method in ("BeginAuthentication", "CancelAuthentication", "BogusMethod"):
        agent = _make_agent()
        conn = _FakeConnection(result=_StubVariant("(u)", (1000,)))
        invocation = _FakeInvocation()
        agent._on_method_call(
            conn,
            ":1.7",
            agent_module.OBJECT_PATH,
            agent_module.INTERFACE_NAME,
            method,
            None,
            invocation,
        )
        assert len(invocation.errors) == 1, method
        assert invocation.errors[0][0] == agent_module.ERROR_FAILED, method


if __name__ == "__main__":
    test_root_sender_is_verified_via_dbus_query()
    test_non_root_sender_is_rejected()
    test_bus_error_fails_closed()
    test_malformed_reply_fails_closed()
    test_method_call_rejects_unverified_sender_with_dbus_error()
    test_verified_root_sender_dispatches_begin_authentication()
    test_verified_root_sender_dispatches_cancel_authentication()
    test_unsupported_interface_rejected_without_bus_query()
    test_unsupported_method_rejected_for_verified_sender()
    test_unverified_sender_cannot_reach_any_method()
    print("PolicyKit agent sender-verification tests passed")