"""The ``fangpdf`` command."""

from __future__ import annotations

import argparse
import getpass
import re
import sys

from . import FangPDFError, page_count, render_pdf


def _indices(text: str, total: int) -> list[int]:
    """Turn ``1,3-5,8-`` (from 1) into 0-based indices."""
    indices = []
    for part in text.split(","):
        match = re.fullmatch(r"\s*([0-9]+)\s*(?:(-)\s*([0-9]*)\s*)?", part)
        if not match:
            raise ValueError(f"not a page or a range of pages: {part!r}")
        first = int(match[1])
        last = int(match[3] or total) if match[2] else first
        if not (1 <= first <= total and last <= total):
            raise IndexError(f"page out of range: the document has {total} pages")
        if last < first:
            raise ValueError(f"the range of pages is backwards: {part!r}")
        indices += range(first - 1, last)
    return indices


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="fangpdf",
        description="Render the pages of a PDF to images and print their paths.",
    )
    parser.add_argument("pdf")
    parser.add_argument("out_dir", nargs="?", default=".", help="default: the current folder")
    parser.add_argument("--dpi", type=float, default=150, help="default: 150")
    parser.add_argument("--pages", help="from 1, such as 1,3-5,8- (default: all)")
    parser.add_argument("--format", choices=["png", "jpeg"], default="png", help="default: png")
    parser.add_argument("--password", action="store_true", help="ask for the password")
    args = parser.parse_args(argv)
    try:
        # Asked for and not given as an argument, which other users of the machine could see.
        password = getpass.getpass() if args.password else None
        pages = None
        if args.pages is not None:
            pages = _indices(args.pages, page_count(args.pdf, password=password))
        files = render_pdf(
            args.pdf,
            args.out_dir,
            dpi=args.dpi,
            pages=pages,
            password=password,
            format=args.format,
        )
    except (FangPDFError, OSError, ValueError, IndexError) as e:
        print(f"fangpdf: {e}", file=sys.stderr)
        return 1
    except (KeyboardInterrupt, EOFError):
        return 130
    for file in files:
        print(file)
    return 0


if __name__ == "__main__":
    sys.exit(main())
