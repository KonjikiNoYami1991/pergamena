"""Firma digitale di uno o più documenti: PDF firmato (PAdES) o busta .p7m (CAdES), con pyHanko.

La chiave sta in un file .p12 o .pfx. La verifica è in verifica.py. Tutto gira in un processo separato: le password
arrivano su stdin e non si scrivono mai su disco né nel registro.
"""
from __future__ import annotations

import asyncio
import base64
import io
import logging
import ssl
import tempfile
import urllib.request
from pathlib import Path

import pymupdf

from . import __version__
from .engine import PdfError, atomic_write
from .i18n import tr

log = logging.getLogger(__name__)
LIMIT = 20_000_000


class _Stay(urllib.request.HTTPRedirectHandler):
    """Una password non segue i rinvii verso un altro indirizzo."""
    def redirect_request(self, *args):
        return None


def post(url: str, body: bytes, headers: dict, timeout: int = 60) -> bytes:
    """Una sola richiesta, mai ripetuta."""
    import certifi
    context = ssl.create_default_context()
    context.load_verify_locations(certifi.where())
    request = urllib.request.Request(url, data=body, headers={"User-Agent": f"Pergamena/{__version__}", **headers})
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=context), _Stay())
    with opener.open(request, timeout=timeout) as answer:
        data = answer.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise OSError(tr("risposta troppo grande"))
    return data


def _allow_direct_encrypt(writer) -> None:
    """pyHanko 0.38 presume che /Encrypt sia un oggetto indiretto, MuPDF lo scrive diretto.

    Entrambe le forme sono valide: diamo al dizionario un numero che non esiste,
    così pyHanko lo riscrive com'è nel trailer.
    """
    from pyhanko.pdf_utils import generic
    enc = writer._encrypt
    if isinstance(enc, generic.DictionaryObject):
        class DirectEncrypt(generic.DictionaryObject):
            idnum = -1
        writer._encrypt = DirectEncrypt(dict(enc))


class Halt(PdfError):
    """Errore che ferma tutto il gruppo: per esempio la password del certificato sbagliata."""


def free_name(folder: Path, stem: str, suffix: str) -> Path:
    """Un nome che non sovrascrive niente."""
    out, n = folder / f"{stem}.{suffix}", 2
    while out.exists():
        out = folder / f"{stem} ({n}).{suffix}"
        n += 1
    return out


def _stamper(url: str, user: str = "", password: str = ""):
    """Chiede la marca temporale (RFC 3161). Al servizio arriva solo l'impronta, mai il documento."""
    from asn1crypto import tsp
    from pyhanko.sign.timestamps import TimeStamper

    headers = {"Content-Type": "application/timestamp-query"}
    if user:
        if not url.lower().startswith("https://"):
            raise Halt(tr("Il servizio di marca temporale chiede una password ma l'indirizzo non è https: "
                       "la password viaggerebbe in chiaro."))
        headers["Authorization"] = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

    class Service(TimeStamper):
        async def async_request_tsa_response(self, req):
            try:
                answer = await asyncio.to_thread(post, url, req.dump(), headers, 20)
                return tsp.TimeStampResp.load(answer)
            except (OSError, ValueError) as exc:
                raise PdfError(tr("Il servizio di marca temporale non risponde come previsto: "
                                  "{0}").format(exc)) from exc
    return Service()


class Local:
    """La firma si compone qui: fuori esce al massimo l'impronta. Il documento non lascia mai il computer."""
    def __init__(self, signer) -> None:
        self.signer = signer

    def close(self) -> None: ...

    def drop(self) -> None: ...

    async def pdf(self, data: bytes, look: dict, password: str, stamper) -> bytes:
        return await _pades(data, self.signer, look, password, stamper)

    async def p7m(self, data: bytes, stamper) -> bytes:
        out = await self.signer.async_sign_general_data(_wrapped(data), "sha256", detached=False, use_cades=True,
                                                        timestamper=stamper)
        return out.dump()


def _wrapped(data: bytes):
    from asn1crypto import cms, core
    return cms.ContentInfo({"content_type": "data", "content": core.OctetString(data)})


def _p12(job: dict, secret: dict) -> Local:
    from pyhanko.sign import signers
    try:
        signer = signers.SimpleSigner.load_pkcs12(job["p12"], passphrase=secret.get("pin", "").encode() or None)
    except Exception as exc:
        log.info("PKCS#12 non caricato: %s", type(exc).__name__)
        signer = None
    if signer is None:
        raise Halt(tr("Non riesco ad aprire il certificato: password errata oppure file .p12/.pfx danneggiato."))
    return Local(signer)


def _backend(job: dict, secret: dict):
    if job.get("kind", "p12") != "p12":
        raise Halt(tr("Pergamena firma solo con un certificato in un file .p12 o .pfx."))
    return _p12(job, secret)


def place(data: bytes, page: str | int, corner, password: str = "") -> tuple[int, tuple, tuple]:
    """Pagina e riquadro della firma: in coordinate PDF e come si vede a schermo, con l'origine in basso."""
    doc = pymupdf.open("pdf", data)
    if doc.needs_pass and not doc.authenticate(password):
        raise PdfError(tr("protetto da password: aprilo e firmalo da solo"))
    n = {"first": 0, "last": len(doc) - 1}.get(page, page)
    if not 0 <= n < len(doc):
        raise PdfError(tr("la pagina {0} non c'è").format(n + 1))
    if not corner:
        return n, (), ()
    p = doc[n]
    w, h = p.rect.width, p.rect.height
    bw, bh, m = min(200, w - 40), 62, 24
    x, y = w - m - bw if corner[0] else m, h - m - bh if corner[1] else m
    r = (pymupdf.Rect(x, y, x + bw, y + bh) * p.derotation_matrix * ~p.transformation_matrix).normalize()
    seen = (x, h - y - bh, x + bw, h - y)
    if not p.rotation:              # senza rotazione le due coincidono, a parte il ritaglio della pagina
        seen = tuple(r)
    return n, tuple(int(v) for v in r), tuple(round(v) for v in seen)


async def _pades(data: bytes, signer, look: dict, password: str, stamper) -> bytes:
    from pyhanko import stamp
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers
    writer = IncrementalPdfFileWriter(io.BytesIO(data), strict=False)
    if writer.prev.encrypted:
        writer.encrypt(password.encode())
        _allow_direct_encrypt(writer)
    taken = {name for name, _, _ in fields.enumerate_sig_fields(writer.prev)}
    name, n = "Firma1", 1
    while name in taken:
        n += 1
        name = f"Firma{n}"
    meta = signers.PdfSignatureMetadata(field_name=name, reason=look.get("reason") or None, md_algorithm="sha256",
                                        location=look.get("location") or None, subfilter=fields.SigSeedSubFilter.PADES)
    box, style = look.get("box"), None
    spec = fields.SigFieldSpec(name, on_page=look.get("page", 0), box=tuple(int(v) for v in box) if box else None)
    if box:
        back = {}
        if look.get("picture"):
            from pyhanko.pdf_utils import content, layout
            middle = layout.AxisAlignment.ALIGN_MID
            back = {"background": content.ImportedPdfPage(look["picture"]), "background_opacity": .4,
                    "background_layout": layout.SimpleBoxLayoutRule(x_align=middle, y_align=middle)}
        style = stamp.TextStampStyle(**{
            "stamp_text": tr("Firmato digitalmente da\n%(signer)s\n%(ts)s"),
            "timestamp_format": "%d/%m/%Y %H:%M:%S", "border_width": 1, "background_opacity": 0, **back})
    out = await signers.PdfSigner(meta, signer=signer, timestamper=stamper, stamp_style=style,
                                  new_field_spec=spec).async_sign_pdf(writer)
    return out.getbuffer().tobytes() if hasattr(out, "getbuffer") else out.read()


async def _lasting(data: bytes, password: str, stamper, trusted: list[str]) -> bytes:
    """PAdES a lungo termine: dentro il PDF certificati, OCSP e CRL, poi una marca temporale su tutto."""
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.signers import PdfTimeStamper
    from pyhanko.sign.validation.dss import async_add_validation_info
    from pyhanko_certvalidator import ValidationContext

    from . import verifica
    reader = PdfFileReader(io.BytesIO(data), strict=False)
    if reader.encrypted:
        reader.decrypt(password.encode())
    sig = reader.embedded_regular_signatures[-1]
    roots, others = await asyncio.to_thread(verifica.chain, sig.signer_cert, list(sig.other_embedded_certs), trusted)

    contexts = [ValidationContext(trust_roots=roots, other_certs=others, allow_fetching=True,
                                  revocation_mode="hard-fail") for _ in range(2)]
    try:
        out = await async_add_validation_info(sig, contexts[0])
        out.seek(0)
        writer = IncrementalPdfFileWriter(out, strict=False)
        if writer.prev.encrypted:
            writer.encrypt(password.encode())
            _allow_direct_encrypt(writer)
        done = await PdfTimeStamper(stamper).async_timestamp_pdf(writer, "sha256", validation_context=contexts[1])
        done.seek(0)
        return done.read()
    finally:
        for context in contexts:
            await context.aclose()


def _check(data: bytes, out: bytes, fmt: str, password: str) -> str:
    """Prima di salvare: il documento è quello di partenza e la firma regge. Restituisce chi ha firmato."""
    from . import verifica
    with tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / ("esito.pdf" if fmt == "pdf" else "esito.p7m")
        path.write_bytes(out)
        same = out.startswith(data) if fmt == "pdf" else verifica.enclosed(out) == data
        report = verifica.verify(str(path), password, online=False)
    mine = [f for f in report.signatures if f.tipo == "Firma"]
    if not same or not mine or not mine[-1].integrita:
        raise PdfError(tr("il risultato non corrisponde al documento di partenza: non l'ho salvato"))
    return mine[-1].firmatario


def _plain(exc: Exception) -> str:
    text = str(exc) or type(exc).__name__
    return text[:300]


async def _run(job: dict, secret: dict, emit) -> int:
    files, fmt, bad = job["files"], job["format"], 0
    stamper = _stamper(job["tsa"], job.get("tsa_user", ""), secret.get("tsa", "")) if job.get("tsa") else None
    backend = await asyncio.to_thread(_backend, job, secret)

    async def one(n: int) -> None:
        nonlocal bad
        item = files[n]
        source, password = Path(item["src"]), secret.get("pdfs", {}).get(item["src"], "")
        try:
            data = source.read_bytes()
            note = ""
            if fmt == "pdf":
                page, box, seen = place(data, job.get("page", 0), job.get("corner"), password)
                look = {"page": page, "box": box, "seen": seen, "picture": job.get("picture", ""),
                        "reason": job.get("reason", ""), "location": job.get("location", "")}
                out = await backend.pdf(data, look, password, stamper)
            else:
                out = await backend.p7m(data, stamper)
            who = await asyncio.to_thread(_check, data, out, fmt, password)
            if fmt == "pdf" and job.get("ltv") and stamper:
                try:
                    out = await _lasting(out, password, stamper, job.get("trusted", []))
                except Exception as exc:
                    log.info("dati di convalida non aggiunti: %s", type(exc).__name__)
                    note = tr("firmato, ma senza i dati per la validità a lungo termine: {0}").format(_plain(exc))
            if item.get("out"):
                target = Path(item["out"])
            elif fmt == "pdf":
                target = free_name(Path(job["folder"]), f"{source.stem}_firmato", "pdf")
            else:
                target = free_name(Path(job["folder"]), source.name, "p7m")
            atomic_write(str(target), out)
        except Halt:
            raise
        except Exception as exc:
            if not isinstance(exc, (PdfError, OSError)):
                log.warning("firma fallita: %s", type(exc).__name__)
            backend.drop()
            bad += 1
            emit({"n": n, "error": getattr(exc, "strerror", None) or _plain(exc)})
            return
        emit({"n": n, "out": str(target), "who": who, "note": note})

    try:
        for n in range(len(files)):
            await one(n)
    finally:
        await asyncio.to_thread(backend.close)
    return bad


def run(job: dict, secret: dict, emit) -> int:
    """Firma i file di `job` e chiama `emit` per ognuno. Restituisce quanti non sono riusciti.

    `job` descrive tutto tranne i segreti: `format` (pdf, p7m), `files`
    ([{"src", "out"}]; senza `out` si usa `folder`), l'aspetto (`page`, `corner`, `picture`, `reason`, `location`),
    `tsa`, `tsa_user`, `ltv`. `secret`: `pin`, `otp`, `tsa`, `password` e `pdfs` (file: password).
    Solleva Halt se bisogna fermarsi.
    """
    return asyncio.run(_run(job, secret, emit))


def sign_file(source: str, out: str, p12: str, password: str, *, pdf_password: str = "", tsa_password: str = "",
              fmt: str = "pdf", **more) -> str:
    """Firma un solo file con un .p12, in questo processo. Restituisce chi ha firmato."""
    said: list[dict] = []
    run({"kind": "p12", "p12": p12, "format": fmt, "files": [{"src": source, "out": out}], **more},
        {"pin": password, "pdfs": {source: pdf_password}, "tsa": tsa_password}, said.append)
    if "error" in said[0]:
        raise PdfError(tr("La firma non è riuscita: {0}").format(said[0]['error']))
    return said[0]["who"]
