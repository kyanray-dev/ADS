"""Build both Chromium extensions from the same client source."""

import argparse
import fcntl
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


HERE = Path(__file__).resolve().parent
PLUGIN = HERE.parent / "plugin"
PACKAGES = {"online": "plugin.zip", "local": "plugin-local.zip"}
DIRECTORIES = {"online": "server-extension", "local": "local-extension"}

# Chromium derives the extension ID from this public key. Keep it across updates
# so moving an unpacked extension preserves its account and settings.
LOCAL_KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAvlBbEijl1Cht87cEmR0A7bogX3LYFFdAq4bKINs4"
    "ItuKu2UsWE+xSsvLBq5eKLkdPcZJeQtMyniK1bgukcb9kQl+KWDPba8FrKnDzuWrgcWfRXsg4bhLGEnumu5S4m"
    "5PTv9prSaXYlUCtnPiL8867BoQK5Jlrh3phXRwSpKCLl43vtJ+X1tVK7lct1b4F76ix7SpnAi1am7ri0A2vFAxm"
    "QwiYc0x8zQBc9YvrnJme7CXqqC6HI/Tw0RyA5pPCQbNAMch1hgv30qCi9pUy/NnKY9eP0O5YoJqYzJ/hienp7t0"
    "RpbtbqvnwwIS6K+4F2Y+WQgICBbIiQIvWzJhV8GLrwIDAQAB"
)


def build(output: Path, variant: str):
    manifest = json.loads((PLUGIN / "manifest.json").read_bytes())
    if variant == "local":
        online_api = manifest["homepage_url"].rstrip("/") + "/*"
        manifest.update(
            name="有点东西 · 商品广告助手（本地版）",
            key=LOCAL_KEY,
            homepage_url="http://127.0.0.1:8127",
            host_permissions=["http://127.0.0.1/*" if rule == online_api else rule
                              for rule in manifest["host_permissions"]],
        )
    elif variant != "online":
        raise ValueError(f"Unknown extension variant: {variant}")
    files = [p for p in PLUGIN.iterdir() if p.suffix in {".js", ".html", ".css", ".json"}]
    files.extend(p for p in (PLUGIN / "icons").iterdir() if p.suffix in {".svg", ".png"})
    output.parent.mkdir(parents=True, exist_ok=True)
    unpacked = output.parent / DIRECTORIES[variant]
    with TemporaryDirectory(dir=output.parent) as tmp:
        staging = Path(tmp)
        package = staging / "release.zip"
        fresh = staging / "extension"
        with ZipFile(package, "w") as archive:
            for path in sorted(files):
                if path.name == "manifest.json":
                    content = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode()
                else:
                    content = path.read_bytes()
                entry = ZipInfo(path.relative_to(PLUGIN).as_posix())
                entry.external_attr = 0o100644 << 16
                archive.writestr(entry, content, compress_type=ZIP_DEFLATED)
        with ZipFile(package) as archive:
            archive.extractall(fresh)
        # Keep the directory Chrome loaded and the ZIP in sync across overlapping builds.
        previous = staging / "previous"
        lock = os.open(output.parent, os.O_RDONLY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if unpacked.exists():
                unpacked.rename(previous)
            try:
                fresh.rename(unpacked)
                package.replace(output)
            except OSError:
                if unpacked.exists():
                    unpacked.rename(fresh)
                if previous.exists():
                    previous.rename(unpacked)
                raise
        finally:
            os.close(lock)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--variant", choices=PACKAGES, help="仅构建指定版本")
    parser.add_argument("--output", type=Path, help="指定单个版本的 ZIP 路径，解压目录建在同级")
    args = parser.parse_args()
    if args.output and not args.variant:
        parser.error("--output 需要同时指定 --variant")
    for variant in ([args.variant] if args.variant else PACKAGES):
        build(args.output or HERE / "downloads" / PACKAGES[variant], variant)
