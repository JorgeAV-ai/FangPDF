# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy", "pillow", "pypdfium2"]
# ///
"""The trial of run.py on thousands of PDFs, each downloaded, drawn, judged and deleted. See README.md.

    uv run tests/external/bulk.py run    [CORPUS...] [--engine PATH] [--again] [--jobs N] [--first N]
    uv run tests/external/bulk.py report [CORPUS...]
    uv run tests/external/bulk.py get    ID...

The corpora are crawl10k and verapdf, and stressful1 to stressful6 only when they are named. `run` goes on where it was left.
Only the PDFs that come out badly, or slowly, stay in data; `get` brings back others of crawl10k.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import io
import itertools
import json
import random
import re
import shutil
import statistics
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import run as trial

HERE, DATA, RESULTS = trial.HERE, trial.DATA, trial.RESULTS

CRAWL_LIST = HERE / "crawl10k.json.gz"
CRAWL_SEED, CRAWL_ZIPS, PER_ZIP = "fastpdf:2", 500, 20
VERAPDF = "bb75f4f0073d9350dfd058c0162a367e6fadf25e"
VERAPDF_ZIP = f"https://codeload.github.com/veraPDF/veraPDF-corpus/zip/{VERAPDF}"

STRESSFUL = "https://labs.pdfa.org/stressful-corpus/pdfs_202011/batch{}.tgz"
# Bytes asked for at a time, the largest PDF tried, the room for those that are kept, and what is always left free on the disk.
CHUNK, BIGGEST, ROOM, SPARE = 16 << 20, 200 << 20, 2 << 30, 4 << 30

# What is worth keeping for a closer look, besides what is badly drawn.
SLOW_SECONDS, SLOW_CYCLES, SLOW_TIMES, BIG = 2, 6e8, 1.5, 700
WATCHED = ("fastpdf", "pdfium")


def pack(path: Path, text: str) -> None:
    """The same text always makes the same file."""
    path.with_suffix(".tmp").write_bytes(gzip.compress(text.encode(), 9, mtime=0))
    path.with_suffix(".tmp").rename(path)


def unpack(path: Path) -> str:
    return gzip.decompress(path.read_bytes()).decode()


# ------------------------------------------------------------------------------------- the files


def draw_lots() -> list[dict]:
    """A draw anyone can repeat, away from those of pdf-arena and of run.py."""
    seen = set(random.Random("internet:20261225").sample(range(7900), 50))
    seen |= {e["zip"] for e in json.loads(trial.CRAWL_LIST.read_text())["pdfs"]}
    free = [z for z in range(7900) if z not in seen]
    zips = sorted(random.Random(CRAWL_SEED).sample(free, CRAWL_ZIPS))

    def of_zip(z: int) -> list[dict]:
        infos = [i for i in zipfile.ZipFile(trial.RemoteZip(trial.zip_url(z))).infolist()
                 if i.filename.endswith(".pdf") and i.file_size <= trial.MAX_BYTES]
        random.Random(f"{CRAWL_SEED}:{z}").shuffle(infos)
        return [{"id": Path(i.filename).stem, "zip": z, "at": i.header_offset,
                 "packed": i.compress_size, "deflate": i.compress_type != 0} for i in infos[:PER_ZIP]]

    with ThreadPoolExecutor(16) as pool:
        return list(itertools.chain(*pool.map(of_zip, zips)))


def save_list(entries: list[dict]) -> None:
    lines = ",\n".join(json.dumps(e) for e in entries)
    pack(CRAWL_LIST, f'{{"source": "{trial.CRAWL}", "seed": "{CRAWL_SEED}", "pdfs": [\n{lines}\n]}}\n')


def crawl10k() -> list[dict]:
    if not CRAWL_LIST.exists():
        save_list(draw_lots())
    return json.loads(unpack(CRAWL_LIST))["pdfs"]


def verapdf() -> list[dict]:
    folder = DATA / "verapdf"
    if not folder.exists():
        DATA.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=DATA) as tmp:
            subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", f"{tmp}/zip", VERAPDF_ZIP], check=True)
            with zipfile.ZipFile(f"{tmp}/zip") as z:
                z.extractall(tmp, [n for n in z.namelist() if n.endswith(".pdf")])
            shutil.move(f"{tmp}/veraPDF-corpus-{VERAPDF}", folder)
    return [{"id": str(p.relative_to(folder).with_suffix("")).replace("/", "__"), "path": p}
            for p in sorted(folder.rglob("*.pdf"))]


class Download(io.RawIOBase):
    """A file read once from beginning to end, asked for in pieces so that a cut connection only costs one."""

    def __init__(self, url: str):
        self.url, self.at, self.size = url, 0, trial.ask(url, method="HEAD")
        self.piece, self.used, self.hash = b"", 0, hashlib.sha512()

    def readable(self):
        return True

    def readinto(self, into):
        if self.used == len(self.piece):
            if self.at == self.size:
                return 0
            last = min(self.at + CHUNK, self.size) - 1
            self.piece, self.used = trial.ask(self.url, self.at, last), 0
            if len(self.piece) != last - self.at + 1:
                raise OSError("a piece of another size")
            self.at = last + 1
            self.hash.update(self.piece)
        n = min(len(into), len(self.piece) - self.used)
        into[:n] = self.piece[self.used : self.used + n]
        self.used += n
        return n


def stressful(batch: int, done: set[str], room: threading.Semaphore, tmp: str):
    """The PDFs of a package as they arrive. Nothing else in it is written, and names in it are never used as paths.
    The caller frees `room` when it is done with each."""
    source = Download(STRESSFUL.format(batch))
    with io.BufferedReader(source, 1 << 20) as stream:
        with tarfile.open(fileobj=stream, mode="r|gz") as tar:
            for i, member in enumerate(tar):
                if not member.isreg() or not member.name.lower().endswith(".pdf"):
                    continue
                parts = member.name[:-4].split("/")[1:]
                entry = {"id": re.sub(r"[^\w.+-]", "_", "__".join(parts), flags=re.ASCII)[:180], "bytes": member.size}
                if entry["id"] in done:
                    continue
                done.add(entry["id"])
                if member.size > BIGGEST:
                    yield entry | {"skipped": "too big"}
                    continue
                if shutil.disk_usage(tmp).free < SPARE:
                    raise SystemExit("the disk is almost full")
                room.acquire()
                path = Path(tmp) / f"{i}.pdf"
                with tar.extractfile(member) as r, path.open("wb") as w:
                    shutil.copyfileobj(r, w, 1 << 20)
                yield entry | {"path": path}
        while stream.read(1 << 20):
            pass
    if source.hash.hexdigest() != trial.ask(STRESSFUL.format(batch) + ".sha512").decode().split()[0]:
        raise SystemExit(f"batch{batch}.tgz is not the file that was published")


CORPORA = {"crawl10k": crawl10k, "verapdf": verapdf}
STREAMED = {f"stressful{n}": n for n in range(1, 7)}


def bring(entry: dict, path: Path) -> str:
    """Writes a PDF of the list and returns its hash."""
    data = trial.crawl_bytes(entry)
    digest = hashlib.sha256(data).hexdigest()
    if digest != entry.get("sha256", digest):
        raise ValueError("not the file of the list")
    path.write_bytes(data)
    return digest


# ----------------------------------------------------------------------------------- the tries

plain_commands = trial.commands


def timed(who: str, *args) -> list:
    """The same commands, telling the CPU and memory of the two engines that are compared."""
    found = plain_commands(who, *args)
    return [["/usr/bin/time", "-l", *c] for c in found] if who in WATCHED else found


trial.commands = timed


def told(run: dict, what: str) -> int:
    found = re.search(rf"(\d+)\s+{what}", run["stderr"])
    return int(found[1]) if found else 0


def weigh(pdf: Path, engine: Path) -> dict:
    """What every engine does with one PDF, and the marks of FastPDF and PDFium."""
    plan = trial.plan_of(pdf, engine)
    out, cells = {"plan": plan}, {}
    for who in ("fastpdf", *trial.JUDGES):
        r, cells[who] = trial.draw(who, engine, pdf, plan)
        out[who] = {"end": r["end"], "s": r["s"], "mb": r["mb"]}
        if r["end"] != "ok":
            out[who]["out"] = r["stdout"][:80]
        if who in WATCHED:
            out[who] |= {"ins": told(r, "instructions retired"), "cyc": told(r, "cycles elapsed"),
                         "peak": told(r, "peak memory footprint") >> 20}
    for who in WATCHED:
        out[who]["pages"] = {str(n): trial.mark(who, {j: cells[j].get(n) for j in {who, *trial.JUDGES}})
                             for n in plan["pages"]}
    return out


def is_bad(r: dict) -> bool:
    ours, theirs = r["fastpdf"], r["pdfium"]
    return (ours["end"] not in ("ok", "error") or (ours["end"] != "ok" and theirs["end"] == "ok")
            or any(m not in ("good", "unjudged") for m in ours["pages"].values()))


def is_slow(r: dict) -> bool:
    ours, theirs = r["fastpdf"], r["pdfium"]
    return (ours["s"] > SLOW_SECONDS or ours["peak"] > BIG
            or (ours["cyc"] > SLOW_CYCLES and ours["cyc"] > SLOW_TIMES * theirs["cyc"]))


def notes(corpus: str) -> Path:
    return DATA / f"{corpus}.jsonl"


def read_notes(corpus: str) -> list[dict]:
    if not notes(corpus).exists():
        return []
    # Written a line at a time: a run cut short may leave half of the last one.
    out = {}
    for line in notes(corpus).read_text().splitlines():
        try:
            r = json.loads(line)
        except ValueError:
            continue
        out[r["id"]] = r
    return list(out.values())


def try_all(corpus: str, engine: Path, again: bool, jobs: int, first: int | None) -> None:
    trial.build_pdfkit()
    entries = CORPORA[corpus]()
    version = hashlib.sha256(engine.read_bytes()).hexdigest()[:16]
    if again:
        notes(corpus).unlink(missing_ok=True)
    known = read_notes(corpus)
    if any(r["engine"] != version for r in known):
        raise SystemExit(f"{corpus}: begun with another engine; --again starts over")
    done = {r["id"] for r in known if "failed" not in r}
    entries = [e for e in entries if e["id"] not in done][:first]
    kept = DATA / corpus
    kept.mkdir(parents=True, exist_ok=True)
    began, lock = time.monotonic(), threading.Lock()

    def one(entry: dict) -> None:
        note = {"id": entry["id"], "engine": version}
        with tempfile.TemporaryDirectory(prefix="external_") as tmp:
            try:
                pdf = entry.get("path") or Path(tmp) / f"{entry['id']}.pdf"
                if "zip" in entry:
                    # One that was kept before is not downloaded again.
                    if (kept / pdf.name).exists():
                        shutil.copy(kept / pdf.name, pdf)
                    else:
                        bring(entry, pdf)
                note["sha256"] = hashlib.sha256(pdf.read_bytes()).hexdigest()
                note |= weigh(pdf, engine)
                if "zip" in entry and (is_bad(note) or is_slow(note)):
                    shutil.copy(pdf, kept / pdf.name)
            except Exception as e:  # noqa: BLE001 - one PDF does not stop the others: it is counted, and tried again next time
                note["failed"] = repr(e)[:200]
        with lock, notes(corpus).open("a") as f:
            f.write(json.dumps(note) + "\n")

    with ThreadPoolExecutor(jobs) as pool:
        list(pool.map(one, entries))
    print(f"{corpus}: {len(entries)} PDFs in {time.monotonic() - began:.0f} s", flush=True)


def try_stream(corpus: str, engine: Path, again: bool, jobs: int, first: int | None) -> None:
    """The same for a package that is read as it is downloaded."""
    trial.build_pdfkit()
    version = hashlib.sha256(engine.read_bytes()).hexdigest()[:16]
    ended = DATA / f"{corpus}.ended"
    if again:
        notes(corpus).unlink(missing_ok=True)
        ended.unlink(missing_ok=True)
    known = read_notes(corpus)
    if any(r["engine"] != version for r in known):
        raise SystemExit(f"{corpus}: begun with another engine; --again starts over")
    done = {r["id"] for r in known if "failed" not in r}
    seen = {r["sha256"]: r["id"] for r in known if "sha256" in r and "same" not in r and "failed" not in r}
    if ended.exists():
        return
    kept = DATA / corpus
    kept.mkdir(parents=True, exist_ok=True)
    room = threading.Semaphore(jobs * 3)
    used = sum(p.stat().st_size for q in STREAMED for p in (DATA / q).glob("*.pdf"))
    began, lock, count = time.monotonic(), threading.Lock(), 0

    def one(entry: dict) -> None:
        nonlocal used
        pdf = entry.pop("path", None)
        note = {**entry, "engine": version}
        try:
            if pdf:
                digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
                note["sha256"] = digest
                with lock:
                    twin = seen.setdefault(digest, entry["id"])
                if twin != entry["id"]:
                    note["same"] = twin
                else:
                    note |= weigh(pdf, engine)
                    if is_bad(note) or is_slow(note):
                        with lock:
                            fits = used + entry["bytes"] <= ROOM
                            used += entry["bytes"] if fits else 0
                        note["kept"] = fits
                        if fits:
                            shutil.copy(pdf, kept / f"{entry['id']}.pdf")
        except Exception as e:  # noqa: BLE001 - one PDF does not stop the others
            note["failed"] = repr(e)[:200]
        finally:
            if pdf:
                pdf.unlink(missing_ok=True)
                room.release()
        with lock, notes(corpus).open("a") as f:
            f.write(json.dumps(note) + "\n")

    with tempfile.TemporaryDirectory(prefix="external_") as tmp, ThreadPoolExecutor(jobs) as pool:
        for entry in itertools.islice(stressful(STREAMED[corpus], done, room, tmp), first):
            pool.submit(one, entry)
            count += 1
    if first is None:
        ended.touch()
    print(f"{corpus}: {count} PDFs in {time.monotonic() - began:.0f} s", flush=True)


# ------------------------------------------------------------------------------------- the marks


def assess(found: list[dict]) -> dict:
    good = [r for r in found if "plan" in r]
    both = [(r["fastpdf"]["pages"][n], r["pdfium"]["pages"][n]) for r in good for n in r["fastpdf"]["pages"]]
    both = [p for p in both if "unjudged" not in p]
    out = {"engine": sorted({r["engine"] for r in found}), "documents": len(found),
           "not_tried": sum("failed" in r or "skipped" in r for r in found), "copies": sum("same" in r for r in found),
           "pages": sum(len(r["plan"]["pages"]) for r in good), "judged_for_both": len(both)}
    for i, who in enumerate(WATCHED):
        out[who] = {
            "ends": dict(collections.Counter(r[who]["end"] for r in good).most_common()),
            "pages": dict(collections.Counter(m for r in good for m in r[who]["pages"].values()).most_common()),
            "good_of_judged_for_both": sum(p[i] == "good" for p in both),
            "gcycles": round(sum(r[who]["cyc"] for r in good) / 1e9),
            "median_gcycles": round(statistics.median(r[who]["cyc"] for r in good) / 1e9, 3),
            "most_mb": max(r[who]["peak"] for r in good),
        }
    out["maybe_incomplete"] = {r["id"]: r["fastpdf"]["s"] for r in good if r["fastpdf"]["s"] >= trial.SLOW}
    out["failures"] = {
        r["id"]: ({} if r["fastpdf"]["end"] in ("ok", "error") else {"end": r["fastpdf"]["end"]})
        | {n: m for n, m in r["fastpdf"]["pages"].items() if m not in ("good", "unjudged")}
        for r in good if is_bad(r)}
    return out


def report(corpus: str) -> None:
    """From the notes of the last run or, without them, from the saved results."""
    saved = RESULTS / f"{corpus}.jsonl.gz"
    found = read_notes(corpus)
    whole = not found or ((DATA / f"{corpus}.ended").exists() if corpus in STREAMED else len(found) >= len(CORPORA[corpus]()))
    if not found:
        found = [json.loads(line) for line in unpack(saved).splitlines()]
    r = assess(found)
    if whole:
        found.sort(key=lambda r: r["id"])
        pack(saved, "".join(json.dumps(r) + "\n" for r in found))
        trial.save(RESULTS / f"{corpus}.json", json.dumps(r, indent=1) + "\n")
    print(f"\n{corpus}: {r['documents']} PDFs, {r['pages']} pages, {r['not_tried']} not tried, {r['copies']} copies, engine {r['engine']}")
    for who in WATCHED:
        w = r[who]
        print(f"  {who:8} ends {w['ends']}  pages {w['pages']}")
        print(f"  {'':8} {w['good_of_judged_for_both']} good of {r['judged_for_both']} pages judged for both, "
              f"{w['gcycles']} G cycles (median {w['median_gcycles']}), {w['most_mb']} MB at most")
    print(f"  15 s or more, maybe half drawn: {r['maybe_incomplete'] or 'none'}")
    if not whole:
        print("  not all of them yet: the saved results stay as they were")


def get(ids: list[str]) -> None:
    listed = {e["id"]: e for e in crawl10k()}
    (DATA / "crawl10k").mkdir(parents=True, exist_ok=True)
    for name in ids:
        if name not in listed:
            raise SystemExit(f"{name} is not in the list")
        path = DATA / "crawl10k" / f"{name}.pdf"
        if not path.exists():
            bring(listed[name], path)
        print(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("run", "report", "get"))
    parser.add_argument("what", nargs="*")
    parser.add_argument("--engine", type=Path, default=trial.ROOT / "python/fastpdf/bin/fastpdf-engine")
    parser.add_argument("--again", action="store_true", help="forget what was tried before")
    parser.add_argument("--jobs", type=int, default=6)
    parser.add_argument("--first", type=int, help="try this many PDFs at most")
    args = parser.parse_args()
    if args.command == "get":
        return get(args.what)
    if unknown := set(args.what) - set(CORPORA) - set(STREAMED):
        parser.error(f"unknown: {', '.join(sorted(unknown))}")
    if args.command == "run" and sys.platform != "darwin":
        raise SystemExit("this needs macOS: PDFKit is one of the judges, and the sandbox is its own")
    for corpus in args.what or CORPORA:
        if args.command == "run":
            (try_stream if corpus in STREAMED else try_all)(corpus, args.engine.resolve(), args.again, args.jobs, args.first)
        report(corpus)


if __name__ == "__main__":
    main()
