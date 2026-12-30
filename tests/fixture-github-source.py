"""Network substitute for synthetic-SHA updater integration fixtures only.

Production transport is exercised separately using actual Git objects.
This fixture is installed into disposable homes and archives by the tests.
"""
# AWTARCHY_PERSISTENT_SOURCE_V1
# AWTARCHY_VERIFIED_PUBLIC_SOURCE_V1
from pathlib import Path
import re
import shutil
import subprocess
import sys

if len(sys.argv) != 4 or sys.argv[1] != "github-archive" or not re.fullmatch(
    r"[0-9a-f]{40}", sys.argv[2]
):
    raise SystemExit("Unexpected fixture source action")
curl = shutil.which("curl")
if not curl or Path(curl).resolve() == Path("/usr/bin/curl").resolve():
    raise SystemExit("The synthetic archive fixture requires a fake curl")
raise SystemExit(subprocess.call([
    curl, "--progress-bar", "--speed-limit", "1024", "--speed-time", "30",
    "-o", sys.argv[3],
    f"https://github.com/dillacorn/awtarchy/archive/{sys.argv[2]}.tar.gz",
]))
