# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "pypdfium2"]
# ///
"""What to pass after every change of the engine: the four phases, over the PDFs that are in data/. See README.md.

    uv run tests/external/phases.py BASE_ENGINE [--engine PATH] [--only 1 2 3 4] [--jobs N]

Phases 1 to 3 draw every PDF with both engines and say what ends worse and which drawings change; phase 4 compares JPEG 2000
images with OpenJPEG and damages files at random. Then every phase is drawn again, one PDF at a time, to compare the time, the
memory and the cycles of both engines.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import random
import re
import signal
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

import fuzz
from run import DATA, DRAWN, HERE, RESULTS, ROOT, SECONDS, SLOW, commands, confined, execute, plan_of

PHASES = {
    1: ("pdfium", "crawl"),
    2: ("crawl10k", "verapdf"),
    3: tuple(f"stressful{n}" for n in range(1, 7)),
}
VISIBLE = 8  # levels of 255

# What each engine takes: seconds, MB at the peak and millions of cycles. From these differences on, and this share, a PDF is
# measured AGAIN times more: a single run may be off by more than that.
MEASURES = (("s", 0.05), ("MB", 5), ("Mc", 10))
APART = 0.1
AGAIN = 6
SHOWN = 8
DAMAGED = 400  # files of phase 4 that are damaged the same way every time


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


def once(engine: Path, pdf: Path, dpi: float, pages: list[int]) -> tuple[float, float, float] | None:
    """Seconds, MB and millions of cycles of a run that ends well. `execute` looks at the clock too seldom for this."""
    with tempfile.TemporaryDirectory(prefix="phases_") as tmp:
        draw = commands("fastpdf", engine, pdf, dpi, pages, f"{tmp}/p")[0]
        command = confined(["/usr/bin/time", "-l", *draw], tmp)
        env = {**os.environ, "TMPDIR": tmp, "MallocLargeCache": "0"}
        began = time.perf_counter()
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   cwd=tmp, env=env, start_new_session=True)
        try:
            text = process.communicate(timeout=SECONDS)[1].decode(errors="replace")
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.communicate()
            return None
        seconds = time.perf_counter() - began
    peak, cycles = re.search(r"(\d+)\s+peak memory", text), re.search(r"(\d+)\s+cycles", text)
    if process.returncode or not peak or not cycles:
        return None
    return seconds, int(peak[1]) / 2**20, int(cycles[1]) / 1e6


def apart(a: tuple, b: tuple) -> list[int]:
    """In which measures they differ."""
    return [k for k, (_, least) in enumerate(MEASURES) if abs(a[k] - b[k]) > max(least, APART * min(a[k], b[k]))]


def cost(name: str, engines: tuple[Path, Path], what: list[tuple[Path, float, list[int]]]) -> None:
    """Both engines over the same pages, one process at a time and taking turns to go first. Of each, the least time and the
    middle memory and cycles, which now and then are far less than usual."""
    rows, left = [], 0
    for i, (pdf, dpi, pages) in enumerate(what):
        runs: list = [[], []]
        best: list = [None, None]
        for turn in range(1 + AGAIN):
            for k in (0, 1) if (i + turn) % 2 else (1, 0):
                if got := once(engines[k], pdf, dpi, pages):
                    runs[k].append(got)
                    s, mb, mc = zip(*runs[k])
                    best[k] = min(s), statistics.median(mb), statistics.median(mc)
            if None in best or not apart(*best):
                break
        if None in best:
            left += 1
        else:
            rows.append({"pdf": f"{pdf.parent.name}/{pdf.name}", "before": best[0], "now": best[1]})
    (RESULTS / f"cost{name}.json").write_text(json.dumps(rows, indent=0))
    print(f"  cost of {len(rows)} PDFs, before and now" + (f" ({left} that do not end well left out)" if left else ""))
    for k, (unit, _) in enumerate(MEASURES):
        a, b = (sum(r[side][k] for r in rows) for side in ("before", "now"))
        far = [r for r in rows if k in apart(r["before"], r["now"])]
        more = sum(r["now"][k] > r["before"][k] for r in far)
        print(f"    {unit:>2}: {a:12.1f} -> {b:12.1f}  {100 * (b / a - 1) if a else 0:+6.1f} %   {more} PDFs more, {len(far) - more} less")
    far = [(r, apart(r["before"], r["now"])) for r in rows]
    worse = [r for r, ks in far if any(r["now"][k] > r["before"][k] for k in ks)]
    for r in sorted(worse, key=lambda r: r["before"][2] - r["now"][2])[:SHOWN]:
        print(f"    more: {r['pdf']}  " + ", ".join(f"{x:.4g} -> {y:.4g} {u}" for x, y, (u, _) in zip(r["before"], r["now"], MEASURES)))


def cost_of_phase(number: int, engines: tuple[Path, Path]) -> None:
    rows = json.loads((RESULTS / f"phase{number}.json").read_text())
    good = {r["pdf"] for r in rows if r["ends"] == ["ok", "ok"]}
    pdfs = [p for name in PHASES[number] for p in sorted((DATA / name).glob("**/*.pdf"))]
    plans = [(p, plan(p, engines[0])) for p in pdfs if f"{p.parent.name}/{p.name}" in good]
    cost(str(number), engines, [(p, w["dpi"], w["pages"]) for p, w in plans])


def around(image: bytes) -> bytes | None:
    """A PDF with one page and a JPEG 2000 image on it."""
    at = image.find(b"\xff\x4f\xff\x51")
    if at < 0 or len(image) < at + 24:
        return None
    x1, y1, x0, y0 = struct.unpack(">IIII", image[at + 8 : at + 24])
    size = b"/Width %d /Height %d" % (max(1, x1 - x0), max(1, y1 - y0))
    page = b"q 500 0 0 500 0 0 cm /I Do Q"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 500] /Contents 4 0 R /Resources << /XObject << /I 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(page), page),
        b"<< /Type /XObject /Subtype /Image %s /Filter /JPXDecode /Length %d >>\nstream\n%s\nendstream" % (size, len(image), image),
    ]
    out, places = bytearray(b"%PDF-1.7\n"), []
    for n, o in enumerate(objects, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, o)
    table = b"".join(b"%010d 00000 n \n" % p for p in places)
    tail = b"trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, len(out))
    return bytes(out + b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1) + table + tail)


def cost_of_last(engines: tuple[Path, Path]) -> None:
    with tempfile.TemporaryDirectory(prefix="phases_") as tmp:
        made = []
        for folder in ("images", "damaged"):
            Path(tmp, folder).mkdir()
        for f in sorted((DATA / "jpx").glob("*/*.j*")):
            if pdf := around(f.read_bytes()):
                made.append(Path(tmp, "images", f"{f.parent.name}-{f.name}.pdf"))
                made[-1].write_bytes(pdf)
        start = fuzz.seeds()
        for n in range(DAMAGED if start else 0):
            made.append(Path(tmp, "damaged", f"{n}.pdf"))
            made[-1].write_bytes(fuzz.damage_pdf(random.Random(n), start))
        cost("4", engines, [(p, 72, [1]) for p in made])


def last_phase(engine: Path) -> bool:
    print("\nPhase 4", flush=True)
    good = True
    for command in (["jpx.py", "compare"], ["fuzz.py", "pdf", "--engine", str(engine)], ["fuzz.py", "jpx"]):
        good &= subprocess.run(["uv", "run", "--script", HERE / command[0], *command[1:]]).returncode == 0
    return good


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("base", type=Path, help="the engine before the change")
    p.add_argument("--engine", type=Path, default=ROOT / "python/fangpdf/bin/fangpdf-engine")
    p.add_argument("--only", type=int, nargs="*", default=[1, 2, 3, 4])
    p.add_argument("--jobs", type=int, default=4)
    a = p.parse_args()
    engines = a.base.resolve(), a.engine.resolve()
    good = True
    for n in a.only:
        good &= last_phase(engines[1]) if n == 4 else phase(n, engines, a.jobs)
        sys.stdout.flush()
        cost_of_last(engines) if n == 4 else cost_of_phase(n, engines)
        sys.stdout.flush()
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
