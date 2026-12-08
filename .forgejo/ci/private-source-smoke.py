"""Read-only live verification; the disposable Actions token is never persisted."""
import importlib.util
import os
from pathlib import Path
import sys
import tarfile
import tempfile

root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("source", root / "local/share/awtarchy/awtarchy-source.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
source = mod.GiteaSource({"origin": os.environ["SERVER_URL"], "username": "x-access-token",
                          "token": os.environ.pop("JOB_TOKEN")})
sha = mod.validate_sha(os.environ["EXPECTED_SHA"])
identity = source.api("/")
assert identity["full_name"] == "dillacorn/awtarchy" and identity["private"] is True
main = source.branch_head("main")
assert "main" in source.branches()
try:
    latest = source.latest()
except FileNotFoundError:
    # Imported tags without published release entries must not become stable updates.
    print("PASS: no published stable release available")
else:
    release_sha = source.release_commit(latest)
    mod.validate_sha(release_sha)
    print("PASS: exact published stable release resolves to a verified Git commit")
source.has_file(sha, "local/share/awtarchy/awtarchy-source.py")
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / "source.tgz"
    source.archive(sha, out)
    with tarfile.open(out, "r:gz") as archive:
        data = archive.extractfile(f"awtarchy-{sha}/local/share/awtarchy/awtarchy-source.py").read()
        assert data == (root / "local/share/awtarchy/awtarchy-source.py").read_bytes()
print("PASS: authenticated repository identity, branches, exact metadata and Git-object archive")
