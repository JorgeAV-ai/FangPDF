import getpass
import subprocess
import sys

import pypdf
import pytest

from fangpdf.__main__ import main


@pytest.fixture
def pdf(tmp_path):
    writer = pypdf.PdfWriter()
    for _ in range(5):
        writer.add_blank_page(72, 72)
    path = tmp_path / "doc.pdf"
    writer.write(path)
    return path


@pytest.mark.parametrize(
    "pages, numbers",
    [(None, [1, 2, 3, 4, 5]), ("2", [2]), ("5,1-2", [5, 1, 2]), ("4-", [4, 5]), ("3,2-3", [3, 2])],
)
def test_pages(pdf, tmp_path, capsys, pages, numbers):
    out = tmp_path / "out"
    options = [] if pages is None else ["--pages", pages]
    assert main([str(pdf), str(out), "--format", "jpeg", *options]) == 0
    expected = [out / f"doc-{number:04}.jpg" for number in numbers]
    assert capsys.readouterr().out.splitlines() == [str(file) for file in expected]
    assert sorted(out.iterdir()) == sorted(expected)


@pytest.mark.parametrize("pages", ["", "0", "6", "3-9", "4-2", "a", "-2", "1,,2", "1-99999999999"])
def test_bad_pages(pdf, tmp_path, capsys, pages):
    out = tmp_path / "out"
    assert main([str(pdf), str(out), f"--pages={pages}"]) == 1
    assert capsys.readouterr().err.startswith("fangpdf: ")
    assert not out.exists()


def test_password(pdf, tmp_path, capsys, monkeypatch):
    writer = pypdf.PdfWriter(clone_from=pdf)
    writer.encrypt("secret", algorithm="AES-256")
    writer.write(pdf)
    assert main([str(pdf), str(tmp_path)]) == 1
    assert "password" in capsys.readouterr().err
    monkeypatch.setattr(getpass, "getpass", lambda: "secret")
    assert main([str(pdf), str(tmp_path), "--password", "--pages", "1"]) == 0


def test_as_a_program(tmp_path):
    command = [sys.executable, "-m", "fangpdf", str(tmp_path / "missing.pdf")]
    result = subprocess.run(command, capture_output=True, text=True)
    assert result.returncode == 1
    assert result.stderr.startswith("fangpdf: no such PDF file")
