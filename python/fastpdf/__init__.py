"""Render PDF pages to images with an engine written in Blood."""

from __future__ import annotations

import math
import os
import subprocess
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

__all__ = ["FastPDFError", "page_count", "render_pdf"]

_REASONS = {
    "unreadable": "the file cannot be read",
    "password": "missing or incorrect password",
    "damaged": "not a valid PDF",
}


# macOS keeps the big blocks that a program frees, in case it wants them again. For the engine that is up to half of
# its memory, and doing without costs it 2 to 4 % of its time. It is only read when a process starts.
_MEMORY = {"MallocLargeCache": "0"}


class FastPDFError(RuntimeError):
    """The document could not be opened or drawn."""


def _run(path: Path, password: str | None, *args: str) -> tuple[int, list[int]]:
    """Run the engine: the number of pages and those (from 1) it could not draw.

    It is a process of its own, so a damaged PDF cannot take this one down.
    """
    engine = os.environ.get("FASTPDF_ENGINE") or Path(__file__).parent / "bin" / "fastpdf-engine"
    command, *rest = args
    try:
        result = subprocess.run(
            [engine, command, path.absolute(), *rest],
            input=(password or "").encode(),
            capture_output=True,
            env={**_MEMORY, **os.environ},
        )
    except OSError as e:
        raise FastPDFError(f"could not run the engine: {e}") from e

    total, failed = None, []
    for line in result.stdout.decode(errors="replace").splitlines():
        key, _, value = line.partition(" ")
        if key == "pages":
            total = int(value)
        elif key == "failed":
            failed.append(int(value))
        elif key == "error" and value == "range":
            raise IndexError(f"page out of range: the document has {total} pages")
        elif key == "error":
            raise FastPDFError(f"could not open {path}: {_REASONS.get(value, value)}")
    if result.returncode or total is None:
        detail = result.stderr.decode(errors="replace").strip()[-500:]
        raise FastPDFError(
            f"the engine stopped with {path} (exit code {result.returncode}): {detail}"
        )
    return total, sorted(failed)


def _existing(path: str | os.PathLike[str]) -> Path:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"no such PDF file: {path}")
    return path


def page_count(path: str | os.PathLike[str], *, password: str | None = None) -> int:
    """Return the number of pages in a PDF."""
    return _run(_existing(path), password, "count")[0]


def render_pdf(
    path: str | os.PathLike[str],
    out_dir: str | os.PathLike[str],
    *,
    dpi: float = 150,
    pages: Iterable[int] | None = None,
    password: str | None = None,
    format: Literal["png", "jpeg"] = "png",
) -> list[Path]:
    """Render a PDF to one image per page and return the paths, in order.

    ``pages`` holds 0-based indices; by default every page is rendered. Files are
    named ``<pdf name>-0001.png`` (1-based) and replace existing ones. If some page
    cannot be drawn, the rest are written before raising ``FastPDFError``.
    """
    path = _existing(path)
    if not (math.isfinite(dpi) and dpi > 0):
        raise ValueError("dpi must be a positive number")
    if format not in ("png", "jpeg"):
        raise ValueError("format must be 'png' or 'jpeg'")
    numbers = None if pages is None else [index + 1 for index in dict.fromkeys(pages)]
    if numbers is not None and any(number < 1 for number in numbers):
        raise IndexError("page indices start at 0")
    if numbers == []:
        return []

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = out_dir.absolute() / path.stem
    total, failed = _run(
        path, password, "draw", f"{dpi:f}", format, str(prefix), *map(str, numbers or [])
    )
    if failed:
        raise FastPDFError(f"could not draw pages {failed} (from 1) of {path}")
    extension = "jpg" if format == "jpeg" else "png"
    return [
        out_dir / f"{path.stem}-{number:04}.{extension}"
        for number in numbers or range(1, total + 1)
    ]
