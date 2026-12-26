"""Firma digitale (certificato PKCS#12) e controllo delle firme, con pyHanko."""
from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field
from pathlib import Path

from .engine import PdfError, atomic_write

log = logging.getLogger(__name__)


@dataclass
class SignatureReport:
    field_name: str
    signer: str
    when: str
    intact: bool
    trusted: bool
    covers_all: bool
    allowed_changes: bool
    messages: list[str] = field(default_factory=list)

    @property
    def level(self) -> str:
        if not self.intact or not self.allowed_changes:
            return "bad"
        return "ok" if self.trusted else "warn"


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


def load_certs(paths: list[str]) -> list:
    from pyhanko.keys import load_cert_from_pemder
    out = []
    for p in paths:
        try:
            out.append(load_cert_from_pemder(p))
        except Exception:
            log.warning("certificato attendibile non leggibile: %s", p)
    return out


def verify(path: str, password: str = "", trusted: list[str] | None = None) -> list[SignatureReport]:
    """Controlla ogni firma. Nessun accesso alla rete: revoche e liste UE non sono verificate."""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.diff_analysis import ModificationLevel
    from pyhanko.sign.validation import validate_pdf_signature
    from pyhanko.sign.validation.status import SignatureCoverageLevel
    from pyhanko_certvalidator import ValidationContext

    out = []
    with Path(path).open("rb") as fh:
        reader = PdfFileReader(fh, strict=False)
        if reader.encrypted:
            reader.decrypt(password.encode())
        roots = load_certs(trusted or [])
        for sig in reader.embedded_regular_signatures:
            cert = sig.signer_cert
            name = cert.subject.native.get("common_name") if cert else None
            rep = SignatureReport(sig.field_name, str(name or "Sconosciuto"), "", False, False, False, False)
            try:
                st = validate_pdf_signature(sig, ValidationContext(trust_roots=roots, allow_fetching=False))
                rep.intact = st.intact and st.valid
                rep.trusted = bool(st.trusted) and bool(roots)
                rep.covers_all = st.coverage == SignatureCoverageLevel.ENTIRE_FILE
                rep.allowed_changes = (st.modification_level or ModificationLevel.OTHER) != ModificationLevel.OTHER
                if st.signer_reported_dt:
                    rep.when = st.signer_reported_dt.astimezone().strftime("%d/%m/%Y %H:%M")
            except Exception as exc:
                log.info("verifica di %s: %s", sig.field_name, exc)
                rep.messages.append(f"Controllo non completato: {type(exc).__name__}")
            if not rep.intact:
                rep.messages.append("Il contenuto firmato è stato alterato o la firma non è valida.")
            elif not rep.allowed_changes:
                rep.messages.append("Dopo la firma sono state fatte modifiche non consentite.")
            elif not rep.covers_all:
                rep.messages.append("Dopo la firma sono state aggiunte solo modifiche consentite "
                                    "(altre firme, moduli o commenti).")
            if rep.intact and not rep.trusted:
                rep.messages.append("Identità non verificata: il certificato non risale a una CA "
                                    "che hai indicato come attendibile.")
            out.append(rep)
    return out


