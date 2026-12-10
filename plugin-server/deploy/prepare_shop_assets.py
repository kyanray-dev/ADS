"""Publish cacheable copies matching the stylesheet and script versions in the storefront HTML."""
import gzip
import hashlib
import os
import re
import shutil
import sys
from pathlib import Path

shop = Path(sys.argv[1])
html = (shop / "index.html").read_text(encoding="utf-8")
for name, revision in re.findall(r'/shop/([\w.-]+)\?v=([a-f0-9]{12})', html):
    source = shop / name
    if hashlib.sha256(source.read_bytes()).hexdigest()[:12] != revision:
        sys.exit(f"Stale asset reference: {name}")
    target = shop / "_assets" / revision / name
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copyfile(source, target)
    elif target.read_bytes() != source.read_bytes():
        sys.exit(f"Version mismatch for {target}")
for directory in (shop, shop / "data", shop / "fonts", shop / "_assets"):
    files = directory.glob("*") if directory == shop else directory.rglob("*")
    for file in files:
        if file.is_file() and file.suffix in {".js", ".css", ".html", ".json", ".svg"}:
            data = file.read_bytes()
            compressed = gzip.compress(data, compresslevel=6, mtime=0)
            if len(compressed) < len(data):
                dest = Path(str(file) + ".gz")
                dest.write_bytes(compressed)
                os.utime(dest, ns=(file.stat().st_atime_ns, file.stat().st_mtime_ns))
