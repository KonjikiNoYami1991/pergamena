"""Firma digitale con certificato PKCS#12, con pyHanko. La verifica è in verifica.py."""
from __future__ import annotations

import io
import logging

from .engine import PdfError, atomic_write

log = logging.getLogger(__name__)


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


def sign_file(pdf_bytes: bytes, out_path: str, p12_path: str, p12_password: str, *,
              reason: str = "", location: str = "", page: int = 0,
              box: tuple[float, float, float, float] | None = None, pdf_password: str = "") -> str:
    """Firma i byte indicati e scrive il risultato. `box` è in coordinate PDF."""
    from pyhanko import stamp
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers

    try:
        signer = signers.SimpleSigner.load_pkcs12(p12_path, passphrase=p12_password.encode() or None)
    except Exception as exc:
        log.info("PKCS#12 non caricato: %s", type(exc).__name__)
        signer = None
    if signer is None:
        raise PdfError("Non riesco ad aprire il certificato: password errata oppure "
                       "file .p12/.pfx danneggiato.")
    try:
        writer = IncrementalPdfFileWriter(io.BytesIO(pdf_bytes), strict=False)
        if writer.prev.encrypted:
            writer.encrypt(pdf_password.encode())
            _allow_direct_encrypt(writer)
        taken = {name for name, _, _ in fields.enumerate_sig_fields(writer.prev)}
        name, n = "Firma1", 1
        while name in taken:
            n += 1
            name = f"Firma{n}"
        meta = signers.PdfSignatureMetadata(
            field_name=name, reason=reason or None, location=location or None,
            subfilter=fields.SigSeedSubFilter.PADES)
        spec = fields.SigFieldSpec(name, on_page=page, box=tuple(int(v) for v in box) if box else None)
        style = None
        if box:
            style = stamp.TextStampStyle(
                stamp_text="Firmato digitalmente da\n%(signer)s\n%(ts)s",
                timestamp_format="%d/%m/%Y %H:%M:%S", border_width=1, background_opacity=0)
        out = signers.PdfSigner(meta, signer=signer, stamp_style=style, new_field_spec=spec).sign_pdf(writer)
        data = out.getbuffer().tobytes() if hasattr(out, "getbuffer") else out.read()
    except PdfError:
        raise
    except Exception as exc:
        log.exception("firma fallita")
        raise PdfError(f"La firma non è riuscita: {exc}") from exc
    try:
        atomic_write(out_path, data)
    except OSError as exc:
        raise PdfError(f"Non riesco a scrivere {out_path}: {exc.strerror}") from exc
    return signer.subject_name
