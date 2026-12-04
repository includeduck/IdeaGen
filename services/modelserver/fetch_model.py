"""Build step: download the GGUF named in model.txt and verify its SHA-256 (or skip if none)."""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from pathlib import Path


def main(spec: Path, out_dir: Path) -> int:
    conf = {}
    for line in spec.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            conf[k.strip()] = v.strip()
    out_dir.mkdir(parents=True, exist_ok=True)
    url, want = conf.get("url", ""), conf.get("sha256", "").lower()
    if not url:
        print("model.txt has no url: building without a local model")
        return 0
    if not url.startswith("https://") or len(want) != 64:
        print("model.txt needs an https url and a 64-character sha256", file=sys.stderr)
        return 1
    dest = out_dir / "model.gguf"
    h = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as r, dest.open("wb") as f:
        while chunk := r.read(1 << 20):
            h.update(chunk)
            f.write(chunk)
    if h.hexdigest() != want:
        dest.unlink()
        print(f"sha256 mismatch: got {h.hexdigest()}, model.txt says {want}", file=sys.stderr)
        return 1
    print(f"model {conf.get('name', '')}: {dest.stat().st_size / 1e6:.0f} MB, sha256 ok")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), Path(sys.argv[2])))
