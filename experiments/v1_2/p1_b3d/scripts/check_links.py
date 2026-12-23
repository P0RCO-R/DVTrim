#!/usr/bin/env python3
"""Check relative Markdown links in the DVTrim 1.2.0 documentation set."""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path("/mnt/data/DV/DVTrim")
LINK_RE = re.compile(r'\[[^\]]*\]\(([^)]+)\)')

files = [ROOT / "README.md", ROOT / "README.zh-CN.md", ROOT / "CHANGELOG.md", ROOT / "NOTICE.md"]
files += sorted((ROOT / "docs").rglob("*.md"))
files = [p for p in files if p.is_file()]

total = 0
broken = []
for path in files:
    text = path.read_text(encoding="utf-8")
    for m in LINK_RE.finditer(text):
        raw = m.group(1).strip()
        if raw.startswith("<") and raw.endswith(">"):
            raw = raw[1:-1]
        target = raw.split("#", 1)[0].strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "data:")):
            continue
        if target.startswith("/"):
            # absolute filesystem references are not repository links
            continue
        total += 1
        resolved = (path.parent / target).resolve()
        if not resolved.exists():
            broken.append((str(path.relative_to(ROOT)), raw, str(resolved)))

print("markdown files scanned:", len(files))
print("relative links checked:", total)
for f, raw, resolved in broken:
    print("BROKEN: %s -> %s (%s)" % (f, raw, resolved))
print("broken:", len(broken))
sys.exit(1 if broken else 0)
