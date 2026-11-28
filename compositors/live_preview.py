"""Preview the active managed compositor before retiring its journal."""
import json
import os
from pathlib import Path
import subprocess
import sys

from update_transaction import ComponentTransaction, digest, regular_bytes, trusted_dir


LEGACY_SWAY_KEY = ".config/sway/awtarchy-trial/config"
LEGACY_SWAY_BRIDGE = b"# Awtarchy legacy session compatibility entrypoint. Original retained in backup.\ninclude ../awtarchy/config/config\n"


def legacy_sway_preflight(home, baseline):
    """Verify the legacy entrypoint and prove no newer legacy layout is lost."""
    legacy = home / LEGACY_SWAY_KEY
    for directory in (home / ".config", home / ".config/sway", legacy.parent):
        trusted_dir(directory)
    body, _ = regular_bytes(legacy)
    if body is None or (body != LEGACY_SWAY_BRIDGE and
                        digest(body) != baseline.get(LEGACY_SWAY_KEY)):
        raise ValueError("Legacy Sway config has unverified edits; preserve and review before live migration")
    current = home / ".config/sway/awtarchy/config/config"
    for directory in (current.parent.parent, current.parent):
        if os.path.lexists(directory):
            trusted_dir(directory)
    current_body, _ = regular_bytes(current)
    if current_body is None:
        if body == LEGACY_SWAY_BRIDGE:
            raise ValueError("Legacy Sway forwarding target is missing")
        # The ordinary transactional sync can stage the old profile first.
        return body
    if body == LEGACY_SWAY_BRIDGE:
        return body
    if str(current.relative_to(home)) not in baseline:
        raise ValueError("Legacy Sway destination has no verified managed baseline")
    old_outputs = legacy.parent / "outputs"
    old, _ = regular_bytes(old_outputs)
    new, _ = regular_bytes(current.parent / "outputs")
    if old != new and (old is None or
                       digest(old) != baseline.get(str(old_outputs.relative_to(home)))):
        raise ValueError("Legacy Sway display settings differ; preserve both profiles for review")
    return body


class UserRollback(Exception):
    """The user rejected the live candidate."""


class RecoveryRequired(Exception):
    """Restoration did not complete; do not claim rollback."""


class AcceptedUpdateError(Exception):
    """The candidate was accepted but later bookkeeping failed."""


def run(argv, *, env=None, timeout=15):
    result = subprocess.run(argv, env=env, timeout=timeout,
                            capture_output=True, text=True)
    if result.returncode:
        raise ValueError("Live command failed: " + " ".join(argv) + ": " + result.stderr.strip())
    return result.stdout


def choose_keep():
    try:
        with open("/dev/tty", "r", encoding="utf-8") as reader, \
                open("/dev/tty", "w", encoding="utf-8", buffering=1) as writer:
            writer.write("\nUpdated desktop is running. Inspect it before finalizing.\n"
                         "  1. Keep changes\n"
                         "  2. Roll back managed config changes\n")
            while True:
                writer.write("Choose [1]: ")
                writer.flush()
                line = reader.readline()
                if line == "":  # EOF is not an affirmative Enter key.
                    return False
                choice = line.strip()
                if choice == "2":
                    return False
                if choice in ("", "1"):
                    return True
    except (OSError, KeyboardInterrupt):
        return False


class LivePreview:
    def __init__(self, home, component, baseline, desired=None, mode="confirm"):
        self.home = Path(home)
        self.component = component
        self.mode = mode
        if component not in ("sway", "umbriel"):
            raise ValueError("Unknown live compositor")
        self.profile = "awtarchy-" + component
        self.manager_key = f".config/{component}/awtarchy/scripts/quickshell.sh"
        self.manager = self.home / self.manager_key
        self.env = dict(os.environ, QUICKSHELL_CONFIG_NAME=self.profile,
                        XDG_CONFIG_HOME=str(self.home / ".config"),
                        AWTARCHY_REPORT_SUPPRESS_QUICKSHELL="1",
                        QT_QPA_PLATFORMTHEME="qt5ct:qt6ct")
        self.original_manager = self.manager
        if component == "sway" and not os.path.lexists(self.manager):
            self.original_manager = self.home / ".config/sway/awtarchy-trial/quickshell.sh"
        self.original = self.manager_bytes(self.original_manager)
        original_key = str(self.original_manager.relative_to(self.home))
        if self.original is None or digest(self.original) != baseline.get(original_key):
            raise ValueError("Missing or customized Quickshell manager; live preview refused")
        self.candidate = self.original if desired is None else desired[self.manager]
        self.baseline = baseline
        self.idle_manager = self.manager.parent / "idle-manager.py"
        self.idle_original = None
        self.idle_candidate = None
        if component == "umbriel":
            key = str(self.idle_manager.relative_to(self.home))
            self.idle_original = regular_bytes(self.idle_manager)[0]
            if self.idle_original is None or digest(self.idle_original) != baseline.get(key):
                raise ValueError("Missing or customized Umbriel idle manager; live preview refused")
            self.idle_candidate = self.idle_original if desired is None else desired[self.idle_manager]
        self.native_key = f".config/{component}/config" + (".toml" if component == "umbriel" else "")
        self.native = self.home / self.native_key
        self.native_stock = None if self.native.is_symlink() else regular_bytes(self.native)[0]
        if component == "umbriel" and (
                self.native_stock is None or digest(self.native_stock) != baseline.get(self.native_key)):
            raise ValueError("Umbriel native entrypoint is not verified managed stock")
        self.legacy_original = None
        self.loaded_sway_config = None
        self.check_session()

    def manager_bytes(self, manager=None):
        manager = self.manager if manager is None else manager
        trusted_dir(self.home)
        for parent in reversed(manager.relative_to(self.home).parents):
            trusted_dir(self.home / parent)
        return regular_bytes(manager)[0]

    def check_session(self):
        if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != self.component
                or not os.environ.get("WAYLAND_DISPLAY")):
            raise ValueError("Requested compositor is not the current Wayland session")
        if self.component == "sway":
            if not os.environ.get("SWAYSOCK"):
                raise ValueError("No active Sway socket")
            version = json.loads(run(["swaymsg", "-r", "-t", "get_version"], env=self.env))
            loaded = version.get("loaded_config_file_name")
            if self.loaded_sway_config is not None and loaded != self.loaded_sway_config:
                raise ValueError("Sway session changed during live update")
            self.loaded_sway_config = loaded
            if loaded == str(self.home / LEGACY_SWAY_KEY):
                if self.legacy_original is None:
                    self.legacy_original = legacy_sway_preflight(self.home, self.baseline)
                elif regular_bytes(self.home / LEGACY_SWAY_KEY)[0] not in (self.legacy_original, LEGACY_SWAY_BRIDGE):
                    raise ValueError("Legacy Sway entrypoint changed during live update")
                return
            if self.original_manager != self.manager:
                raise ValueError("Legacy Quickshell manager is not valid for the active Sway profile")
            direct = str(self.home / ".config/sway/awtarchy/config/config")
            if loaded != direct and not (
                    loaded == str(self.native) and self.native_stock is not None
                    and digest(self.native_stock) == self.baseline.get(self.native_key)):
                raise ValueError("Active Sway session is not the managed profile")
        else:
            run(["umbriel", "outputs", "--json"], env=self.env)

    def reload_config(self):
        self.check_session()
        if self.component == "sway":
            response = json.loads(run(["swaymsg", "-r", "-t", "command", "reload"], env=self.env))
            if (not isinstance(response, list) or not response or
                    any(not isinstance(item, dict) or item.get("success") is not True
                        for item in response)):
                raise ValueError("Sway rejected live config reload")
        else:
            run(["umbriel", "config", "validate"], env=self.env)
            run(["umbriel", "msg", "config-reload"], env=self.env)

    def manager_action(self, action, expected, manager=None):
        manager = self.manager if manager is None else manager
        if self.manager_bytes(manager) != expected:
            raise ValueError("Quickshell manager changed during live preview")
        run(["bash", str(manager), action], env=self.env, timeout=45)

    def activate(self, expected, expected_idle, manager=None):
        self.reload_config()
        self.manager_action("restart", expected, manager)
        if run(["qs", "-c", self.profile, "ipc", "call", "control", "ping"],
               env=self.env).strip() != "ok":
            raise ValueError("Updated Quickshell profile did not acknowledge IPC readiness")
        # Umbriel config-reload does not rerun session.sh. Reload the exact
        # managed swayidle config, including restored timers on rollback.
        if self.component == "umbriel":
            if regular_bytes(self.idle_manager)[0] != expected_idle:
                raise ValueError("Umbriel idle manager changed during live preview")
            run(["python3", str(self.idle_manager), "start"], env=self.env, timeout=20)
            print("LIVE: Umbriel idle daemon checked and activated.", flush=True)

    def restore(self):
        self.activate(self.original, self.idle_original, self.original_manager)

    def commit(self, transaction):
        commit_started = False
        try:
            self.activate(self.candidate, self.idle_candidate)
            print("LIVE: " + self.component + " Quickshell restarted and IPC validated.", flush=True)
            if self.mode == "confirm" and not choose_keep():
                raise UserRollback("User rejected the live desktop candidate")
            commit_started = True
            transaction.commit()
        except (Exception, KeyboardInterrupt) as error:
            if commit_started and not transaction.started:
                raise AcceptedUpdateError(str(error)) from error
            try:
                try:
                    self.manager_action("stop", self.candidate)
                except (OSError, ValueError, subprocess.SubprocessError):
                    pass
                if transaction.started:
                    transaction.recover()
                self.restore()
            except (Exception, KeyboardInterrupt) as recovery:
                raise RecoveryRequired("Live preview restoration incomplete: " + str(recovery)) from recovery
            raise


def restore_current(component):
    home = Path.home().resolve()
    with ComponentTransaction(home, component, False):
        state = home / ".local/state/awtarchy" / (component + "-managed-baseline.json")
        raw, _ = regular_bytes(state)
        if raw is None:
            raise ValueError("Managed compositor baseline is unavailable")
        baseline = json.loads(raw)
        if component == "umbriel":
            baseline = baseline["hashes"]
        LivePreview(home, component, baseline).restore()


if __name__ == "__main__":
    try:
        if os.geteuid() == 0 or len(sys.argv) != 2 or sys.argv[1] not in ("sway", "umbriel"):
            raise ValueError("Run as the desktop user with sway or umbriel")
        restore_current(sys.argv[1])
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        print("Live desktop recovery: " + str(error), file=sys.stderr)
        sys.exit(1)
