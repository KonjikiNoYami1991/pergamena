#!/usr/bin/env python3
"""Scrive il testo della pagina di una versione su GitHub (Markdown, inglese e poi italiano).

Uso: python packaging/release_notes.py [--since 0.14.0] [--version 0.14.1] > note.md
Le novità vengono da CHANGELOG in pergamena/__init__.py: senza --since quelle della versione corrente, con --since
tutte quelle delle versioni successive a quella indicata (di solito l'ultima pubblicata). Il resto è il modello qui
sotto: quale file scaricare, i comandi unici, come controllare le impronte, che cosa non è stato provato.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REPO = "https://github.com/KonjikiNoYami1991/pergamena"
RAW = "https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main"


def source() -> tuple[str, tuple]:
    """Versione e novità lette dal sorgente senza importare il programma (che vorrebbe Qt)."""
    text = (ROOT / "pergamena" / "__init__.py").read_text(encoding="utf-8")
    space: dict = {}
    start = text.index("CHANGELOG = (")
    depth, end = 0, start
    for end in range(text.index("(", start), len(text)):
        depth += {"(": 1, ")": -1}.get(text[end], 0)
        if depth == 0:
            break
    exec(text[start:end + 1], space)  # noqa: S102 - testo del nostro stesso repository
    version = re.search(r'__version__ = "([^"]+)"', text).group(1)
    return version, space["CHANGELOG"]


def key(version: str) -> tuple:
    return tuple(int(n) for n in version.split("."))


def news(log: tuple, version: str, since: str | None) -> list[tuple[str, tuple]]:
    if since is None:
        return [(v, items) for v, _, items in log if v == version]
    return [(v, items) for v, _, items in log if key(since) < key(v) <= key(version)]


def bullets(found: list, english: dict | None) -> str:
    lines = []
    for version, items in found:
        if len(found) > 1:
            lines.append(f"**{version}**\n")
        lines += [f"- {english.get(i, i) if english is not None else i}." for i in items]
        if len(found) > 1:
            lines.append("")
    return "\n".join(lines).strip()


FILES = (
    ("Debian 13, Ubuntu 24.04, Mint 22", "pergamena_{v}_amd64.deb", "pergamena_{v}_arm64.deb",
     "sudo apt install ./pergamena_*.deb"),
    ("Fedora 43", "pergamena-{v}-1.x86_64.rpm", "pergamena-{v}-1.aarch64.rpm", "sudo dnf install ./pergamena-*.rpm"),
    ("Arch, CachyOS, Manjaro", "pergamena-{v}-1-x86_64.pkg.tar.zst", "pergamena-{v}-1-aarch64.pkg.tar.zst",
     "sudo pacman -U ./pergamena-*.pkg.tar.zst"),
    ("Windows 10, 11", "Pergamena-{v}-windows-x64-setup.exe", "", ""),
    ("Windows, portable", "Pergamena-{v}-windows-x64.zip", "", ""),
    ("Windows, GPO", "Pergamena-{v}-windows-x64.msi", "", ""),
    ("macOS 14+", "", "Pergamena-{v}-macos-arm64.zip", ""),
)


def table(v: str, it: bool) -> str:
    docs = f"{REPO}/blob/main/docs/{'it' if it else 'en'}"
    setup, msi = (f"[{'guida' if it else 'guide'}]({docs}/windows-{name}.md)" for name in ("setup", "msi"))
    then = {"Windows 10, 11": (f"aprilo: installa o aggiorna, per te o per tutto il computer ({setup})" if it
                               else f"open it: installs or updates, for you or for the whole computer ({setup})"),
            "Windows, portable": ("estrai e apri `pergamena.exe`" if it else "unzip and open `pergamena.exe`"),
            "Windows, GPO": (f"per chi amministra più PC ({msi})" if it
                             else f"for administrators of many PCs ({msi})"),
            "macOS 14+": ("meglio il comando unico, vedi sopra" if it else "better use the one command above")}
    head = ("| Sistema | Intel e AMD (x86_64) | ARM (aarch64) | Poi |" if it
            else "| System | Intel and AMD (x86_64) | ARM (aarch64) | Then |")
    rows = [head, "|---|---|---|---|"]
    for system, x86, arm, command in FILES:
        cells = [f"[{f.format(v=v)}]({REPO}/releases/download/v{v}/{f.format(v=v)})" if f else "–" for f in (x86, arm)]
        rows.append(f"| {system} | {cells[0]} | {cells[1]} | {f'`{command}`' if command else then[system]} |")
    return "\n".join(rows)


ENGLISH = """\
<p align="center"><img src="{raw}/docs/en/home.png" width="760" alt="Pergamena's start screen"></p>

Pergamena is a PDF reader and editor for Linux, macOS and Windows: reading, annotating, filling in forms, editing,
converting to and from office formats, OCR, reducing file size, signing with a certificate file and verifying
signatures. Italian, English, French, German, Spanish and Portuguese. More in the [README]({repo}#readme).

## What's new

{news}

## Install with one command

**Linux** (the script recognises distribution and processor, checks the download and installs the package):

```bash
curl -fsSL {raw}/install.sh | bash
```

**Windows** (in PowerShell, no administrator rights; adds a Start menu entry):

```powershell
irm {raw}/install.ps1 | iex
```

**macOS** (in Terminal; builds the app on your Mac, which takes a few minutes):

```bash
curl -fsSL {raw}/install.sh | bash
```

## Or pick your file

{table}

Everything is 64-bit. There is no build for Intel Macs or for Windows on ARM.

## Check the download

`SHA256SUMS` lists the SHA-256 of every file. Put it in the folder with what you downloaded, then:

| System | Command |
|---|---|
| Linux | `sha256sum -c SHA256SUMS --ignore-missing` |
| macOS | `shasum -a 256 -c SHA256SUMS --ignore-missing` |
| Windows | `Get-FileHash Pergamena-{v}-windows-x64-setup.exe`, then compare with the line in `SHA256SUMS` |

The one-command install on Linux does this check by itself.

## Before you rely on it

- The files are **not signed**. Windows SmartScreen warns the first time ("More info", then "Run anyway"). macOS
  Gatekeeper stops the downloaded app, which is why the command that builds it on your Mac is the suggested way.
  The Fedora package is not signed either.
- Tested by automatic checks on Linux, Windows and macOS machines provided by GitHub, including the one-command
  install on new Debian, Ubuntu, Fedora and Arch systems. Not tested by hand in a systematic way: screen readers,
  printers, audio, Wayland and real qualified signatures have not been tried.
- A young project by a single author. The [known limits]({repo}#known-limits) are listed in the README.
"""

ITALIAN = """\
---

## In italiano

Pergamena è un lettore ed editor PDF per Linux, macOS e Windows: leggere, annotare, compilare moduli, modificare,
convertire da e verso i formati d'ufficio, riconoscere il testo delle scansioni, ridurre il peso, firmare con un
file di certificato e verificare le firme. Italiano, inglese, francese, tedesco, spagnolo e portoghese. Il resto è
nel [README]({repo}#italiano).

### Novità

{news}

### Installare con un solo comando

I comandi sono gli stessi mostrati sopra: su **Linux** e su **macOS** quello che comincia con `curl`, da incollare
nel terminale; su **Windows** quello che comincia con `irm`, da incollare in PowerShell. Su Linux lo script
riconosce distribuzione e processore, controlla il file scaricato e installa il pacchetto. Su Windows non servono
diritti di amministratore. Su macOS l'app viene creata sul tuo Mac, e ci vogliono alcuni minuti.

### Oppure scegli il tuo file

{table}

Tutto è a 64 bit. Non esiste una versione per i Mac Intel né per Windows su ARM.

### Controllare ciò che hai scaricato

`SHA256SUMS` elenca l'impronta SHA-256 di ogni file. Mettilo nella cartella con ciò che hai scaricato e usa il
comando del tuo sistema nella tabella «Check the download» qui sopra. Su Linux il comando unico fa questo
controllo da solo.

### Prima di farci affidamento

- I file **non sono firmati**. Windows SmartScreen avvisa alla prima apertura («Ulteriori informazioni», poi
  «Esegui comunque»). Gatekeeper di macOS ferma l'app scaricata: per questo si consiglia il comando che la crea
  sul tuo Mac. Nemmeno il pacchetto Fedora è firmato.
- Le prove sono quelle automatiche su macchine Linux, Windows e macOS di GitHub, compreso il comando unico su
  sistemi Debian, Ubuntu, Fedora e Arch appena creati. Non c'è stata una prova a mano sistematica: screen reader,
  stampanti, audio, Wayland e firme qualificate vere non sono stati provati.
- È un progetto giovane, di un solo autore. I [limiti noti]({repo}#limiti-noti) sono nel README.
"""


def notes(since: str | None = None, version: str | None = None) -> str:
    current, log = source()
    version = version or current
    found = news(log, version, since)
    if not found:
        raise SystemExit(f"CHANGELOG non ha voci per la versione {version}")
    english = json.loads((ROOT / "pergamena" / "assets" / "lang" / "en.json").read_text(encoding="utf-8"))
    fill = {"raw": RAW, "repo": REPO, "v": version}
    return (ENGLISH.format(news=bullets(found, english), table=table(version, False), **fill)
            + "\n" + ITALIAN.format(news=bullets(found, None), table=table(version, True), **fill))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--since", help="ultima versione già pubblicata, per esempio 0.14.0")
    parser.add_argument("--version", help="versione di cui scrivere la pagina, se non è quella corrente")
    asked = parser.parse_args()
    sys.stdout.write(notes(asked.since, asked.version))


if __name__ == "__main__":
    main()
