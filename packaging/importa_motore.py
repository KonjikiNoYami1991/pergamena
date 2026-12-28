"""Ricava pergamena/motore_firme.py da P7MReader.py: il motore di verifica delle firme resta uno solo.

Uso:  python packaging/importa_motore.py ../p7mreader

Non modificare a mano il file generato: le correzioni al motore si fanno in P7MReader (e PostaReader) e poi si
rilancia questo script. Se il sorgente cambia forma e una sostituzione non trova più il suo punto, lo script si ferma.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
TARGET = PROJECT / "pergamena" / "motore_firme.py"
TSL = PROJECT / "pergamena" / "assets" / "TSL-IT.xml"

HEADER = '''# File generato da packaging/importa_motore.py: non modificare a mano.
"""Motore di verifica delle firme digitali (PAdES, CAdES, XAdES) di P7MReader {version}.

Origine: https://github.com/KonjikiNoYami1991/p7mreader, licenza GNU GPL v3.0.
Differenze: niente interfaccia grafica, testi solo in italiano, impostazioni e cache fornite da Pergamena,
password per i PDF cifrati. Regole ed esiti sono gli stessi. Importarlo legge la Trusted List: farlo in un thread.
"""
# ruff: noqa
'''

SETTINGS = '''# ============================================================ IMPOSTAZIONI (di Pergamena: verifica.py)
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


'''


def between(text: str, start: str, end: str) -> tuple[int, int]:
    if text.count(start) != 1:
        sys.exit(f"Punto non trovato o ripetuto in P7MReader.py: {start!r}")
    a = text.index(start)
    b = text.find(end, a)
    if b < 0:
        sys.exit(f"Fine non trovata in P7MReader.py: {end!r}")
    return a, b


def cut(text: str, start: str, end: str, new: str = "") -> str:
    a, b = between(text, start, end)
    return text[:a] + new + text[b:]


def swap(text: str, old: str, new: str) -> str:
    if text.count(old) != 1:
        sys.exit(f"Atteso una volta sola in P7MReader.py: {old!r} ({text.count(old)})")
    return text.replace(old, new)


def convert(source: str) -> str:
    version = re.search(r'^APP_VERSION = "([^"]+)"', source, re.M).group(1)
    a, _ = between(source, "from __future__ import annotations\n", "\n")
    _, b = between(source, "def esporta_html(",
                   "# ============================================================ RAPPORTO DI CONVALIDA ETSI")
    code = source[a:b]
    code = cut(code, "from PyQt6 import sip", "# cryptography 51 depreca DSA",
               "from . import __version__\nfrom .paths import ASSETS, config_dir\n\n")
    code = swap(code, "import subprocess\n", "import contextvars\nimport subprocess\n")
    code = swap(code, 'APP_NAME = "P7MReader"', 'APP_NAME = "Pergamena"')
    code = swap(code, f'APP_VERSION = "{version}"', f'APP_VERSION = __version__\nVERSIONE_MOTORE = "{version}"')
    code = cut(code, "# ============================================================ IMPOSTAZIONI",
               "# ============================================================ UTILITA'", SETTINGS)
    code = cut(code, "def _percorsi_tsl_distribuita()", "def _tag_locale(",
               'def _percorsi_tsl_distribuita() -> List[str]:\n    return [str(ASSETS / "TSL-IT.xml")]\n\n\n')
    code = swap(code, 'reader.decrypt("")', "reader.decrypt(PASSWORD_PDF.get().encode())")
    code = cut(code, "def esporta_csv(", "AVVERTENZA_CONVALIDA = ")
    code = swap(code, "P7MReader non è un servizio", "Pergamena non è un servizio")
    leftovers = [w for w in ("PyQt6", "_MEIPASS", "P7MREADER") if w in code]
    if leftovers:
        sys.exit(f"Restano parti da togliere: {leftovers}")
    return HEADER.format(version=version) + code.rstrip() + "\n"


def main() -> int:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    origin = Path(sys.argv[1])
    code = convert((origin / "P7MReader.py").read_text(encoding="utf-8"))
    compile(code, str(TARGET), "exec")
    TARGET.write_text(code, encoding="utf-8", newline="\n")
    shutil.copyfile(origin / "TSL-IT.xml", TSL)
    print(f"Scritto {TARGET.relative_to(PROJECT)}: {code.count(chr(10))} righe")
    return 0


if __name__ == "__main__":
    sys.exit(main())
