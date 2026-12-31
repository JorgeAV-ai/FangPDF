# /// script
# requires-python = ">=3.11"
# ///
"""Damage PDFs and JPEG 2000 images at random and look for crashes, hangs and too much memory. See README.md.

    uv run tests/external/fuzz.py pdf [--seed N] [--seconds N] [--engine PATH]
    uv run tests/external/fuzz.py jpx [--seed N] [--seconds N]    # after jpx.py extract and variants

What fails is kept in data/fuzz. A case only depends on its number and the files it starts from.
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import hashlib
import os
import random
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
WORK = DATA / "fuzz"
# Some of the PDFs have pages of 13,733 x 10,625 pixels at 150 DPI, which take 1,270 MB undamaged.
MANY_MB = {"pdf": 1400, "jpx": 1300}

NUMBER = re.compile(rb"(?<![\w.])-?\d+(?:\.\d+)?")
NAME = re.compile(rb"/[A-Za-z][A-Za-z0-9]*")
NUMBERS = [b"0", b"-1", b"1", b"65535", b"2147483647", b"-2147483648", b"4294967296", b"9" * 20, b"1e30", b"0.0000001", b"32768", b"1000000"]
WORDS = [b" " + w + b" " for w in b"BI ID EI q Q BT ET f* sh [ ] << >> ( < / Do cm re TJ BMC EMC 1e9 -0 d S".split()] + [b" W n "]


def seeds() -> list[Path]:
    """Small PDFs of every collection, also with their streams uncompressed so that damage reaches the content."""
    out = WORK / "seeds"
    if not out.exists():
        groups: dict[str, list[Path]] = {}
        for p in sorted(DATA.glob("*/**/*.pdf")):
            if WORK not in p.parents and 300 < p.stat().st_size < 150_000:
                groups.setdefault(p.relative_to(DATA).parts[0], []).append(p)
        r = random.Random(5)
        picked = [p for group in groups.values() for p in r.sample(group, min(120, len(group)))]
        out.mkdir(parents=True)

        def one(p: Path) -> None:
            name = hashlib.sha1(p.read_bytes()).hexdigest()[:12]
            shutil.copy(p, out / f"{name}.pdf")
            plain = out / f"{name}d.pdf"
            try:
                subprocess.run(["mutool", "clean", "-d", p, plain], capture_output=True, timeout=10)
            except subprocess.TimeoutExpired:
                pass
            if plain.exists() and plain.stat().st_size > 600_000:
                plain.unlink()

        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            list(pool.map(one, picked))
    return sorted(out.glob("*.pdf"))


def damage_stream(r: random.Random, b: bytearray, near: int) -> None:
    """Cut, repeat, remove or add something inside a stream, mostly between words."""
    a = b.find(b"stream", near)
    a = a if a >= 0 else b.find(b"stream")
    z = b.find(b"endstream", a + 7)
    if a < 0 or z < a + 12:
        return
    x = r.randrange(a + 7, z)
    while x < z and r.random() < 0.9 and b[x] not in b" \n\r":
        x += 1
    y = min(z, x + r.choice([1, 3, 10, 80]))
    how = r.randrange(4)
    if how == 0:
        del b[x:z]
    elif how == 1:
        del b[x:y]
    elif how == 2:
        b[x:x] = b[x:y]
    else:
        b[x:x] = r.choice(WORDS)


def damage_pdf(r: random.Random, start: list[Path]) -> bytes:
    b = bytearray(r.choice(start).read_bytes())
    for _ in range(r.choice([1, 1, 2, 3, 5, 12, 40])):
        n = len(b)
        if n < 50:
            break
        i, how = r.randrange(n - 1), r.randrange(13)
        window = bytes(b[i : i + 3000])
        if how == 0:
            b[i] = r.randrange(256)
        elif how == 1:
            b[i] ^= 1 << r.randrange(8)
        elif how in (2, 3):
            if m := NUMBER.search(window):
                b[i + m.start() : i + m.end()] = r.choice(NUMBERS) if r.random() < 0.7 else b"%d" % r.randrange(400)
        elif how in (4, 5):
            j = r.randrange(n - 1)
            m, other = NAME.search(window), NAME.search(bytes(b[j : j + 3000]))
            if m and other:
                b[i + m.start() : i + m.end()] = other[0]
        elif how == 6:
            del b[i : i + r.choice([1, 5, 40, 600])]
        elif how == 7:
            j = r.randrange(n - 1)
            b[i:i] = b[j : j + r.choice([5, 60, 800])]
        elif how == 8:
            if r.random() < 0.3:
                del b[r.randrange(n // 3, n) :]
        else:
            damage_stream(r, b, i)
    return bytes(b)


def damage_jpx(r: random.Random, start: list[Path]) -> bytes:
    b = bytearray(r.choice(start).read_bytes())
    head = b.find(b"\xff\x93")
    head = head if head > 0 else min(400, len(b))
    for _ in range(r.choice([1, 1, 1, 2, 3, 6, 20])):
        n = len(b)
        if n < 30:
            break
        # Most of what can go wrong is in the headers.
        i = r.randrange(min(head, n - 1)) if r.random() < 0.6 else r.randrange(n - 1)
        how = r.randrange(9)
        if how < 3:
            b[i] = r.randrange(256)
        elif how == 3:
            b[i] = r.choice([0, 1, 127, 128, 254, 255])
        elif how == 4:
            b[i : i + 4] = struct.pack(">I", r.choice([0, 1, 0x7FFFFFFF, 0xFFFFFFFF, 0x80000000, 65535, 65536, n, r.randrange(1 << 32)]))
        elif how == 5:
            del b[i : i + r.choice([1, 2, 8, 50, 500])]
        elif how == 6:
            b[i:i] = r.randbytes(r.choice([1, 2, 6, 40]))
        elif how == 7:
            del b[r.randrange(n // 4, n) :]
        else:
            other = r.choice(start).read_bytes()
            j = r.randrange(len(other))
            b[i:i] = other[j : j + r.choice([10, 60, 400])]
    return bytes(b)


def attempt(kind: str, engine: Path, start: list[Path], number: int) -> tuple[str, float, int]:
    r = random.Random(number)
    with tempfile.TemporaryDirectory(dir=WORK) as tmp:
        file = Path(tmp, f"a.{kind}")
        file.write_bytes((damage_pdf if kind == "pdf" else damage_jpx)(r, start))
        if kind == "pdf":
            cmd, feed = [engine, "draw", file, r.choice(["36", "72", "150"]), "png", f"{tmp}/o", "1"], ""
        else:
            cmd, feed = [engine, r.choice(["0", "0", "0", "1", "3"]), "-"], f"{file}\n"
        began, mb, text = time.time(), 0, ""
        try:
            done = subprocess.run(["/usr/bin/time", "-l", *map(str, cmd)], input=feed.encode(), capture_output=True, timeout=40)
        except subprocess.TimeoutExpired:
            end = "hang"
        else:
            text, out = done.stderr.decode("latin1"), done.stdout.decode("latin1")
            if m := re.search(r"(\d+)\s+peak", text):
                mb = int(m[1]) // 1_000_000
            # Our own errors end in 0 to 3; a trap in 101.
            end = "crash" if not 0 <= done.returncode <= 3 else "memory" if mb > MANY_MB[kind] else "error" if "error" in out else "ok"
        took = time.time() - began
        if end in ("crash", "hang", "memory"):
            shutil.copy(file, WORK / f"{end}-{number}.{kind}")
            print(end, number, f"{took:.1f} s, {mb} MB", *map(str, cmd[1:4]), text.split("\n")[0] if end == "crash" else "", flush=True)
        return end, took, mb


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["pdf", "jpx"])
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--seconds", type=float, default=60)
    p.add_argument("--engine", type=Path, default=HERE.parents[1] / "python/fangpdf/bin/fangpdf-engine")
    a = p.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.kind == "pdf":
        engine, start = a.engine.resolve(), seeds()
    else:
        engine = DATA / "jpx/jpxt"
        start = sorted(f for f in (DATA / "jpx").glob("*/*.j*") if f.stat().st_size < 60_000)
        if not engine.exists():
            sys.exit("run jpx.py compare first")
    if not start:
        sys.exit("nothing to start from: see README.md")
    ends: collections.Counter = collections.Counter()
    worst = [0.0, 0]
    number, until = a.seed * 1_000_000, time.time() + a.seconds
    with concurrent.futures.ThreadPoolExecutor(max(2, (os.cpu_count() or 4) // 2)) as pool:
        while time.time() < until:
            for end, took, mb in pool.map(lambda n: attempt(a.kind, engine, start, n), range(number, number + 200)):
                ends[end] += 1
                worst = [max(worst[0], took), max(worst[1], mb)]
            number += 200
    print(f"{ends.total()} files: {dict(ends)}; longest {worst[0]:.1f} s, most memory {worst[1]} MB")
    sys.exit(1 if ends["crash"] or ends["hang"] else 0)


if __name__ == "__main__":
    main()
