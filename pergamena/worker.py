"""Lavori pesanti in un processo separato: la finestra non si blocca mai."""
from __future__ import annotations

import json
import secrets
import sys
from pathlib import Path

import pymupdf

from .i18n import tr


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
        raise ValueError(tr("password errata"))
    return doc


def _images(doc, folder: str, stem: str, dpi: str, fmt: str, pages: str) -> None:
    chosen = [int(v) for v in pages.split(",")] if pages else list(range(len(doc)))
    for n, i in enumerate(chosen):
        name = Path(folder) / f"{stem}_{i + 1:0{len(str(doc.page_count))}d}.{fmt}"
        pix = doc[i].get_pixmap(dpi=int(dpi), alpha=False)
        pix.save(str(name), jpg_quality=92) if fmt == "jpg" else pix.save(str(name))
        progress(n + 1, len(chosen))


def _document(doc, out: str, kind: str, title: str, langs: str = "", pages: str = "", style: str = "auto",
              paper: str = "") -> dict:
    """Da PDF a documento modificabile. `langs`: lingue con cui leggere prima le scansioni. `style`: auto, fixed
    (ogni pezzo al suo posto) o flow (testo che scorre); conta solo per i documenti di testo. `paper`: a4 porta
    ogni pagina a quel formato prima di convertirla."""
    from . import export, fonts, layout, slides, word
    if pages:
        doc.select([int(v) for v in pages.split(",")])
    lang = doc.language or ""
    doc = layout.copy(doc)
    read = export.recognise(doc, langs, progress) if langs else 0
    if paper == "a4":
        doc = layout.to_a4(doc)
    source = export.OPEN.get(kind, kind)        # ciò che scriviamo noi; il resto passa da LibreOffice
    if source == "pptx":
        data = slides.to_pptx(doc, title, lang, progress, fonts.substitutes(doc, layout.font_name), style)
        Path(out).write_bytes(export.through_office(data, source, kind) if kind != source else data)
        return {"read": read, "scans": 0}
    swap = {} if source in ("html", "epub", "md") else fonts.substitutes(doc, layout.font_name)
    model = layout.analyse(doc, progress, swap, style if source == "docx" else "flow")
    info = {"read": read, "scans": sum(p.empty_scan for p in model.pages), "fixed": model.fixed}
    if source == "xlsx":
        found, info["guessed"] = export.tables(doc, model, progress)
        info["count"] = len(found)
        data = export.to_xlsx(found)
    else:
        export.require_text(model)
        if kind == "epub":
            data = export.to_epub(model, title, lang)
        elif kind == "html":
            data = export.to_html(model, title, lang)
        elif kind == "md":
            data = export.to_markdown(model)
        else:
            data = word.to_docx(model, title, lang)
    if kind != source:
        data = export.through_office(data, source, kind)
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


def _to_pdf(source: Path, out: Path) -> None:
    """Da Word, Excel, immagine o testo a PDF."""
    from . import create, tools
    kind = source.suffix.lower()
    if kind in tools.OFFICE:
        tools.office_to_pdf(source, source.parent).replace(out)
    elif kind in create.TEXT:
        out.write_bytes(create.from_text(str(source)))
    else:
        with pymupdf.open(source) as image:
            out.write_bytes(image.convert_to_pdf())


def _find(needle: str, listing: str) -> dict:
    """Cerca in tanti PDF: una riga JSON per ogni pagina che contiene il testo."""
    from .engine import PdfError
    paths, found, failed = json.loads(Path(listing).read_text(encoding="utf-8")), 0, []
    wanted = " ".join(needle.casefold().split())
    if not wanted:
        raise PdfError(tr("Scrivi cosa cercare."))
    for n, path in enumerate(paths):
        try:
            with pymupdf.open(path) as doc:
                if doc.needs_pass:
                    raise ValueError(tr("protetto da password"))
                for i in range(len(doc)):
                    text = " ".join(doc[i].get_text(flags=pymupdf.TEXT_DEHYPHENATE).split())
                    at = text.casefold().find(wanted)
                    if at >= 0:
                        found += 1
                        start = max(0, at - 40)
                        near = text[start:at + len(wanted) + 60]
                        print(json.dumps({"path": path, "page": i, "text": near}), flush=True)
        except Exception as exc:
            failed.append([path, str(exc)])
        progress(n + 1, len(paths))
    return {"count": found, "failed": failed}


def _signature(source: str, secret: dict) -> int:
    """Firma digitale di un gruppo di file: un esito per riga."""
    from . import signing
    signing.run(json.loads(Path(source).read_text(encoding="utf-8")), secret,
                lambda what: print(json.dumps(what), flush=True))
    return 0


def _stamp(source: str, password: str, out: str, kind: str, text: str, size: str, color: str, place: str) -> None:
    """Filigrana (kind «mark») o numeri e intestazioni su tutte le pagine."""
    from .engine import PdfDoc
    pdf = PdfDoc.open(source, password)
    rgb = tuple(int(color[k:k + 2], 16) / 255 for k in (1, 3, 5))
    pdf.stamp_pages(list(range(pdf.count)), text, watermark=kind == "mark", size=float(size), color=rgb,
                    opacity=.22 if kind == "mark" else 1, place=place)
    Path(out).write_bytes(pdf.export_bytes())


def _split(doc, folder: str, stem: str, every: str) -> dict:
    step, digits = max(1, int(every)), len(str(doc.page_count))
    for n, a in enumerate(range(0, doc.page_count, step)):
        b = min(a + step, doc.page_count) - 1
        part = pymupdf.open()
        part.insert_pdf(doc, from_page=a, to_page=b)
        name = f"{stem}_{a + 1:0{digits}d}" + (f"-{b + 1:0{digits}d}" if b > a else "")
        part.save(str(Path(folder) / f"{name}.pdf"), garbage=3, deflate=1)
        part.close()
        progress(n + 1, -(-doc.page_count // step))
    return {"count": -(-doc.page_count // step)}


def _verify(source: str, password: str, listing: str) -> dict:
    """Esito delle firme di un file, in parole."""
    from . import verifica
    asked = json.loads(Path(listing).read_text(encoding="utf-8"))
    report = verifica.verify(source, password, asked["trusted"], asked["online"])
    return {"level": report.level if report.signatures else "none", "summary": report.summary,
            "signers": [f.firmatario for f in report.signatures if f.tipo == "Firma"]}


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
        if job == "sign":
            return _signature(source, json.loads(password or "{}"))
        if job == "office":
            from . import tools
            tools.office_to_pdf(Path(rest[0]), Path(rest[1]))
            return 0
        if job == "web":
            from . import web
            web.to_pdf(Path(source).read_text(encoding="utf-8"), rest[0], header=rest[1] == "1")
            return 0
        if job == "to_pdf":
            _to_pdf(Path(source), Path(rest[0]))
            return 0
        if job == "squeeze":
            from . import squeeze
            data = Path(source).read_bytes()
            recipe = squeeze.Recipe.from_dict(json.loads(Path(rest[1]).read_text(encoding="utf-8")))
            try:
                made, said = squeeze.squeeze(data, recipe, password, progress)
                said["advice"] = squeeze.advise(data, password)
            except ValueError as exc:
                raise PdfError(tr("è protetto da password: aprilo e comprimilo da solo")) from exc
            Path(rest[0]).write_bytes(made)
            (Path(rest[0]).parent / (Path(rest[0]).name + ".json")).write_text(json.dumps(said), encoding="utf-8")
            return 0
        if job == "verify":
            (here / "info.json").write_text(json.dumps(_verify(source, password, rest[0])), encoding="utf-8")
            return 0
        if job == "merge":
            from .engine import atomic_write, merge_files
            atomic_write(rest[0], merge_files(json.loads(Path(source).read_text(encoding="utf-8"))))
            return 0
        if job == "stamp":
            _stamp(source, password, *rest)
            return 0
        if job == "find":
            (here / "info.json").write_text(json.dumps(_find(*rest)))
            return 0
        doc = _open(source, password)
        if job == "split":
            info = _split(doc, *rest)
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
        elif job == "ocr":
            from . import export
            info = {"count": export.recognise(doc, rest[1], progress)}
            doc.save(rest[0], garbage=2, deflate=1, encryption=pymupdf.PDF_ENCRYPT_KEEP)
        elif job == "headings":
            from . import marks
            info = {"count": marks.headings(rest[0], doc)}
        elif job == "text":
            chunks = [page.get_text(sort=True) for page in doc]
            if not any(c.strip() for c in chunks):
                raise PdfError(tr("Non c'è testo: è una scansione, prima serve il riconoscimento."))
            Path(rest[0]).write_text("\f".join(chunks), encoding="utf-8")
        elif job == "lock":
            secret = sys.stdin.readline().rstrip("\n")
            owner = secrets.token_urlsafe(24)
            doc.save(rest[0], encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=secret, owner_pw=owner,
                     permissions=int(pymupdf.PDF_PERM_ACCESSIBILITY | pymupdf.PDF_PERM_PRINT | pymupdf.PDF_PERM_COPY
                                     | pymupdf.PDF_PERM_ANNOTATE | pymupdf.PDF_PERM_FORM), garbage=2, deflate=1)
        elif job == "new":
            info = _new(doc, *rest)
        else:
            raise ValueError(tr("lavoro sconosciuto: {0}").format(job))
        if info is not None:
            (here / "info.json").write_text(json.dumps(info))
    except PdfError as exc:
        print(exc, file=sys.stderr)
        return 3                            # messaggio già adatto a chi legge
    except Exception as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0
