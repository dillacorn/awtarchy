"""Recover interrupted compositor staging without taking ownership of personal edits.

Only the two optional compositor sync paths use this journal. A per-user
shared lock serializes them. The journal records preimages before replacing
files; the baseline is part of the same transaction. Backups and immutable
stock caches may remain after rollback. Recovery never follows symlinks.
"""
import base64
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
import uuid


def digest(data):
    return None if data is None else hashlib.sha256(data).hexdigest()


def managed_mode(path, previous_mode):
    """Preserve existing ordinary permissions; use managed defaults for new files."""
    if previous_mode is not None:
        return previous_mode & 0o777
    executable = (path.suffix == ".sh" or
                  (path.name in ("sway", "umbriel") and path.parent.name == "bin"
                   and path.parent.parent.name == ".local"))
    return 0o755 if executable else 0o644


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def durable_replace(path, data, mode=0o600):
    fd, name = tempfile.mkstemp(prefix=".awtarchy-transaction-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
        sync_dir(path.parent)
    finally:
        if os.path.lexists(name):
            os.unlink(name)


def trusted_dir(path):
    st = path.lstat()
    if not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid():
        raise ValueError("Unsafe transaction directory: " + str(path))


def regular_bytes(path):
    if not os.path.lexists(path):
        return None, None
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1:
        raise ValueError("Unsafe transaction file: " + str(path))
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino) != (st.st_dev, st.st_ino):
            raise ValueError("Transaction file changed while opening: " + str(path))
        return stream.read(), stat.S_IMODE(opened.st_mode)


class ComponentTransaction:
    def __init__(self, home, component, writable):
        if component not in ("sway", "umbriel"):
            raise ValueError("Unknown compositor transaction")
        self.home = Path(home)
        self.component = component
        self.writable = writable
        self.state = self.home / ".local/state/awtarchy"
        self.pending = self.state / "compositor-transaction"
        self.lock = None
        self.started = False

    def path_for(self, key):
        # Restrict recovery to the managed compositor trees, common helpers,
        # and the named baseline. Never use an arbitrary journal path.
        rel = Path(key)
        if rel.is_absolute() or ".." in rel.parts or str(rel) != key:
            raise ValueError("Invalid transaction path")
        comp = self.component
        allowed = (
            rel.is_relative_to(Path(f".config/{comp}/awtarchy"))
            or rel.is_relative_to(Path(f".config/quickshell/awtarchy-{comp}"))
            or rel.is_relative_to(Path(".config/awtarchy/scripts"))
            or key in {
                f".local/bin/{comp}",
                f".local/state/awtarchy/{comp}-managed-baseline.json",
                *((".config/sway/config", ".config/sway/workspaces",
                   ".config/sway/awtarchy-trial/config",
                   ".config/xdg-desktop-portal/sway-portals.conf",
                   ".config/xdg-desktop-portal-wlr/sway",
                   ".local/share/awtarchy/awtarchy-compositor-manager.sh",
                   ".local/state/awtarchy/sway-activation-pending.json")
                  if comp == "sway" else
                  (".config/umbriel/config.toml",
                   ".local/state/awtarchy/active-theme-umbriel"))
            }
        )
        if not allowed:
            raise ValueError("Unrecognized transaction path: " + key)
        path = self.home
        for part in rel.parts[:-1]:
            path /= part
            trusted_dir(path)
        return self.home / rel

    def __enter__(self):
        trusted_dir(self.home)
        if not self.writable:
            if os.path.lexists(self.pending):
                raise ValueError("Interrupted compositor transaction requires apply/recovery before preview")
            return self
        for directory in (self.home / ".local", self.home / ".local/state", self.state):
            directory.mkdir(mode=0o700, exist_ok=True)
            trusted_dir(directory)
        lock_path = self.state / "compositor-transaction.lock"
        self.lock = os.open(lock_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        try:
            st = os.fstat(self.lock)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid() or st.st_nlink != 1:
                raise ValueError("Unsafe compositor transaction lock")
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as error:
                raise ValueError("Another compositor update is in progress") from error
            if os.path.lexists(self.pending):
                self.recover()
            return self
        except BaseException:
            os.close(self.lock)
            self.lock = None
            raise

    def begin(self):
        # Publish the initialized journal atomically: a crash during creation
        # can leave only an unpublished empty preparation directory.
        stage = Path(tempfile.mkdtemp(prefix=".compositor-prepare-", dir=self.state))
        try:
            durable_replace(stage / "owner", self.component.encode())
            os.rename(stage, self.pending)
            sync_dir(self.state)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
        self.started = True

    def write(self, path, data, writer, *args, expected=None, check_expected=False,
              after_mode=None):
        if not self.writable:
            raise ValueError("Read-only compositor transaction")
        path = Path(path)
        key = str(path.relative_to(self.home))
        if self.path_for(key) != path:
            raise ValueError("Invalid transaction destination")
        previous, mode = regular_bytes(path)
        if check_expected and digest(previous) != expected:
            raise ValueError("Compositor file changed during update: " + key)
        if previous == data:
            return
        if after_mode is None:
            after_mode = managed_mode(path, mode)
        if not self.started:
            self.begin()
        entry = self.pending / (hashlib.sha256(key.encode()).hexdigest() + ".json")
        if os.path.lexists(entry):
            raise ValueError("Duplicate transaction destination: " + key)
        record = {
            "key": key,
            "before": None if previous is None else base64.b64encode(previous).decode(),
            "mode": mode,
            "after": digest(data),
            "after_mode": after_mode,
        }
        durable_replace(entry, json.dumps(record, separators=(",", ":")).encode())
        if regular_bytes(path) != (previous, mode):
            raise ValueError("Compositor file changed during update: " + key)
        writer(path, data, *args)
        written, written_mode = regular_bytes(path)
        if (digest(written), written_mode) != (record["after"], after_mode):
            raise ValueError("Compositor write verification failed: " + key)
        sync_dir(path.parent)

    def retire(self):
        # Renaming the complete journal is the commit/rollback boundary.
        # Cleanup after that boundary cannot turn a commit into a rollback.
        retired = self.state / (".compositor-finished-" + uuid.uuid4().hex)
        os.rename(self.pending, retired)
        # The rename has already crossed the commit boundary. Do not
        # attempt rollback from a missing journal if directory fsync fails.
        self.started = False
        sync_dir(self.state)
        shutil.rmtree(retired, ignore_errors=True)

    def recover(self):
        trusted_dir(self.pending)
        if self.pending.stat().st_mode & 0o077:
            raise ValueError("Unsafe compositor journal permissions")
        owner, _ = regular_bytes(self.pending / "owner")
        if owner != self.component.encode():
            raise ValueError("Another compositor has an interrupted transaction; recover it first")
        entries = []
        for child in self.pending.iterdir():
            if (child.name != "owner" and not child.name.endswith(".json")
                    and not child.name.startswith(".awtarchy-transaction-")):
                raise ValueError("Unrecognized compositor journal entry: " + child.name)
        for entry in sorted(self.pending.glob("*.json")):
            raw, _ = regular_bytes(entry)
            row = json.loads(raw)
            key = row["key"]
            if entry.name != hashlib.sha256(key.encode()).hexdigest() + ".json":
                raise ValueError("Invalid compositor journal entry")
            path = self.path_for(key)
            before = None if row["before"] is None else base64.b64decode(row["before"], validate=True)
            mode = row["mode"]
            after = row["after"]
            after_mode = row.get("after_mode")
            if (type(after_mode) is not int or not 0 <= after_mode <= 0o777
                    or not isinstance(after, str) or len(after) != 64
                    or any(c not in "0123456789abcdef" for c in after)
                    or (before is None and mode is not None)
                    or (before is not None and (type(mode) is not int or not 0 <= mode <= 0o7777))):
                raise ValueError("Invalid compositor journal data")
            current, current_mode = regular_bytes(path)
            if (current, current_mode) == (before, mode):
                continue
            if (digest(current), current_mode) != (after, after_mode):
                raise ValueError("Interrupted update conflicts with a newer edit; preserving journal and file: " + key)
            entries.append((path, before, mode, current, current_mode))
        # Preflight every entry before touching any affected file.
        for path, before, mode, current, current_mode in entries:
            if regular_bytes(path) != (current, current_mode):
                raise ValueError("File changed during compositor recovery: " + str(path))
            if before is None:
                path.unlink()
                sync_dir(path.parent)
            else:
                durable_replace(path, before, mode)
        self.retire()
        print("Recovered interrupted " + self.component + " staging; previous managed files restored.")

    def commit(self):
        if self.started:
            self.retire()

    def __exit__(self, kind, value, traceback):
        try:
            if self.started:
                # Handle ordinary errors immediately. SIGKILL/power loss or
                # a conflicting newer edit leaves the journal for the next
                # apply, without concealing the original exception.
                if kind is None:
                    raise ValueError("Compositor transaction was not committed")
                try:
                    self.recover()
                except (OSError, ValueError, KeyError, TypeError) as error:
                    print("Incomplete " + self.component +
                          " transaction retained for recovery: " + str(error))
        finally:
            if self.lock is not None:
                os.close(self.lock)
                self.lock = None


def recover_pending(home):
    """Recover the interrupted optional transaction before a primary update."""
    home = Path(home)
    trusted_dir(home)
    state = home / ".local/state/awtarchy"
    for directory in (home / ".local", home / ".local/state", state):
        if not os.path.lexists(directory):
            return
        trusted_dir(directory)
    pending = state / "compositor-transaction"
    if not os.path.lexists(pending):
        return
    trusted_dir(pending)
    owner, _ = regular_bytes(pending / "owner")
    if owner not in (b"sway", b"umbriel"):
        raise ValueError("Unknown interrupted compositor transaction owner")
    with ComponentTransaction(home, owner.decode(), True):
        pass


if __name__ == "__main__":
    import argparse
    import sys
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("recover",))
    args = parser.parse_args()
    try:
        if os.geteuid() == 0:
            raise ValueError("Run compositor recovery as the normal user")
        recover_pending(Path.home().resolve())
    except (OSError, ValueError, KeyError, TypeError) as error:
        print("Compositor transaction recovery: " + str(error), file=sys.stderr)
        sys.exit(1)
