# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "pypdfium2"]
# ///
"""What to pass after every change of the engine: the four phases, over the PDFs that are in data/. See README.md.

    uv run tests/external/phases.py BASE_ENGINE [--engine PATH] [--only 1 2 3 4] [--jobs N]

Phases 1 to 3 draw every PDF with both engines and say what ends worse and which drawings change; phase 4 compares JPEG 2000
images with OpenJPEG and damages files at random.
"""

from __future__ import annotations

import argparse
import collections
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from run import DATA, DRAWN, HERE, RESULTS, ROOT, SLOW, commands, execute, plan_of

PHASES = {
    1: ("pdfium", "crawl"),
    2: ("crawl10k", "verapdf"),
    3: tuple(f"stressful{n}" for n in range(1, 7)),
}
VISIBLE = 8  # levels of 255


def pixels(path: Path) -> np.ndarray | None:
    try:
        with Image.open(path) as image:
            return np.asarray(image.convert("RGB")).astype(np.int16)
    except (OSError, SyntaxError, ValueError):
        return None


def plan(pdf: Path, engine: Path) -> dict:
    known = DRAWN / pdf.parent.name / "plan" / f"{pdf.stem}.json"
    return json.loads(known.read_text()) if known.exists() else plan_of(pdf, engine)


def both(pdf: Path, engines: tuple[Path, Path]) -> dict:
    """How each engine ends, and how far apart their pages are: most levels, and share of pixels that differ visibly."""
    what = plan(pdf, engines[0])
    with tempfile.TemporaryDirectory(prefix="phases_") as tmp:
        runs, made = [], []
        for k, engine in enumerate(engines):
            pages = what["pages"]
            run = execute(commands("fastpdf", engine, pdf, what["dpi"], pages, f"{tmp}/{k}")[0], tmp)
            if "error range" in run["stdout"]:
                total = int(run["stdout"].split()[1])
                if pages := [n for n in pages if n <= total]:
                    run = execute(commands("fastpdf", engine, pdf, what["dpi"], pages, f"{tmp}/{k}")[0], tmp)
            runs.append(run)
            made.append({n: Path(f"{tmp}/{k}-{n:04}.png") for n in what["pages"]})
        changed = {}
        for n in what["pages"]:
            old, new = (m[n].read_bytes() if m[n].exists() else None for m in made)
            if old == new:
                continue
            a, b = pixels(made[0][n]), pixels(made[1][n])
            if a is None or b is None or a.shape != b.shape:
                changed[n] = [255, 1.0] if (a is None) != (b is None) or a is not None else [0, 0.0]
            else:
                far = np.abs(a - b).max(2)
                changed[n] = [int(far.max()), round(float((far > VISIBLE).mean()), 6)]
        return {
            "pdf": f"{pdf.parent.name}/{pdf.name}", "ends": [r["end"] for r in runs], "s": [r["s"] for r in runs],
            "mb": [r["mb"] for r in runs], "pages": len(what["pages"]), "changed": {n: c for n, c in changed.items() if c[0]},
        }


def phase(number: int, engines: tuple[Path, Path], jobs: int) -> bool:
    pdfs = [p for name in PHASES[number] for p in sorted((DATA / name).glob("**/*.pdf"))]
    with ThreadPoolExecutor(jobs) as pool:
        rows = list(pool.map(lambda p: both(p, engines), pdfs))
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"phase{number}.json").write_text(json.dumps(rows, indent=0))
    ends = [dict(collections.Counter(r["ends"][k] for r in rows)) for k in (0, 1)]
    changed = [r for r in rows if r["changed"]]
    seen = [r for r in changed if any(c[1] > 0 for c in r["changed"].values())]
    print(f"\nPhase {number}: {len(rows)} PDFs, {sum(r['pages'] for r in rows)} pages")
    print(f"  ends before {ends[0]}, now {ends[1]}")
    print(f"  drawn differently: {len(changed)} PDFs, {len(seen)} of them by more than {VISIBLE} levels somewhere")
    for r in sorted(seen, key=lambda r: -max(c[1] for c in r["changed"].values())):
        print(f"    {r['pdf']} {r['changed']}")
    worse = [r for r in rows if r["ends"][0] != r["ends"][1]]
    for r in worse:
        print(f"    ends otherwise: {r['pdf']} {r['ends']} {r['s']} s {r['mb']} MB")
    slow = [r for r in rows if r["s"][1] >= SLOW]
    print(f"  {SLOW} s or more now: {[(r['pdf'], r['s']) for r in slow] or 'none'}")
    return not any(r["ends"][1] in ("crash", "hang", "memory") for r in rows)


def last_phase(engine: Path) -> bool:
    print("\nPhase 4", flush=True)
    good = True
    for command in (["jpx.py", "compare"], ["fuzz.py", "pdf", "--engine", str(engine)], ["fuzz.py", "jpx"]):
        good &= subprocess.run(["uv", "run", "--script", HERE / command[0], *command[1:]]).returncode == 0
    return good


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("base", type=Path, help="the engine before the change")
    p.add_argument("--engine", type=Path, default=ROOT / "python/fastpdf/bin/fastpdf-engine")
    p.add_argument("--only", type=int, nargs="*", default=[1, 2, 3, 4])
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    engines = a.base.resolve(), a.engine.resolve()
    good = True
    for n in a.only:
        good &= last_phase(engines[1]) if n == 4 else phase(n, engines, a.jobs)
        sys.stdout.flush()
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
