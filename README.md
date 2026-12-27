# Pergamena

Lettore ed editor PDF per Linux, macOS e Windows: accessibile, senza pubblicità e senza account.
I documenti restano sul tuo computer.

![Schermata iniziale con tutti gli strumenti](docs/inizio.png)

## Installazione

Su Windows e macOS Pergamena si installa dai sorgenti: lo script scarica [uv](https://docs.astral.sh/uv/), una copia
privata di Python e le librerie (circa 250 MB), poi controlla che tutto funzioni. Python non va installato a mano.

### Windows 11 e 10 (64 bit)

Serve [Git](https://git-scm.com): `winget install -e --id Git.Git`, poi riapri PowerShell. Non servono diritti di
amministratore.

```powershell
git clone https://github.com/KonjikiNoYami1991/pergamena "$HOME\pergamena"
powershell -ExecutionPolicy Bypass -File "$HOME\pergamena\install.ps1"
```

Pergamena compare nel menu Start e in «Apri con». Per usarla sempre con i PDF: Impostazioni > App > App predefinite.
Per aggiornare: `git -C "$HOME\pergamena" pull` e di nuovo il secondo comando. Per toglierla: Impostazioni > App.

### macOS 14 o successivo

Servono gli strumenti a riga di comando di Apple, che comprendono Git: `xcode-select --install`.

```bash
git clone https://github.com/KonjikiNoYami1991/pergamena ~/pergamena
~/pergamena/install.sh
```

Lo script crea `Pergamena.app` sul tuo Mac e la mette in Applicazioni. L'app non è firmata con un certificato Apple:
funziona sul Mac che l'ha creata, copiata su un altro verrebbe bloccata da Gatekeeper.
Per aggiornare: `git -C ~/pergamena pull` e di nuovo il secondo comando. Per toglierla: `~/pergamena/install.sh --uninstall`.

### Repository privato o pubblico

Se il repository è privato, Git chiede l'accesso a GitHub: su Windows apre il browser, su macOS conviene
`brew install gh`, `gh auth login` e poi `gh repo clone KonjikiNoYami1991/pergamena ~/pergamena`.
Se è pubblico basta un comando, senza Git:

```powershell
irm https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.ps1 | iex
```

```bash
curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
```

### Linux

I pacchetti si scaricano dalle versioni pubblicate su GitHub. Finché non ce n'è una, si creano dai sorgenti con
`packaging/build-all.sh` (vedi Sviluppo).

Un solo comando, uguale per tutti: riconosce la distribuzione, scarica l'ultima versione, la controlla e la installa.

```bash
curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
```

Oppure scarica e installa a mano:

```bash
# Debian 13, Ubuntu 24.04, Mint 22 e successivi
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.3.0/pergamena_0.3.0_amd64.deb
sudo apt install ./pergamena_0.3.0_amd64.deb

# Fedora 43 e successive
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.3.0/pergamena-0.3.0-1.x86_64.rpm
sudo dnf install ./pergamena-0.3.0-1.x86_64.rpm

# Arch, Manjaro, EndeavourOS
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.3.0/pergamena-0.3.0-1-x86_64.pkg.tar.zst
sudo pacman -U ./pergamena-0.3.0-1-x86_64.pkg.tar.zst
```

Serve un sistema a 64 bit (x86_64) con glibc 2.39 o successiva. Per aggiornare ripeti il comando.
Per togliere il programma: `sudo apt remove pergamena`, `sudo dnf remove pergamena` oppure `sudo pacman -R pergamena`.

Il pacchetto Fedora non è firmato. Se il sistema lo rifiuta (controllo previsto di serie da Fedora 45), usa
`sudo rpm -i --nosignature pergamena-0.3.0-1.x86_64.rpm` dopo aver confrontato `SHA256SUMS`.

### Android (telefoni e tablet, da Android 8)

Nella cartella [android/](android/README.md): lettura, annotazioni, modifica di testo e immagini col dito, compilazione
e firma, scansione con la fotocamera, OCR con Tesseract (italiano e inglese, processori ARM a 64 bit), strumenti per le
pagine, verifica e firma digitale. L'unico permesso è la rete, usata solo per controllare la revoca delle firme quando
lo si chiede. Provata solo con Android simulato, mai su un dispositivo vero.

### Programmi facoltativi

Alcune funzioni usano programmi del sistema. Se mancano, Pergamena dice come installarli.

| Per | Windows | macOS (con [Homebrew](https://brew.sh)) |
|---|---|---|
| Word, Excel, PowerPoint: LibreOffice | `winget install -e --id TheDocumentFoundation.LibreOffice` | `brew install --cask libreoffice` |
| PDF/A: Ghostscript | `winget install -e --id ArtifexSoftware.GhostScript` | `brew install ghostscript` |

Il riconoscimento del testo (Tesseract) è già dentro Pergamena, con italiano e inglese. Le altre lingue si scaricano
dalla finestra dell'OCR. Solo su macOS 14 serve il Tesseract di Homebrew: ci pensa `install.sh`.
Su Arch voce e PDF/A si aggiungono con:
`sudo pacman -S speech-dispatcher espeak-ng ghostscript`

## Cosa fa

- **Leggi**: schede, miniature, segnalibri, ricerca anche con errori di battitura, una o due pagine, stampa.
- **Annota**: evidenzia, sottolinea, barra, note, caselle di testo, timbri, penna, forme.
- **Modifica**: riscrive righe e paragrafi, sposta, ridimensiona, sostituisce ed elimina immagini.
- **Pagine**: riordina, ruota, elimina, duplica, inserisce, estrae, divide, unisce, ritaglia, filigrana, numeri,
  intestazioni, carta intestata, più pagine per foglio, opuscolo, poster, pagine doppie, cambio formato.
- **Moduli**: compila con Tab e Spazio, crea campi, rende definitivi i dati.
- **Proteggi e firma**: oscuramento reale, pulizia dei dati nascosti, AES-256, firma PKCS#12.
- **Verifica le firme** di PDF, `.p7m`, `.p7s` e XML con il motore di
  [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader): integrità, catena di fiducia, Trusted List AgID, revoche,
  marche temporali, requisiti eIDAS, rapporto da salvare.
- **Converti**: OCR, raddrizzamento scansioni, da PDF a Word, Excel, HTML, Markdown, testo e immagini, da Word, Excel
  e PowerPoint a PDF, scala di grigi, PDF/A-2b, riduzione del peso.
- **Confronta**: due versioni affiancate con l'elenco delle differenze di testo e grafica.

![Confronto tra due versioni](docs/confronto.png)

`Ctrl+K` trova ogni comando scrivendone il nome. `F1` elenca le scorciatoie.

## Accessibilità

Quattro temi con contrasto WCAG AA verificato dai test, interfaccia fino al 200%, colori della pagina a scelta,
righello di lettura, pannello **Lettura facile** (F7) con testo ingrandibile, lettura ad alta voce (F8) e nomi
dei controlli esposti agli screen reader.

## Limiti noti

- La modifica del testo lavora su testo orizzontale. Se servono lettere che il carattere incorporato non contiene,
  usa il più simile installato e lo segnala. Un paragrafo riscritto ha un solo stile. Il testo che segue non scorre.
- Immagini dentro blocchi composti (Form XObject) non sono modificabili.
- Firma: niente smart card, chiavette, firma remota o marca temporale.
- La verifica delle firme è tecnica: Pergamena non è un servizio di convalida qualificato (art. 33 eIDAS).
  Un commento aggiunto dopo la firma lascia intatti i byte firmati ma viene segnalato come modifica.
- macOS e Windows sono nuovi: vedi «Stato delle prove».
- Moduli XFA e pulsanti con JavaScript non sono supportati.
- Un ritaglio nasconde soltanto: per eliminare dati usa l'oscuramento.
- Word, HTML e Markdown ricostruiscono testo, stili, tabelle con bordi e immagini (Markdown senza immagini):
  l'impaginazione non è identica.
  Le grafiche vettoriali non vengono esportate.
- Il raddrizzamento e l'impaginazione creano un documento nuovo, senza collegamenti.
- L'interfaccia è solo in italiano.

## Rete

L'unica funzione che usa la rete è la verifica delle firme: scarica la Trusted List da AgID e dalla Commissione europea
e chiede ai server delle CA se un certificato è revocato (OCSP, CRL) o chi lo ha emesso. Il documento non parte mai.
Si spegne in Impostazioni; allora vale l'ultima lista scaricata o quella inclusa.

## Stato delle prove

| Sistema | Provato |
|---|---|
| Linux | tutti i test, OCR, conversioni, PDF/A |
| Windows | test con Python e Qt per Windows dentro Wine, senza schermo; `install.ps1` solo in una simulazione |
| macOS | librerie disponibili per Apple silicon; `install.sh` solo in una simulazione, l'app non è mai stata avviata su un Mac |

## Sviluppo

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e . pytest ruff
python -m pergamena
python -m pytest
packaging/build-all.sh      # pacchetti Linux, serve docker
```

`pergamena/motore_firme.py` si genera da P7MReader: le correzioni si fanno lì, poi
`python packaging/importa_motore.py ../p7mreader`.

Licenza AGPL-3.0-or-later. Componenti di terze parti in [THIRD-PARTY.md](THIRD-PARTY.md).
