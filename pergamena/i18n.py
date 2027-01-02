"""Lingue dell'interfaccia.

I testi nel codice sono in italiano e fanno da chiave: `tr("Apri…")` restituisce la traduzione nella lingua in
uso, oppure il testo stesso se manca. La lingua si decide una volta, al primo testo richiesto: quella scelta nelle
impostazioni, altrimenti quella decisa da chi amministra il computer (`machine`), altrimenti quella del sistema,
altrimenti l'inglese. Cambiarla richiede di riaprire Pergamena, perché molti testi vengono preparati all'avvio.
"""
from __future__ import annotations

import functools
import json
import os
import re
import sys
from pathlib import Path

# codice: nome della lingua scritto in quella lingua
LANGUAGES = {"it": "Italiano", "en": "English", "fr": "Français", "de": "Deutsch", "es": "Español",
             "pt": "Português"}
SOURCE, FALLBACK = "it", "en"
_FOLDER = Path(__file__).resolve().parent / "assets" / "lang"


def _mac_languages() -> list[str]:
    """Le «Lingue preferite» del Mac: prima quelle scelte per la sola Pergamena, poi quelle di tutto il sistema.

    Si leggono dalle preferenze e non da Qt, che su un Mac vero ha risposto inglese anche con l'italiano al primo posto.
    """
    import subprocess

    from . import APP_ID
    names: list[str] = []
    for domain in (APP_ID, "-g"):
        try:
            done = subprocess.run(["/usr/bin/defaults", "read", domain, "AppleLanguages"], capture_output=True,
                                  text=True, timeout=5, check=False)
        except (OSError, subprocess.SubprocessError):
            continue
        if done.returncode == 0:
            names += re.findall(r"[A-Za-z]{2,3}(?:[-_][A-Za-z0-9]+)*", done.stdout)
    return names


def wanted() -> list[str]:
    """Le lingue che il sistema chiede, dalla preferita in giù, come le scrive lui."""
    names = _mac_languages() if sys.platform == "darwin" else []
    try:
        from PySide6.QtCore import QLocale
        names += [*QLocale.system().uiLanguages(), QLocale.system().name()]
    except Exception:
        pass
    return [n for n in (*names, *(os.environ.get(k, "") for k in ("LC_ALL", "LC_MESSAGES", "LANG"))) if n]


def system_language() -> str:
    """La prima lingua del sistema che Pergamena conosce."""
    for name in wanted():
        code = re.split(r"[-_.@]", name.strip().lower())[0]
        if code in LANGUAGES:
            return code
    return FALLBACK


def _saved() -> str | None:
    """La scelta nelle impostazioni, letta dal file senza caricare altro: vuota vuol dire «segui il sistema», None mai scelta."""
    try:
        from .paths import config_dir
        text = (config_dir() / "pergamena.ini").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = re.search(r"^language=[ \t]*\"?([a-z]{2}|)\"?[ \t]*$", text, re.M)
    return found[1] if found else None


def _choose() -> str:
    from . import machine
    saved = _saved()
    if saved is None:           # nessuna scelta dell'utente: quella di chi amministra il computer, se c'è
        saved = machine.defaults().get("language", "").lower()
    for code in (os.environ.get("PERGAMENA_LANG", "").strip().lower(), saved):
        if code in LANGUAGES:
            return code
    return system_language()


@functools.cache
def _load(code: str) -> dict[str, str]:
    if code == SOURCE:
        return {}
    try:
        data = json.loads((_FOLDER / f"{code}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: v for k, v in data.items() if isinstance(v, str) and v}


_state: dict = {}


def _start() -> dict:
    """Sceglie la lingua al primo testo richiesto, non all'importazione: `paths` usa a sua volta tr()."""
    if not _state:
        use(SOURCE)          # finché si sceglie, chi chiede un testo lo riceve com'è scritto
        use(_choose())
    return _state


def language() -> str:
    return _start()["language"]


def decimal(text: str) -> str:
    """Un numero scritto col punto, con il separatore decimale della lingua in uso: 2.4 in inglese, 2,4 altrove."""
    return text if language() == "en" else text.replace(".", ",")


def tr(text: str) -> str:
    state = _state or _start()
    return state["table"].get(text) or state["second"].get(text) or text


def source(text: str, keys: tuple[str, ...]) -> str:
    """Il testo italiano di un nome di serie scritto in una lingua qualsiasi; se non è fra `keys`, il nome stesso.

    Serve per i nomi che finiscono nelle impostazioni (i preset): chi cambia lingua li ritrova.
    """
    for key in keys:
        if text == key or any(_load(code).get(key) == text for code in LANGUAGES):
            return key
    return text


def use(code: str) -> None:
    """Cambia lingua. I testi già preparati non cambiano: nell'app serve solo all'avvio, il resto sono prove."""
    code = code if code in LANGUAGES else FALLBACK
    _state.update(language=code, table=_load(code),
                  second=_load(FALLBACK) if code not in (SOURCE, FALLBACK) else {})
