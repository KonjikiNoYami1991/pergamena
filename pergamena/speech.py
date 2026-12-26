"""Lettura ad alta voce, una frase alla volta, con le voci di sistema."""
from __future__ import annotations

import re
import shutil

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

from .paths import child_env

STOPWORDS = {
    "it": {"il", "di", "che", "la", "e", "per", "un", "una", "sono", "con", "del", "della", "non", "è"},
    "en": {"the", "of", "and", "to", "in", "is", "that", "for", "with", "are", "this", "not"},
    "fr": {"le", "la", "les", "des", "et", "est", "une", "pour", "dans", "que", "pas", "du"},
    "de": {"der", "die", "das", "und", "ist", "nicht", "mit", "ein", "eine", "den", "von", "zu"},
    "es": {"el", "la", "los", "que", "y", "es", "una", "para", "con", "por", "del", "no"},
}


def sentences(text: str) -> list[str]:
    """Divide in frasi senza spezzare abbreviazioni comuni e numeri."""
    parts = re.split(r"(?<=[.!?…])\s+(?=[«\"“(]?[A-ZÀ-Ý0-9])", text.strip())
    out: list[str] = []
    for part in parts:
        if out and re.search(r"\b(?:[A-Z]|art|artt|dott|sig|prof|ing|avv|pag|n|cfr|es|ecc|Dr|Mr|Mrs)\.$",
                             out[-1], re.IGNORECASE):
            out[-1] += " " + part
        elif part:
            out.append(part)
    return out


def guess_language(text: str, default: str = "it") -> str:
    words = re.findall(r"\w+", text.lower())[:400]
    scores = {lang: sum(w in stop for w in words) for lang, stop in STOPWORDS.items()}
    best = max(scores, key=scores.get)
    return best if scores[best] >= 2 else default


def backend() -> str:
    for name in ("spd-say", "espeak-ng", "espeak"):
        if shutil.which(name):
            return name
    return ""


class Speaker(QObject):
    sentenceStarted = Signal(int)
    finished = Signal()
    stateChanged = Signal(str)      # "playing" | "paused" | "stopped"
    failed = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.items: list[str] = []
        self.index = 0
        self.rate = 0               # da -100 a 100
        self.lang = "it"
        self.state = "stopped"
        self._proc: QProcess | None = None

    def start(self, items: list[str], index: int = 0) -> None:
        self._kill()
        self.items, self.index = items, index
        if not backend():
            self.failed.emit("Per la lettura ad alta voce serve speech-dispatcher.\n\n"
                             "Debian/Ubuntu:  sudo apt install speech-dispatcher espeak-ng\n"
                             "Fedora:  sudo dnf install speech-dispatcher-utils espeak-ng\n"
                             "Arch:  sudo pacman -S speech-dispatcher espeak-ng")
            return
        self._speak()

    def _set(self, state: str) -> None:
        self.state = state
        self.stateChanged.emit(state)

    def _speak(self) -> None:
        if self.index >= len(self.items):
            self._set("stopped")
            self.finished.emit()
            return
        name, text = backend(), self.items[self.index]
        if name == "spd-say":
            args = ["-w", "-l", self.lang, "-r", str(self.rate), "--", text]
        else:
            args = ["-v", self.lang, "-s", str(int(175 * (1 + self.rate / 150))), "--", text]
        proc = QProcess(self)
        env = QProcessEnvironment()
        for k, v in child_env().items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
        proc.finished.connect(lambda code, _st, p=proc: self._ended(p, code))
        self._proc = proc
        self._set("playing")
        self.sentenceStarted.emit(self.index)
        proc.start(name, args)

    def _ended(self, proc: QProcess, code: int) -> None:
        proc.deleteLater()
        if proc is not self._proc:
            return
        self._proc = None
        if code != 0:
            self._set("stopped")
            self.failed.emit("Il sintetizzatore vocale di sistema ha dato un errore. "
                             "Prova da terminale:  spd-say ciao")
            return
        self.index += 1
        self._speak()

    def _kill(self) -> None:
        proc, self._proc = self._proc, None
        if proc is not None:
            proc.kill()
            if backend() == "spd-say":
                QProcess.startDetached("spd-say", ["-C"])

    def pause(self) -> None:
        if self.state == "playing":
            self._kill()
            self._set("paused")

    def resume(self) -> None:
        if self.state == "paused":
            self._speak()

    def skip(self, by: int) -> None:
        if self.items:
            self._kill()
            self.index = max(0, min(len(self.items) - 1, self.index + by))
            self._speak()

    def stop(self) -> None:
        self._kill()
        if self.state != "stopped":
            self._set("stopped")
