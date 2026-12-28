"""Da pagina web a PDF, con il browser che c'è già sul computer.

Pergamena non si porta dietro un browser, che peserebbe centinaia di megabyte: chiede a Chrome, Edge, Chromium,
Brave o Vivaldi di aprire la pagina senza finestra e di stamparla in PDF. La pagina la scarica il browser.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
from pathlib import Path

from .engine import PdfError
from .i18n import tr

_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge",
          "microsoft-edge-stable", "brave-browser", "vivaldi", "vivaldi-stable")
_WINDOWS = ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe",
            "BraveSoftware/Brave-Browser/Application/brave.exe", "Chromium/Application/chrome.exe",
            "Vivaldi/Application/vivaldi.exe")
_MACOS = ("Google Chrome.app/Contents/MacOS/Google Chrome", "Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
          "Chromium.app/Contents/MacOS/Chromium", "Brave Browser.app/Contents/MacOS/Brave Browser",
          "Vivaldi.app/Contents/MacOS/Vivaldi")
HINT = (tr("Per trasformare una pagina web in PDF serve uno di questi browser: Chrome, Edge, Chromium, Brave o "
           "Vivaldi. "
        "Firefox e Safari non sanno farlo senza finestra: da lì usa Stampa e poi «Salva come PDF»."))


def browser() -> str | None:
    """Il primo browser adatto installato, o None."""
    if custom := os.environ.get("PERGAMENA_BROWSER"):
        return custom if os.access(custom, os.X_OK) else None
    if sys.platform == "win32":
        roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        places = [Path(r) / p for p in _WINDOWS for r in roots if r]
    elif sys.platform == "darwin":
        places = [root / p for p in _MACOS for root in (Path("/Applications"), Path.home() / "Applications")]
    else:
        places = [Path(found) for name in _NAMES if (found := shutil.which(name))]
    return next((str(p) for p in places if p.is_file()), None)


def address(text: str) -> str:
    """Un indirizzo completo e sicuro da passare al browser: solo http, https o un file HTML del computer."""
    text = text.strip()
    if not text:
        raise PdfError(tr("Scrivi l'indirizzo della pagina."))
    if os.path.isfile(text):
        return Path(text).resolve().as_uri()
    if "://" not in text:
        text = "https://" + text
    parts = urllib.parse.urlsplit(text)
    if parts.scheme not in ("http", "https", "file") or (parts.scheme != "file" and not parts.hostname):
        raise PdfError(tr("L'indirizzo deve essere una pagina web, per esempio https://www.esempio.it"))
    if any(c.isspace() or ord(c) < 32 for c in text):
        raise PdfError(tr("Nell'indirizzo non possono esserci spazi."))
    return text


def to_pdf(url: str, out: str, *, header: bool = False, wait: int = 20, program: str | None = None) -> None:
    """Stampa la pagina in `out`. `wait` è quanti secondi al massimo si aspetta che finisca di caricarsi."""
    program = program or browser()
    if not program:
        raise PdfError(HINT)
    url = address(url)
    flags = 0x08000000 if sys.platform == "win32" else 0            # niente finestra nera di console
    with tempfile.TemporaryDirectory(prefix="pergamena-", ignore_cleanup_errors=True) as profile:
        made = Path(profile) / "pagina.pdf"
        cmd = [program, "--headless", "--disable-gpu", "--no-first-run", "--disable-extensions",
               "--disable-component-update", "--disable-background-networking",
               f"--user-data-dir={Path(profile) / 'profilo'}", f"--print-to-pdf={made}", f"--timeout={wait * 1000}"]
        if not header:
            cmd.append("--no-pdf-header-footer")
        if os.environ.get("PERGAMENA_BROWSER_NO_SANDBOX"):          # solo per le prove in un contenitore
            cmd.append("--no-sandbox")
        try:
            done = subprocess.run([*cmd, url], capture_output=True, timeout=wait + 40, creationflags=flags)
        except subprocess.TimeoutExpired as exc:
            raise PdfError(tr("La pagina non ha finito di caricarsi in tempo.")) from exc
        except OSError as exc:
            raise PdfError(tr("Non riesco ad avviare il browser: {0}").format(exc.strerror or exc)) from exc
        if not made.is_file() or made.stat().st_size < 200:
            detail = done.stderr.decode(errors="replace").strip().splitlines()[-1:] or [""]
            raise PdfError(tr("Il browser non è riuscito a stampare la pagina: controlla l'indirizzo e la "
                              "connessione. ")
                           + detail[0][-160:])
        shutil.copyfile(made, out)
