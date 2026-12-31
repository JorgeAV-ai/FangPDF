import io
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor

import pypdf
import pytest

import fangpdf


def make_pdf(sizes):
    """Build a PDF with one page per (width, height), its lower-left quarter red."""
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(sizes)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(sizes)} >>",
    ]
    for i, (w, h) in enumerate(sizes):
        content = f"1 0 0 rg 0 0 {w // 2} {h // 2} re f"
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Contents {4 + 2 * i} 0 R >>"
        )
        objects.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010} 00000 n \n".encode() for o in offsets)
    out += f"trailer << /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return out


def png_size(path):
    data = path.read_bytes()
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", data[16:24])


@pytest.fixture
def pdf(tmp_path):
    path = tmp_path / "doc.pdf"
    path.write_bytes(make_pdf([(200, 100)] * 29 + [(100, 300)]))
    return path


def test_renders_every_page_in_order(pdf, tmp_path):
    assert fangpdf.page_count(pdf) == 30
    files = fangpdf.render_pdf(pdf, tmp_path / "new" / "out", dpi=144)
    assert [f.name for f in files] == [f"doc-{n:04}.png" for n in range(1, 31)]
    assert png_size(files[0]) == (400, 200)
    assert png_size(files[-1]) == (200, 600)


@pytest.mark.parametrize("unit, size", [(2, (400, 200)), (10000, (200, 100))])
def test_user_unit(tmp_path, unit, size):
    """A unit that would make the page too big to draw is left out, as PDFium does."""
    path = tmp_path / "unit.pdf"
    path.write_bytes(make_pdf([(200, 100)]).replace(b"/MediaBox", b"/UserUnit %d /MediaBox" % unit))
    (file,) = fangpdf.render_pdf(path, tmp_path, dpi=72)
    assert png_size(file) == size


def pixels(file):
    """The rows of an RGB PNG."""
    data, pos, idat = file.read_bytes(), 8, b""
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        if data[pos + 4 : pos + 8] == b"IDAT":
            idat += data[pos + 8 : pos + 8 + length]
        pos += length + 12
    width, height = png_size(file)
    raw, stride, rows = zlib.decompress(idat), width * 3, []
    previous = bytes(stride)
    for y in range(height):
        kind, line = raw[y * (stride + 1)], bytearray(raw[y * (stride + 1) + 1 :][:stride])
        for x in range(stride):
            a = line[x - 3] if x >= 3 else 0
            b, c = previous[x], previous[x - 3] if x >= 3 else 0
            paeth = min((a, b, c), key=lambda v: abs(a + b - c - v))
            line[x] = (line[x] + (0, a, b, (a + b) // 2, paeth)[kind]) % 256
        rows.append(line)
        previous = bytes(line)
    return rows


def test_pixels(pdf, tmp_path):
    (file,) = fangpdf.render_pdf(pdf, tmp_path, dpi=72, pages=[0])
    rows = pixels(file)
    assert tuple(rows[90][30:33]) == (255, 0, 0)  # bottom left: red, not blue
    assert tuple(rows[10][30:33]) == (255, 255, 255)


def test_selected_pages_as_jpeg(pdf, tmp_path):
    files = fangpdf.render_pdf(pdf, tmp_path, pages=[29, 0, 0], format="jpeg")
    assert [f.name for f in files] == ["doc-0030.jpg", "doc-0001.jpg"]
    assert files[0].read_bytes().startswith(b"\xff\xd8\xff")


def test_photo_in_a_tile(tmp_path):
    """The photos of a page are worked out late, but a tile that has one is drawn before that."""
    red = tmp_path / "red.pdf"
    red.write_bytes(make_pdf([(1600, 1600)]).replace(b"0 0 800 800 re", b"0 0 1600 1600 re"))
    (jpeg,) = fangpdf.render_pdf(red, tmp_path, dpi=72, format="jpeg")
    photo, tile = jpeg.read_bytes(), b"q 50 0 0 50 0 0 cm /P Do Q"
    page = b"/Pattern cs /T scn 0 0 200 200 re f q 100 0 0 100 0 200 cm /P Do Q"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 300] /Contents 4 0 R"
        b" /Resources << /Pattern << /T 5 0 R >> /XObject << /P 6 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%b\nendstream" % (len(page), page),
        b"<< /PatternType 1 /PaintType 1 /TilingType 1 /BBox [0 0 50 50] /XStep 50 /YStep 50"
        b" /Resources << /XObject << /P 6 0 R >> >> /Length %d >>\nstream\n%b\nendstream"
        % (len(tile), tile),
        b"<< /Type /XObject /Subtype /Image /Width 1600 /Height 1600 /ColorSpace /DeviceRGB"
        b" /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n%b\nendstream"
        % (len(photo), photo),
    ]
    path = tmp_path / "tile.pdf"
    body = b"".join(b"%d 0 obj\n%b\nendobj\n" % item for item in enumerate(objects, 1))
    path.write_bytes(b"%PDF-1.7\n" + body + b"trailer << /Root 1 0 R >>\n%%EOF")
    (file,) = fangpdf.render_pdf(path, tmp_path, dpi=72)
    rows = pixels(file)
    for x, y in [(50, 50), (25, 125), (175, 275)]:
        r, g, b = rows[y][x * 3 : x * 3 + 3]
        assert r > 250 and g < 5 and b < 5
    assert tuple(rows[50][450:453]) == (255, 255, 255)


def test_concurrent_calls(pdf, tmp_path):
    with ThreadPoolExecutor(8) as pool:
        jobs = [pool.submit(fangpdf.render_pdf, pdf, tmp_path / str(i)) for i in range(16)]
        assert all(len(job.result(timeout=30)) == 30 for job in jobs)


@pytest.mark.parametrize("page", [30, -1, 5_000_000_000])
def test_page_out_of_range(pdf, tmp_path, page):
    with pytest.raises(IndexError):
        fangpdf.render_pdf(pdf, tmp_path, pages=[page])


@pytest.mark.parametrize("options", [{"dpi": 0}, {"dpi": float("nan")}, {"format": "gif"}])
def test_bad_options(pdf, tmp_path, options):
    with pytest.raises(ValueError):
        fangpdf.render_pdf(pdf, tmp_path, **options)


def test_bad_files(tmp_path):
    with pytest.raises(FileNotFoundError):
        fangpdf.page_count(tmp_path / "missing.pdf")
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"not a pdf")
    with pytest.raises(fangpdf.FangPDFError, match="not a valid PDF"):
        fangpdf.page_count(broken)


@pytest.mark.parametrize("algorithm", ["RC4-40", "RC4-128", "AES-128", "AES-256-R5", "AES-256"])
@pytest.mark.parametrize("user", ["secret", "contraseña"])
def test_password(tmp_path, algorithm, user):
    writer = pypdf.PdfWriter(clone_from=io.BytesIO(make_pdf([(200, 100)])))
    writer.encrypt(user, "owner", algorithm=algorithm)
    path = tmp_path / "locked.pdf"
    writer.write(path)
    images = set()
    for password in (user, "owner"):
        (file,) = fangpdf.render_pdf(path, tmp_path, password=password)
        images.add(file.read_bytes())
    assert len(images) == 1
    (plain,) = fangpdf.render_pdf(make_plain(tmp_path), tmp_path)
    assert images == {plain.read_bytes()}
    for password in (None, "wrong"):
        with pytest.raises(fangpdf.FangPDFError, match="password"):
            fangpdf.page_count(path, password=password)


def make_plain(tmp_path):
    path = tmp_path / "plain.pdf"
    path.write_bytes(make_pdf([(200, 100)]))
    return path


def test_unneeded_password(pdf):
    assert fangpdf.page_count(pdf, password="secret") == 30


def test_cannot_write(pdf, tmp_path):
    (tmp_path / "doc-0002.png").mkdir()
    with pytest.raises(fangpdf.FangPDFError, match=r"\[2\]"):
        fangpdf.render_pdf(pdf, tmp_path, pages=[0, 1, 2])
    assert (tmp_path / "doc-0001.png").is_file() and (tmp_path / "doc-0003.png").is_file()


@pytest.mark.parametrize("script", ["exit 1", "kill -SEGV $$", "echo 'pages 30'; kill -SEGV $$", "true"])
def test_engine_crash(pdf, tmp_path, monkeypatch, script):
    program = tmp_path / "engine"
    program.write_text(f"#!/bin/sh\n{script}\n")
    program.chmod(0o755)
    monkeypatch.setenv("FANGPDF_ENGINE", str(program))
    with pytest.raises(fangpdf.FangPDFError, match="engine stopped"):
        fangpdf.render_pdf(pdf, tmp_path)


def test_no_engine(pdf, monkeypatch):
    monkeypatch.setenv("FANGPDF_ENGINE", "/missing")
    with pytest.raises(fangpdf.FangPDFError, match="could not run"):
        fangpdf.page_count(pdf)
