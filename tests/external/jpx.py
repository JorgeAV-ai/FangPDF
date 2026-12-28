# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""Compare our JPEG 2000 decoder with OpenJPEG, sample by sample. See README.md.

    uv run tests/external/jpx.py extract    # images of the PDFs in data/, to data/jpx/real
    uv run tests/external/jpx.py variants   # files with options real ones lack, to data/jpx/made
    uv run tests/external/jpx.py compare [real] [made] [--reduce N]

Needs mupdf-tools, openjpeg (Homebrew) and the toolchain of tools/build_engine.sh.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import hashlib
import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ENGINE = HERE.parents[1] / "engine"
DATA = HERE / "data"
WORK = DATA / "jpx"
FOLDERS = {"real": WORK / "real", "made": WORK / "made"}
SOC_SIZ = b"\xff\x4f\xff\x51"


def tools() -> tuple[Path, Path]:
    """Our decoder and OpenJPEG's behind the same small protocol, built when missing or old."""
    WORK.mkdir(parents=True, exist_ok=True)
    ours, theirs = WORK / "jpxt", WORK / "opjt"
    chain = next(ENGINE.glob(".toolchain/*/blood"), None)
    if chain is None:
        sys.exit("run tools/build_engine.sh first")
    env = {**os.environ, "HOME": str(chain.parent / "home"), "BLOOD_TOOLCHAIN": "local"}
    subprocess.run([chain, "build", "jpxt.main", "--opt", "3", "-o", ours], cwd=ENGINE, env=env, check=True, stdout=subprocess.DEVNULL)
    if not theirs.exists() or theirs.stat().st_mtime < (HERE / "opjt.c").stat().st_mtime:
        flags = subprocess.run(["pkg-config", "--cflags", "--libs", "libopenjp2"], capture_output=True, text=True, check=True).stdout.split()
        subprocess.run(["cc", "-O2", "-o", theirs, HERE / "opjt.c", *flags], check=True)
    return ours, theirs


def options(data: bytes) -> tuple:
    """What tells one kind of codestream from another: components, coding style, tiles, optional markers."""
    at = data.find(SOC_SIZ)
    if at < 0:
        return ("no codestream",)
    s = data[at + 6 :]
    comps = int.from_bytes(s[34:36])
    cod = data.find(b"\xff\x52", at, at + 4000)
    marks = tuple(data.find(m, at, at + 4000) > 0 for m in (b"\xff\x5f", b"\xff\x5d", b"\xff\x5e"))
    tiled = int.from_bytes(s[18:22]) < int.from_bytes(s[2:6]) - int.from_bytes(s[10:14])
    return (comps, s[36 : 36 + 3 * min(comps, 4)], data[cod + 4 : cod + 14] if cod > 0 else b"", tiled, *marks)


def extract_one(pdf: Path) -> int:
    try:
        text = subprocess.run(["mutool", "info", "-M", "-I", pdf], capture_output=True, timeout=60).stdout.decode("latin1")
    except subprocess.TimeoutExpired:
        return 0
    ids = list(dict.fromkeys(m[1] for m in re.finditer(r"\[ [^\]]*JPX[^\]]*\] .*?\((\d+) 0 R\)", text)))
    seen: collections.Counter = collections.Counter()
    for num in ids[:: max(1, len(ids) // 60)][:80]:
        data = subprocess.run(["mutool", "show", "-b", "-e", pdf, num], capture_output=True).stdout
        kind = options(data)
        if not 20 <= len(data) <= 25_000_000 or seen[kind] == 3 or seen.total() == 14:
            continue
        seen[kind] += 1
        ext = "jp2" if data[4:8] == b"jP  " else "j2k"
        (FOLDERS["real"] / f"{hashlib.sha1(data).hexdigest()[:12]}.{ext}").write_bytes(data)
    return seen.total()


def extract() -> None:
    FOLDERS["real"].mkdir(parents=True, exist_ok=True)
    pdfs = [p for p in DATA.glob("*/**/*.pdf") if p.stat().st_size < 200_000_000 and b"JPXDecode" in p.read_bytes()]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        total = sum(pool.map(extract_one, pdfs))
    print(f"{total} images of {len(pdfs)} PDFs, {len(list(FOLDERS['real'].iterdir()))} different")


def picture(rng, w: int, h: int, comps: int, bits: int, kind: str) -> list[np.ndarray]:
    y, x = np.mgrid[0:h, 0:w]
    planes = []
    for c in range(comps):
        smooth = (np.sin(x / (7 + c * 3)) + np.cos(y / (11 + c))) / 4 + 0.5
        g = {"smooth": smooth, "noise": rng.random((h, w)), "text": ((x // 5 + y // 7 + c) % 3 == 0) * 1.0}[kind]
        planes.append(np.round(g * ((1 << bits) - 1)).astype(np.int64))
    return planes


def compress_options(r: random.Random, comps: int, w: int, h: int, sub: bool) -> list[str]:
    o: list[str] = []
    if r.random() < 0.45:
        o += ["-I"]
    if r.random() < 0.5:
        o += ["-r", r.choice(["1", "8", "30", "40,20,1", "60,30,10,3", "200"])]
    if r.random() < 0.7:
        o += ["-n", str(r.choice([1, 2, 3, 4, 6, 8]))]
    if r.random() < 0.6:
        o += ["-b", r.choice(["4,4", "4,64", "64,4", "16,16", "32,32", "8,128", "1024,4", "32,64"])]
    if r.random() < 0.4:
        o += ["-c", r.choice(["[64,64]", "[64,64],[32,32]", "[128,32]", "[256,256],[128,128],[64,64]"])]
    if r.random() < 0.45 and min(w, h) > 8:
        o += ["-t", r.choice([f"{w // 2 + 1},{h // 2 + 1}", "50,40", "33,77", "64,64", f"{w},16"])]
    if r.random() < 0.6:
        o += ["-p", r.choice(["LRCP", "RLCP", "RPCL", "PCRL", "CPRL"])]
    if r.random() < 0.45:
        o += ["-M", str(r.randrange(1, 64))]
    o += [flag for flag in ("-SOP", "-EPH", "-PLT", "-TLM") if r.random() < 0.25]
    if r.random() < 0.2:
        o += ["-TP", r.choice("RLC")]
    if r.random() < 0.2:
        o += ["-ROI", f"c={r.randrange(comps)},U={r.choice([1, 5, 9, 12])}"]
    if r.random() < 0.25:
        a, b = r.randrange(1, 40), r.randrange(1, 40)
        o += ["-d", f"{a},{b}"]
        if "-t" in o and r.random() < 0.6:
            o += ["-T", f"{r.randrange(a + 1)},{r.randrange(b + 1)}"]
    if sub or (comps >= 3 and r.random() < 0.4):
        o += ["-mct", "0"]
    return o


def variants(count: int = 1100) -> None:
    out = FOLDERS["made"]
    out.mkdir(parents=True, exist_ok=True)
    rng, r = np.random.default_rng(3), random.Random(11)
    sources = [(w, h, n, 8, "u", None) for w, h in ((1, 1), (1, 37), (37, 1), (3, 2), (17, 64), (100, 75), (129, 131), (300, 211), (640, 400)) for n in (1, 2, 3, 4)]
    sources += [(150, 110, r.choice([1, 3]), bits, sign, None) for bits in (1, 2, 3, 4, 5, 7, 9, 10, 12, 14, 16) for sign in "us"]
    sources += [(w, h, 3, 8, "u", sub) for w, h in ((128, 96), (131, 97)) for sub in ("1x1:2x2:2x2", "1x1:2x1:2x1", "1x1:1x2:1x2", "1x1:4x1:4x1")]
    sources += [(200, 150, 5, 8, "u", None)]
    made: dict[str, dict] = {}
    with tempfile.TemporaryDirectory() as tmp:
        jobs = []
        for i, (w, h, n, bits, sign, sub) in enumerate(sources):
            steps = [tuple(map(int, s.split("x"))) for s in sub.split(":")] if sub else [(1, 1)] * n
            raw = b""
            for plane, (dx, dy) in zip(picture(rng, w, h, n, bits, r.choice(["smooth", "noise", "text"])), steps):
                plane = plane[::dy, ::dx] - ((1 << (bits - 1)) if sign == "s" else 0)
                raw += plane.astype(("i1" if sign == "s" else "u1") if bits <= 8 else (">i2" if sign == "s" else ">u2")).tobytes()
            Path(tmp, f"{i}.raw").write_bytes(raw)
        for i in range(count):
            k = i if i < len(sources) else r.randrange(len(sources))
            w, h, n, bits, sign, sub = sources[k]
            extra = compress_options(r, n, w, h, bool(sub)) if i >= len(sources) else (["-mct", "0"] if sub else [])
            jobs.append((out / f"{i:04}.{r.choice(['jp2', 'j2k'])}", f"{tmp}/{k}.raw", f"{w},{h},{n},{bits},{sign}" + (f"@{sub}" if sub else ""), extra))

        def one(job) -> None:
            path, raw, shape, extra = job
            path.unlink(missing_ok=True)
            done = subprocess.run(["opj_compress", "-i", raw, "-F", shape, "-o", path, *extra], capture_output=True)
            if done.returncode == 0 and path.exists() and path.stat().st_size > 40:
                made[path.name] = {"shape": shape, "options": " ".join(extra)}
            else:
                path.unlink(missing_ok=True)

        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(one, jobs))
    (WORK / "made.json").write_text(json.dumps(dict(sorted(made.items())), indent=0))
    print(f"{len(made)} files; opj_compress refused {count - len(made)}")


def run(tool: Path, files: list[Path], reduce: int, out: str) -> list[list[str]]:
    os.mkdir(out)
    done = subprocess.run([tool, str(reduce), out], input="".join(f"{f}\n" for f in files), capture_output=True, text=True, timeout=600)
    lines = [line.split() for line in done.stdout.splitlines() if not line.startswith("> ")]
    return lines + [["crash"]] * (len(files) - len(lines))


def compare(names: list[str], reduce: int) -> None:
    ours, theirs = tools()
    made = json.loads((WORK / "made.json").read_text()) if (WORK / "made.json").exists() else {}
    for name in names:
        files = sorted(FOLDERS[name].glob("*.j*"))
        rows: list[tuple] = []

        def batch(part: list[Path]) -> None:
            with tempfile.TemporaryDirectory(dir=WORK) as tmp:
                a, b = run(ours, part, reduce, f"{tmp}/a"), run(theirs, part, reduce, f"{tmp}/b")
                for i, file in enumerate(part):
                    if a[i][0] != "ok" or b[i][0] != "ok" or a[i][1:3] != b[i][1:3]:
                        rows.append((file.name, f"{a[i][0]}/{b[i][0]}", 0, a[i], b[i]))
                        continue
                    pixels = int(a[i][1]) * int(a[i][2])
                    p, q = (np.fromfile(f"{tmp}/{d}/{i}.raw", np.uint8).astype(np.int16).reshape(pixels, -1) for d in "ab")
                    n = min(p.shape[1], q.shape[1])
                    rows.append((file.name, "both", int(abs(p[:, :n] - q[:, :n]).max()), a[i], b[i]))

        step = max(1, len(files) // 12)
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            list(pool.map(batch, [files[i::step] for i in range(step)]))
        both = [r for r in rows if r[1] == "both"]
        print(f"{name}: {len(rows)} files, {len(both)} decoded by both: {sum(r[2] == 0 for r in both)} equal, {sum(r[2] == 1 for r in both)} off by 1, {sum(r[2] > 1 for r in both)} by more")
        print("  the rest, ours/OpenJPEG:", dict(collections.Counter(r[1] for r in rows if r[1] != "both")))
        print(f"  OpenJPEG takes {statistics.median(int(r[4][7]) / int(r[3][7]) for r in both):.1f} times as long (median)")
        for r in sorted((r for r in rows if r[2] > 1 or r[1] not in ("both", "error/error")), key=lambda r: -r[2]):
            print("   ", r[0], r[1], r[2] or "", *r[3][:5], "|", *r[4][:5], made.get(r[0], {}).get("options", ""))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["extract", "variants", "compare"])
    p.add_argument("names", nargs="*", choices=[*FOLDERS, []])
    p.add_argument("--reduce", type=int, default=0)
    a = p.parse_args()
    if a.command == "extract":
        extract()
    elif a.command == "variants":
        variants()
    else:
        compare(a.names or [n for n in FOLDERS if FOLDERS[n].exists()], a.reduce)


if __name__ == "__main__":
    main()
