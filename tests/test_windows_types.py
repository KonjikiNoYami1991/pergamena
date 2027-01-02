"""I tipi di file registrati su Windows sono quelli che il programma apre: né di più né di meno."""
import base64
import re
import sys
import zipfile
from pathlib import Path

import pymupdf
import pytest
from PySide6.QtGui import QImage

from pergamena import create, dialogs, tools, verifica
from pergamena.engine import PdfDoc

FOLDER = Path(__file__).resolve().parent.parent / "packaging" / "windows"
sys.path.insert(0, str(FOLDER))
import tipi  # noqa: E402

KINDS = {prog: set(kind["types"]) for prog, kind in tipi.kinds().items()}
GIF = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"><rect width="9" height="9"/></svg>'
FB2 = ('<?xml version="1.0"?><FictionBook xmlns="http://www.gribuser.ru/xml/fictionbook/2.0"><description><title-info>'
       "<book-title>x</book-title></title-info></description><body><section><p>ciao</p></section></body></FictionBook>")


def test_registered_types_are_the_ones_the_program_opens():
    offered = set(re.findall(r"\*(\.\w+)", dialogs.OPEN_FILTER.split(";;")[0]))
    found = set().union(*KINDS.values())
    assert sum(map(len, KINDS.values())) == len(found)              # nessun tipo in due gruppi
    assert offered <= found
    assert KINDS["Pergamena.Ufficio"] == set(tools.OFFICE) - {".key", ".pub"}
    assert KINDS["Pergamena.Firmato"] == set(verifica.SIGNED)
    assert KINDS["Pergamena.Testo"] == set(create.TEXT)
    for kind in tipi.kinds().values():
        assert all(kind[language] for language in tipi.LANGUAGES)


def test_rows_for_both_packages_cover_every_type():
    for text in (tipi.inno(), tipi.wix()):
        for prog, types in KINDS.items():
            for ext in types:
                assert rf"Software\Classes\{ext}\OpenWithProgids" in text, (prog, ext)


@pytest.mark.parametrize("ext", sorted(KINDS["Pergamena.Immagine"] | {".cbz", ".fb2", ".pdf"}))
def test_each_type_opens(app, tmp_path, ext):
    path, picture = tmp_path / f"prova{ext}", pymupdf.Pixmap(pymupdf.csRGB, (0, 0, 20, 20))
    picture.clear_with(200)
    png = picture.tobytes("png")
    if ext == ".gif":
        path.write_bytes(base64.b64decode(GIF))
    elif ext in (".svg", ".fb2"):
        path.write_text(SVG if ext == ".svg" else FB2, encoding="utf-8")
    elif ext == ".cbz":
        with zipfile.ZipFile(path, "w") as comic:
            comic.writestr("1.png", png)
    elif ext == ".pdf":
        doc = pymupdf.open()
        doc.new_page()
        doc.save(path)
    else:
        assert QImage.fromData(png).save(str(path))
    assert PdfDoc.open(str(path)).count == 1
