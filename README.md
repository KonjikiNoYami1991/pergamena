# Pergamena

Lettore ed editor PDF per Linux, accessibile, senza pubblicità e senza account. Lavora tutto sul tuo computer.

![Schermata iniziale con tutti gli strumenti](docs/inizio.png)

## Installazione

Un solo comando, uguale per tutti: riconosce la distribuzione, scarica l'ultima versione, la controlla e la installa.

```bash
curl -fsSL https://raw.githubusercontent.com/KonjikiNoYami1991/pergamena/main/install.sh | bash
```

Oppure scarica e installa a mano:

```bash
# Debian 13, Ubuntu 24.04, Mint 22 e successivi
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.2.0/pergamena_0.2.0_amd64.deb
sudo apt install ./pergamena_0.2.0_amd64.deb

# Fedora 43 e successive
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.2.0/pergamena-0.2.0-1.x86_64.rpm
sudo dnf install ./pergamena-0.2.0-1.x86_64.rpm

# Arch, Manjaro, EndeavourOS
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.2.0/pergamena-0.2.0-1-x86_64.pkg.tar.zst
sudo pacman -U ./pergamena-0.2.0-1-x86_64.pkg.tar.zst
```

Serve un sistema a 64 bit (x86_64) con glibc 2.39 o successiva. Per aggiornare ripeti il comando.
Per togliere il programma: `sudo apt remove pergamena`, `sudo dnf remove pergamena` oppure `sudo pacman -R pergamena`.

Il pacchetto Fedora non è firmato. Se il sistema lo rifiuta (controllo previsto di serie da Fedora 45), usa
`sudo rpm -i --nosignature pergamena-0.2.0-1.x86_64.rpm` dopo aver confrontato `SHA256SUMS`.

Alcune funzioni usano programmi del sistema: **LibreOffice** per convertire da Word, Excel e PowerPoint,
**Ghostscript** per il PDF/A, **Tesseract** per l'OCR. Se mancano, Pergamena dice come installarli.

Su Arch OCR, voce e PDF/A si aggiungono con:
`sudo pacman -S tesseract tesseract-data-ita tesseract-data-eng speech-dispatcher espeak-ng ghostscript`

## Cosa fa

- **Leggi**: schede, miniature, segnalibri, ricerca anche con errori di battitura, una o due pagine, stampa.
- **Annota**: evidenzia, sottolinea, barra, note, caselle di testo, timbri, penna, forme.
- **Modifica**: riscrive righe e paragrafi, sposta, ridimensiona, sostituisce ed elimina immagini.
- **Pagine**: riordina, ruota, elimina, duplica, inserisce, estrae, divide, unisce, ritaglia, filigrana, numeri,
  intestazioni, carta intestata, più pagine per foglio, opuscolo, poster, pagine doppie, cambio formato.
- **Moduli**: compila con Tab e Spazio, crea campi, rende definitivi i dati.
- **Proteggi e firma**: oscuramento reale, pulizia dei dati nascosti, AES-256, firma PKCS#12, controllo firme.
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
- Firma: niente smart card, chiavette, firma remota o marca temporale. La verifica non consulta revoche né liste eIDAS.
- Moduli XFA e pulsanti con JavaScript non sono supportati.
- Un ritaglio nasconde soltanto: per eliminare dati usa l'oscuramento.
- Word, HTML e Markdown ricostruiscono testo, stili, tabelle con bordi e immagini (Markdown senza immagini):
  l'impaginazione non è identica.
  Le grafiche vettoriali non vengono esportate.
- Il raddrizzamento e l'impaginazione creano un documento nuovo, senza collegamenti.
- L'interfaccia è solo in italiano.

## Sviluppo

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e . pytest ruff
python -m pergamena
python -m pytest
packaging/build-all.sh      # pacchetti, serve docker
```

Licenza AGPL-3.0-or-later. Componenti di terze parti in [THIRD-PARTY.md](THIRD-PARTY.md).
