"""Percorsi, ambiente dei processi esterni e log."""
from __future__ import annotations

import logging
import logging.handlers
import os
import subprocess
import sys
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "assets"


def _xdg(var: str, default: str) -> Path:
    value = os.environ.get(var, "")
    base = Path(value) if value.startswith("/") else Path.home() / default
    return base / "pergamena"


def config_dir() -> Path:
    path = _xdg("XDG_CONFIG_HOME", ".config")
    path.mkdir(parents=True, exist_ok=True)
    return path


def state_dir() -> Path:
    path = _xdg("XDG_STATE_HOME", ".local/state")
    path.mkdir(parents=True, exist_ok=True)
    return path


def log_file() -> Path:
    return state_dir() / "pergamena.log"


def setup_logging() -> None:
    handlers: list[logging.Handler] = [logging.StreamHandler()]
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


def run(cmd: list[str], *, data: bytes | None = None, timeout: float = 30) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, input=data, capture_output=True, timeout=timeout,
                          env=child_env(), check=False)
