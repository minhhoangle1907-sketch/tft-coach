"""Assemble the publishable page folder: index.html + site.json + icons/ (used by the Claude publish step)."""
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
    n = 0
    if icons.exists():
        for f in icons.rglob("*.webp"):
            dest = out / "icons" / f.relative_to(icons)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(f, dest)
            n += 1
    print(f"site ready in {out}: {n} icons")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ROOT / "_site")
