#!/usr/bin/env python3
"""Check local README link destinations without accessing the network."""
from pathlib import Path
import re
from urllib.parse import unquote, urlsplit

root = Path(__file__).resolve().parents[1]
readme = root / "README.md"
text = readme.read_text(encoding="utf-8")
for link in re.findall(r"\]\(([^)\s]+)\)", text):
    url = urlsplit(link)
    if url.scheme in ("http", "https", "mailto") or (not url.path and url.fragment):
        continue
    if url.scheme or url.netloc:
        raise SystemExit(f"Unsupported README link: {link}")
    target = (root / unquote(url.path)).resolve()
    if not target.is_relative_to(root) or not target.exists():
        raise SystemExit(f"Missing or nonlocal README target: {link}")
print("PASS: README local link targets")
