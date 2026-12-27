"""Lavori pesanti in un processo separato: la finestra non si blocca mai."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pymupdf


def command(*args: str) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--worker", *args]
    # -P: la cartella da cui si è aperto il documento non deve poter fornire moduli Python
    root = str(Path(__file__).resolve().parent.parent)
    start = f"import sys; sys.path.append({root!r}); from pergamena.app import main; sys.exit(main(sys.argv[1:]))"
    return [sys.executable, "-P", "-c", start, "--worker", *args]


def progress(done: int, total: int) -> None:
    print(f"{done}/{total}", flush=True)


def _open(path: str, password: str) -> pymupdf.Document:
    doc = pymupdf.open(path)
    if doc.needs_pass and not doc.authenticate(password):
        raise ValueError("password errata")
    return doc


def _compress(doc, out: str, dpi: str, quality: str) -> None:
    if int(dpi):
        doc.rewrite_images(dpi_threshold=int(int(dpi) * 1.2), dpi_target=int(dpi), quality=int(quality))
    doc.save(out, garbage=4, deflate=1, deflate_images=1, deflate_fonts=1, use_objstms=1,
             encryption=pymupdf.PDF_ENCRYPT_KEEP)


def _images(doc, folder: str, stem: str, dpi: str, fmt: str, pages: str) -> None:
    chosen = [int(v) for v in pages.split(",")]
    for n, i in enumerate(chosen):
        name = Path(folder) / f"{stem}_{i + 1:0{len(str(doc.page_count))}d}.{fmt}"
        pix = doc[i].get_pixmap(dpi=int(dpi), alpha=False)
        pix.save(str(name), jpg_quality=92) if fmt == "jpg" else pix.save(str(name))
        progress(n + 1, len(chosen))


def _document(doc, out: str, kind: str, title: str, langs: str = "", pages: str = "") -> dict:
    """Da PDF a documento modificabile. `langs`: lingue con cui leggere prima le scansioni."""
    from . import export, layout, word
    if pages:
        doc.select([int(v) for v in pages.split(",")])
    lang = doc.language or ""
    doc = layout.copy(doc)
    read = export.recognise(doc, langs, progress) if langs else 0
    model = layout.analyse(doc, progress)
    info = {"read": read, "scans": sum(p.empty_scan for p in model.pages)}
    if kind == "xlsx":
        found, info["guessed"] = export.tables(doc, model, progress)
        info["count"] = len(found)
        data = export.to_xlsx(found)
    else:
        export.require_text(model)
        if kind == "html":
            data = export.to_html(model, title, lang)
        elif kind == "md":
            data = export.to_markdown(model)
        else:
            data = word.to_docx(model, title, lang)
            if kind != "docx":
                data = export.from_docx(data, kind)
    Path(out).write_bytes(data)
    return info


def _new(doc, out: str, job: str, *args: str) -> dict | None:
    """Lavori che creano un PDF nuovo."""
    from . import tools
    info = None
    if job == "layout":
        new = tools.layout(doc, args[0], args[1], args[2] == "1")
    elif job == "gray":
        new = tools.gray(doc, progress)
    elif job == "raster":
        new = tools.raster(doc, int(args[0]), progress)
    elif job == "deskew":
        new, fixed = tools.deskew(doc, progress)
        info = {"count": fixed}
    else:
        other = _open(args[0], sys.stdin.readline().rstrip("\n"))
        new, n = tools.compare(other, doc, (args[1], args[2]), progress)
        info = {"count": n}
    new.save(out, garbage=3 if len(new) < 300 else 2, deflate=1)
    return info


def main(args: list[str]) -> int:
    """LAVORO IN ARGOMENTI…; la password arriva su stdin, l'esito in info.json accanto a IN."""
    from .engine import PdfError
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")    # su Windows altrimenti sarebbe la codifica della console
    password = sys.stdin.readline().rstrip("\n") if not sys.stdin.isatty() else ""
    try:
        job, source, *rest = args
        here, info = Path(source).parent, None
        if job == "office":
            from . import tools
            tools.office_to_pdf(Path(rest[0]), Path(rest[1]))
            return 0
        doc = _open(source, password)
        if job == "compress":
            _compress(doc, *rest)
        elif job == "images":
            _images(doc, *rest)
        elif job == "document":
            info = _document(doc, *rest)
        elif job == "save_images":
            from . import tools
            info = {"count": tools.save_images(doc, Path(rest[0]), rest[1], progress)}
        elif job == "pdfa":
            from . import tools
            tools.to_pdfa(Path(source), Path(rest[0]), here)
        elif job == "new":
            info = _new(doc, *rest)
        else:
            raise ValueError(f"lavoro sconosciuto: {job}")
        if info is not None:
            (here / "info.json").write_text(json.dumps(info))
    except PdfError as exc:
        print(exc, file=sys.stderr)
        return 3                            # messaggio già adatto a chi legge
    except Exception as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0
