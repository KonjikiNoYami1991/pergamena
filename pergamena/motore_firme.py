# File generato da packaging/importa_motore.py: non modificare a mano.
"""Motore di verifica delle firme digitali (PAdES, CAdES, XAdES) di P7MReader 3.3.3.

Origine: https://github.com/KonjikiNoYami1991/p7mreader, licenza GNU GPL v3.0.
Differenze: niente interfaccia grafica, testi solo in italiano, impostazioni e cache fornite da Pergamena,
password per i PDF cifrati. Regole ed esiti sono gli stessi. Importarlo legge la Trusted List: farlo in un thread.
"""
# ruff: noqa
from __future__ import annotations

import os
import sys
import re
import io
import ssl
import csv
import json
import html
import logging
import warnings
import math
import time
import base64
import hashlib
import asyncio
import zipfile
import shutil
import tarfile
import tempfile
import datetime
import threading
import contextvars
import subprocess
import traceback
import weakref
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from . import __version__
from .paths import ASSETS, config_dir

# cryptography 51 depreca DSA e pyhanko importa il modulo all'avvio: l'avviso non riguarda l'utente (le rare firme DSA
# si verificano ancora). Solo questo avviso, per messaggio: gli altri restano visibili.
warnings.filterwarnings("ignore", message="DSA is deprecated")
from asn1crypto import cms, x509, pem, tsp
from asn1crypto import core as asn1core
from asn1crypto.core import Void
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko_certvalidator import CertificateValidator, ValidationContext
from pyhanko_certvalidator.errors import PathValidationError

try:
    from pyhanko.sign.validation import async_validate_pdf_signature
except ImportError:
    async_validate_pdf_signature = None
try:
    from pyhanko.sign.validation import validate_pdf_signature
except ImportError:
    validate_pdf_signature = None
try:
    from pyhanko.sign.validation import async_validate_pdf_timestamp
except ImportError:
    async_validate_pdf_timestamp = None

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    from cryptography.exceptions import InvalidSignature
    HAS_CRYPTO = True
except ImportError:
    HAS_CRYPTO = False

try:
    from lxml import etree
except ImportError:
    etree = None

for _nome_log in ("pyhanko", "pyhanko_certvalidator"):      # gli esiti li gestisce il programma: niente traceback sul log
    logging.getLogger(_nome_log).setLevel(logging.CRITICAL)

APP_NAME = "Pergamena"
APP_VERSION = __version__
VERSIONE_MOTORE = "3.3.3"
ESTENSIONI_VERIFICA = ('.p7m', '.p7s', '.pdf', '.xml')
ESTENSIONI_ESTRAI = ('.p7m',)
MAX_ANNIDAMENTO = 6
OID_TIMESTAMP_TOKEN = '1.2.840.113549.1.9.16.2.14'
OID_COUNTER_SIGNATURE = '1.2.840.113549.1.9.6'


# ============================================================ IMPOSTAZIONI (di Pergamena: verifica.py)
def cartella_config() -> str:
    percorso = config_dir() / "firme"
    percorso.mkdir(parents=True, exist_ok=True)
    return str(percorso)


IMP = {
    "revoca": True,                # controllo OCSP/CRL (soft-fail)
    "valida_data_firma": True,     # se il certificato e' scaduto, valida alla data di firma dichiarata
    "estrai_annidati": True,       # scarta le buste p7m annidate
    "radici_extra": [],            # percorsi di certificati CA aggiuntivi
    "convalida_rigorosa": False,   # esito "Verificato" solo con convalida ETSI TOTAL-PASSED
}
PASSWORD_PDF = contextvars.ContextVar("PASSWORD_PDF", default="")
LINGUA = "it"


def T(testo: str, **valori) -> str:
    """Testo dell'interfaccia nella lingua in uso; i {segnaposto} si riempiono con valori."""
    from .i18n import tr
    testo = tr(testo)
    return testo.format(**valori) if valori else testo


# ============================================================ UTILITA'
_EST_BUSTA = ('.p7m', '.p7s')
_RE_SEGNO_COPIA = re.compile(r'\s*(?:[\(\[]\s*(\d+)\s*[\)\]]|-\s*cop(?:ia|y))\s*$', re.IGNORECASE)
_RE_ESTENSIONE = re.compile(r'\.[A-Za-z0-9]{1,8}$')


def _estensione_vera(s: str) -> bool:
    m = _RE_ESTENSIONE.search(s)
    return bool(m) and any(c.isalpha() for c in m.group(0))


def _togli_segni_copia(s: str) -> str:
    """Toglie dalla coda i segni di copia ripetuti: " (1)", "(1) (2)", "[1]", " - Copia", " - Copia (3)".
    Un numero di 4+ cifre resta, a meno che non venga dopo un'estensione: "Bilancio (2024)" e' un nome legittimo."""
    while True:
        s = s.rstrip(' .')
        m = _RE_SEGNO_COPIA.search(s)
        if not m or not s[:m.start()].rstrip(' .'):
            return s
        if m.group(1) and len(m.group(1)) > 3 and not _estensione_vera(s[:m.start()].rstrip(' .')):
            return s
        s = s[:m.start()]


def pulisci_nome_file_globale(filename: str) -> str:
    """"doc.pdf (1) (1).p7m", "doc.pdf.p7m (2)", "doc (3).pdf - Copia.p7m.p7m" -> "doc.pdf"."""
    nome = filename.strip()
    while True:
        nome = _togli_segni_copia(nome)
        base, ext = os.path.splitext(nome)
        if ext.lower() in _EST_BUSTA and base:
            nome = base
            continue
        break
    if nome.lower() in _EST_BUSTA:
        return T("documento")
    while _estensione_vera(nome):
        base, ext = os.path.splitext(nome)
        pulita = _togli_segni_copia(base)
        if not pulita:
            break
        if pulita.lower().endswith(ext.lower()):     # "doc.pdf (1).pdf" -> "doc.pdf"
            nome = pulita
            continue
        nome = pulita + ext
        break
    return nome or T("documento")


def tipo_documento(nome: str) -> str:
    """Estensione significativa di un file, ignorando i segni di copia in coda: "x.p7m (1)" -> ".p7m"."""
    n = nome.strip().rstrip(' .')
    while True:
        m = _RE_SEGNO_COPIA.search(n)
        if not m or not n[:m.start()]:
            break
        n = n[:m.start()].rstrip(' .')
    return os.path.splitext(n)[1].lower()


# estensioni che possono eseguire codice: prima di aprirle si chiede conferma (stesso elenco di PostaReader)
ESTENSIONI_PERICOLOSE = {
    '.exe', '.bat', '.cmd', '.com', '.scr', '.pif', '.msi', '.dll', '.cpl', '.lnk',
    '.js', '.jse', '.vbs', '.vbe', '.wsf', '.wsh', '.ps1', '.hta', '.jar', '.reg',
    '.url', '.website', '.chm', '.msc', '.xll', '.jnlp', '.appref-ms', '.application', '.settingcontent-ms', '.gadget',
    '.msp', '.mst', '.msix', '.msixbundle', '.appx', '.appxbundle', '.appinstaller', '.scf', '.library-ms', '.search-ms',
    '.psm1', '.psd1', '.ps1xml', '.ws', '.wsc', '.sct', '.inf', '.iso', '.img', '.vhd', '.vhdx',
    '.docm', '.dotm', '.xlsm', '.xltm', '.xlam', '.pptm', '.ppam', '.ade', '.adp', '.mde', '.accde',   # Office con macro
    '.sh', '.bash', '.zsh', '.run', '.bin', '.appimage', '.desktop', '.deb', '.rpm', '.py', '.pyw', '.pl',  # Linux
    '.app', '.command', '.tool', '.pkg', '.mpkg', '.dmg', '.workflow', '.scpt', '.applescript', '.terminal',  # macOS
}


def e_pericoloso(nome: str) -> bool:
    """Vale il nome con cui il file viene aperto: Windows ignora punti e spazi finali."""
    return os.path.splitext(nome.rstrip(' .').lower())[1] in ESTENSIONI_PERICOLOSE


def supportato(nome: str, estensioni=ESTENSIONI_VERIFICA) -> bool:
    return tipo_documento(nome) in estensioni


def _sembra_der(dati: bytes) -> bool:
    """SEQUENCE DER/BER con lunghezza in forma lunga o indefinita: e' l'inizio di una busta CMS."""
    return len(dati) > 1 and dati[0] == 0x30 and dati[1] >= 0x80


def sniff_contenuto(dati: bytes) -> Tuple[str, str]:
    if _sembra_der(dati):
        return "Busta P7M", ".p7m"
    if b'%PDF-' in dati[:1024]:
        return "PDF", ".pdf"
    testa = dati[:300].lstrip(b'\xef\xbb\xbf \r\n\t')
    minuscolo = testa[:15].lower()
    if minuscolo.startswith((b'<!doctype html', b'<html')):
        return "HTML", ".html"
    if testa.startswith(b'<'):
        return "XML", ".xml"
    if dati[:3] == b'\xff\xd8\xff':
        return "JPEG", ".jpg"
    if dati[:8] == b'\x89PNG\r\n\x1a\n':
        return "PNG", ".png"
    if dati[:4] in (b'II*\x00', b'MM\x00*'):
        return "TIFF", ".tif"
    if dati[:6] in (b'GIF87a', b'GIF89a'):
        return "GIF", ".gif"
    if dati[:5] == b'{\\rtf':
        return "RTF", ".rtf"
    if dati[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        return "Office 97-2003", ".doc"
    if dati[:6] == b'7z\xbc\xaf\x27\x1c':
        return "7-Zip", ".7z"
    if dati[:4] == b'Rar!':
        return "RAR", ".rar"
    if dati[:2] == b'PK':
        try:
            with zipfile.ZipFile(io.BytesIO(dati)) as z:
                nomi = set(z.namelist())
                if 'word/document.xml' in nomi:
                    return "Word", ".docx"
                if 'xl/workbook.xml' in nomi:
                    return "Excel", ".xlsx"
                if 'ppt/presentation.xml' in nomi:
                    return "PowerPoint", ".pptx"
                if 'mimetype' in nomi:
                    tipo = z.read('mimetype')
                    for chiave, risultato in ((b'opendocument.text', ("ODF Testo", ".odt")),
                                              (b'opendocument.spreadsheet', ("ODF Foglio", ".ods")),
                                              (b'opendocument.presentation', ("ODF Presentazione", ".odp"))):
                        if chiave in tipo:
                            return risultato
        except Exception:
            pass
        return "ZIP", ".zip"
    return "File", ""


_EST_DI_TIPO = {"PDF": {".pdf"}, "JPEG": {".jpg", ".jpeg", ".jpe", ".jfif"}, "PNG": {".png"}, "TIFF": {".tif", ".tiff"},
                "GIF": {".gif"}, "RTF": {".rtf", ".doc"}}


def nome_per_contenuto(filename: str, dati: bytes) -> str:
    """Nome pulito con l'estensione giusta per il contenuto: "Determina n.123.p7m" con un PDF -> "Determina n.123.pdf"."""
    nome = pulisci_nome_file_globale(filename)
    tipo, ext_reale = sniff_contenuto(dati)
    ext = os.path.splitext(nome)[1].lower() if _estensione_vera(nome) else ""
    if ext_reale and ((tipo in _EST_DI_TIPO and ext not in _EST_DI_TIPO[tipo]) or not ext):
        nome += ext_reale
    return nome


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for blocco in iter(lambda: f.read(1 << 20), b''):
            h.update(blocco)
    return h.hexdigest()


def fmt_size(n: int) -> str:
    n = float(n or 0)
    for unita in ("B", "KB", "MB", "GB"):
        if n < 1024 or unita == "GB":
            return f"{n:.0f} {unita}" if unita == "B" else f"{n:.1f} {unita}"
        n /= 1024
    return "-"


def dt_locale(dt):
    if dt is None:
        return None
    try:
        return dt.astimezone()
    except Exception:
        return dt


FORMATO_DATA = "%d/%m/%Y" if LINGUA == "it" else "%Y-%m-%d"


def fmt_data(dt) -> str:
    d = dt_locale(dt)
    return d.strftime(FORMATO_DATA) if d else T("N/D")


def fmt_ora(dt) -> str:
    d = dt_locale(dt)
    if not d:
        return T("N/D")
    off = d.strftime("%z")
    sfx = f" (UTC{off[:3]}:{off[3:]})" if off else ""
    return d.strftime("%H:%M:%S") + sfx


def fmt_dt(dt) -> str:
    return f"{fmt_data(dt)} {fmt_ora(dt)}" if dt else T("N/D")


def tronca(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n - 1] + "…"


def parse_pdf_date(s) -> Optional[datetime.datetime]:
    """Converte una data PDF (D:YYYYMMDDHHmmSS+HH'mm') in datetime consapevole del fuso."""
    if not s:
        return None
    s = str(s).strip()
    if s.startswith("D:"):
        s = s[2:]
    m = re.match(r"(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?(?:(Z)|([+\-])(\d{2})(?:'?(\d{2})'?)?)?", s)
    if not m:
        return None
    try:
        anno, mese, giorno, ore, minuti, sec = [int(x) if x else d for x, d in
                                                  zip(m.groups()[:6], (0, 1, 1, 0, 0, 0))]
        dt = datetime.datetime(anno, mese, giorno, ore, minuti, sec)
        if m.group(7):
            return dt.replace(tzinfo=datetime.timezone.utc)
        if m.group(8):
            delta = datetime.timedelta(hours=int(m.group(9)), minutes=int(m.group(10) or 0))
            return dt.replace(tzinfo=datetime.timezone(delta if m.group(8) == '+' else -delta))
        return dt.astimezone()          # fuso assente: si assume quello locale
    except Exception:
        return None


def parse_iso(s) -> Optional[datetime.datetime]:
    if not s:
        return None
    try:
        s2 = str(s).strip().replace('Z', '+00:00')
        s2 = re.sub(r'\.(\d+)', lambda m: '.' + (m.group(1) + '000000')[:6], s2)
        dt = datetime.datetime.fromisoformat(s2)
        return dt if dt.tzinfo else dt.replace(tzinfo=datetime.timezone.utc)
    except Exception:
        return None


def apri_con_sistema(path: str) -> bool:
    try:
        if sys.platform == "win32":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


def mostra_in_cartella(path: str):
    try:
        if sys.platform == "win32":
            subprocess.Popen(["explorer", f"/select,{os.path.normpath(path)}"])
        else:
            apri_con_sistema(os.path.dirname(path))
    except Exception:
        pass


def _get(nome_obj, chiave: str) -> str:
    try:
        v = nome_obj.native.get(chiave)
        if isinstance(v, (list, tuple)):
            v = ", ".join(str(x) for x in v)
        return str(v) if v else ""
    except Exception:
        return ""


# ============================================================ MODELLO DATI
ORDINE_STATO = {"ok": 0, "none": 1, "warn": 2, "error": 3}


@dataclass
class Controllo:
    nome: str
    stato: str                        # ok / warn / error / none (solo informativo)
    dettaglio: str = ""
    codice: str = ""                   # identificativo interno (indipendente dalla lingua): tl, qualificazione...
    valore: str = ""                   # dato strutturato (per "qualificazione": QESig, QESeal, AdESigQC... come in ETSI TS 119 172-4)


@dataclass
class FirmaInfo:
    tipo: str = "Firma"               # codice interno (Firma / Controfirma / Marca temporale del documento): si traduce in vista
    formato: str = ""
    livello: int = 0
    firmatario: str = T("Sconosciuto")
    identificativo: str = ""
    organizzazione: str = ""
    emittente: str = ""
    seriale: str = ""
    data_firma: Optional[datetime.datetime] = None
    fonte_data: str = ""
    data_pdf_m: Optional[datetime.datetime] = None
    marca_temporale: Optional[datetime.datetime] = None
    marca_valida: Optional[bool] = None
    marca_tsa: str = ""
    valido_dal: Optional[datetime.datetime] = None
    valido_al: Optional[datetime.datetime] = None
    algo_hash: str = ""
    algo_firma: str = ""
    integrita: Optional[bool] = None
    integrita_msg: str = ""
    stato: str = "none"
    esito: str = ""
    note: List[str] = field(default_factory=list)
    controlli: List[Controllo] = field(default_factory=list)
    cert_der: Optional[bytes] = None
    campo: str = ""
    motivo: str = ""
    luogo: str = ""
    contatto: str = ""
    modifiche: str = ""
    mod_livello: str = ""
    valore_firma: Optional[bytes] = None   # valore crittografico della firma: la identifica nel rapporto ETSI
    # convalida secondo il Regolamento eIDAS (art. 32 / 32 bis / 40) ed ETSI EN 319 102-1 / TS 119 172-4
    articolo: str = ""                 # "32", "32 bis", "40", "40 bis", "26" (avanzata), "" (non applicabile)
    requisiti: List[Controllo] = field(default_factory=list)
    conclusione: str = ""              # esito dei requisiti eIDAS, in una frase
    conclusione_stato: str = "none"    # ok / warn / error
    indicazione: str = ""              # TOTAL-PASSED / TOTAL-FAILED / INDETERMINATE (ETSI EN 319 102-1)
    sotto_indicazione: str = ""        # es. HASH_FAILURE, TRY_LATER, NO_CERTIFICATE_CHAIN_FOUND
    qualifica: str = ""                # QESig, AdESigQC, ... (anche indeterminateQESig, notAdESbutQC... come in DSS)
    pseudonimo: str = ""               # pseudonimo indicato nel certificato (art. 32, par. 1, lett. e)


@dataclass
class RisultatoDoc:
    percorso: str
    nome: str = ""
    formato: str = "?"
    dimensione: int = 0
    sha256: str = ""
    firme: List[FirmaInfo] = field(default_factory=list)
    stato: str = "none"
    esito: str = ""
    errore: str = ""
    nome_contenuto: str = ""
    tipo_contenuto: str = ""
    livelli: int = 0
    fattura: Optional[dict] = None
    durata: float = 0.0
    verificato: bool = True
    note: List[str] = field(default_factory=list)
    estr_esito: str = ""              # ok / duplicato / permessi / errore
    estr_dettaglio: str = ""          # percorso di destinazione o messaggio di errore
    originale_eliminato: bool = False

    def finalizza(self):
        if self.errore:
            self.stato, self.esito = "error", self.errore
        elif not self.firme:
            self.stato, self.esito = "none", T("Nessuna firma digitale presente")
        elif not self.verificato:
            self.stato, self.esito = "none", T("Verifica non eseguita (solo estrazione)")
        else:
            peggiore = max(self.firme, key=lambda f: ORDINE_STATO.get(f.stato, 0))
            self.stato, self.esito = peggiore.stato, peggiore.esito


ETICHETTA = {"ok": T("Verificato"), "warn": T("Attenzione"), "error": T("Non valido"), "none": T("Senza firma")}
ETICHETTA_ESTRAZIONE = {"ok": T("Estratto"), "duplicato": T("Già presente"), "permessi": T("Permessi negati"),
                        "errore": T("Fallito"), "": "—"}


# come lo dice un lettore di schermo (al posto dei simboli colorati)
STATO_CONTROLLO = {"ok": T("superato"), "warn": T("attenzione"), "error": T("non superato"), "none": T("informativo")}


def etichetta_doc(r: RisultatoDoc) -> str:
    return T("Non verificato") if (r.stato == "none" and r.firme) else ETICHETTA[r.stato]


def etichetta_firma(f: FirmaInfo) -> str:
    return T("Non verificata") if f.stato == "none" else ETICHETTA[f.stato]


# ============================================================ ARCHIVIO DI FIDUCIA
# Trusted List italiana (AgID, eIDAS): l'elenco ufficiale dei prestatori qualificati e' la fonte giusta per le radici
# delle firme. Si riscarica a ogni avvio (se c'e' connessione) e si tiene in cache; offline si usa l'ultima copia
# scaricata, altrimenti il TSL-IT.xml distribuito accanto al programma o incluso nell'exe.
# Ogni copia si accetta solo se la sua firma XAdES e' integra; il firmatario si confronta con i certificati che la
# Commissione europea pubblica per l'Italia nella List of Trusted Lists (LOTL): cosi' una lista contraffatta non passa.
URL_TSL = "https://eidas.agid.gov.it/TL/TSL-IT.xml"
URL_LOTL = "https://ec.europa.eu/tools/lotl/eu-lotl.xml"
_TSL_TIPI_TSA = {"TSA", "TSA/QTST", "TSA/TSS-QC", "TSA/TSS-AdESQCandQES"}
_TSL_TIPI_FIDUCIA = {"CA/QC", "CA/PKC"} | _TSL_TIPI_TSA
# stati in cui il servizio e' attivo: "granted" con eIDAS (dal 1/7/2016), i vecchi stati della direttiva 1999/93 prima
_STATI_ATTIVI = {"granted", "recognisedatnationallevel", "undersupervision", "accredited", "supervisionincessation"}
_INIZIO_EIDAS = datetime.datetime(2016, 7, 1, tzinfo=datetime.timezone.utc)
_DATA_MINIMA = datetime.datetime(1900, 1, 1, tzinfo=datetime.timezone.utc)
STATI_TL = {"granted": T("qualificato"), "withdrawn": T("ritirato"), "accredited": T("accreditato"),
            "undersupervision": T("sotto vigilanza"), "supervisionincessation": T("vigilanza in cessazione"),
            "supervisionceased": T("vigilanza cessata"), "supervisionrevoked": T("vigilanza revocata"),
            "accreditationceased": T("accreditamento cessato"), "accreditationrevoked": T("accreditamento revocato"),
            "recognisedatnationallevel": T("riconosciuto a livello nazionale"),
            "deprecatedatnationallevel": T("dismesso a livello nazionale")}


def _percorso_cache_tsl() -> str:
    return os.path.join(cartella_config(), "TSL-IT.xml")


def _percorsi_tsl_distribuita() -> List[str]:
    return [str(ASSETS / "TSL-IT.xml")]


def _tag_locale(tag) -> str:
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ""


def _figlio_tl(el, nome):
    if el is None:
        return None
    return next((c for c in el if _tag_locale(c.tag) == nome), None)


def _figli_tl(el, nome) -> list:
    return [c for c in el if _tag_locale(c.tag) == nome] if el is not None else []


def _testo_tl(el) -> str:
    return (el.text or "").strip() if el is not None else ""


def _ultimo_pezzo(uri: str) -> str:
    return uri.strip().rstrip("/#").rsplit("/", 1)[-1]


def _primo_nome(el) -> str:
    """Primo <Name> di un elemento multilingue, preferendo la lingua dell'interfaccia."""
    nomi = _figli_tl(el, "Name")
    for c in nomi:
        if c.get("{http://www.w3.org/XML/1998/namespace}lang", "") == LINGUA:
            return _testo_tl(c)
    return _testo_tl(nomi[0]) if nomi else ""


def _impronta_chiave(c) -> str:
    return hashlib.sha256(c['tbs_certificate']['subject_public_key_info'].dump()).hexdigest()


def _identificativi_chiave(c) -> set:
    """SKI dichiarato e SHA-1 della chiave pubblica (RFC 5280, metodo 1): quello che compare negli AKI dei figli."""
    out = set()
    for f in (lambda: c.key_identifier, lambda: c.public_key.sha1):
        try:
            v = f()
            if v:
                out.add(bytes(v))
        except Exception:
            pass
    return out


@dataclass
class IstanzaServizio:
    """Uno stato del servizio nel tempo (ServiceInformation o ServiceHistoryInstance)."""
    inizio: Optional[datetime.datetime]
    stato: str
    tipo: str
    ambito: set = field(default_factory=set)                 # AdditionalServiceInformation: ForeSignatures, ForeSeals...
    qualificazioni: list = field(default_factory=list)       # [(qualificatori, CriteriaList)]


@dataclass
class ServizioTSL:
    tipo: str
    nome: str
    tsp: str
    certificati: list
    ski: set
    chiavi: set
    storia: List[IstanzaServizio]                            # dalla piu' recente

    def istanza_a(self, quando) -> Optional[IstanzaServizio]:
        """Lo stato in vigore a una certa data (None se il servizio non era ancora in lista)."""
        if quando is None:
            return self.storia[0] if self.storia else None
        if quando.tzinfo is None:
            quando = quando.replace(tzinfo=datetime.timezone.utc)
        return next((i for i in self.storia if (i.inizio or _DATA_MINIMA) <= quando), None)

    @property
    def nome_breve(self) -> str:
        m = re.search(r'(?:^|,)\s*CN=([^,]+)', self.nome)
        return (m.group(1) if m else self.nome).strip() or self.tsp


def _leggi_istanza(nodo):
    tipo = _testo_tl(_figlio_tl(nodo, "ServiceTypeIdentifier")).split("/Svctype/")[-1]
    ist = IstanzaServizio(inizio=parse_iso(_testo_tl(_figlio_tl(nodo, "StatusStartingTime"))),
                          stato=_ultimo_pezzo(_testo_tl(_figlio_tl(nodo, "ServiceStatus"))), tipo=tipo)
    certificati, ski = [], set()
    sdi = _figlio_tl(nodo, "ServiceDigitalIdentity")
    for e in (sdi.iter() if sdi is not None else []):
        nome = _tag_locale(e.tag)
        try:
            if nome == "X509Certificate" and e.text:
                certificati.append(x509.Certificate.load(base64.b64decode("".join(e.text.split()))))
            elif nome == "X509SKI" and e.text:
                ski.add(base64.b64decode("".join(e.text.split())))
        except Exception:
            pass
    est = _figlio_tl(nodo, "ServiceInformationExtensions")
    for e in (est.iter() if est is not None else []):
        nome = _tag_locale(e.tag)
        if nome == "AdditionalServiceInformation":
            uri = _testo_tl(_figlio_tl(e, "URI"))
            if uri:
                ist.ambito.add(_ultimo_pezzo(uri))
        elif nome == "QualificationElement":
            qualificatori = {_ultimo_pezzo(q.get("uri", "")) for q in e.iter() if _tag_locale(q.tag) == "Qualifier" and q.get("uri")}
            ist.qualificazioni.append((qualificatori, _figlio_tl(e, "CriteriaList")))
    return tipo, _primo_nome(_figlio_tl(nodo, "ServiceName")), certificati, ski, ist


def leggi_tsl(dati: bytes):
    """Servizi della Trusted List con tutto lo storico, piu' i metadati della lista.
    Solleva un'eccezione se il file non e' una Trusted List con certificati (download troncato, pagina di errore...)."""
    radice = ET.fromstring(dati)
    if _tag_locale(radice.tag) != "TrustServiceStatusList":
        raise ValueError("non e' una Trusted List")
    schema = _figlio_tl(radice, "SchemeInformation")
    meta = {"numero": _testo_tl(_figlio_tl(schema, "TSLSequenceNumber")),
            "emessa": parse_iso(_testo_tl(_figlio_tl(schema, "ListIssueDateTime"))),
            "prossima": parse_iso(_testo_tl(_figlio_tl(_figlio_tl(schema, "NextUpdate"), "dateTime")))}
    servizi = []
    for prestatore in radice.iter():
        if _tag_locale(prestatore.tag) != "TrustServiceProvider":
            continue
        nome_tsp = _primo_nome(_figlio_tl(_figlio_tl(prestatore, "TSPInformation"), "TSPName"))
        for srv in _figli_tl(_figlio_tl(prestatore, "TSPServices"), "TSPService"):
            info = _figlio_tl(srv, "ServiceInformation")
            if info is None:
                continue
            tipo, nome, certificati, ski, ist = _leggi_istanza(info)
            storia = [ist]
            for h in _figli_tl(_figlio_tl(srv, "ServiceHistory"), "ServiceHistoryInstance"):
                _t, _n, c2, s2, ist2 = _leggi_istanza(h)
                certificati += c2
                ski |= s2
                storia.append(ist2)
            storia.sort(key=lambda i: i.inizio or _DATA_MINIMA, reverse=True)
            chiavi = set()
            for c in certificati:
                ski |= _identificativi_chiave(c)
                chiavi.add(_impronta_chiave(c))
            servizi.append(ServizioTSL(tipo, nome, nome_tsp, certificati, ski, chiavi, storia))
    if not any(s.certificati for s in servizi):
        raise ValueError("Trusted List senza certificati")
    return servizi, meta


def _firma_lista_xml(dati: bytes):
    """Verifica la firma XAdES enveloped di una Trusted List o della LOTL. -> (esito, messaggio, certificato firmatario)"""
    if etree is None or not HAS_CRYPTO:
        return None, T("librerie lxml/cryptography non disponibili"), None
    radice = etree.fromstring(dati, _parser_xml())
    firma = next((c for c in radice if isinstance(c.tag, str) and c.tag == _DS + "Signature"), None)
    if firma is None:
        return False, T("la lista non è firmata"), None
    cert = None
    for e in firma.iter(_DS + "X509Certificate"):
        try:
            cert = x509.Certificate.load(base64.b64decode("".join((e.text or "").split())))
            break
        except Exception:
            continue
    if cert is None:
        return None, T("certificato del firmatario assente"), None
    esito, msg, copre = verifica_xmldsig(firma, radice, dati, cert)
    if esito and not copre:
        return False, T("la firma non copre l'intera lista"), cert
    return esito, msg, cert


# Raccolte di certificati delle principali distribuzioni (Debian/Ubuntu, Fedora/RHEL, openSUSE, Arch, Alpine) e macOS
FILE_CA_SISTEMA = ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
                   "/etc/ssl/ca-bundle.pem", "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem",
                   "/etc/ca-certificates/extracted/tls-ca-bundle.pem", "/etc/ssl/cert.pem")


def contesto_ssl() -> ssl.SSLContext:
    """HTTPS verificato ovunque: certificati di sistema + quelli di certifi. Negli eseguibili per macOS e Linux
    l'OpenSSL incluso non sa dove il sistema tiene i suoi: senza certifi ogni connessione HTTPS fallirebbe."""
    ctx = ssl.create_default_context()
    try:
        import certifi
        ctx.load_verify_locations(certifi.where())
    except Exception:
        pass
    if sys.platform != "win32":
        for f in FILE_CA_SISTEMA:
            if os.path.isfile(f):
                try:
                    ctx.load_verify_locations(f)
                except Exception:
                    pass
                break
    return ctx


_CTX_SSL: List[ssl.SSLContext] = []            # creato al primo uso: serve a ogni certificato intermedio da scaricare


def _scarica_url(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={'User-Agent': f'{APP_NAME}/{APP_VERSION}'})
    if not _CTX_SSL:
        _CTX_SSL.append(contesto_ssl())
    with urllib.request.urlopen(req, timeout=timeout, context=_CTX_SSL[0]) as r:
        return r.read(50 * 1024 * 1024)


def _scrivi_atomico(percorso: str, dati: bytes):
    try:
        os.makedirs(os.path.dirname(percorso), exist_ok=True)
        with open(percorso + ".tmp", "wb") as f:
            f.write(dati)
        os.replace(percorso + ".tmp", percorso)
    except Exception:
        pass


def certificati_lotl_italia(dati: bytes) -> set:
    """Impronte SHA-256 dei certificati con cui AgID puo' firmare la Trusted List, secondo la LOTL della Commissione."""
    radice = ET.fromstring(dati)
    out = set()
    for ptr in radice.iter():
        if _tag_locale(ptr.tag) != "OtherTSLPointer":
            continue
        territorio = next((_testo_tl(e) for e in ptr.iter() if _tag_locale(e.tag) == "SchemeTerritory"), "")
        if territorio != "IT":
            continue
        for e in ptr.iter():
            if _tag_locale(e.tag) == "X509Certificate" and e.text:
                try:
                    out.add(hashlib.sha256(base64.b64decode("".join(e.text.split()))).hexdigest())
                except Exception:
                    pass
    return out


def carica_lotl(online: bool) -> Optional[set]:
    """Certificati dei firmatari della lista italiana secondo la LOTL UE (scaricata o in cache); None se non disponibile."""
    cache = os.path.join(cartella_config(), "eu-lotl.xml")
    fonti = []
    if online:
        try:
            fonti.append(("rete", _scarica_url(URL_LOTL)))
        except Exception:
            pass
    try:
        with open(cache, "rb") as f:
            fonti.append(("cache", f.read()))
    except Exception:
        pass
    for origine, dati in fonti:
        try:
            if _firma_lista_xml(dati)[0] is False:      # LOTL alterata: si ignora
                continue
            certificati = certificati_lotl_italia(dati)
            if not certificati:
                continue
            if origine == "rete":
                _scrivi_atomico(cache, dati)
            return certificati
        except Exception:
            continue
    return None


def autenticita_tsl(dati: bytes, firmatari_lotl: Optional[set]) -> Tuple[str, str]:
    """-> (codice, descrizione). codice: ok / non_autenticata (LOTL assente o firma non verificabile) /
    firmatario_ignoto (firma integra ma firmatario non nella LOTL) / alterata (firma non valida)."""
    try:
        esito, msg, firmatario = _firma_lista_xml(dati)
    except Exception as e:
        esito, msg, firmatario = None, type(e).__name__, None
    if esito is False:
        return "alterata", T("firma della lista NON valida: {msg}", msg=msg)
    if esito is None or firmatario is None:
        return "non_autenticata", T("firma della lista non verificabile ({msg})", msg=msg)
    chi = _get(firmatario.subject, 'common_name') or _get(firmatario.subject, 'organization_name')
    if firmatari_lotl is None:
        return "non_autenticata", T("firma integra di «{chi}», non confrontata con la LOTL UE (non disponibile)", chi=chi)
    if hashlib.sha256(firmatario.dump()).hexdigest() in firmatari_lotl:
        return "ok", T("firma verificata: «{chi}», autorizzato dalla LOTL della Commissione UE", chi=chi)
    return "firmatario_ignoto", T("firma integra ma il firmatario «{chi}» non è tra quelli indicati dalla LOTL UE", chi=chi)


def _descrivi_tsl(meta: dict, origine: str) -> str:
    testo = T("Trusted List AgID n. {numero} del {data}", numero=meta.get("numero") or "?",
              data=fmt_data(meta["emessa"]) if meta.get("emessa") else "?")
    prossima = meta.get("prossima")
    if prossima and prossima < datetime.datetime.now(datetime.timezone.utc):
        testo += " · " + T("SCADUTA il {data}", data=fmt_data(prossima))
    return f"{testo} ({origine})"


def carica_tsl(online: bool):
    """Scarica la Trusted List AgID (e aggiorna la cache); senza rete, o con online=False, usa la cache
    o la copia distribuita. -> (servizi, metadati, descrizione breve, dettaglio sull'autenticita')"""
    cache = _percorso_cache_tsl()
    firmatari = carica_lotl(online)
    rifiuti = []
    if online:
        try:
            dati = _scarica_url(URL_TSL)
            servizi, meta = leggi_tsl(dati)
            codice, autenticita = autenticita_tsl(dati, firmatari)
            if codice in ("ok", "non_autenticata"):
                _scrivi_atomico(cache, dati)
                meta["autenticita"] = codice
                return servizi, meta, _descrivi_tsl(meta, T("aggiornata online")), autenticita
            rifiuti.append(T("copia scaricata scartata: {motivo}", motivo=autenticita))
        except Exception:
            pass
    motivo = T("rete non disponibile") if online else T("aggiornamento online in corso")
    for percorso, origine in [(cache, T("copia in cache"))] + [(p, T("copia distribuita")) for p in _percorsi_tsl_distribuita()]:
        try:
            with open(percorso, "rb") as f:
                dati = f.read()
            servizi, meta = leggi_tsl(dati)
            codice, autenticita = autenticita_tsl(dati, firmatari)
            if codice == "alterata":                   # una copia locale manomessa non si usa mai
                rifiuti.append(f"{origine}: {autenticita}")
                continue
            meta["autenticita"] = codice
            return servizi, meta, _descrivi_tsl(meta, f"{origine}, {motivo}"), "\n".join([autenticita] + rifiuti)
        except Exception:
            continue
    return [], {}, T("Trusted List AgID non disponibile (nessuna rete e nessuna copia locale valida)"), "\n".join(rifiuti)


# secondi in cui si riusa un esito che la rete assente puo' aver peggiorato (server muto, certificato non scaricato): basta a
# non ripetere le attese su mille file dello stesso firmatario, ma quando la rete torna la verifica si rifa' davvero
DURATA_ESITI_PROVVISORI = 30


class ArchivioFiducia:
    """Radici attendibili: Trusted List AgID (eIDAS) + archivio di sistema + CA aggiunte dall'utente."""

    def __init__(self):
        self.lock = threading.Lock()
        self.radici: List[x509.Certificate] = []
        self.intermedi: List[x509.Certificate] = []
        self.hash_radici = set()
        self.servizi: List[ServizioTSL] = []
        self.per_chiave, self.per_ski = {}, {}         # indici dei servizi della Trusted List
        self.tsl_meta = {}
        self.tsl_descrizione = ""
        self.tsl_dettaglio = ""
        self._tsl_letta = None
        self._di_sistema = None
        self.cache_http = {}
        self.cache_validazione = {}
        self._lock_chiavi = weakref.WeakKeyDictionary()
        self.ricarica()

    def lock_chiave(self, chiave):
        """Un lock asincrono per certificato: lo stesso firmatario su mille file si valida una volta sola."""
        # per ciclo asyncio (chiave debole): un lock legato a un ciclo chiuso non deve mai finire in uno nuovo
        with self.lock:                  # Verifica ed Estrazione possono lavorare insieme, ognuna nel suo thread
            locks = self._lock_chiavi.setdefault(asyncio.get_running_loop(), {})
            if chiave not in locks:
                locks[chiave] = asyncio.Lock()
            return locks[chiave]

    @staticmethod
    def _carica_file(percorso: str) -> List[x509.Certificate]:
        with open(percorso, 'rb') as f:
            dati = f.read()
        if b'-----BEGIN' in dati:     # PEM, anche con commenti in testa
            return [x509.Certificate.load(der) for _, _, der in pem.unarmor(dati, multiple=True)]
        return [x509.Certificate.load(dati)]

    def _radici_di_sistema(self) -> List[x509.Certificate]:
        """CA attendibili fuori da Windows: portachiavi di macOS, raccolta della distribuzione Linux, in mancanza certifi."""
        radici = []
        if sys.platform == "darwin":
            for portachiavi in ("/System/Library/Keychains/SystemRootCertificates.keychain", "/Library/Keychains/System.keychain"):
                try:
                    r = subprocess.run(["/usr/bin/security", "find-certificate", "-a", "-p", portachiavi],
                                       capture_output=True, timeout=20)
                    if r.returncode == 0 and r.stdout:
                        radici.extend(x509.Certificate.load(der) for _, _, der in pem.unarmor(r.stdout, multiple=True))
                except Exception:
                    pass
        else:
            for f in FILE_CA_SISTEMA:
                if os.path.isfile(f):
                    try:
                        trovate = self._carica_file(f)
                    except Exception:
                        continue
                    if trovate:
                        radici.extend(trovate)
                        break
        if not radici:
            try:
                import certifi
                radici.extend(self._carica_file(certifi.where()))
            except Exception:
                pass
        return radici

    def ricarica(self, scarica_tsl: bool = False):
        """Ricostruisce l'archivio. La Trusted List si scarica solo con scarica_tsl (all'avvio, in sottofondo);
        altrimenti si riusa quella gia' letta o la copia locale, cosi' l'interfaccia non aspetta la rete."""
        radici, intermedi = [], []
        if scarica_tsl or self._tsl_letta is None:
            self._tsl_letta = carica_tsl(online=scarica_tsl)
        servizi, meta, descrizione, dettaglio = self._tsl_letta
        per_chiave, per_ski = {}, {}
        for s in servizi:
            if s.tipo in _TSL_TIPI_FIDUCIA:
                radici.extend(s.certificati)
            for k in s.chiavi:
                per_chiave.setdefault(k, []).append(s)
            for k in s.ski:
                per_ski.setdefault(k, []).append(s)
        if sys.platform == "win32":
            for store, dest in (("ROOT", radici), ("CA", intermedi)):
                try:
                    for cert_bytes, encoding, _trust in ssl.enum_certificates(store):
                        if encoding == "x509_asn":
                            try:
                                dest.append(x509.Certificate.load(cert_bytes))
                            except Exception:
                                pass
                except Exception:
                    pass
        else:
            if self._di_sistema is None:        # una volta per avvio: ricarica() si chiama anche dall'interfaccia
                self._di_sistema = self._radici_di_sistema()
            radici.extend(self._di_sistema)
        for p in IMP["radici_extra"]:
            try:
                radici.extend(self._carica_file(p))
            except Exception:
                pass
        visti, finali = set(), []
        for c in radici:
            h = hashlib.sha256(c.dump()).hexdigest()
            if h not in visti:
                visti.add(h)
                finali.append(c)
        with self.lock:
            self.radici, self.intermedi = finali, intermedi
            self.hash_radici = visti
            self.servizi, self.per_chiave, self.per_ski = servizi, per_chiave, per_ski
            self.tsl_meta, self.tsl_descrizione, self.tsl_dettaglio = meta, descrizione, dettaglio
            self.cache_validazione.clear()

    def _servizi_di(self, c) -> List[ServizioTSL]:
        out = list(self.per_chiave.get(_impronta_chiave(c), []))
        for k in _identificativi_chiave(c):
            out += [s for s in self.per_ski.get(k, []) if s not in out]
        return out

    def trova_servizi(self, cert, extra, includi_se_stesso=False) -> Tuple[List[ServizioTSL], Optional[x509.Certificate]]:
        """Servizi della Trusted List che hanno emesso il certificato: si risale la catena e si confronta la chiave
        (impronta della chiave pubblica o SKI/AKI), cosi' anche un certificato CA rinnovato viene riconosciuto.
        includi_se_stesso: per le TSA, il cui certificato puo' essere direttamente l'identita' del servizio."""
        pool = list(extra) + self.intermedi + self.radici
        if includi_se_stesso:
            trovati = self._servizi_di(cert)
            if trovati:
                return trovati, cert
        corrente = cert
        for _ in range(8):
            emittente = self._cerca_emittente(corrente, pool)
            try:
                aki = corrente.authority_key_identifier
            except Exception:
                aki = None
            if aki and bytes(aki) in self.per_ski:
                return list(self.per_ski[bytes(aki)]), emittente
            if emittente is None:
                return [], None
            trovati = self._servizi_di(emittente)
            if trovati:
                return trovati, emittente
            if emittente.issuer == emittente.subject:
                return [], None
            corrente = emittente
        return [], None

    def scarica(self, url: str) -> Optional[bytes]:
        dati, scade = self.cache_http.get(url, (None, 0))
        if dati is not None or time.monotonic() < scade:
            return dati
        dati = None
        if url.lower().startswith(("http://", "https://")):
            try:
                dati = _scarica_url(url, timeout=6)
            except Exception:
                dati = None
        self.cache_http[url] = (dati, time.monotonic() + DURATA_ESITI_PROVVISORI)
        return dati

    @staticmethod
    def _cerca_emittente(cert, pool):
        aki = None
        try:
            aki = cert.authority_key_identifier
        except Exception:
            pass
        for c in pool:
            try:
                if c.subject != cert.issuer and c.subject.dump() != cert.issuer.dump():
                    continue
                if aki and c.key_identifier and aki != c.key_identifier:
                    continue
                return c
            except Exception:
                continue
        return None

    def completa_catena(self, cert, extra_certs) -> List[x509.Certificate]:
        """Risale la catena usando busta, archivio di sistema e AIA. Restituisce i certificati utili."""
        trovati = list(extra_certs)
        corrente = cert
        for _ in range(6):
            if corrente.issuer == corrente.subject:
                break
            emittente = self._cerca_emittente(corrente, trovati + self.intermedi + self.radici)
            if emittente is not None:
                corrente = emittente
                continue
            nuovo = None
            try:
                aia = corrente.authority_information_access_value
            except Exception:
                aia = None
            for ad in (aia or []):
                try:
                    if ad['access_method'].native != 'ca_issuers':
                        continue
                    dati = self.scarica(ad['access_location'].native)
                    if not dati:
                        continue
                    try:
                        nuovo = x509.Certificate.load(dati)
                    except Exception:
                        sd = cms.ContentInfo.load(dati)['content']
                        cand = [c.chosen for c in sd['certificates'] if c.name == 'certificate']
                        nuovo = self._cerca_emittente(corrente, cand)
                    if nuovo is not None:
                        break
                except Exception:
                    continue
            if nuovo is None:
                break
            trovati.append(nuovo)
            corrente = nuovo
        return trovati

    def radice_catena(self, cert, extra):
        corrente = cert
        for _ in range(8):
            if corrente.issuer == corrente.subject:
                return corrente
            nxt = self._cerca_emittente(corrente, list(extra) + self.intermedi + self.radici)
            if nxt is None:
                return None
            corrente = nxt
        return None



# ============================================================ MOTORE: CMS / CERTIFICATI
def carica_cms(raw: bytes, consenti_b64: bool = False):
    if raw[:1] != b'\x30':
        try:
            testa = raw.lstrip()
            if testa.startswith(b'-----BEGIN'):
                _, _, raw = pem.unarmor(testa)
            elif consenti_b64:
                raw = base64.b64decode(b''.join(raw.split()), validate=True)
        except Exception:
            pass
    return cms.ContentInfo.load(raw)


def e_busta_cms(raw: bytes):
    try:
        info = carica_cms(raw, raw.lstrip()[:1] == b'M')       # le buste base64 iniziano sempre per "M"
        return info if info['content_type'].native == 'signed_data' else None
    except Exception:
        return None


def byte_ottetti(v) -> bytes:
    """Byte di un OCTET STRING, anche costruito o a lunghezza indefinita."""
    try:
        return v.__bytes__()
    except Exception:
        return v.contents


def certificati_da_sd(sd) -> List[x509.Certificate]:
    try:
        campo = sd['certificates']
        if isinstance(campo, Void):
            return []
        return [c.chosen for c in campo if c.name == 'certificate']
    except Exception:
        return []


def _stessi_nomi(a, b) -> bool:
    try:
        return a == b or a.dump() == b.dump()
    except Exception:
        return False


def trova_cert_signer(signer_info, certs):
    try:
        sid = signer_info['sid']
        if sid.name == 'issuer_and_serial_number':
            emittente = sid.chosen['issuer']
            seriale = sid.chosen['serial_number'].native
            for c in certs:
                if c.serial_number == seriale and _stessi_nomi(c.issuer, emittente):
                    return c
            for c in certs:
                if c.serial_number == seriale:
                    return c
        elif sid.name == 'subject_key_identifier':
            ski = sid.chosen.native
            for c in certs:
                if c.key_identifier == ski:
                    return c
    except Exception:
        pass
    return None


def gen_time_da_eci(eci):
    try:
        return tsp.TSTInfo.load(byte_ottetti(eci['content']))['gen_time'].native
    except Exception:
        return None


def estrai_tempi(signer_info):
    """(signing_time dichiarato, gen_time della marca temporale)"""
    st = marca = None
    try:
        sa = signer_info['signed_attrs']
        if not isinstance(sa, Void):
            for a in sa:
                if a['type'].native == 'signing_time':
                    st = a['values'][0].native
                    break
    except Exception:
        pass
    try:
        ua = signer_info['unsigned_attrs']
        if not isinstance(ua, Void):
            for a in ua:
                if a['type'].dotted == OID_TIMESTAMP_TOKEN:
                    tok = a['values'][0]
                    marca = gen_time_da_eci(tok['content']['encap_content_info'])
                    break
    except Exception:
        pass
    return st, marca


def controfirme(signer_info):
    out = []
    try:
        ua = signer_info['unsigned_attrs']
        if not isinstance(ua, Void):
            for a in ua:
                if a['type'].dotted == OID_COUNTER_SIGNATURE:
                    out.extend(list(a['values']))
    except Exception:
        pass
    return out


def algoritmi(signer_info) -> Tuple[str, str]:
    h = s = ""
    try:
        h = signer_info['digest_algorithm']['algorithm'].native
    except Exception:
        pass
    try:
        s = signer_info['signature_algorithm'].signature_algo
    except Exception:
        try:
            s = signer_info['signature_algorithm']['algorithm'].native
        except Exception:
            pass
    return str(h), str(s)


_HASH_CLASSI = ({'sha1': hashes.SHA1, 'sha224': hashes.SHA224, 'sha256': hashes.SHA256, 'sha384': hashes.SHA384,
                 'sha512': hashes.SHA512, 'sha3_224': hashes.SHA3_224, 'sha3_256': hashes.SHA3_256,
                 'sha3_384': hashes.SHA3_384, 'sha3_512': hashes.SHA3_512} if HAS_CRYPTO else {})


def _verifica_firma_grezza(chiave, firma: bytes, dati: bytes, sig_algo, classe_hash):
    tipo = sig_algo.signature_algo
    try:
        classe_h = _HASH_CLASSI.get(sig_algo.hash_algo, classe_hash)
    except Exception:
        classe_h = classe_hash
    if tipo == 'rsassa_pkcs1v15':
        chiave.verify(firma, dati, padding.PKCS1v15(), classe_h())
    elif tipo == 'rsassa_pss':
        p = sig_algo['parameters']
        h_pss = _HASH_CLASSI.get(p['hash_algorithm']['algorithm'].native, classe_h)
        h_mgf = _HASH_CLASSI.get(p['mask_gen_algorithm']['parameters']['algorithm'].native, h_pss)
        chiave.verify(firma, dati, padding.PSS(mgf=padding.MGF1(h_mgf()), salt_length=p['salt_length'].native), h_pss())
    elif tipo == 'ecdsa':
        chiave.verify(firma, dati, ec.ECDSA(classe_h()))
    elif tipo == 'dsa':
        chiave.verify(firma, dati, classe_h())
    elif tipo in ('ed25519', 'ed448'):
        chiave.verify(firma, dati)
    else:
        raise NotImplementedError(tipo)


def verifica_integrita(signer_info, cert, payload: Optional[bytes]) -> Tuple[Optional[bool], str]:
    """Controlla digest del contenuto e firma. (True/False/None, messaggio)"""
    if not HAS_CRYPTO:
        return None, T("libreria 'cryptography' non disponibile")
    if payload is None:
        return None, T("firma detached: documento originale non disponibile")
    try:
        algo = signer_info['digest_algorithm']['algorithm'].native
        classe_hash = _HASH_CLASSI.get(algo)
        if classe_hash is None:
            return None, T("algoritmo di digest '{algo}' non supportato", algo=algo)
        sa = signer_info['signed_attrs']
        if isinstance(sa, Void):
            candidati = [payload]
        else:
            md = None
            for a in sa:
                if a['type'].native == 'message_digest':
                    md = a['values'][0].native
                    break
            if md is None:
                return False, T("attributo message-digest mancante")
            if hashlib.new(algo, payload).digest() != md:
                return False, T("l'impronta del contenuto non corrisponde: documento alterato dopo la firma")
            # prima la codifica originale (alcuni software non ordinano il SET), poi quella DER canonica
            candidati = [b'\x31' + sa.dump()[1:]]
            canonica = b'\x31' + sa.dump(force=True)[1:]
            if canonica != candidati[0]:
                candidati.append(canonica)
        firma = signer_info['signature'].native
        chiave = serialization.load_der_public_key(cert['tbs_certificate']['subject_public_key_info'].dump())
        for dati in candidati:
            try:
                _verifica_firma_grezza(chiave, firma, dati, signer_info['signature_algorithm'], classe_hash)
                return True, T("impronta e firma crittografica verificate: documento integro")
            except InvalidSignature:
                continue
        return False, T("firma crittografica non valida: documento alterato o firma corrotta")
    except NotImplementedError as e:
        return None, T("algoritmo di firma '{algo}' non supportato", algo=e)
    except Exception as e:
        return None, T("verifica non eseguibile ({errore})", errore=type(e).__name__)


def verifica_legame_certificato(signer_info, cert) -> Controllo:
    """Attributo ESS signing-certificate: lega la firma proprio a quel certificato."""
    nome = T("Legame firma-certificato")
    try:
        sa = signer_info['signed_attrs']
        if not isinstance(sa, Void):
            for a in sa:
                t = a['type'].native
                if t in ('signing_certificate', 'signing_certificate_v2'):
                    primo = a['values'][0]['certs'][0]
                    algo = 'sha1' if t == 'signing_certificate' else primo['hash_algorithm']['algorithm'].native
                    if hashlib.new(algo, cert.dump()).digest() == primo['cert_hash'].native:
                        return Controllo(nome, "ok", T("l'attributo signing-certificate corrisponde al certificato usato"))
                    return Controllo(nome, "error", T("l'attributo signing-certificate indica un certificato diverso da quello usato"))
    except Exception as e:
        return Controllo(nome, "none", T("attributo non leggibile ({errore})", errore=type(e).__name__))
    return Controllo(nome, "none", T("attributo signing-certificate assente"))


def token_marca(signer_info):
    try:
        ua = signer_info['unsigned_attrs']
        if not isinstance(ua, Void):
            for a in ua:
                if a['type'].dotted == OID_TIMESTAMP_TOKEN:
                    return a['values'][0]
    except Exception:
        pass
    return None


async def verifica_marca(token, dati_marcati: Optional[bytes]) -> Tuple[Optional[bool], Optional[datetime.datetime], str, str]:
    """Verifica una marca RFC 3161: impronta dei dati marcati, firma del token, certificato TSA (e se e' qualificata).
    -> (valida, istante, TSA, spiegazione)"""
    quando, tsa = None, ""
    try:
        sd = token['content']
        eci = sd['encap_content_info']
        contenuto = byte_ottetti(eci['content'])
        info = tsp.TSTInfo.load(contenuto)
        quando = info['gen_time'].native
        imprint = info['message_imprint']
        algo = imprint['hash_algorithm']['algorithm'].native
        if dati_marcati is not None and hashlib.new(algo, dati_marcati).digest() != imprint['hashed_message'].native:
            return False, quando, tsa, T("l'impronta della marca non corrisponde alla firma: marca non valida")
        si = sd['signer_infos'][0]
        certs = certificati_da_sd(sd)
        cert = trova_cert_signer(si, certs)
        if cert is None:
            return None, quando, tsa, T("certificato della TSA non incluso nella marca")
        tsa = _get(cert.subject, 'common_name') or _get(cert.subject, 'organization_name')
        integra, msg = verifica_integrita(si, cert, contenuto)
        if integra is False:
            return False, quando, tsa, T("firma della marca non valida ({msg})", msg=msg)
        if integra is None:
            return None, quando, tsa, T("firma della marca non verificabile ({msg})", msg=msg)
        controlli = await valida_certificato(cert, certs, quando, tsa=True)
        peggiore = next((c for c in controlli if c.stato == "error"), None)
        if peggiore is not None:
            return False, quando, tsa, T("certificato TSA non attendibile: {motivo}", motivo=peggiore.dettaglio)
        if not any(c.nome == T("Catena di fiducia") and c.stato == "ok" for c in controlli):
            # senza una catena fino a una radice attendibile chiunque potrebbe scrivere la data che vuole: niente data certa
            motivo = next((c.dettaglio for c in controlli if c.stato == "warn"), T("sconosciuto"))
            return None, quando, tsa, T("certificato TSA non attendibile: {motivo}", motivo=motivo)
        if any(c.codice == "qualificazione" and c.stato == "ok" for c in controlli):
            return True, quando, tsa, T("marca temporale qualificata eIDAS emessa da {tsa} il {data}", tsa=tsa or "TSA", data=fmt_dt(quando))
        return True, quando, tsa, T("marca valida emessa da {tsa} il {data}", tsa=tsa or "TSA", data=fmt_dt(quando))
    except Exception as e:
        return None, quando, tsa, T("marca non verificabile ({errore})", errore=type(e).__name__)


def popola_da_cert(fi: FirmaInfo, cert: x509.Certificate):
    fi.cert_der = cert.dump()
    cn = _get(cert.subject, 'common_name')
    nome = " ".join(x for x in (_get(cert.subject, 'given_name'), _get(cert.subject, 'surname')) if x)
    fi.organizzazione = _get(cert.subject, 'organization_name')
    fi.firmatario = cn or nome or fi.organizzazione or T("Sconosciuto")
    fi.identificativo = _get(cert.subject, 'serial_number')
    fi.emittente = _get(cert.issuer, 'common_name') or _get(cert.issuer, 'organization_name')
    fi.seriale = format(cert.serial_number, 'X')
    try:
        fi.valido_dal = cert['tbs_certificate']['validity']['not_before'].native
        fi.valido_al = cert['tbs_certificate']['validity']['not_after'].native
    except Exception:
        pass


# ---- qualificazione eIDAS (ETSI EN 319 412-5 per i QcStatements, ETSI TS 119 612 / 119 615 per la Trusted List)
OID_QC_STATEMENTS = '1.3.6.1.5.5.7.1.3'
_QC_COMPLIANCE, _QC_SSCD, _QC_TYPE = '0.4.0.1862.1.1', '0.4.0.1862.1.4', '0.4.0.1862.1.6'
_QC_TIPI = {'0.4.0.1862.1.6.1': 'esign', '0.4.0.1862.1.6.2': 'eseal', '0.4.0.1862.1.6.3': 'web'}
# policy dei certificati qualificati: EN 319 411-2 (qcp-n, qcp-l, qcp-n-qscd, qcp-l-qscd, qcp-w) e TS 101 456 (QCP+, QCP)
_POLICY_QC = {'0.4.0.194112.1.0': ('esign', False), '0.4.0.194112.1.1': ('eseal', False),
              '0.4.0.194112.1.2': ('esign', True), '0.4.0.194112.1.3': ('eseal', True),
              '0.4.0.194112.1.4': ('web', False), '0.4.0.1456.1.1': ('', True), '0.4.0.1456.1.2': ('', False)}
_AMBITO_TIPO = {"ForeSignatures": "esign", "ForeSeals": "eseal", "ForWebSiteAuthentication": "web"}
_KU_TL = {"digitalSignature": "digital_signature", "nonRepudiation": "non_repudiation", "keyEncipherment": "key_encipherment",
          "dataEncipherment": "data_encipherment", "keyAgreement": "key_agreement", "keyCertSign": "key_cert_sign",
          "crlSign": "crl_sign", "encipherOnly": "encipher_only", "decipherOnly": "decipher_only"}


class _QcStatement(asn1core.Sequence):
    _fields = [('statement_id', asn1core.ObjectIdentifier), ('statement_info', asn1core.Any, {'optional': True})]


class _QcStatements(asn1core.SequenceOf):
    _child_spec = _QcStatement


class _ListaOid(asn1core.SequenceOf):
    _child_spec = asn1core.ObjectIdentifier


def info_qc(cert) -> dict:
    """Cosa dichiara il certificato: qualificato, su QSCD, per firma/sigillo/web, policy e usi della chiave."""
    out = {"qc": False, "qscd": False, "tipi": set(), "policy": set(), "ku": set()}
    try:
        for ext in cert['tbs_certificate']['extensions']:
            if ext['extn_id'].dotted != OID_QC_STATEMENTS:
                continue
            for st in _QcStatements.load(ext['extn_value'].contents):
                oid = st['statement_id'].dotted
                if oid == _QC_COMPLIANCE:
                    out["qc"] = True
                elif oid == _QC_SSCD:
                    out["qscd"] = True
                elif oid == _QC_TYPE and not isinstance(st['statement_info'], Void):
                    out["tipi"] |= {_QC_TIPI.get(t.dotted, "") for t in _ListaOid.load(st['statement_info'].dump())}
    except Exception:
        pass
    try:
        for p in (cert.certificate_policies_value or []):
            oid = p['policy_identifier'].dotted
            out["policy"].add(oid)
            if oid in _POLICY_QC:
                tipo, qscd = _POLICY_QC[oid]
                out["qc"] = True
                out["qscd"] = out["qscd"] or qscd
                if tipo:
                    out["tipi"].add(tipo)
    except Exception:
        pass
    try:
        ku = cert.key_usage_value
        out["ku"] = set(ku.native) if ku is not None else set()
    except Exception:
        pass
    out["tipi"].discard("")
    return out


def _criteri_soddisfatti(criteri, info: dict) -> bool:
    """CriteriaList di una QualificationElement (TS 119 612, 5.5.9.2): KeyUsage, PolicySet e liste annidate.
    Un criterio che non si sa valutare conta come non soddisfatto: meglio non applicare un qualificatore che sbagliarlo."""
    if criteri is None:
        return True
    esiti = []
    for c in criteri:
        nome = _tag_locale(c.tag)
        if nome in ("Description", ""):
            continue
        if nome == "KeyUsage":
            esiti.append(all((_KU_TL.get(b.get("name", ""), "?") in info["ku"]) == (_testo_tl(b).lower() == "true")
                             for b in c if _tag_locale(b.tag) == "KeyUsageBit"))
        elif nome == "PolicySet":
            oid = {_testo_tl(i).replace("urn:oid:", "") for i in c.iter() if _tag_locale(i.tag) == "Identifier"}
            esiti.append(bool(oid) and oid <= info["policy"])
        elif nome == "CriteriaList":
            esiti.append(_criteri_soddisfatti(c, info))
        else:
            esiti.append(False)
    modo = criteri.get("assert", "all")
    if modo == "atLeastOne":
        return any(esiti)
    if modo == "none":
        return not any(esiti)
    return all(esiti)


def controllo_qualificazione(cert, servizi: List[ServizioTSL], quando, tsa=False) -> Controllo:
    """Qualificazione eIDAS alla data della firma (o della marca): QES, sigillo qualificato, AdES/QC, non qualificata."""
    nome, data = T("Qualificazione eIDAS"), fmt_data(quando)

    def esito(stato, testo, valore=""):
        return Controllo(nome, stato, testo, "qualificazione", valore)

    def attivi(tipi):
        return [(s, i) for s in servizi if s.tipo in tipi and (i := s.istanza_a(quando)) is not None and i.stato in _STATI_ATTIVI]

    if tsa:
        if attivi({"TSA/QTST"}):
            return esito("ok", T("servizio di marca temporale qualificato (TSA/QTST) attivo al {data}", data=data), "QTST")
        return esito("none", T("marca temporale non qualificata secondo la Trusted List"), "TST")
    info = info_qc(cert)
    if not any(s.tipo == "CA/QC" for s in servizi):
        if info["qc"]:
            return esito("warn", T("il certificato si dichiara qualificato, ma il certificatore non è tra i servizi "
                                   "qualificati della Trusted List"), "UnknownQC")
        return esito("none", T("certificato non qualificato: firma elettronica avanzata"), "AdES")
    servizio = attivi({"CA/QC"})
    if not servizio:
        return esito("warn", T("al {data} il servizio qualificato del certificatore non era attivo: "
                               "la firma non è qualificata", data=data), "AdES")
    _s, ist = servizio[0]
    qc, qscd, tipi, remota = info["qc"], info["qscd"], set(info["tipi"]), False
    for qualificatori, criteri in ist.qualificazioni:
        if not _criteri_soddisfatti(criteri, info):
            continue
        if "NotQualified" in qualificatori:
            qc = False
        if "QCStatement" in qualificatori:
            qc = True
        if qualificatori & {"QCWithSSCD", "QCWithQSCD"}:
            qscd = True
        if "QCQSCDManagedOnBehalf" in qualificatori:
            qscd = remota = True
        if qualificatori & {"QCNoSSCD", "QCNoQSCD"}:
            qscd = False
        for q, t in (("QCForESig", "esign"), ("QCForESeal", "eseal"), ("QCForWSA", "web")):
            if q in qualificatori:
                tipi = {t}
    ambito = {_AMBITO_TIPO[a] for a in ist.ambito if a in _AMBITO_TIPO}
    if not tipi:                       # tipo non dichiarato: lo dice il campo d'azione del servizio (prima di eIDAS: firma)
        tipi = ambito if len(ambito) == 1 else ({"esign"} if not ambito else set())
    elif ambito and not tipi & ambito:
        qc = False                     # il servizio non e' qualificato per quel tipo di certificato
    if not qc:
        if info["qc"]:
            return esito("warn", T("la Trusted List non conferma la qualificazione dichiarata dal certificato"), "UnknownQC")
        return esito("none", T("certificato non qualificato secondo la Trusted List"), "AdES")
    dispositivo = T("dispositivo qualificato gestito dal prestatore (firma remota)") if remota else T("dispositivo qualificato (QSCD)")
    if "esign" in tipi:
        if qscd:
            return esito("ok", T("firma elettronica qualificata (QES): certificato qualificato su {dispositivo}", dispositivo=dispositivo), "QESig")
        return esito("none", T("firma elettronica avanzata con certificato qualificato (AdES/QC): nessun dispositivo qualificato"), "AdESigQC")
    if "eseal" in tipi:
        if qscd:
            return esito("ok", T("sigillo elettronico qualificato: certificato qualificato su {dispositivo}", dispositivo=dispositivo), "QESeal")
        return esito("none", T("sigillo elettronico avanzato con certificato qualificato (AdES/QC): nessun dispositivo qualificato"), "AdESealQC")
    if "web" in tipi:
        return esito("warn", T("certificato qualificato per siti web (QWAC): non è destinato alla firma di documenti"), "NA")
    return esito("none", T("certificato qualificato di tipo non determinabile dalla Trusted List"), "UnknownQC")


def controlli_trusted_list(cert, extra, quando, tsa=False) -> List[Controllo]:
    """Catena, stato del certificatore nella Trusted List alla data indicata (storico compreso) e qualificazione."""
    servizi, ancora = ARCHIVIO.trova_servizi(cert, extra, includi_se_stesso=tsa)
    rilevanti = [s for s in servizi if (s.tipo in _TSL_TIPI_TSA if tsa else s.tipo.startswith("CA/"))] or servizi
    nome_tl, data = T("Trusted List AgID"), fmt_data(quando)
    out = []
    if not rilevanti:
        out.append(Controllo(T("Catena di fiducia"), "ok", T("verificata sull'archivio di sistema o sulle CA aggiunte")))
        out.append(Controllo(nome_tl, "none", T("certificatore non presente nella lista"), "tl"))
    else:
        nome_ca = ((_get(ancora.subject, 'common_name') or _get(ancora.subject, 'organization_name')) if ancora is not None
                   else "") or rilevanti[0].nome_breve
        out.append(Controllo(T("Catena di fiducia"), "ok", T("verificata fino a «{nome}»", nome=nome_ca)))
        attivi = [(s, i) for s in rilevanti if (i := s.istanza_a(quando)) is not None and i.stato in _STATI_ATTIVI]
        if attivi:
            s, i = attivi[0]
            tl = Controllo(nome_tl, "ok", T("«{tsp}»: servizio {tipo} {stato} al {data}", tsp=s.tsp or s.nome_breve,
                                            tipo=s.tipo, stato=STATI_TL.get(i.stato, i.stato), data=data), "tl")
        else:
            s = rilevanti[0]
            i = s.istanza_a(quando)
            if i is None:
                tl = Controllo(nome_tl, "warn", T("al {data} il servizio «{nome}» non era ancora nella lista",
                                                  data=data, nome=s.nome_breve), "tl")
            else:
                tl = Controllo(nome_tl, "warn", T("«{tsp}»: al {data} il servizio {tipo} risultava {stato} (dal {dal})",
                                                  tsp=s.tsp or s.nome_breve, data=data, tipo=s.tipo,
                                                  stato=STATI_TL.get(i.stato, i.stato), dal=fmt_data(i.inizio)), "tl")
        prossima = ARCHIVIO.tsl_meta.get("prossima")
        if prossima and prossima < datetime.datetime.now(datetime.timezone.utc):
            tl.stato = "warn" if tl.stato == "ok" else tl.stato
            tl.dettaglio += " — " + T("lista scaduta il {data}: aggiornala dalle Impostazioni", data=fmt_data(prossima))
        out.append(tl)
    out.append(controllo_qualificazione(cert, rilevanti, quando, tsa))
    return out


def controllo_uso_chiave(cert) -> Controllo:
    nome = T("Uso della chiave")
    ku = info_qc(cert)["ku"]
    if not ku:
        return Controllo(nome, "none", T("estensione keyUsage assente"))
    if "non_repudiation" in ku:
        return Controllo(nome, "ok", T("chiave abilitata alla firma con non ripudio"))
    if "digital_signature" in ku:
        return Controllo(nome, "ok", T("chiave abilitata alla firma digitale (senza non ripudio)"))
    return Controllo(nome, "error", T("il certificato non è abilitato alla firma (usi: {usi})", usi=", ".join(sorted(ku))))


def controllo_algoritmi(fi: FirmaInfo, cert) -> Controllo:
    deboli = []
    if fi.algo_hash.lower() in ('md5', 'md2', 'sha1'):
        deboli.append(T("impronta {algo}", algo=fi.algo_hash.upper()))
    try:
        if cert.public_key.algorithm == 'rsa' and cert.public_key.bit_size < 2048:
            deboli.append(T("chiave RSA a {bit} bit", bit=cert.public_key.bit_size))
    except Exception:
        pass
    testo = " / ".join(x for x in (fi.algo_hash, fi.algo_firma) if x)
    if deboli:
        return Controllo(T("Algoritmi"), "warn", T("algoritmi oggi considerati deboli: {elenco}", elenco=", ".join(deboli)))
    return Controllo(T("Algoritmi"), "ok", testo or T("non indicati"))


def controllo_tempi(fi: FirmaInfo) -> Optional[Controllo]:
    d = fi.data_firma
    if not d or fi.marca_valida:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=datetime.timezone.utc)
    nome = T("Data di firma")
    if d > datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=5):
        return Controllo(nome, "warn", T("la data dichiarata ({data}) è nel futuro", data=fmt_dt(d)))
    if fi.valido_dal and d < fi.valido_dal:
        return Controllo(nome, "warn", T("la data dichiarata ({data}) precede l'inizio di validità del certificato", data=fmt_dt(d)))
    if fi.valido_al and d > fi.valido_al:
        return Controllo(nome, "warn", T("la data dichiarata ({data}) è successiva alla scadenza del certificato", data=fmt_dt(d)))
    return None


async def _valida_cert_reale(cert, certs_busta, momento_firma, moment, marca, tsa):
    """Validazione del percorso (costosa, con rete): -> (controlli prima, controlli dopo, catena estesa, percorso valido)"""
    c: List[Controllo] = []
    ora = datetime.datetime.now(datetime.timezone.utc)
    try:
        nb = cert['tbs_certificate']['validity']['not_before'].native
        na = cert['tbs_certificate']['validity']['not_after'].native
    except Exception:
        nb = na = None
    scaduto = bool(na and na < ora)
    futuro = bool(nb and nb > ora)
    revoca_attiva = bool(IMP["revoca"])
    extra = await asyncio.to_thread(ARCHIVIO.completa_catena, cert, list(certs_busta))
    ctx = ValidationContext(trust_roots=list(ARCHIVIO.radici), other_certs=list(ARCHIVIO.intermedi) + extra,
                            allow_fetching=revoca_attiva, revocation_mode="soft-fail", moment=moment,
                            # a una data passata OCSP/CRL sono per forza successive: vanno accettate lo stesso
                            retroactive_revinfo=bool(moment))
    n_validita, n_catena, n_revoca = T("Validità del certificato"), T("Catena di fiducia"), T("Revoca")
    try:
        validatore = CertificateValidator(cert, validation_context=ctx)
        if tsa:
            await validatore.async_validate_usage(set(), extended_key_usage={'time_stamping'})
        else:
            await validatore.async_validate_usage(set())
    except Exception as e:
        nome_err = type(e).__name__
        msg = (str(e).strip().splitlines() or [nome_err])[0]
        if 'Revoked' in nome_err:
            quando = getattr(e, 'revocation_dt', None)
            motivo = getattr(getattr(e, 'reason', None), 'human_friendly', '')
            c.append(Controllo(n_revoca, "error", T("certificato REVOCATO") + (" " + T("il {data}", data=fmt_dt(quando)) if quando else "")
                               + (f" ({motivo})" if motivo else "")))
        elif futuro:
            c.append(Controllo(n_validita, "error", T("non ancora valido (dal {data})", data=fmt_data(nb))))
        elif 'Expired' in nome_err or (scaduto and not moment):
            c.append(Controllo(n_validita, "error", T("scaduto il {data}, nessuna data utile per valutarlo", data=fmt_data(na))))
        elif 'self-signed' in msg.lower() or 'self signed' in msg.lower():
            c.append(Controllo(n_catena, "error", T("certificato autofirmato: nessuna autorità di certificazione attendibile "
                                                    "ne garantisce l'identità")))
        elif isinstance(e, PathValidationError) or 'PathBuilding' in nome_err or 'Validation' in nome_err:
            radice = ARCHIVIO.radice_catena(cert, extra)
            if radice is not None and hashlib.sha256(radice.dump()).hexdigest() not in ARCHIVIO.hash_radici:
                nome_radice = _get(radice.subject, 'common_name') or _get(radice.subject, 'organization_name')
                c.append(Controllo(n_catena, "warn", T("catena completa fino a «{nome}», radice non presente tra quelle "
                                                       "attendibili (si può aggiungere in Impostazioni)", nome=nome_radice)))
            else:
                emittente = _get(cert.issuer, 'common_name') or _get(cert.issuer, 'organization_name') or T("sconosciuto")
                if 'PathBuilding' in nome_err:
                    c.append(Controllo(n_catena, "error", T("l'emittente «{nome}» non è tra le autorità attendibili "
                                                            "(Trusted List AgID, archivio di sistema, CA aggiunte)", nome=emittente)))
                else:
                    c.append(Controllo(n_catena, "error", T("non verificata: {msg}", msg=msg)))
        else:
            c.append(Controllo(T("Validazione del certificato"), "warn", T("verifica parziale: {msg}", msg=msg)))
        return c, [], extra, False
    finally:
        try:
            await ctx.aclose()
        except Exception:
            pass

    periodo = T("dal {inizio} al {fine}", inizio=fmt_data(nb), fine=fmt_data(na))
    if tsa:
        c.append(Controllo(n_validita, "ok", T("valido al momento della marca ({periodo})", periodo=periodo)))
    elif moment and marca:
        c.append(Controllo(n_validita, "ok", T("valido alla data della marca temporale, {data} ({periodo})",
                                               data=fmt_dt(moment), periodo=periodo)))
    elif moment:
        c.append(Controllo(n_validita, "warn", T("scaduto il {data}: valido solo alla data di firma dichiarata dal firmatario, "
                                                 "senza marca temporale opponibile", data=fmt_data(na))))
    else:
        c.append(Controllo(n_validita, "ok", T("in corso di validità ({periodo})", periodo=periodo)))
    dopo: List[Controllo] = []
    if not revoca_attiva:
        dopo.append(Controllo(n_revoca, "none", T("controllo OCSP/CRL disattivato nelle impostazioni")))
    else:
        try:
            mancate = list(ctx.soft_fail_exceptions)
        except Exception:
            mancate = []
        if mancate:
            dopo.append(Controllo(n_revoca, "warn", T("stato non determinabile: server OCSP/CRL non raggiungibili o senza risposta utile")))
        else:
            dopo.append(Controllo(n_revoca, "ok", T("nessuna revoca risultante da OCSP/CRL")))
    return c, dopo, extra, True


async def valida_certificato(cert, certs_busta, momento_firma, marca=None, tsa=False) -> List[Controllo]:
    """Elenco dei controlli sul certificato. marca: istante di una marca GIA' verificata; tsa: certificato di una TSA."""
    ora = datetime.datetime.now(datetime.timezone.utc)
    try:
        scaduto = cert['tbs_certificate']['validity']['not_after'].native < ora
    except Exception:
        scaduto = False
    if tsa:
        moment = momento_firma
    elif marca:
        moment = marca                      # data certa: revoche e scadenze successive non contano
    elif scaduto and momento_firma and IMP["valida_data_firma"]:
        moment = momento_firma
    else:
        moment = None
    # anche i certificati della busta: la catena puo' dipendere dagli intermedi che un file contiene e un altro no
    busta = frozenset(hashlib.sha256(c.dump()).digest() for c in certs_busta)
    chiave = (hashlib.sha256(cert.dump()).hexdigest(), moment.isoformat() if moment else "", bool(IMP["revoca"]), bool(marca), tsa, busta)
    async with ARCHIVIO.lock_chiave(chiave):
        if chiave in ARCHIVIO.cache_validazione and time.monotonic() < ARCHIVIO.cache_validazione[chiave][4]:
            prima, dopo, extra, valido, _scade = ARCHIVIO.cache_validazione[chiave]
        else:
            prima, dopo, extra, valido = await _valida_cert_reale(cert, certs_busta, momento_firma, moment, marca, tsa)
            if len(ARCHIVIO.cache_validazione) > 3000:
                ARCHIVIO.cache_validazione.clear()
            certo = valido and not any(x.stato == "warn" for x in dopo)      # il resto puo' dipendere dalla rete assente
            ARCHIVIO.cache_validazione[chiave] = (prima, dopo, extra, valido,
                                                  float("inf") if certo else time.monotonic() + DURATA_ESITI_PROVVISORI)
    if not valido:
        return [Controllo(x.nome, x.stato, x.dettaglio, x.codice) for x in prima]
    # la Trusted List si valuta alla data piu' affidabile: marca verificata, poi data dichiarata, poi oggi
    quando = moment or momento_firma or ora
    if quando.tzinfo is None:
        quando = quando.replace(tzinfo=datetime.timezone.utc)
    return ([Controllo(x.nome, x.stato, x.dettaglio, x.codice) for x in prima] + controlli_trusted_list(cert, extra, quando, tsa)
            + [Controllo(x.nome, x.stato, x.dettaglio, x.codice) for x in dopo])


def controllo_integrita(fi: FirmaInfo) -> Controllo:
    return Controllo(T("Integrità del documento"), {True: "ok", False: "error", None: "warn"}[fi.integrita],
                     fi.integrita_msg or T("non verificata"))


def controllo_marca(fi: FirmaInfo, msg: str) -> Controllo:
    if fi.marca_temporale is None and not msg:
        return Controllo(T("Marca temporale"), "none", T("assente: la data di firma è solo dichiarata"))
    return Controllo(T("Marca temporale"), {True: "ok", False: "warn", None: "warn"}[fi.marca_valida], msg)


def combina_esito(fi: FirmaInfo):
    """L'esito della firma e' il primo controllo peggiore: cosi' la tabella dice sempre il motivo."""
    for s in ("error", "warn"):
        c = next((x for x in fi.controlli if x.stato == s), None)
        if c is not None:
            fi.stato, fi.esito = s, f"{c.nome}: {c.dettaglio}"
            applica_convalida(fi)
            return
    fi.stato = "ok"
    qualificata = any(c.codice == "qualificazione" and c.stato == "ok" for c in fi.controlli)
    fi.esito = (T("Firma valida e qualificata eIDAS: integrità, certificato, catena e qualificazione verificati") if qualificata
                else T("Firma valida: integrità, certificato e catena di fiducia verificati"))
    applica_convalida(fi)


# ============================================================ CONVALIDA eIDAS (art. 32, 32 bis, 40) ed ETSI
# Requisiti dell'art. 32, par. 1 e 2, del Regolamento (UE) 910/2014 (eIDAS) per la convalida delle firme qualificate;
# l'art. 40 li applica ai sigilli, il 32 bis alle firme avanzate con certificato qualificato (senza il dispositivo).
# L'esito tecnico segue le indicazioni di ETSI EN 319 102-1, la qualificazione quelle di ETSI TS 119 172-4 (URI come in
# DSS, la libreria di riferimento della Commissione europea). P7MReader esegue la convalida secondo questi requisiti,
# ma NON e' un servizio di convalida qualificato (art. 33): quello lo offre solo un prestatore qualificato.
OID_PSEUDONIMO = '2.5.4.65'
_QUALIFICATE = {"QESig", "QESeal"}
_CON_QC = {"QESig", "QESeal", "AdESigQC", "AdESealQC"}


def _per_nome():
    """Nome del controllo (nella lingua dell'interfaccia) -> codice stabile."""
    return {T("Integrità del documento"): "integrita", T("Legame firma-certificato"): "legame", T("Marca temporale"): "marca",
            T("Validità del certificato"): "validita", T("Catena di fiducia"): "catena", T("Revoca"): "revoca",
            T("Validazione del certificato"): "validazione", T("Trusted List AgID"): "tl", T("Qualificazione eIDAS"): "qualificazione",
            T("Algoritmi"): "algoritmi", T("Uso della chiave"): "uso_chiave", T("Data di firma"): "data", T("Certificato"): "certificato",
            T("Copertura"): "copertura", T("Modifiche dopo la firma"): "modifiche"}


def controlli_per_codice(fi: FirmaInfo) -> dict:
    nomi = _per_nome()
    out = {}
    for c in fi.controlli:
        out.setdefault(c.codice or nomi.get(c.nome, c.nome), c)
    return out


def dati_soggetto(der: Optional[bytes]) -> dict:
    """Attributi del soggetto del certificato (nome, cognome, CN, codice fiscale, organizzazione, pseudonimo)."""
    out = {}
    if not der:
        return out
    try:
        cert = x509.Certificate.load(der)
        for rdn in cert.subject.chosen:
            for atv in rdn:
                oid = atv['type'].dotted
                try:
                    v = atv['value'].native
                except Exception:
                    v = ""
                v = v if isinstance(v, str) else str(v)
                chiave = {'2.5.4.3': 'cn', '2.5.4.42': 'nome', '2.5.4.4': 'cognome', '2.5.4.5': 'seriale', '2.5.4.10': 'org',
                          '2.5.4.97': 'id_org', OID_PSEUDONIMO: 'pseudonimo', '2.5.4.6': 'paese'}.get(oid)
                if chiave and v:
                    out.setdefault(chiave, v)
    except Exception:
        pass
    return out


def _indicazione_etsi(fi: FirmaInfo, c: dict) -> Tuple[str, str]:
    """Indicazione principale e sotto-indicazione secondo ETSI EN 319 102-1 (convalida di base, con marca se presente)."""
    if not fi.cert_der or ("certificato" in c and c["certificato"].stato == "error"):
        return "INDETERMINATE", "NO_SIGNING_CERTIFICATE_FOUND"
    integ = c.get("integrita")
    if integ is not None and integ.stato == "error":
        msg = integ.dettaglio.lower()
        impronta = any(x in msg for x in (T("impronta").lower(), "digest", "message-digest"))
        crypto = T("firma crittografica").lower() in msg
        return "TOTAL-FAILED", ("HASH_FAILURE" if impronta and not crypto else "SIG_CRYPTO_FAILURE")
    if integ is not None and integ.stato == "warn":
        return "INDETERMINATE", ("SIGNED_DATA_NOT_FOUND" if "detached" in integ.dettaglio.lower() else "FORMAT_FAILURE")
    if c.get("legame") is not None and c["legame"].stato == "error":
        return "INDETERMINATE", "NO_SIGNING_CERTIFICATE_FOUND"
    if c.get("modifiche") is not None and c["modifiche"].stato == "error":
        return "INDETERMINATE", "SIG_CONSTRAINTS_FAILURE"
    rev = c.get("revoca")
    if rev is not None and rev.stato == "error":
        return ("TOTAL-FAILED", "REVOKED") if fi.marca_valida else ("INDETERMINATE", "REVOKED_NO_POE")
    val = c.get("validita")
    if val is not None and val.stato == "error":
        if T("non ancora valido").lower() in val.dettaglio.lower():
            return ("TOTAL-FAILED", "NOT_YET_VALID") if fi.marca_valida else ("INDETERMINATE", "NOT_YET_VALID")
        return "INDETERMINATE", "OUT_OF_BOUNDS_NO_POE"
    cat = c.get("catena")
    if cat is not None and cat.stato in ("error", "warn"):
        generico = cat.stato == "error" and T("non verificata").lower() in cat.dettaglio.lower()
        return "INDETERMINATE", ("CERTIFICATE_CHAIN_GENERAL_FAILURE" if generico else "NO_CERTIFICATE_CHAIN_FOUND")
    if c.get("validazione") is not None:
        return "INDETERMINATE", "CERTIFICATE_CHAIN_GENERAL_FAILURE"
    if c.get("uso_chiave") is not None and c["uso_chiave"].stato == "error":
        return "INDETERMINATE", "CHAIN_CONSTRAINTS_FAILURE"
    if val is not None and val.stato == "warn":
        return "INDETERMINATE", "OUT_OF_BOUNDS_NO_POE"
    if rev is None or rev.stato in ("warn", "none"):
        return "INDETERMINATE", "TRY_LATER"            # revoca non verificata (server muti o controllo disattivato)
    if c.get("algoritmi") is not None and c["algoritmi"].stato == "warn":
        return "INDETERMINATE", "CRYPTO_CONSTRAINTS_FAILURE_NO_POE"
    return "TOTAL-PASSED", ""


def _qualifica(valore: str, indicazione: str) -> str:
    """Qualificazione della firma come la esprime DSS (ETSI TS 119 172-4), tenendo conto dell'esito tecnico."""
    base = {"QESig": "QESig", "QESeal": "QESeal", "AdESigQC": "AdESigQC", "AdESealQC": "AdESealQC", "UnknownQC": "UnknownQC",
            "AdES": "AdESig", "NA": "notApplicable"}.get(valore, "Unknown")
    if base == "notApplicable" or indicazione == "TOTAL-PASSED":
        return base
    if indicazione == "INDETERMINATE":
        return "indeterminate" + base[0].upper() + base[1:]
    return {"QESig": "notAdESbutQCwithQSCD", "QESeal": "notAdESbutQCwithQSCD", "AdESigQC": "notAdESbutQC",
            "AdESealQC": "notAdESbutQC", "UnknownQC": "notAdESbutQC"}.get(base, "notAdES")


def _requisito(lettera, testo, stato, dettaglio):
    return Controllo(testo, stato, dettaglio, f"art32.{lettera}")


def applica_convalida(fi: FirmaInfo):
    """Requisiti eIDAS voce per voce, indicazione ETSI e qualificazione. Si chiama dopo combina_esito."""
    c = controlli_per_codice(fi)
    fi.indicazione, fi.sotto_indicazione = _indicazione_etsi(fi, c)
    q = c.get("qualificazione")
    valore = q.valore if q is not None else ""
    fi.qualifica = _qualifica(valore, fi.indicazione)
    fi.requisiti = []
    if fi.tipo == "Marca temporale del documento" or not fi.cert_der:
        fi.articolo = ""
        fi.conclusione, fi.conclusione_stato = "", "none"
        return
    sigillo = valore in ("QESeal", "AdESealQC")
    if valore in _QUALIFICATE:
        fi.articolo = "40" if sigillo else "32"
    elif valore in _CON_QC:
        fi.articolo = "40 bis" if sigillo else "32 bis"
    else:
        fi.articolo = "26"
    chi = T("creatore del sigillo") if sigillo else T("firmatario")
    soggetto = dati_soggetto(fi.cert_der)
    fi.pseudonimo = soggetto.get("pseudonimo", "")
    R = fi.requisiti

    def stato_di(*codici):
        stati = [c[k].stato for k in codici if k in c]
        return "error" if "error" in stati else "warn" if "warn" in stati else "ok"

    def dettagli(*codici, solo_problemi=False):
        return " · ".join(f"{c[k].nome}: {c[k].dettaglio}" for k in codici
                          if k in c and (not solo_problemi or c[k].stato in ("error", "warn")))

    # a) certificato qualificato al momento della firma (Allegato I)
    if valore in _CON_QC:
        R.append(_requisito("a", T("Certificato qualificato al momento della firma (Allegato I)"), "ok", q.dettaglio))
    elif valore == "UnknownQC":
        R.append(_requisito("a", T("Certificato qualificato al momento della firma (Allegato I)"), "warn", q.dettaglio))
    else:
        R.append(_requisito("a", T("Certificato qualificato al momento della firma (Allegato I)"), "error",
                            q.dettaglio if q is not None else T("qualificazione non determinata")))
    # b) rilasciato da un prestatore qualificato e valido al momento della firma
    st = stato_di("catena", "validita", "revoca", "validazione")
    tl = c.get("tl")
    if valore in _CON_QC and tl is not None and tl.stato == "warn":
        st = "warn" if st == "ok" else st
    if valore not in _CON_QC and st == "ok":
        st = "error"
    if "revoca" in c and c["revoca"].stato == "none" and st == "ok":
        st = "warn"                                    # revoca non verificata: la validita' non e' dimostrata
    testo_b = dettagli("catena", "validita", "revoca", "validazione", solo_problemi=st != "ok") or dettagli("catena", "validita", "revoca")
    if tl is not None:
        testo_b = f"{tl.dettaglio} · {testo_b}" if testo_b else tl.dettaglio
    R.append(_requisito("b", T("Rilasciato da un prestatore qualificato e valido al momento della firma"), st, testo_b))
    # c) i dati di convalida corrispondono a quelli forniti a chi verifica (valore della firma, certificato, legame)
    st = stato_di("integrita", "legame")
    if "legame" in c and c["legame"].stato == "none" and st == "ok":
        st = "warn"
    R.append(_requisito("c", T("Dati per la convalida corrispondenti a quelli forniti"), st,
                        dettagli("integrita", "legame") or T("non verificati")))
    # d) insieme univoco di dati che rappresenta il firmatario
    nome = " ".join(x for x in (soggetto.get("nome"), soggetto.get("cognome")) if x) or soggetto.get("cn", "")
    parti = [x for x in (nome, soggetto.get("seriale"), soggetto.get("org"), soggetto.get("id_org")) if x]
    if parti:
        R.append(_requisito("d", T("Dati che identificano il {chi} forniti correttamente", chi=chi), "ok", " · ".join(parti)))
    else:
        R.append(_requisito("d", T("Dati che identificano il {chi} forniti correttamente", chi=chi), "error",
                            T("il certificato non riporta dati identificativi del {chi}", chi=chi)))
    # e) uso di uno pseudonimo indicato chiaramente
    if fi.pseudonimo:
        # la norma non vieta lo pseudonimo: chiede che chi verifica lo sappia. Lo si dice qui, accanto al nome e in una nota
        R.append(_requisito("e", T("Uso di uno pseudonimo indicato chiaramente"), "ok",
                            T("PSEUDONIMO «{p}»: il nome mostrato non è quello anagrafico del {chi}", p=fi.pseudonimo, chi=chi)))
        marca_ps = T("pseudonimo")
        if marca_ps not in fi.firmatario:
            fi.firmatario = f"{fi.firmatario} ({marca_ps})"
        nota = T("Il certificato usa uno pseudonimo («{p}»), non il nome anagrafico del {chi}", p=fi.pseudonimo, chi=chi)
        if nota not in fi.note:
            fi.note.append(nota)
    else:
        R.append(_requisito("e", T("Uso di uno pseudonimo indicato chiaramente"), "ok", T("nessuno pseudonimo nel certificato")))
    # f) creata con un dispositivo per la creazione di una firma qualificata (solo art. 32 / 40)
    disp = T("Creata con un dispositivo qualificato (QSCD)")
    if valore in _QUALIFICATE:
        R.append(_requisito("f", disp, "ok", q.dettaglio))
    elif valore in _CON_QC:
        R.append(_requisito("f", disp, "none", T("non richiesto per la firma avanzata con certificato qualificato (art. 32 bis): "
                                                 "il dispositivo non è qualificato, quindi la firma non è qualificata")))
    else:
        R.append(_requisito("f", disp, "error", T("nessun dispositivo qualificato attestato dal certificato o dalla Trusted List")))
    # g) integrita' dei dati firmati
    R.append(_requisito("g", T("Integrità dei dati firmati"), stato_di("integrita", "modifiche", "copertura"),
                        dettagli("integrita", "modifiche", "copertura")))
    # h) requisiti della firma avanzata (art. 26) al momento della firma
    st = stato_di("integrita", "legame", "uso_chiave", "algoritmi")
    R.append(_requisito("h", T("Requisiti della firma avanzata (art. 26) al momento della firma"), st,
                        dettagli("legame", "uso_chiave", "algoritmi", solo_problemi=st != "ok")
                        or T("firma connessa unicamente al {chi} e ai dati, modifiche successive rilevabili", chi=chi)))
    # par. 2: risultato corretto e problemi di sicurezza rilevati
    problemi = []
    if "algoritmi" in c and c["algoritmi"].stato == "warn":
        problemi.append(c["algoritmi"].dettaglio)
    if "revoca" in c and c["revoca"].stato in ("warn", "none"):
        problemi.append(c["revoca"].dettaglio)
    if "marca" in c and c["marca"].stato == "warn":
        problemi.append(T("marca temporale: {msg}", msg=c["marca"].dettaglio))
    if tl is not None and T("lista scaduta").lower() in tl.dettaglio.lower():
        problemi.append(T("Trusted List AgID scaduta"))
    if ARCHIVIO.tsl_meta.get("autenticita") == "non_autenticata":
        problemi.append(T("Trusted List non confrontata con la LOTL della Commissione europea"))
    R.append(_requisito("2", T("Problemi di sicurezza rilevati (par. 2)"), "warn" if problemi else "ok",
                        " · ".join(problemi) if problemi else T("nessuno")))
    # conclusione
    obbligatori = [r for r in R if not (r.codice == "art32.f" and fi.articolo in ("32 bis", "40 bis"))]
    errore = next((r for r in obbligatori if r.stato == "error"), None)
    dubbio = next((r for r in obbligatori if r.stato == "warn"), None)
    art = T("art. {n}", n=fi.articolo)
    if fi.articolo == "26":
        fi.conclusione_stato = "none" if fi.indicazione == "TOTAL-PASSED" else ("error" if fi.indicazione == "TOTAL-FAILED" else "warn")
        fi.conclusione = T("Firma elettronica non qualificata: i requisiti dell'art. 32 non si applicano (firma avanzata, art. 26)")
    elif errore is not None:
        fi.conclusione_stato = "error"
        fi.conclusione = T("Requisiti dell'{art} non soddisfatti: {motivo}", art=art, motivo=errore.nome)
    elif dubbio is not None or fi.indicazione != "TOTAL-PASSED":
        fi.conclusione_stato = "warn"
        motivo = dubbio.nome if dubbio is not None else f"{fi.indicazione} {fi.sotto_indicazione}".strip()
        fi.conclusione = T("Requisiti dell'{art} non dimostrabili per intero: {motivo}", art=art, motivo=motivo)
    else:
        fi.conclusione_stato = "ok"
        fi.conclusione = {"32": T("Requisiti dell'art. 32 soddisfatti: firma elettronica qualificata convalidata"),
                          "40": T("Requisiti dell'art. 40 soddisfatti: sigillo elettronico qualificato convalidato"),
                          "32 bis": T("Requisiti dell'art. 32 bis soddisfatti: firma avanzata con certificato qualificato convalidata"),
                          "40 bis": T("Requisiti dell'art. 40 bis soddisfatti: sigillo avanzato con certificato qualificato convalidato")
                          }[fi.articolo]
    # convalida rigorosa: l'esito principale non e' mai "Verificato" se la convalida ETSI non e' TOTAL-PASSED
    if IMP["convalida_rigorosa"] and fi.stato == "ok" and fi.indicazione != "TOTAL-PASSED":
        fi.stato = "warn"
        fi.esito = T("Convalida rigorosa: esito {ind} ({sotto})", ind=fi.indicazione, sotto=fi.sotto_indicazione or "-")


# ============================================================ MOTORE: CAdES
async def _analizza_signer(si, certs, payload, livello, tipo="Firma", formato="CAdES", valida=True) -> FirmaInfo:
    fi = FirmaInfo(tipo=tipo, formato=formato, livello=livello)
    fi.algo_hash, fi.algo_firma = algoritmi(si)
    st, marca = estrai_tempi(si)
    if st:
        fi.data_firma, fi.fonte_data = st, T("Attributo signing-time della firma")
    fi.marca_temporale = marca
    if marca and not fi.data_firma:
        fi.data_firma, fi.fonte_data = marca, T("Marca temporale (RFC 3161)")
    cert = trova_cert_signer(si, certs)
    if cert is None:
        fi.stato, fi.esito = "error", T("Certificato del firmatario non presente nella busta")
        fi.controlli.append(Controllo(T("Certificato"), "error", T("non presente nella busta")))
        return fi
    popola_da_cert(fi, cert)
    if not valida:
        fi.esito = T("Verifica non eseguita (solo estrazione)")
        return fi
    fi.valore_firma = si['signature'].native
    fi.integrita, fi.integrita_msg = verifica_integrita(si, cert, payload)
    fi.controlli.append(controllo_integrita(fi))
    fi.controlli.append(verifica_legame_certificato(si, cert))
    msg_marca = ""
    token = token_marca(si)
    if token is not None:
        fi.marca_valida, istante, fi.marca_tsa, msg_marca = await verifica_marca(token, si['signature'].native)
        fi.marca_temporale = istante or fi.marca_temporale
    fi.controlli.append(controllo_marca(fi, msg_marca))
    fi.controlli += await valida_certificato(cert, certs, fi.data_firma, fi.marca_temporale if fi.marca_valida else None)
    fi.controlli.append(controllo_algoritmi(fi, cert))
    fi.controlli.append(controllo_uso_chiave(cert))
    t = controllo_tempi(fi)
    if t is not None:
        fi.controlli.append(t)
    combina_esito(fi)
    return fi


async def _firma_con_controfirme(si, certs, payload, livello, tipo, valida, prof=0) -> List[FirmaInfo]:
    out = [await _analizza_signer(si, certs, payload, livello, tipo=tipo, valida=valida)]
    if prof < 4:
        for ctr in controfirme(si):              # la controfirma firma il valore della firma madre
            out += await _firma_con_controfirme(ctr, certs, si['signature'].native, livello, "Controfirma", valida, prof + 1)
    return out


async def analizza_signed_data(sd, payload, livello, valida=True) -> List[FirmaInfo]:
    certs = certificati_da_sd(sd)
    out = []
    for si in sd['signer_infos']:
        out += await _firma_con_controfirme(si, certs, payload, livello, "Firma", valida)
    return out


def trova_originale_detached(percorso: str) -> Optional[str]:
    """Per una firma detached cerca accanto il file firmato: "doc.pdf.p7s" -> "doc.pdf"."""
    cartella, nome = os.path.split(percorso)
    candidato = pulisci_nome_file_globale(nome)
    p = os.path.join(cartella, candidato)
    if candidato != nome and os.path.isfile(p):
        return p
    return None


async def analizza_p7m(ris: RisultatoDoc, valida: bool = True):
    with open(ris.percorso, 'rb') as f:
        contenuto = f.read()
    livello = 0
    payload_bytes = None
    while True:
        try:
            info = carica_cms(contenuto, consenti_b64=(contenuto.lstrip()[:1] == b'M'))
        except Exception:
            ris.errore = T("Decodifica fallita: il file non è una busta CMS/PKCS#7 valida")
            return
        if info['content_type'].native != 'signed_data':
            ris.errore = T("Busta corrotta: tipo CMS diverso da SignedData")
            return
        sd = info['content']
        payload = sd['encap_content_info']['content']
        payload_bytes = None if isinstance(payload, Void) else byte_ottetti(payload)
        detached = payload_bytes is None
        if detached:
            originale = trova_originale_detached(ris.percorso)
            if originale:
                with open(originale, 'rb') as f:
                    payload_bytes = f.read()
                ris.note.append(T("Firma detached verificata sul file accanto: {nome}", nome=os.path.basename(originale)))
            else:
                ris.note.append(T("Firma detached: il documento firmato non è incluso e non è stato trovato accanto"))
        ris.firme.extend(await analizza_signed_data(sd, payload_bytes, livello, valida))
        if not detached and payload_bytes and livello < MAX_ANNIDAMENTO and IMP["estrai_annidati"] and e_busta_cms(payload_bytes):
            contenuto = payload_bytes
            livello += 1
            ris.livelli = livello
            continue
        break
    ris.nome_contenuto = pulisci_nome_file_globale(ris.nome)
    if payload_bytes:
        ris.tipo_contenuto = sniff_contenuto(payload_bytes)[0]
        ris.nome_contenuto = nome_per_contenuto(ris.nome, payload_bytes)
        if ris.tipo_contenuto == "XML" and len(payload_bytes) < 30_000_000:
            ris.fattura = riepilogo_fattura(payload_bytes)


def leggi_contenuto_p7m(path: str) -> bytes:
    with open(path, 'rb') as f:
        dati = f.read()
    livello = 0
    while True:
        info = carica_cms(dati, dati.lstrip()[:1] == b'M')
        if info['content_type'].native != 'signed_data':
            raise ValueError(T("busta non valida"))
        payload = info['content']['encap_content_info']['content']
        if isinstance(payload, Void):
            raise ValueError(T("contenuto assente (firma detached)"))
        dati = byte_ottetti(payload)
        if not dati:
            raise ValueError(T("contenuto vuoto"))
        if IMP["estrai_annidati"] and livello < MAX_ANNIDAMENTO and e_busta_cms(dati):
            livello += 1
            continue
        return dati


_LOCK_ESTRAZIONE = threading.Lock()


def estrai_p7m_su_disco(path: str, cartella_out: Optional[str] = None) -> Tuple[str, str]:
    """-> ('ok'|'duplicato'|'permessi'|'errore', percorso o messaggio).
    A parita' di nome pulito: stesso contenuto = gia' presente, contenuto diverso = "doc (2).pdf"."""
    try:
        dati = leggi_contenuto_p7m(path)
        nome = nome_per_contenuto(os.path.basename(path), dati)
        dest_dir = cartella_out or os.path.dirname(path)
        os.makedirs(dest_dir, exist_ok=True)
        impronta = hashlib.sha256(dati).hexdigest()
        base, ext = os.path.splitext(nome)
        with _LOCK_ESTRAZIONE:
            dest, n = os.path.join(dest_dir, nome), 2
            while os.path.exists(dest):
                if os.path.getsize(dest) == len(dati) and sha256_file(dest) == impronta:
                    return "duplicato", dest
                dest, n = os.path.join(dest_dir, f"{base} ({n}){ext}"), n + 1
            tmp = dest + ".part"
            with open(tmp, 'wb') as f:
                f.write(dati)
            os.replace(tmp, dest)
        return "ok", dest
    except PermissionError as e:
        return "permessi", str(e)
    except Exception as e:
        return "errore", f"{type(e).__name__}: {e}"


# ============================================================ MOTORE: PAdES
def _pdf_val(obj, chiave: str) -> str:
    try:
        v = obj[chiave]
        return str(v) if v is not None else ""
    except Exception:
        return ""


def descrivi_modifiche(status) -> Tuple[str, str]:
    dr = getattr(status, 'diff_result', None)
    cov = getattr(getattr(status, 'coverage', None), 'name', None)
    if dr is not None and type(dr).__name__ == 'SuspiciousModification':
        return "error", T("Il documento risulta MODIFICATO dopo la firma")
    lvl = getattr(getattr(status, 'modification_level', None), 'name', None)
    if cov == 'ENTIRE_FILE':
        return "ok", T("La firma copre l'intero file: documento non modificato dopo la firma")
    if cov == 'ENTIRE_REVISION':
        if lvl in (None, 'NONE'):
            return "ok", T("Documento non modificato dopo la firma")
        if getattr(status, 'docmdp_ok', None) is False:
            return "error", T("Il documento contiene modifiche che il firmatario non ha ammesso")
        if lvl in ('LTA_UPDATES', 'FORM_FILLING', 'ANNOTATIONS'):
            etichette = {'LTA_UPDATES': T("aggiornamenti di validazione a lungo termine"),
                         'FORM_FILLING': T("compilazione di moduli"), 'ANNOTATIONS': T("annotazioni")}
            return "warn", T("Dopo la firma sono state aggiunte modifiche consentite ({tipo})", tipo=etichette[lvl])
        return "error", T("Il documento risulta MODIFICATO dopo la firma")
    if cov:
        return "warn", T("La firma non copre l'intero file (copertura: {copertura})", copertura=cov.lower().replace('_', ' '))
    return "", ""


async def _firma_pdf(sig, valida=True) -> FirmaInfo:
    fi = FirmaInfo(formato="PAdES")
    obj = sig.sig_object
    is_ts = 'DocTimeStamp' in str(getattr(sig, 'sig_object_type', ''))
    fi.tipo = "Marca temporale del documento" if is_ts else "Firma"
    fi.campo = str(getattr(sig, 'field_name', '') or '')
    fi.motivo, fi.luogo = _pdf_val(obj, '/Reason'), _pdf_val(obj, '/Location')
    fi.contatto = _pdf_val(obj, '/ContactInfo')
    sd = sig.signed_data
    certs = certificati_da_sd(sd)
    si = sd['signer_infos'][0]
    fi.valore_firma = si['signature'].native
    fi.algo_hash, fi.algo_firma = algoritmi(si)
    st, marca = estrai_tempi(si)
    if is_ts:
        marca = gen_time_da_eci(sd['encap_content_info']) or marca
    try:
        attr = getattr(sig, 'self_reported_timestamp', None) or st
    except Exception:
        attr = st
    m = parse_pdf_date(_pdf_val(obj, '/M'))
    fi.data_pdf_m, fi.marca_temporale = m, marca
    if is_ts and marca:
        fi.data_firma, fi.fonte_data = marca, T("Marca temporale (RFC 3161)")
    elif attr:
        fi.data_firma, fi.fonte_data = attr, T("Attributo signing-time della firma")
    elif m:
        fi.data_firma, fi.fonte_data = m, T("Data /M del dizionario di firma PDF")
    elif marca:
        fi.data_firma, fi.fonte_data = marca, T("Marca temporale (RFC 3161)")
    if attr and m and abs((attr - m).total_seconds()) > 300:
        fi.note.append(T("La data /M del PDF differisce dall'attributo signing-time di oltre 5 minuti"))
    cert = trova_cert_signer(si, certs)
    if cert is not None:
        popola_da_cert(fi, cert)
    if not valida:
        fi.esito = T("Verifica non eseguita (solo estrazione)")
        return fi

    # integrita' (digest + firma + analisi modifiche) tramite pyHanko; la fiducia si valuta a parte
    ctx_vuoto = ValidationContext(trust_roots=[], allow_fetching=False)
    try:
        if is_ts and async_validate_pdf_timestamp:
            status = await async_validate_pdf_timestamp(sig, validation_context=ctx_vuoto)
        elif async_validate_pdf_signature:
            status = await async_validate_pdf_signature(sig, signer_validation_context=ctx_vuoto)
        elif validate_pdf_signature:
            status = await asyncio.to_thread(validate_pdf_signature, sig)
        else:
            status = None
        if status is not None:
            fi.integrita = bool(status.intact and status.valid)
            fi.integrita_msg = (T("impronta e firma crittografica verificate") if fi.integrita
                                else T("impronta o firma crittografica non valide: documento alterato o firma corrotta"))
            fi.mod_livello, fi.modifiche = descrivi_modifiche(status)
        else:
            fi.integrita_msg = T("motore di verifica PDF non disponibile")
    except Exception as e:
        fi.integrita, fi.integrita_msg = None, T("verifica non eseguibile ({errore})", errore=type(e).__name__)
    fi.controlli.append(controllo_integrita(fi))
    if fi.modifiche and fi.integrita is not False:        # se l'impronta non torna, l'analisi delle revisioni non conta
        fi.controlli.append(Controllo(T("Modifiche dopo la firma"), fi.mod_livello or "none", fi.modifiche))

    if cert is None:
        fi.controlli.append(Controllo(T("Certificato"), "error", T("non presente nella firma")))
        combina_esito(fi)
        return fi
    msg_marca = ""
    if is_ts:
        fi.marca_valida = fi.integrita
        msg_marca = T("marca del documento: {esito}", esito=fi.integrita_msg)
    else:
        fi.controlli.append(verifica_legame_certificato(si, cert))
        token = token_marca(si)
        if token is not None:
            fi.marca_valida, istante, fi.marca_tsa, msg_marca = await verifica_marca(token, si['signature'].native)
            fi.marca_temporale = istante or fi.marca_temporale
    fi.controlli.append(controllo_marca(fi, msg_marca))
    if is_ts:
        fi.controlli += await valida_certificato(cert, certs, fi.data_firma, tsa=True)
    else:
        fi.controlli += await valida_certificato(cert, certs, fi.data_firma, fi.marca_temporale if fi.marca_valida else None)
    fi.controlli.append(controllo_algoritmi(fi, cert))
    if not is_ts:
        fi.controlli.append(controllo_uso_chiave(cert))
        t = controllo_tempi(fi)
        if t is not None:
            fi.controlli.append(t)
    combina_esito(fi)
    return fi


def _apri_pdf(f):
    """Prima lettura rigorosa, poi tollerante (molti PDF reali hanno piccoli difetti). I PDF cifrati senza password si aprono."""
    ultimo = None
    for rigoroso in (True, False):
        try:
            f.seek(0)
            reader = PdfFileReader(f, strict=rigoroso)
            if reader.encrypted:
                reader.decrypt(PASSWORD_PDF.get().encode())
            return list(reader.embedded_signatures)
        except Exception as e:
            ultimo = e
    raise ultimo


async def analizza_pdf(ris: RisultatoDoc, valida: bool = True):
    with open(ris.percorso, 'rb') as f:
        try:
            sigs = _apri_pdf(f)
        except Exception as e:
            ris.errore = T("PDF non leggibile o protetto da password ({errore})", errore=type(e).__name__)
            return
        for sig in sigs:
            try:
                ris.firme.append(await _firma_pdf(sig, valida))
            except Exception as e:
                ris.firme.append(FirmaInfo(formato="PAdES", stato="error",
                                           esito=T("Errore di lettura della firma ({errore})", errore=f"{type(e).__name__}: {e}")))


# ============================================================ MOTORE: XAdES + FatturaPA
def _loc(tag) -> str:
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ""


def _figlio(el, nome):
    for c in el:
        if _loc(c.tag) == nome:
            return c
    return None


def _percorso(el, *nomi) -> str:
    cur = el
    for n in nomi:
        cur = _figlio(cur, n) if cur is not None else None
    return (cur.text or "").strip() if cur is not None and cur.text else ""


def riepilogo_fattura(dati: bytes) -> Optional[dict]:
    try:
        root = ET.fromstring(dati)
    except Exception:
        return None
    if _loc(root.tag) != 'FatturaElettronica':
        return None
    h, b = _figlio(root, 'FatturaElettronicaHeader'), _figlio(root, 'FatturaElettronicaBody')
    if h is None:
        return None

    def anagrafica(sezione):
        a = _percorso(h, sezione, 'DatiAnagrafici', 'Anagrafica', 'Denominazione')
        if not a:
            a = (_percorso(h, sezione, 'DatiAnagrafici', 'Anagrafica', 'Nome') + " " +
                 _percorso(h, sezione, 'DatiAnagrafici', 'Anagrafica', 'Cognome')).strip()
        return a

    out = {
        T("Cedente / prestatore"): anagrafica('CedentePrestatore'),
        T("P.IVA cedente"): _percorso(h, 'CedentePrestatore', 'DatiAnagrafici', 'IdFiscaleIVA', 'IdCodice'),
        T("Cessionario / committente"): anagrafica('CessionarioCommittente'),
        T("P.IVA cessionario"): _percorso(h, 'CessionarioCommittente', 'DatiAnagrafici', 'IdFiscaleIVA', 'IdCodice'),
        T("Progressivo invio"): _percorso(h, 'DatiTrasmissione', 'ProgressivoInvio'),
        T("Codice destinatario"): _percorso(h, 'DatiTrasmissione', 'CodiceDestinatario'),
    }
    if b is not None:
        out.update({
            T("Tipo documento"): _percorso(b, 'DatiGenerali', 'DatiGeneraliDocumento', 'TipoDocumento'),
            T("Numero"): _percorso(b, 'DatiGenerali', 'DatiGeneraliDocumento', 'Numero'),
            T("Data"): _percorso(b, 'DatiGenerali', 'DatiGeneraliDocumento', 'Data'),
            T("Importo totale"): (_percorso(b, 'DatiGenerali', 'DatiGeneraliDocumento', 'ImportoTotaleDocumento') + " " +
                               _percorso(b, 'DatiGenerali', 'DatiGeneraliDocumento', 'Divisa')).strip(),
        })
    return {k: v for k, v in out.items() if v}


NS_DS = "http://www.w3.org/2000/09/xmldsig#"
_DS = "{%s}" % NS_DS
_XML_HASH = {"xmldsig#sha1": "sha1", "xmlenc#sha256": "sha256", "xmldsig-more#sha224": "sha224", "xmldsig-more#sha384": "sha384",
             "xmlenc#sha512": "sha512", "xmldsig-more#sha512": "sha512", "xmlenc#sha384": "sha384"}


def _alg_hash_xml(uri: str) -> Optional[str]:
    return next((v for k, v in _XML_HASH.items() if uri.endswith(k)), None)


def _parser_xml():
    return etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True, remove_blank_text=False)


def _prefissi_c14n(metodo) -> Optional[List[str]]:
    """PrefixList di InclusiveNamespaces (exc-c14n): prefissi da trattare come nella forma canonica inclusiva."""
    for e in (metodo if metodo is not None else []):
        if isinstance(e.tag, str) and _loc(e.tag) == "InclusiveNamespaces":
            return e.get("PrefixList", "").split() or None
    return None


def _c14n(nodo, alg: str, prefissi: Optional[List[str]] = None) -> bytes:
    esclusiva = "xml-exc-c14n" in alg
    return etree.tostring(nodo, method="c14n", exclusive=esclusiva, with_comments=alg.endswith("WithComments"),
                          inclusive_ns_prefixes=prefissi if esclusiva else None)


def _togli_nodo(el):
    """Rimuove un elemento lasciando il testo che lo segue (etree.remove lo perderebbe)."""
    padre, coda = el.getparent(), el.tail
    if coda:
        prec = el.getprevious()
        if prec is not None:
            prec.tail = (prec.tail or "") + coda
        else:
            padre.text = (padre.text or "") + coda
    padre.remove(el)


def _mappa_id(radice) -> Tuple[dict, set]:
    ids, doppi = {}, set()
    for e in radice.iter():
        if not isinstance(e.tag, str):
            continue
        for a in ("Id", "ID", "id"):
            v = e.get(a)
            if v:
                if v in ids and ids[v] is not e:
                    doppi.add(v)
                ids[v] = e
    return ids, doppi


def _verifica_riferimento(rif, sig_indice: int, dati: bytes) -> Tuple[Optional[bool], str, bool]:
    """Ricalcola l'impronta di un ds:Reference su una copia fresca del documento. -> (esito, messaggio, copre l'intero documento)"""
    albero = etree.parse(io.BytesIO(dati), _parser_xml())
    radice = albero.getroot()
    firma = list(radice.iter())[sig_indice]
    uri = rif.get("URI")
    if uri is None or (uri and not uri.startswith("#")):
        return None, T("riferimento esterno non verificabile ({uri})", uri=uri), False
    if uri in ("", "#xpointer(/)"):
        nodo, copre = albero, True
    else:
        ident = re.sub(r"^#xpointer\(id\('(.*)'\)\)$", r"\1", uri).lstrip("#")
        ids, doppi = _mappa_id(radice)
        if ident in doppi:
            return False, T("Id «{id}» duplicato nel documento: possibile manomissione", id=ident), False
        if ident not in ids:
            return False, T("elemento «{id}» firmato non trovato", id=ident), False
        nodo, copre = ids[ident], ids[ident] is radice
    c14n_alg = "http://www.w3.org/TR/2001/REC-xml-c14n-20010315"
    prefissi = None
    trasf = rif.find(_DS + "Transforms")
    for t in (trasf if trasf is not None else []):
        if not isinstance(t.tag, str):
            continue
        alg = t.get("Algorithm", "")
        if alg.endswith("#enveloped-signature"):
            _togli_nodo(firma)
        elif "c14n" in alg:
            c14n_alg, prefissi = alg, _prefissi_c14n(t)
        elif alg.endswith("REC-xpath-19991116") or alg.endswith("xmldsig-filter2"):
            testo = " ".join((x.text or "") for x in t if isinstance(x.tag, str))
            if "Signature" not in testo or not ("not(" in testo or any(x.get("Filter") == "subtract" for x in t if isinstance(x.tag, str))):
                return None, T("trasformazione XPath non supportata ({testo})", testo=testo.strip()[:60]), False
            for s in list(radice.iter(_DS + "Signature")):
                _togli_nodo(s)
        else:
            return None, T("trasformazione non supportata ({alg})", alg=alg), False
    dm, dv = rif.find(_DS + "DigestMethod"), rif.find(_DS + "DigestValue")
    algo = _alg_hash_xml(dm.get("Algorithm", "")) if dm is not None else None
    if algo is None or dv is None:
        return None, T("algoritmo di impronta non supportato"), False
    calcolata = hashlib.new(algo, _c14n(nodo, c14n_alg, prefissi)).digest()
    if calcolata != base64.b64decode("".join((dv.text or "").split())):
        if "#default" in (prefissi or ()):         # lxml non applica questo prefisso: differenza forse solo di forma
            return None, T("trasformazione non supportata ({alg})", alg="PrefixList #default"), copre
        return False, T("l'impronta del riferimento «{uri}» non corrisponde: documento alterato", uri=uri or T("documento")), copre
    return True, "", copre


def verifica_xmldsig(firma, radice, dati: bytes, cert) -> Tuple[Optional[bool], str, Optional[bool]]:
    """Verifica un ds:Signature: riferimenti + SignedInfo. -> (esito, messaggio, firma copre l'intero documento)"""
    if etree is None or not HAS_CRYPTO:
        return None, T("librerie lxml/cryptography non disponibili"), None
    try:
        si = firma.find(_DS + "SignedInfo")
        sv = firma.find(_DS + "SignatureValue")
        if si is None or sv is None:
            return False, T("struttura ds:Signature incompleta"), None
        indice = list(radice.iter()).index(firma)
        rifs = si.findall(_DS + "Reference")
        if not rifs:
            return False, T("nessun riferimento firmato"), None
        copre = False
        for r in rifs:
            esito, msg, c = _verifica_riferimento(r, indice, dati)
            if esito is not True:
                return esito, msg, None
            copre = copre or c
        c14n_alg = si.find(_DS + "CanonicalizationMethod").get("Algorithm", "")
        alg_uri = si.find(_DS + "SignatureMethod").get("Algorithm", "")
        canonico = _c14n(si, c14n_alg, _prefissi_c14n(si.find(_DS + "CanonicalizationMethod")))
        valore = base64.b64decode("".join((sv.text or "").split()))
        chiave = serialization.load_der_public_key(cert['tbs_certificate']['subject_public_key_info'].dump())
        nome_h = next((n for n in ("sha3-256", "sha3-384", "sha3-512", "sha224", "sha256", "sha384", "sha512", "sha1") if n in alg_uri.lower()), None)
        if nome_h is None:
            return None, T("algoritmo di firma non supportato ({alg})", alg=alg_uri), copre
        h = _HASH_CLASSI[nome_h.replace("-", "_")]()
        if "MGF1" in alg_uri or "rsa-pss" in alg_uri.lower():
            chiave.verify(valore, canonico, padding.PSS(mgf=padding.MGF1(h), salt_length=h.digest_size), h)
        elif "ecdsa" in alg_uri.lower():
            meta = len(valore) // 2
            der = encode_dss_signature(int.from_bytes(valore[:meta], "big"), int.from_bytes(valore[meta:], "big"))
            chiave.verify(der, canonico, ec.ECDSA(h))
        elif "rsa" in alg_uri.lower():
            chiave.verify(valore, canonico, padding.PKCS1v15(), h)
        else:
            return None, T("algoritmo di firma non supportato ({alg})", alg=alg_uri), copre
        return True, T("riferimenti e firma crittografica verificati: documento integro"), copre
    except InvalidSignature:
        return False, T("firma crittografica non valida: documento alterato o firma corrotta"), None
    except Exception as e:
        return None, T("verifica non eseguibile ({errore})", errore=f"{type(e).__name__}: {e}"), None


def _certificato_xades(firma, certs) -> Tuple[Optional[x509.Certificate], Optional[Controllo]]:
    """Sceglie il certificato del firmatario: quello indicato da xades:SigningCertificate, se presente."""
    nome = T("Legame firma-certificato")
    non_ca = [c for c in certs if not getattr(c, 'ca', False)]
    scelto = non_ca[0] if non_ca else (certs[0] if certs else None)
    digest_attesi = []
    for e in firma.iter():
        if isinstance(e.tag, str) and _loc(e.tag) in ("SigningCertificate", "SigningCertificateV2"):
            for cd in e.iter():
                if isinstance(cd.tag, str) and _loc(cd.tag) == "CertDigest":
                    dm, dv = cd.find(_DS + "DigestMethod"), cd.find(_DS + "DigestValue")
                    if dm is not None and dv is not None:
                        digest_attesi.append((_alg_hash_xml(dm.get("Algorithm", "")), "".join((dv.text or "").split())))
    if not digest_attesi:
        return scelto, Controllo(nome, "none", T("elemento SigningCertificate assente"))
    for algo, valore in digest_attesi:
        if not algo:
            continue
        for c in certs:
            if base64.b64encode(hashlib.new(algo, c.dump()).digest()).decode() == valore:
                return c, Controllo(nome, "ok", T("SigningCertificate corrisponde al certificato usato"))
    return scelto, Controllo(nome, "error", T("SigningCertificate indica un certificato diverso da quello incluso"))


async def analizza_xml(ris: RisultatoDoc, valida: bool = True):
    try:
        with open(ris.percorso, 'rb') as f:
            dati = f.read()
        if etree is None:
            ris.errore = T("Libreria lxml non disponibile")
            return
        radice = etree.fromstring(dati, _parser_xml())
    except Exception:
        ris.errore = T("XML malformato o non leggibile")
        return
    if ris.dimensione < 30_000_000:
        ris.fattura = riepilogo_fattura(dati)
    for firma in list(radice.iter(_DS + "Signature")):
        fi = FirmaInfo(formato="XAdES")
        certs = []
        for e in firma.iter(_DS + "X509Certificate"):
            if e.text:
                try:
                    certs.append(x509.Certificate.load(base64.b64decode("".join(e.text.split()))))
                except Exception:
                    pass
        for e in firma.iter():
            if isinstance(e.tag, str) and _loc(e.tag) == 'SigningTime' and e.text:
                fi.data_firma = parse_iso(e.text)
                fi.fonte_data = T("Elemento SigningTime (XAdES)")
                break
        if not certs:
            fi.stato, fi.esito = "error", T("Firma XML senza certificato del firmatario")
            fi.controlli.append(Controllo(T("Certificato"), "error", T("non presente nella firma")))
            ris.firme.append(fi)
            continue
        cert, legame = _certificato_xades(firma, certs)
        popola_da_cert(fi, cert)
        sv = firma.find(_DS + "SignatureValue")
        if sv is not None and sv.text:
            try:
                fi.valore_firma = base64.b64decode("".join(sv.text.split()))
            except Exception:
                pass
        sm = firma.find(_DS + "SignedInfo/" + _DS + "SignatureMethod")
        rm = firma.find(_DS + "SignedInfo/" + _DS + "Reference/" + _DS + "DigestMethod")
        fi.algo_firma = (sm.get("Algorithm", "").rsplit("#", 1)[-1] if sm is not None else "")
        fi.algo_hash = (_alg_hash_xml(rm.get("Algorithm", "")) or "") if rm is not None else ""
        if not valida:
            fi.esito = T("Verifica non eseguita (solo estrazione)")
            ris.firme.append(fi)
            continue
        fi.integrita, fi.integrita_msg, copre = verifica_xmldsig(firma, radice, dati, cert)
        fi.controlli.append(controllo_integrita(fi))
        if fi.integrita and copre is False:
            fi.controlli.append(Controllo(T("Copertura"), "warn", T("la firma copre solo una parte del documento")))
        fi.controlli.append(legame)
        msg_marca = ""
        for e in firma.iter():
            if isinstance(e.tag, str) and _loc(e.tag) == "EncapsulatedTimeStamp" and e.text and \
                    any(_loc(x.tag) == "SignatureTimeStamp" for x in e.iterancestors()):   # non le marche di contenuto o d'archivio
                try:
                    token = cms.ContentInfo.load(base64.b64decode("".join(e.text.split())))
                    cm = next((x for x in e.getparent() if isinstance(x.tag, str) and _loc(x.tag) == "CanonicalizationMethod"), None)
                    alg = cm.get("Algorithm", "") if cm is not None else ""
                    sv = firma.find(_DS + "SignatureValue")
                    fi.marca_valida, istante, fi.marca_tsa, msg_marca = await verifica_marca(token, _c14n(sv, alg, _prefissi_c14n(cm)))
                    fi.marca_temporale = istante
                except Exception as ex:
                    fi.marca_valida, msg_marca = None, T("marca non leggibile ({errore})", errore=type(ex).__name__)
                break
        fi.controlli.append(controllo_marca(fi, msg_marca))
        fi.controlli += await valida_certificato(cert, certs, fi.data_firma, fi.marca_temporale if fi.marca_valida else None)
        fi.controlli.append(controllo_algoritmi(fi, cert))
        fi.controlli.append(controllo_uso_chiave(cert))
        t = controllo_tempi(fi)
        if t is not None:
            fi.controlli.append(t)
        combina_esito(fi)
        ris.firme.append(fi)


ARCHIVIO = ArchivioFiducia()      # qui: la lettura della Trusted List usa la verifica XAdES definita sopra


# ============================================================ ORCHESTRATORE
def _tipo_reale(path: str) -> str:
    """Il tipo si riconosce dal contenuto; l'estensione conta solo se il contenuto non dice nulla."""
    with open(path, 'rb') as f:
        testa = f.read(2048)
    if _sembra_der(testa):                  # prima la busta: dentro i primi byte puo' esserci il PDF firmato
        return '.p7m'
    if b'%PDF-' in testa[:1024]:
        return '.pdf'
    t = testa.lstrip(b'\xef\xbb\xbf \r\n\t')
    if t[:1] == b'<':
        return '.xml'
    if t[:2] in (b'MI', b'MB', b'MD') or t.startswith(b'-----BEGIN'):
        return '.p7m'
    return ''


async def analizza_file(path: str, valida: bool = True) -> RisultatoDoc:
    t0 = time.time()
    nome = os.path.basename(path)
    ext = tipo_documento(nome)
    ris = RisultatoDoc(percorso=path, nome=nome, verificato=valida)
    try:
        ris.dimensione = os.path.getsize(path)
        reale = _tipo_reale(path)
        if reale and reale != ext and not (reale == '.p7m' and ext == '.p7s'):
            if ext in ESTENSIONI_VERIFICA:
                ris.note.append(T("L'estensione {ext} non corrisponde al contenuto: analizzato come {reale}", ext=ext, reale=reale))
            ext = reale
        ris.formato = {'.p7m': 'CAdES', '.p7s': 'CAdES', '.pdf': 'PAdES', '.xml': 'XAdES'}.get(ext, '?')
        ris.sha256 = await asyncio.to_thread(sha256_file, path)
        if ext in ('.p7m', '.p7s'):
            await analizza_p7m(ris, valida)
        elif ext == '.pdf':
            await analizza_pdf(ris, valida)
        elif ext == '.xml':
            await analizza_xml(ris, valida)
        else:
            ris.errore = T("Formato non supportato")
    except PermissionError:
        ris.errore = T("Accesso al file negato")
    except Exception as e:
        ris.errore = T("Errore imprevisto: {errore}", errore=f"{type(e).__name__}: {e}")
    ris.durata = time.time() - t0
    ris.finalizza()
    return ris


# ============================================================ REPORT / EXPORT
def report_testuale(r: RisultatoDoc) -> str:
    L = [f"{T('File')}: {r.nome}", f"{T('Percorso')}: {r.percorso}", f"{T('Formato')}: {r.formato}",
         f"{T('Dimensione')}: {fmt_size(r.dimensione)}", f"SHA-256: {r.sha256}",
         f"{T('Esito complessivo')}: {etichetta_doc(r)} - {r.esito}", f"{T('Firme rilevate')}: {len(r.firme)}"]
    if r.nome_contenuto and r.formato == 'CAdES':
        L.append(f"{T('Documento contenuto')}: {r.nome_contenuto} ({T(r.tipo_contenuto)})")
    if r.estr_esito:
        L.append(f"{T('Estrazione')}: {ETICHETTA_ESTRAZIONE[r.estr_esito]} - {r.estr_dettaglio}")
    L += [f"{T('Nota')}: {n}" for n in r.note]
    for i, f in enumerate(r.firme, 1):
        L += ["", f"--- {T(f.tipo)} {i} ---", f"{T('Firmatario')}: {f.firmatario}"]
        if f.identificativo:
            L.append(f"{T('Identificativo')}: {f.identificativo}")
        if f.organizzazione:
            L.append(f"{T('Organizzazione')}: {f.organizzazione}")
        L.append(f"{T('Data e ora firma')}: {fmt_dt(f.data_firma)}" + (f"  [{f.fonte_data}]" if f.fonte_data else ""))
        if f.data_pdf_m:
            L.append(f"{T('Data /M del PDF')}: {fmt_dt(f.data_pdf_m)}")
        if f.marca_temporale:
            L.append(f"{T('Marca temporale')}: {fmt_dt(f.marca_temporale)}")
        L += [f"{T('Emittente')}: {f.emittente}",
              T("Certificato valido dal {inizio} al {fine}", inizio=fmt_data(f.valido_dal), fine=fmt_data(f.valido_al)),
              f"{T('Esito')}: {etichetta_firma(f)} - {f.esito}", f"{T('Controlli')}:"]
        simboli = {"ok": "[OK]", "warn": "[!!]", "error": "[KO]", "none": "[--]"}
        L += [f"  {simboli[c.stato]} {c.nome}: {c.dettaglio}" for c in f.controlli]
        if f.indicazione:
            L.append(T("Esito ETSI EN 319 102-1: {ind}", ind=f.indicazione) + (f" / {f.sotto_indicazione}" if f.sotto_indicazione else "")
                     + " · " + T("qualificazione: {q}", q=f.qualifica))
        if f.requisiti:
            L.append(T("Convalida eIDAS (art. {n})", n=f.articolo) + f": {f.conclusione}")
            L += [f"  {simboli[r.stato]} {r.codice.replace('art32.', '')}) {r.nome}: {r.dettaglio}" for r in f.requisiti]
        L += [f"{T('Nota')}: {n}" for n in f.note]
    L += ["", T("Verifica eseguita il {data} con {app}", data=fmt_dt(datetime.datetime.now().astimezone()), app=f"{APP_NAME} {APP_VERSION}"),
          f"{ARCHIVIO.tsl_descrizione}", AVVERTENZA_CONVALIDA]
    return "\n".join(L)


def cella_csv(v):
    """Testo di una cella CSV: Excel eseguirebbe come formula quello che inizia con = + - @, e nomi e oggetti li scrive chi
    ha creato il documento. L'apostrofo davanti lo lascia testo; numeri e telefoni ("+39 06...") restano come sono."""
    if isinstance(v, str) and (v[:1] in ("=", "@", "\t", "\r") or v[:1] in ("+", "-") and not re.fullmatch(r"[+-][\d\s().,/-]*", v)):
        return "'" + v
    return v


AVVERTENZA_CONVALIDA = T("Convalida tecnica eseguita secondo i requisiti dell'art. 32 (e 32 bis, 40) del Regolamento (UE) 910/2014 "
                          "e le norme ETSI EN 319 102-1 / TS 119 172-4. Pergamena non è un servizio di convalida qualificato "
                          "(art. 33): quello può offrirlo solo un prestatore di servizi fiduciari qualificato.")


def _html_convalida(fi, colori_testo, simbolo) -> str:
    if not fi.indicazione:
        return ""
    e = html.escape
    etsi = T("Esito ETSI EN 319 102-1: {ind}", ind=fi.indicazione) + (f" / {fi.sotto_indicazione}" if fi.sotto_indicazione else "") \
        + " · " + T("qualificazione: {q}", q=fi.qualifica)
    if not fi.requisiti:
        return f"<p><small>{e(etsi)}</small></p>"
    voci = "".join(f"<li><span aria-hidden='true' style='color:{colori_testo[r.stato]};font-weight:700'>{simbolo[r.stato]}</span> "
                   f"<span class='sr'>{e(STATO_CONTROLLO[r.stato])}: </span>{e(r.codice.replace('art32.', ''))}) {e(r.nome)}: {e(r.dettaglio)}</li>"
                   for r in fi.requisiti)
    return (f"<p style='margin:8px 0 0'><b style='color:{colori_testo[fi.conclusione_stato]}'>"
            f"{e(T('Convalida eIDAS (art. {n})', n=fi.articolo))}: {e(fi.conclusione)}</b><br><small>{e(etsi)}</small></p><ul>{voci}</ul>")


def html_rapporto(risultati: List[RisultatoDoc]) -> str:
    colori = {"ok": "#11714D", "warn": "#E8A317", "error": "#B92C49", "none": "#5F6376"}
    testo_badge = {"ok": "#fff", "warn": "#101828", "error": "#fff", "none": "#fff"}     # contrasto >= 4.5:1
    colori_testo = {"ok": "#11714D", "warn": "#8A5800", "error": "#B92C49", "none": "#5F6376"}
    e = html.escape
    tot = {k: sum(1 for r in risultati if r.stato == k) for k in colori}
    righe = []
    for r in risultati:
        estr = (f"<br><small>{e(T('Estrazione'))}: {e(ETICHETTA_ESTRAZIONE[r.estr_esito])} · {e(r.estr_dettaglio)}</small>"
                if r.estr_esito else "")
        righe.append(f"<tr class='doc'><td><span class='b' style='background:{colori[r.stato]};color:{testo_badge[r.stato]}'>"
                     f"{e(etichetta_doc(r))}</span></td>"
                     f"<th scope='row'><b>{e(r.nome)}</b><br><small>{e(r.formato)} · {e(fmt_size(r.dimensione))}<br>SHA-256 {e(r.sha256[:32])}…</small>{estr}</th>"
                     f"<td colspan='3'>{e(r.esito)}</td></tr>")
        for fi in r.firme:
            simbolo = {"ok": "✓", "warn": "!", "error": "✕", "none": "–"}
            controlli = "".join(f"<li><span aria-hidden='true' style='color:{colori_testo[c.stato]};font-weight:700'>{simbolo[c.stato]}</span> "
                                f"<span class='sr'>{e(STATO_CONTROLLO[c.stato])}: </span>{e(c.nome)}: {e(c.dettaglio)}</li>" for c in fi.controlli)
            righe.append(f"<tr><td></td><td>↳ {e(T(fi.tipo))}: <b>{e(fi.firmatario)}</b><br><small>{e(fi.identificativo)}</small></td>"
                         f"<td>{e(fmt_dt(fi.data_firma))}<br><small>{e(fi.fonte_data)}</small></td>"
                         f"<td>{e(fi.emittente)}<br><small>{e(T('valido'))} {e(fmt_data(fi.valido_dal))} → {e(fmt_data(fi.valido_al))}</small></td>"
                         f"<td><span class='b' style='background:{colori[fi.stato]};color:{testo_badge[fi.stato]}'>{e(etichetta_firma(fi))}</span> "
                         f"{e(fi.esito)}<ul>{controlli}</ul>{_html_convalida(fi, colori_testo, simbolo)}</td></tr>")
    ora = fmt_dt(datetime.datetime.now().astimezone())
    titolo = T("Report di verifica firme")
    doc = f"""<!doctype html><html lang="{LINGUA}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{e(titolo)}</title>
<style>body{{font:14px Segoe UI,Arial,sans-serif;margin:32px;color:#101828;background:#f2f4f8}}
h1{{color:#4C57CC;margin:0 0 4px}}table{{border-collapse:collapse;width:100%;background:#fff;border-radius:10px;overflow:hidden}}
td,th{{padding:8px 10px;border-right:1px solid #e3e7ee;vertical-align:top;text-align:left}}th{{background:#13141B;color:#fff}}
tr.doc td{{background:#f6f8fb}}.b{{color:#fff;border-radius:8px;padding:2px 8px;font-size:12px;font-weight:600}}
small{{color:#596173}}ul{{margin:6px 0 0;padding-left:18px;font-size:12px;list-style:none}}.k{{display:inline-block;margin-right:18px;font-weight:600}}
th[scope=row]{{font-weight:400;background:#f6f8fb}}caption{{text-align:left;padding:0 0 8px;color:#596173}}
.sr{{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}}</style></head><body><main>
<h1>{e(titolo)}</h1><p>{e(T("Generato il {data} con {app}", data=ora, app=f"{APP_NAME} {APP_VERSION}"))} · {e(ARCHIVIO.tsl_descrizione)}</p>
<p><span class='k'>{e(T("Totale"))}: {len(risultati)}</span><span class='k' style='color:{colori_testo["ok"]}'>{e(T("Verificati"))}: {tot['ok']}</span>
<span class='k' style='color:{colori_testo["warn"]}'>{e(T("Attenzione"))}: {tot['warn'] + tot['none']}</span><span class='k' style='color:{colori_testo["error"]}'>{e(T("Non validi"))}: {tot['error']}</span></p>
<table><caption>{e(titolo)}</caption><thead><tr><th scope='col'>{e(T("Stato"))}</th><th scope='col'>{e(T("Documento / firmatario"))}</th>
<th scope='col'>{e(T("Data e ora firma"))}</th><th scope='col'>{e(T("Emittente"))}</th><th scope='col'>{e(T("Esito e controlli"))}</th></tr></thead>
<tbody>{''.join(righe)}</tbody></table><p><small>{e(AVVERTENZA_CONVALIDA)}</small></p></main></body></html>"""
    return doc


def esporta_html(risultati: List[RisultatoDoc], path: str):
    with open(path, 'w', encoding='utf-8') as f:
        f.write(html_rapporto(risultati))
