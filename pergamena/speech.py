"""Lettura ad alta voce, una frase alla volta, con le voci di sistema."""
from __future__ import annotations

import os
import re
import subprocess
from functools import lru_cache

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, Signal

from . import paths
from .i18n import tr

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
    if paths.WINDOWS:
        return "powershell"
    for name in ("say",) if paths.MACOS else ("spd-say", "espeak-ng", "espeak"):
        if paths.find(name):
            return name
    return ""


@lru_cache
def mac_voice(lang: str) -> str:
    """Una voce di macOS nella lingua chiesta («Alice   it_IT   # Ciao!»), vuoto se manca."""
    try:
        text = paths.run(["say", "-v", "?"], timeout=10).stdout.decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        return ""
    voices = [m[1] for m in re.finditer(rf"^(.+?)\s+{lang}[_-]\w+\s+#", text, re.MULTILINE)]
    return next((v for v in voices if v == "Samantha"), voices[0] if voices else "")


# testo, lingua e velocità passano dall'ambiente: niente virgolette da proteggere
WINDOWS_SPEAK = (
    "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$v = $s.GetInstalledVoices() | Where-Object { $_.Enabled -and "
    "$_.VoiceInfo.Culture.TwoLetterISOLanguageName -eq $env:PERGAMENA_LANG } | Select-Object -First 1; "
    "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; $s.Rate = [int]$env:PERGAMENA_RATE; $s.Speak($env:PERGAMENA_TEXT)")


def command(name: str, text: str, lang: str, rate: int) -> tuple[str, list[str], dict[str, str], str]:
    """Programma, argomenti, ambiente e testo da passare su stdin. `rate` va da -100 a 100."""
    words = str(int(175 * (1 + rate / 150)))
    if name == "powershell":
        program = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0",
                               "powershell.exe")
        return program, ["-NoProfile", "-NonInteractive", "-Command", WINDOWS_SPEAK], {
            "PERGAMENA_TEXT": text, "PERGAMENA_LANG": lang, "PERGAMENA_RATE": str(round(rate / 10))}, ""
    if name == "say":
        voice = mac_voice(lang)
        return "say", [*(("-v", voice) if voice else ()), "-r", words, "-f", "-"], {}, text
    if name == "spd-say":
        return name, ["-w", "-l", lang, "-r", str(rate), "--", text], {}, ""
    return name, ["-v", lang, "-s", words, "--", text], {}, ""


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
            self.failed.emit(tr("Per la lettura ad alta voce serve speech-dispatcher.\n\n")
                             + paths.install_hint("spd-say"))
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
        name, args, extra, data = command(backend(), self.items[self.index], self.lang, self.rate)
        proc = QProcess(self)
        env = QProcessEnvironment()
        for k, v in {**paths.child_env(), **extra}.items():
            env.insert(k, v)
        proc.setProcessEnvironment(env)
        proc.finished.connect(lambda code, _st, p=proc: self._ended(p, code))
        self._proc = proc
        self._set("playing")
        self.sentenceStarted.emit(self.index)
        proc.start(name, args)
        if data:
            proc.write(data.encode())
        proc.closeWriteChannel()

    def _ended(self, proc: QProcess, code: int) -> None:
        proc.deleteLater()
        if proc is not self._proc:
            return
        self._proc = None
        if code != 0:
            self._set("stopped")
            self.failed.emit(tr("Il sintetizzatore vocale di sistema ha dato un errore. "
                             "Controlla le voci nelle impostazioni del sistema."))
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
