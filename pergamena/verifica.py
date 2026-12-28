"""Verifica delle firme digitali con il motore di P7MReader (vedi motore_firme.py).

Il motore si importa alla prima verifica: legge la Trusted List e richiede qualche secondo, quindi
`verify` va chiamata da un thread.
"""
from __future__ import annotations

import asyncio
import html
import logging
import threading
from dataclasses import dataclass

from .engine import PdfError
from .i18n import tr

log = logging.getLogger(__name__)
SIGNED = (".p7m", ".p7s", ".xml")
_LEVELS = {"ok": "ok", "warn": "warn", "error": "bad", "none": "warn"}
_MARKS = {"ok": "✓", "warn": "!", "error": "✕", "none": "–"}
_lock = threading.Lock()        # impostazioni e archivio di fiducia del motore sono globali
_updated = False


@dataclass
class Report:
    """Esito di un documento: `doc` è il RisultatoDoc del motore."""
    doc: object
    trust: str

    @property
    def signatures(self) -> list:
        return self.doc.firme

    @property
    def error(self) -> str:
        return self.doc.errore

    @property
    def level(self) -> str:
        return _LEVELS[self.doc.stato]

    @property
    def intact(self) -> bool:
        return bool(self.signatures) and all(f.integrita for f in self.signatures) and not self.error

    @property
    def summary(self) -> str:
        """Una frase per la barra in alto."""
        firme = self.signatures
        if self.error:
            return self.error
        if not firme:
            return tr("Questo documento non è firmato.")
        if any(f.integrita is False or f.mod_livello == "error" for f in firme):
            return tr("Almeno una firma non è valida: il documento può essere stato alterato.")
        names = ", ".join(dict.fromkeys(f.firmatario for f in firme if f.tipo == "Firma")) or firme[0].firmatario
        if self.level == "ok":
            return tr("Firmato da {0}: firme valide e attendibili.").format(names)
        if self.intact:
            return tr("Firmato da {0}. Il documento è integro, ma la firma ha un "
                      "problema: {1}").format(names, self.doc.esito)
        return tr("Firmato da {0}. {1}").format(names, self.doc.esito)


def level(signature) -> str:
    return _LEVELS[signature.stato]


def _engine():
    from . import motore_firme
    return motore_firme


def _ready(engine, trusted: list[str] | None, online: bool):
    """Prepara l'archivio di fiducia del motore. Da chiamare con _lock."""
    global _updated
    store = engine.ARCHIVIO
    engine.IMP["revoca"] = online
    changed = engine.IMP["radici_extra"] != list(trusted or [])
    engine.IMP["radici_extra"] = list(trusted or [])
    if online and not _updated:
        store.ricarica(scarica_tsl=True)
        _updated = store.tsl_meta.get("autenticita") == "ok"
    elif changed:
        store.ricarica()
    if online:
        store.__dict__.pop("scarica", None)
    else:
        store.scarica = lambda url: None
    return store


def chain(cert, others: list, trusted: list[str] | None = None) -> tuple[list, list]:
    """Radici attendibili e certificati intermedi utili per `cert`. Usa la rete."""
    with _lock:
        store = _ready(_engine(), trusted, True)
        return list(store.radici), [*store.intermedi, *store.completa_catena(cert, others)]


def verify(path: str, password: str = "", trusted: list[str] | None = None, online: bool = True) -> Report:
    """Controlla tutte le firme di un PDF, .p7m, .p7s o XML.

    Con `online` consulta la Trusted List aggiornata, OCSP/CRL e i certificati intermedi delle CA;
    senza, non apre nessuna connessione e usa l'ultima Trusted List salvata.
    """
    with _lock:
        engine = _engine()
        store = _ready(engine, trusted, online)
        token = engine.PASSWORD_PDF.set(password or "")
        try:
            doc = asyncio.run(engine.analizza_file(path))
        finally:
            engine.PASSWORD_PDF.reset(token)
        return Report(doc, store.tsl_descrizione)


def content(path: str) -> tuple[str, bytes]:
    """Nome e byte del documento chiuso in una busta .p7m, anche annidata."""
    engine = _engine()
    try:
        data = engine.leggi_contenuto_p7m(path)
    except OSError:
        raise
    except Exception as exc:
        log.info("busta non leggibile: %s", exc)
        raise PdfError(tr("Non riesco ad aprire la busta firmata: {0}").format(exc)) from exc
    return engine.nome_per_contenuto(path.replace("\\", "/").rsplit("/", 1)[-1], data), data


def enclosed(envelope: bytes) -> bytes:
    """Il documento chiuso nella busta più esterna."""
    engine = _engine()
    return engine.byte_ottetti(engine.carica_cms(envelope)["content"]["encap_content_info"]["content"])


def save_report(report: Report, path: str) -> None:
    """Rapporto da conservare: HTML, oppure testo se il nome finisce in .txt."""
    from .engine import atomic_write
    engine = _engine()
    text = engine.report_testuale(report.doc) if path.lower().endswith(".txt") else engine.html_rapporto([report.doc])
    atomic_write(path, text.encode("utf-8"))


def facts(sig) -> list[tuple[str, str]]:
    """Dati essenziali della firma, nell'ordine in cui servono."""
    engine = _engine()
    out = [(tr("Identificativo"), sig.identificativo), (tr("Organizzazione"), sig.organizzazione),
           (tr("Data"), engine.fmt_dt(sig.data_firma) if sig.data_firma else ""),
           (tr("Marca temporale"), engine.fmt_dt(sig.marca_temporale) if sig.marca_temporale else ""),
           (tr("Emesso da"), sig.emittente), (tr("Motivo"), sig.motivo), (tr("Luogo"), sig.luogo)]
    return [(k, v) for k, v in out if v]


def checks_html(items: list) -> str:
    """Elenco di controlli con simbolo e parola, così il colore non è mai l'unica informazione."""
    names = _engine().STATO_CONTROLLO
    return "".join(f"<p style='margin:0 0 6px'><b>{_MARKS[c.stato]} {html.escape(c.nome)}</b> ({names[c.stato]})<br>"
                   f"{html.escape(c.dettaglio)}</p>" for c in items)
