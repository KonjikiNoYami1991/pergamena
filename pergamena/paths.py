"""Percorsi, ambiente dei processi esterni e log."""
from __future__ import annotations

import logging
import logging.handlers
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

from .i18n import tr

ASSETS = Path(__file__).resolve().parent / "assets"
WINDOWS, MACOS = sys.platform == "win32", sys.platform == "darwin"


def _folder(xdg: str, linux: str, windows: str, mac: str) -> Path:
    """Cartella dell'utente secondo le abitudini del sistema; XDG_*, se c'è, vale ovunque."""
    value = Path(os.environ.get(xdg, ""))
    if value.is_absolute():
        path = value / "pergamena"
    elif WINDOWS:
        path = Path(os.environ.get(windows) or Path.home() / "AppData" / "Local") / "Pergamena"
    elif MACOS:
        path = Path.home() / "Library" / mac / "Pergamena"
    else:
        path = Path.home() / linux / "pergamena"
    path.mkdir(parents=True, exist_ok=True)
    return path


def config_dir() -> Path:
    return _folder("XDG_CONFIG_HOME", ".config", "APPDATA", "Application Support")


def data_dir() -> Path:
    return _folder("XDG_DATA_HOME", ".local/share", "LOCALAPPDATA", "Application Support")


def state_dir() -> Path:
    return _folder("XDG_STATE_HOME", ".local/state", "LOCALAPPDATA", "Logs")


def log_file() -> Path:
    return state_dir() / "pergamena.log"


def setup_logging() -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()] if sys.stderr else []
    try:
        handlers.append(logging.handlers.RotatingFileHandler(
            log_file(), maxBytes=512_000, backupCount=2, encoding="utf-8"))
    except OSError:
        pass  # home in sola lettura: resta il log su stderr
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    # pyHanko scrive traceback interi anche per firme semplicemente non attendibili
    logging.getLogger("pyhanko").setLevel(logging.CRITICAL)
    logging.getLogger("pyhanko_certvalidator").setLevel(logging.CRITICAL)


def child_env() -> dict[str, str]:
    """Ambiente per i programmi di sistema.

    PyInstaller cambia LD_LIBRARY_PATH: senza ripristinarlo, tesseract e
    speech-dispatcher caricherebbero le nostre librerie al posto delle loro.
    """
    env = dict(os.environ)
    if getattr(sys, "frozen", False):
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original:
            env["LD_LIBRARY_PATH"] = original
    return env


def run(cmd: list[str], *, data: bytes | None = None, timeout: float = 30, cwd: Path | None = None,
        env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, input=data, capture_output=True, timeout=timeout, cwd=cwd,
                          env={**child_env(), **(env or {})}, check=False,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


# dove cercare i programmi quando non sono nel PATH: gli installatori per Windows non lo toccano
# e le app aperte dal Finder non vedono quello di Homebrew
_NAMES = {"gs": ("gs", "gswin64c", "gswin32c"), "soffice": ("soffice", "libreoffice")}
_WINDOWS_PLACES = {"tesseract": ("Tesseract-OCR/tesseract.exe",),
                   "soffice": ("LibreOffice/program/soffice.com", "LibreOffice/program/soffice.exe"),
                   "gs": ("gs/gs*/bin/gswin64c.exe", "gs/gs*/bin/gswin32c.exe")}


def find(program: str) -> str | None:
    """Percorso di un programma del sistema: tesseract, gs, soffice, spd-say…"""
    if WINDOWS:
        roots = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)")]
        roots.append(os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs"))
        for root in filter(None, roots):
            for place in _WINDOWS_PLACES.get(program, ()):
                found = sorted(Path(root).glob(place), key=lambda p: [int(n) for n in re.findall(r"\d+", str(p))])
                if found:
                    return str(found[-1])
    for name in _NAMES.get(program, (program,)):
        if path := shutil.which(name):
            return path
        if MACOS:
            for folder in ("/opt/homebrew/bin", "/usr/local/bin", "/Applications/LibreOffice.app/Contents/MacOS"):
                if os.access(f"{folder}/{name}", os.X_OK):
                    return f"{folder}/{name}"
    return None


# programma: (Windows, macOS, Debian, Fedora, Arch)
_PACKAGES = {
    "tesseract": ("UB-Mannheim.TesseractOCR", "tesseract tesseract-lang", "tesseract-ocr tesseract-ocr-ita",
                  "tesseract tesseract-langpack-ita", "tesseract tesseract-data-ita tesseract-data-eng"),
    "gs": ("ArtifexSoftware.GhostScript", "ghostscript", "ghostscript", "ghostscript", "ghostscript"),
    "soffice": ("TheDocumentFoundation.LibreOffice", "--cask libreoffice", "libreoffice", "libreoffice",
                "libreoffice-fresh"),
    "spd-say": ("", "", "speech-dispatcher espeak-ng", "speech-dispatcher-utils espeak-ng",
                "speech-dispatcher espeak-ng"),
}


def install_hint(program: str) -> str:
    """Il comando per installare un programma su questo sistema."""
    windows, mac, debian, fedora, arch = _PACKAGES[program]
    if WINDOWS:
        return tr("Da PowerShell:  winget install -e --id {0}").format(windows)
    if MACOS:
        return tr("Dal Terminale, con Homebrew (brew.sh):  brew install {0}").format(mac)
    return (tr("Debian/Ubuntu:  sudo apt install {0}\nFedora:  sudo dnf install "
               "{1}\nArch:  sudo pacman -S {2}").format(debian, fedora, arch))
