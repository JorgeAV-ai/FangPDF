# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "pypdfium2"]
# ///
"""Try FangPDF on PDFs nobody here wrote, next to PDFium. See README.md.

    uv run tests/external/run.py fetch  [pdfium] [crawl]
    uv run tests/external/run.py run    [pdfium] [crawl] [--engine PATH] [--again] [--jobs N]
    uv run tests/external/run.py report [pdfium] [crawl]
    uv run tests/external/run.py show ID [PAGE]

How pages are judged, how the crawl is sampled and the sandbox come from pdf-arena
(MIT, Copyright (c) 2026 devruso and contributors).
"""

from __future__ import annotations

import argparse
import collections
import ctypes
import hashlib
import io
import itertools
import json
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
DATA = HERE / "data"  # ignored by Git
DRAWN = DATA / "drawn"
RESULTS = HERE / "results"

SECONDS = 45  # per process, as in pdf-arena
MEMORY = 4 << 30  # per process, counting what is compressed or swapped
SLOW = 15  # from here on the engine may give a page up half drawn, and it does not say so
SIDE = 800  # pixels of the longest side of a document's largest page

GRID = 100  # cells on the longest side of a page when two drawings are compared
LEVELS = 32  # a cell differs if some channel is off by more
SHARE = 0.01  # and two pages if more than this share of their cells do

JUDGES = ("pdfium", "mupdf", "poppler", "pdfkit")
Image.MAX_IMAGE_PIXELS = None

# ------------------------------------------------------------------------------------- the files

PDFIUM = ("https://pdfium.googlesource.com/pdfium", "8d9f8aba18d48f3433103eae6851cde525821a26")
PDFIUM_TESTS = (
    "https://pdfium.googlesource.com/pdfium_tests",
    "0c0508abcde2b9a24e6272e80ff87859a4de68ed",
)
CRAWL = (
    "https://digitalcorpora.s3.amazonaws.com/corpora/files/"
    "CC-MAIN-2021-31-PDF-UNTRUNCATED/zipfiles/"
)
CRAWL_LIST = HERE / "crawl.json"
CRAWL_SEED, CRAWL_ZIPS, PER_ZIP, MAX_BYTES = "fastpdf:1", 50, 20, 20 << 20


def checkout(source: tuple[str, str], where: Path, *patterns: str) -> None:
    url, commit = source
    where.mkdir(parents=True, exist_ok=True)
    for args in (
        ["init", "-q"],
        ["config", "remote.origin.url", url],
        ["config", "remote.origin.promisor", "true"],
        ["config", "remote.origin.partialclonefilter", "blob:none"],
        ["sparse-checkout", "set", "--no-cone", *patterns],
        ["fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", commit],
        ["checkout", "-q", commit],
    ):
        subprocess.run(["git", "-C", where, *args], check=True)


def fetch_pdfium() -> None:
    source, more = DATA / "pdfium-source", DATA / "pdfium-tests"
    checkout(PDFIUM, source, "/testing/resources/", "/testing/tools/")
    checkout(PDFIUM_TESTS, more, "*.pdf")
    out = DATA / "pdfium"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir()
    base = source / "testing/resources"
    # Most of PDFium's own tests are templates that its script turns into PDFs.
    fixup = source / "testing/tools/fixup_pdf_template.py"
    for template in sorted(base.rglob("*.in")):
        name = str(template.relative_to(base).with_suffix("")).replace("/", "__")
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run([sys.executable, fixup, f"--output-dir={tmp}", template], check=True)
            for made in Path(tmp).glob("*.pdf"):
                shutil.move(made, out / f"{name}.pdf")
    for folder, prefix in ((base, ""), (more, "tests__")):
        for pdf in folder.rglob("*.pdf"):
            target = out / (prefix + str(pdf.relative_to(folder)).replace("/", "__"))
            if not target.exists():
                shutil.copy(pdf, target)


def ask(url: str, first: int | None = None, last: int | None = None, method: str = "GET"):
    headers = {"User-Agent": "curl/8"}
    if first is not None:
        headers["Range"] = f"bytes={first}-{last}"
    for attempt in range(4):
        try:
            request = urllib.request.Request(url, headers=headers, method=method)
            with urllib.request.urlopen(request, timeout=60) as r:
                return int(r.headers["Content-Length"]) if method == "HEAD" else r.read()
        except OSError:
            if attempt == 3:
                raise
            time.sleep(2**attempt)


class RemoteZip(io.RawIOBase):
    """A ZIP of the collection, over 1 GB, of which only the index at the end is read."""

    def __init__(self, url: str):
        self.url, self.at, self.size = url, 0, ask(url, method="HEAD")
        self.start = max(0, self.size - (1 << 19))
        self.tail = ask(url, self.start, self.size - 1)

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.at

    def seek(self, offset, whence=0):
        self.at = offset + (0, self.at, self.size)[whence]
        return self.at

    def read(self, n=-1):
        n = self.size - self.at if n < 0 else min(n, self.size - self.at)
        if n <= 0:
            return b""
        if self.at >= self.start:
            data = self.tail[self.at - self.start : self.at - self.start + n]
        else:
            data = ask(self.url, self.at, self.at + n - 1)
        self.at += len(data)
        return data


def zip_url(z: int) -> str:
    return f"{CRAWL}{z // 1000 * 1000:04}-{z // 1000 * 1000 + 999:04}/{z:04}.zip"


def crawl_bytes(entry: dict) -> bytes:
    data = ask(zip_url(entry["zip"]), entry["at"], entry["at"] + entry["packed"] + 1024)
    start = 30 + int.from_bytes(data[26:28], "little") + int.from_bytes(data[28:30], "little")
    data = data[start : start + entry["packed"]]
    return zlib.decompress(data, -15) if entry["deflate"] else data


def draw_lots() -> list[dict]:
    """The PDFs of the crawl to try: a draw anyone can repeat, away from the one of pdf-arena."""
    seen = set(random.Random("internet:20261225").sample(range(7900), 50))
    free = [z for z in range(7900) if z not in seen]
    zips = sorted(random.Random(CRAWL_SEED).sample(free, CRAWL_ZIPS))

    def of_zip(z: int) -> list[dict]:
        infos = [i for i in zipfile.ZipFile(RemoteZip(zip_url(z))).infolist()
                 if i.filename.endswith(".pdf") and i.file_size <= MAX_BYTES]
        random.Random(f"{CRAWL_SEED}:{z}").shuffle(infos)
        return [{"id": Path(i.filename).stem, "zip": z, "at": i.header_offset,
                 "packed": i.compress_size, "deflate": i.compress_type != 0} for i in infos[:PER_ZIP]]

    with ThreadPoolExecutor(16) as pool:
        return sorted(itertools.chain(*pool.map(of_zip, zips)), key=lambda e: e["id"])


def fetch_crawl() -> None:
    out = DATA / "crawl"
    out.mkdir(parents=True, exist_ok=True)
    listed = CRAWL_LIST.exists()
    entries = json.loads(CRAWL_LIST.read_text())["pdfs"] if listed else draw_lots()

    def one(entry: dict) -> dict:
        path = out / f"{entry['id']}.pdf"
        data = path.read_bytes() if path.exists() else crawl_bytes(entry)
        digest = hashlib.sha256(data).hexdigest()
        if digest != entry.setdefault("sha256", digest):
            raise SystemExit(f"{path.name} is not the file of the list")
        if not path.exists():
            path.with_suffix(".tmp").write_bytes(data)
            path.with_suffix(".tmp").rename(path)
        return entry

    with ThreadPoolExecutor(16) as pool:
        entries = list(pool.map(one, entries))
    if not listed:
        lines = ",\n".join(json.dumps(e) for e in entries)
        CRAWL_LIST.write_text(f'{{"source": "{CRAWL}", "seed": "{CRAWL_SEED}", "pdfs": [\n{lines}\n]}}\n')


# --------------------------------------------------------------------------------- the programs


def footprint(group: int) -> int:
    """Memory of a group of processes, counting what macOS has compressed or swapped."""
    lib = ctypes.CDLL("/usr/lib/libproc.dylib")
    pids = (ctypes.c_int * 256)()
    count = lib.proc_listpids(2, group, pids, ctypes.sizeof(pids)) // 4
    total = 0
    for pid in pids[: max(count, 0)]:
        info = (ctypes.c_uint64 * 64)()
        if pid and lib.proc_pid_rusage(pid, 0, ctypes.byref(info)) == 0:
            total += info[9]
    return total


def confined(command: list, tmp: str) -> list:
    """The PDFs are anybody's: no network, and nothing written outside its own folder."""
    rules = (
        "(version 1)(allow default)(deny network*)(deny file-write*)"
        f'(allow file-write* (subpath "{os.path.realpath(tmp)}") (subpath "/dev"))'
    )
    return ["/usr/bin/sandbox-exec", "-p", rules, *map(str, command)]


def execute(command: list, tmp: str) -> dict:
    """Run it within the limits. `end` is ok, error (a clean one), crash, hang or memory."""
    env = {**os.environ, "TMPDIR": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
    if len(command) > 1 and command[1] in ("draw", "count"):
        env = {"MallocLargeCache": "0", **env}  # as the package runs its engine
    with open(f"{tmp}/stdout", "w+b") as out, open(f"{tmp}/stderr", "w+b") as err:
        began = time.monotonic()
        process = subprocess.Popen(confined(command, tmp), stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=err, cwd=tmp, env=env, start_new_session=True)
        cut, peak = None, 0
        while True:
            try:
                process.wait(0.02 if time.monotonic() - began < 0.5 else 0.1)
                break
            except subprocess.TimeoutExpired:
                peak = max(peak, footprint(process.pid))
                if peak > MEMORY:
                    cut = "memory"
                elif time.monotonic() - began > SECONDS:
                    cut = "hang"
                if cut:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()
                    break
        seconds = time.monotonic() - began
        out.seek(0)
        err.seek(0)
        stdout = out.read(1 << 16).decode(errors="replace")
        stderr = err.read()[-600:].decode(errors="replace")
    code = process.returncode
    # A trap of Blood exits with 101, not with a signal.
    end = cut or ("ok" if code == 0 else "error" if code == 1 else "crash")
    return {"end": end, "code": code, "s": round(seconds, 2), "mb": peak >> 20,
            "stdout": stdout, "stderr": stderr}


def commands(who: str, engine: Path, pdf: Path, dpi: float, pages: list[int], prefix: str) -> list:
    if who == "fastpdf":
        return [[engine, "draw", pdf, f"{dpi:f}", "png", prefix, *pages]]
    if who == "pdfium":
        return [[sys.executable, HERE / "draw_pdfium.py", "draw", pdf, f"{dpi:f}", prefix, *pages]]
    if who == "pdfkit":
        return [[DATA / "draw_pdfkit", pdf, f"{dpi:f}", prefix, *pages]]
    if who == "mupdf":
        return [["mutool", "draw", "-q", "-r", f"{dpi:f}", "-o", f"{prefix}-%d.png", pdf,
                 ",".join(map(str, pages))]]
    return [["pdftoppm", "-q", "-png", "-cropbox", "-r", f"{dpi:f}", "-f", n, "-l", n,
             "-singlefile", pdf, f"{prefix}-{n}"] for n in pages]


def reduce(path: Path) -> np.ndarray | None:
    """The mean of each cell of a drawing, or nothing if it was not drawn."""
    try:
        with Image.open(path) as image:
            w, h = image.size
            k = GRID / max(w, h)
            size = max(1, round(w * k)), max(1, round(h * k))
            return np.asarray(image.convert("RGB").resize(size, Image.Resampling.BOX))
    except (OSError, SyntaxError, ValueError):
        return None


def draw(who: str, engine: Path, pdf: Path, plan: dict) -> tuple[dict, dict[int, np.ndarray]]:
    with tempfile.TemporaryDirectory(prefix="external_") as tmp:
        prefix = f"{tmp}/p"
        runs = [execute(c, tmp) for c in commands(who, engine, pdf, plan["dpi"], plan["pages"], prefix)]
        if who == "fastpdf" and "error range" in runs[0]["stdout"]:
            # It finds fewer pages than PDFium, and refuses them all if one does not exist.
            total = int(runs[0]["stdout"].split()[1])
            if pages := [n for n in plan["pages"] if n <= total]:
                runs = [execute(c, tmp) for c in commands(who, engine, pdf, plan["dpi"], pages, prefix)]
        cells = {}
        for n in plan["pages"]:
            name = f"{prefix}-{n:04}.png" if who == "fastpdf" else f"{prefix}-{n}.png"
            if (reduced := reduce(Path(name))) is not None:
                cells[n] = reduced
    worst = max(runs, key=lambda r: ("ok", "error", "crash", "hang", "memory").index(r["end"]))
    return worst, cells


# ----------------------------------------------------------------------------------- the tries


def plan_of(pdf: Path, engine: Path) -> dict:
    """Which pages to draw, the first two, the middle one and the last, and how big."""
    with tempfile.TemporaryDirectory(prefix="external_") as tmp:
        r = execute([sys.executable, HERE / "draw_pdfium.py", "info", pdf], tmp)
        if r["end"] == "ok" and (plan := json.loads(r["stdout"]))["total"]:
            side = plan.pop("side") or 800
            return {**plan, "dpi": min(max(72 * SIDE / side, 1), 600)}
        r = execute([engine, "count", pdf], tmp)
        total = next((int(x.split()[1]) for x in r["stdout"].splitlines() if x.startswith("pages ")), 0)
    pages = sorted({1, min(2, total), (total + 1) // 2, total} - {0}) or [1]
    return {"total": total, "pages": pages, "dpi": 72.0}


def save(path: Path, text: str) -> None:
    path.with_suffix(".tmp").write_text(text)
    path.with_suffix(".tmp").rename(path)


def build_pdfkit() -> None:
    DATA.mkdir(exist_ok=True)
    if not (DATA / "draw_pdfkit").exists():
        subprocess.run(["swiftc", "-O", HERE / "draw_pdfkit.swift", "-o", DATA / "draw_pdfkit"], check=True)


def try_all(corpus: str, engine: Path, again: bool, jobs: int) -> None:
    pdfs = sorted((DATA / corpus).glob("*.pdf"))
    version = hashlib.sha256(engine.read_bytes()).hexdigest()[:16]
    build_pdfkit()
    for who in ("plan", "fastpdf", *JUDGES):
        (DRAWN / corpus / who).mkdir(parents=True, exist_ok=True)

    def one(task: tuple[str, Path]) -> None:
        who, pdf = task
        base = DRAWN / corpus / who / pdf.stem
        note = base.with_name(base.name + ".json")
        if who == "plan":
            if not note.exists():
                save(note, json.dumps(plan_of(pdf, engine)))
            return
        if note.exists() and not (who == "fastpdf" and (again or json.loads(note.read_text())["engine"] != version)):
            return
        plan = json.loads((DRAWN / corpus / "plan" / f"{pdf.stem}.json").read_text())
        run, cells = draw(who, engine, pdf, plan)
        np.savez_compressed(base.with_name(base.name + ".npz"), **{str(n): a for n, a in cells.items()})
        save(note, json.dumps({**run, "engine": version if who == "fastpdf" else who}))

    with ThreadPoolExecutor(jobs) as pool:
        for who in ("plan", "fastpdf", *JUDGES):
            began = time.monotonic()
            list(pool.map(one, [(who, pdf) for pdf in pdfs]))
            print(f"{corpus}: {who} in {time.monotonic() - began:.0f} s", flush=True)


# ------------------------------------------------------------------------------------- the marks


def apart(a: np.ndarray, b: np.ndarray) -> float:
    """Share of the cells that look different; all of them if the shapes do."""
    if abs(a.shape[0] - b.shape[0]) > 1 or abs(a.shape[1] - b.shape[1]) > 1:
        return 1.0
    h, w = min(a.shape[0], b.shape[0]), min(a.shape[1], b.shape[1])
    return float((np.abs(a[:h, :w].astype(int) - b[:h, :w]).max(2) > LEVELS).mean())


def mark(who: str, drawn: dict[str, np.ndarray | None]) -> str:
    """good, wrong, blank or missing; or unjudged unless three others agree on the page."""
    others = [j for j in JUDGES if j != who and drawn[j] is not None]
    for three in itertools.combinations(others, 3):
        if all(apart(drawn[a], drawn[b]) <= SHARE for a, b in itertools.combinations(three, 2)):
            break
    else:
        return "unjudged"
    mine = drawn[who]
    if mine is None:
        return "missing"
    if min(apart(mine, drawn[j]) for j in three) <= SHARE:
        return "good"
    return "blank" if mine.std() < 1 <= drawn[three[0]].std() else "wrong"


def assess(corpus: str) -> dict:
    out = {who: {"ends": collections.Counter(), "pages": collections.Counter(), "failures": {}}
           for who in ("fastpdf", "pdfium")}
    engines, slow, documents, pages = set(), {}, 0, 0
    for pdf in sorted((DATA / corpus).glob("*.pdf")):
        documents += 1
        plan = json.loads((DRAWN / corpus / "plan" / f"{pdf.stem}.json").read_text())
        cells = {}
        for who in ("fastpdf", *JUDGES):
            with np.load(DRAWN / corpus / who / f"{pdf.stem}.npz") as z:
                cells[who] = {int(n): z[n] for n in z.files}
        pages += len(plan["pages"])
        for who, tally in out.items():
            run = json.loads((DRAWN / corpus / who / f"{pdf.stem}.json").read_text())
            tally["ends"][run["end"]] += 1
            bad = {}
            if run["end"] not in ("ok", "error"):
                bad["end"] = run["end"]
            for n in plan["pages"]:
                m = mark(who, {j: cells[j].get(n) for j in {who, *JUDGES}})
                tally["pages"][m] += 1
                if m not in ("good", "unjudged"):
                    bad[str(n)] = m
            if bad:
                tally["failures"][pdf.stem] = bad
            if who == "fastpdf":
                engines.add(run["engine"])
                if run["s"] >= SLOW:
                    slow[pdf.stem] = run["s"]
    if len(engines) != 1:
        raise SystemExit(f"{corpus}: drawings of {len(engines)} engines, run it again")
    return {"engine": engines.pop(), "documents": documents, "pages": pages, "maybe_incomplete": slow, **out}


def report(corpus: str) -> None:
    r = assess(corpus)
    RESULTS.mkdir(exist_ok=True)
    save(RESULTS / f"{corpus}.json", json.dumps(r, indent=1) + "\n")
    print(f"\n{corpus}: {r['documents']} PDFs, {r['pages']} pages, engine {r['engine']}")
    for who in ("fastpdf", "pdfium"):
        judged = sum(n for m, n in r[who]["pages"].items() if m != "unjudged")
        print(f"  {who:8} ends {dict(r[who]['ends'])}")
        print(f"  {'':8} {r[who]['pages']['good']} good of {judged} judged pages {dict(r[who]['pages'])}")
    print(f"  15 s or more, maybe half drawn: {r['maybe_incomplete'] or 'none'}")


def show(name: str, page: int | None, engine: Path) -> None:
    """Everybody's drawing of a page, side by side, in data/show."""
    pdf = next(DATA.glob(f"*/{name}.pdf"))
    plan = json.loads((DRAWN / pdf.parent.name / "plan" / f"{name}.json").read_text())
    plan["pages"] = [page or plan["pages"][0]]
    n = plan["pages"][0]
    with tempfile.TemporaryDirectory(prefix="external_") as tmp:
        images = []
        for who in ("fastpdf", *JUDGES):
            for command in commands(who, engine, pdf, plan["dpi"], [n], f"{tmp}/{who}"):
                execute(command, tmp)
            file = Path(f"{tmp}/{who}-{n:04}.png" if who == "fastpdf" else f"{tmp}/{who}-{n}.png")
            images.append(Image.open(file).convert("RGB") if file.exists() else Image.new("RGB", (300, 300), "red"))
        sheet = Image.new("RGB", (sum(i.width + 8 for i in images), max(i.height for i in images)), "blue")
        x = 0
        for image in images:
            sheet.paste(image, (x, 0))
            x += image.width + 8
    (DATA / "show").mkdir(exist_ok=True)
    sheet.save(DATA / "show" / f"{name}-{n}.png")
    print(DATA / "show" / f"{name}-{n}.png")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("fetch", "run", "report", "show"))
    parser.add_argument("what", nargs="*")
    parser.add_argument("--engine", type=Path, default=ROOT / "python/fangpdf/bin/fangpdf-engine")
    parser.add_argument("--again", action="store_true", help="draw with FangPDF again")
    parser.add_argument("--jobs", type=int, default=5)
    args = parser.parse_args()
    if sys.platform != "darwin":
        raise SystemExit("this needs macOS: PDFKit is one of the judges, and the sandbox is its own")
    engine = args.engine.resolve()
    if args.command == "show":
        return show(args.what[0], int(args.what[1]) if len(args.what) > 1 else None, engine)
    for corpus in args.what or ("pdfium", "crawl"):
        if args.command == "fetch":
            {"pdfium": fetch_pdfium, "crawl": fetch_crawl}[corpus]()
            print(f"{corpus}: {len(list((DATA / corpus).glob('*.pdf')))} PDFs")
        else:
            if args.command == "run":
                try_all(corpus, engine, args.again, args.jobs)
            report(corpus)


if __name__ == "__main__":
    main()
