"""Preview the active managed compositor before retiring its journal."""
import json
import os
from pathlib import Path
import subprocess
import sys

from update_transaction import ComponentTransaction, digest, regular_bytes, trusted_dir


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
                writer.write("Choose [2]: ")
                writer.flush()
                choice = reader.readline().strip()
                if choice in ("", "2"):
                    return False
                if choice == "1":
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
        self.original = self.manager_bytes()
        if self.original is None or digest(self.original) != baseline.get(self.manager_key):
            raise ValueError("Missing or customized Quickshell manager; live preview refused")
        self.candidate = self.original if desired is None else desired[self.manager]
        self.baseline = baseline
        self.native_key = f".config/{component}/config" + (".toml" if component == "umbriel" else "")
        self.native = self.home / self.native_key
        self.native_stock = None if self.native.is_symlink() else regular_bytes(self.native)[0]
        if component == "umbriel" and (
                self.native_stock is None or digest(self.native_stock) != baseline.get(self.native_key)):
            raise ValueError("Umbriel native entrypoint is not verified managed stock")
        self.check_session()

    def manager_bytes(self):
        for parent in (self.home, self.home / ".config",
                       self.home / ".config" / self.component,
                       self.manager.parent.parent, self.manager.parent):
            trusted_dir(parent)
        return regular_bytes(self.manager)[0]

    def check_session(self):
        if (os.environ.get("XDG_CURRENT_DESKTOP", "").casefold() != self.component
                or not os.environ.get("WAYLAND_DISPLAY")):
            raise ValueError("Requested compositor is not the current Wayland session")
        if self.component == "sway":
            if not os.environ.get("SWAYSOCK"):
                raise ValueError("No active Sway socket")
            version = json.loads(run(["swaymsg", "-r", "-t", "get_version"], env=self.env))
            loaded = version.get("loaded_config_file_name")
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

    def manager_action(self, action, expected):
        if self.manager_bytes() != expected:
            raise ValueError("Quickshell manager changed during live preview")
        run(["bash", str(self.manager), action], env=self.env, timeout=45)

    def activate(self, expected):
        self.reload_config()
        self.manager_action("restart", expected)
        if run(["qs", "-c", self.profile, "ipc", "call", "control", "ping"],
               env=self.env).strip() != "ok":
            raise ValueError("Updated Quickshell profile did not acknowledge IPC readiness")

    def restore(self):
        self.activate(self.original)

    def commit(self, transaction):
        commit_started = False
        try:
            self.activate(self.candidate)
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
