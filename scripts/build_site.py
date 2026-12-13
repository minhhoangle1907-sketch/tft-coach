"""Assemble the publishable page folder: index.html + site.json + icons.json (used by the Claude publish step)."""
import base64
import json
import pathlib
import shutil
import sys

from common import DATA, ROOT


def main(out):
    out = pathlib.Path(out)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copy(ROOT / "site" / "index.html", out / "index.html")
    src = DATA / "derived" / "site.json"
    if not src.exists():
        raise SystemExit("data/derived/site.json missing: run build_derived.py first")
    shutil.copy(src, out / "site.json")
    icons = DATA / "icons"
    pack = {}
    if icons.exists():
        for f in sorted(icons.rglob("*.webp")):
            key = f"{f.parent.name}/{f.stem}"
            pack[key] = "data:image/webp;base64," + base64.b64encode(f.read_bytes()).decode()
    (out / "icons.json").write_text(json.dumps(pack, separators=(",", ":")), encoding="utf-8")
    print(f"site ready in {out}: {len(pack)} icons packed")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_site")
