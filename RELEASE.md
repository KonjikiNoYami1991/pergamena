Pergamena is a PDF reader and editor for Linux, macOS and Windows. This is the first published version.

## Install

**Linux** (Debian, Ubuntu, Mint, Fedora, Arch and relatives; x86_64 and aarch64). One command recognises the
distribution and the processor, downloads the right package from this page, checks it and installs it:

```bash
curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
```

Or download the file for your system from the list below: `.deb` for Debian, Ubuntu and Mint, `.rpm` for Fedora,
`.pkg.tar.zst` for Arch (`amd64`/`x86_64` for Intel and AMD, `arm64`/`aarch64` for ARM).

**Windows 10 and 11, 64-bit.** Download `Pergamena-…-windows-x64.zip`, unzip it anywhere and open `pergamena.exe`.
Or, in PowerShell, install it with a Start menu entry:

```powershell
irm https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.ps1 | iex
```

**macOS 14 or later, Apple silicon.** The same command as Linux builds the app on your Mac and puts it in
Applications. `Pergamena-…-macos-arm64.zip` is the ready-made app, but it is not signed: see below.

## Please read

- The files are **not signed**. Windows SmartScreen warns the first time ("More info", then "Run anyway").
  macOS Gatekeeper blocks the downloaded app; the install command avoids this because the app is built on your Mac.
  The Fedora package is not signed either.
- Everything is 64-bit. There is no build for Intel Macs or for Windows on ARM (the x64 build runs there emulated).
- Tested by the automatic checks on Linux, Windows and macOS machines provided by GitHub. Not tested by hand in a
  systematic way: screen readers, printers, audio, Wayland and real qualified signatures have not been tried.
- A young project by a single author. The known limits are listed in the
  [README](https://github.com/KonjikiNoYami1991/pergamena#known-limits).
- `SHA256SUMS` holds the SHA-256 of every file.

## What it does

Reading, annotating, form filling, editing text, images and the graphic objects already on the page, converting to
and from Word, LibreOffice, Excel, PowerPoint and EPUB, OCR with Tesseract, reducing file size, digital signature
with a certificate file and signature verification, work on many files at once. Italian, English, French, German,
Spanish and Portuguese.

---

## In italiano

Pergamena è un lettore ed editor PDF per Linux, macOS e Windows. Questa è la prima versione pubblicata.

- **Linux**: il comando qui sopra (`curl … | bash`) riconosce distribuzione e processore, scarica il pacchetto
  giusto, lo controlla e lo installa. In alternativa scarica il file dall'elenco: `.deb` per Debian, Ubuntu e Mint,
  `.rpm` per Fedora, `.pkg.tar.zst` per Arch.
- **Windows 10 e 11 a 64 bit**: scarica `Pergamena-…-windows-x64.zip`, estrailo dove vuoi e apri `pergamena.exe`;
  oppure usa il comando PowerShell qui sopra, che aggiunge anche la voce nel menu Start.
- **macOS 14 o successivo, Apple silicon**: lo stesso comando di Linux crea l'app sul tuo Mac.

Da sapere: i file **non sono firmati**, quindi Windows avvisa alla prima apertura e macOS blocca l'app scaricata
(il comando di installazione lo evita, perché l'app nasce sul tuo Mac). Tutto è a 64 bit. Le prove sono quelle
automatiche su macchine Linux, Windows e macOS di GitHub: non c'è stata una prova a mano sistematica, e screen
reader, stampanti, audio, Wayland e firme qualificate vere non sono stati provati. I limiti noti sono nel
[README](https://github.com/KonjikiNoYami1991/pergamena#limiti-noti). Le impronte SHA-256 sono in `SHA256SUMS`.
