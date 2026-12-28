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
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.11.0/pergamena_0.11.0_amd64.deb
sudo apt install ./pergamena_0.11.0_amd64.deb

# Fedora 43 e successive
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.11.0/pergamena-0.11.0-1.x86_64.rpm
sudo dnf install ./pergamena-0.11.0-1.x86_64.rpm

# Arch, Manjaro, EndeavourOS
curl -fLO https://github.com/KonjikiNoYami1991/pergamena/releases/download/v0.11.0/pergamena-0.11.0-1-x86_64.pkg.tar.zst
sudo pacman -U ./pergamena-0.11.0-1-x86_64.pkg.tar.zst
```

Serve un sistema a 64 bit con glibc 2.39 o successiva. Per i processori ARM a 64 bit (aarch64: Raspberry Pi 5,
portatili Snapdragon, Asahi) i file si chiamano `_arm64.deb`, `.aarch64.rpm` e `-aarch64.pkg.tar.zst`, e il comando
unico sceglie da solo. Per aggiornare ripeti il comando.
Per togliere il programma: `sudo apt remove pergamena`, `sudo dnf remove pergamena` oppure `sudo pacman -R pergamena`.

Il pacchetto Fedora non è firmato. Se il sistema lo rifiuta (controllo previsto di serie da Fedora 45), usa
`sudo rpm -i --nosignature pergamena-0.11.0-1.x86_64.rpm` dopo aver confrontato `SHA256SUMS`.

### Quali processori, e i pacchetti già pronti

Tutto è a 64 bit; non esistono versioni a 32 bit.

| Sistema | Intel e AMD (x86_64) | ARM a 64 bit |
|---|---|---|
| Linux | pacchetti deb, rpm e Arch | pacchetti deb, rpm e Arch (aarch64) |
| Windows | `install.ps1`, oppure la cartella portatile | la stessa versione x64, che Windows 11 per ARM fa girare in emulazione: JPEG di qualità e Tesseract non esistono ancora compilati per ARM su Windows |
| macOS | non previsto: PyMuPDF e cryptography, nelle versioni usate, non si pubblicano più compilate per i Mac Intel | Apple silicon (M1 e successivi), con `install.sh` oppure l'app già pronta |

Quando una versione viene pubblicata, tra i suoi file ci sono anche `Pergamena-…-windows-x64.zip` (si scompatta dove
vuoi e si apre `pergamena.exe`: niente menu Start né «Apri con», per quelli usa `install.ps1`) e
`Pergamena-…-macos-arm64.zip` (si scompatta e si trascina in Applicazioni). Nessuno dei due è firmato: Windows
SmartScreen e Gatekeeper avvisano alla prima apertura. Sul Mac, se l'app viene bloccata: Impostazioni di Sistema >
Privacy e sicurezza > «Apri comunque». I pacchetti li costruisce GitHub con il pulsante «Run workflow»: restano in una bozza privata finché non si spunta
«Pubblica la versione»; quelli per
ARM, Windows e macOS non sono ancora mai stati costruiti né provati.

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

Prima di leggere, Pergamena prepara la pagina: la raddrizza, la gira dal verso giusto se è capovolta o coricata,
toglie ombre, carta colorata e i puntini dei fax. Su un banco di 43 pagine con testo noto (italiano e inglese, 39
costruite e rovinate apposta, 4 scansioni vere del progetto Tesseract) i caratteri sbagliati scendono dal 14,9% allo
0,9%; quasi tutto il guadagno viene da pagine storte, capovolte, in ombra e fotografate. Resta debole la pagina
fotografata curva, come quella di un libro aperto (dal 3 al 9% di errori), e il verso si corregge solo con il
Tesseract incluso, non con quello di Homebrew. I modelli più grandi di Tesseract («best») sul banco non hanno dato
vantaggi misurabili e sono due volte e mezzo più lenti: restano quelli veloci.
Su Arch voce e PDF/A si aggiungono con:
`sudo pacman -S speech-dispatcher espeak-ng ghostscript`

## Cosa fa

- **Leggi**: schede, miniature, ricerca anche con errori di battitura e in un'intera cartella, una o due pagine, due
  viste dello stesso documento, avanti e indietro fra i punti visitati, scorrimento automatico, stampa.
- **Segnalibri**: si rinominano, si riordinano, si annidano o si creano da soli dai titoli.
- **Annota**: evidenzia testo o aree, note, richiami, timbri, penna, forme, nuvole di revisione, misure in scala.
  I commenti hanno risposte, stato, filtro e un riepilogo in HTML, CSV o testo.
- **Compila e firma**: campi con Tab e Spazio, spunte, croci e data dove i campi non ci sono, firma e sigla a mano,
  firma digitale. Crea campi, anche riconoscendo da sola righe e caselle.
- **Firma digitale**: con un certificato in un file .p12 o .pfx. PDF firmato (PAdES) o busta .p7m (CAdES), marca
  temporale e validità a lungo termine. Anche su molti file insieme: la password una volta sola, esito per ogni
  file, si riprovano solo quelli non riusciti. Ogni firma viene controllata prima di essere salvata.
- **Modifica**: riscrive i paragrafi andando a capo da sola, con stile, colore, allineamento ed elenchi; trova e
  sostituisce; sposta, ridimensiona, allinea e cambia le immagini; crea e corregge i collegamenti.
- **Pagine**: riordina, ruota, elimina, duplica, inserisce, estrae, unisce, ritaglia, filigrana, numeri, intestazioni,
  carta intestata, più pagine per foglio, opuscolo, poster, pagine doppie. Divide per pagine, intervalli, segnalibri,
  pagine vuote o peso.
- **Converti**: da PDF a Word, ODT, RTF, Excel, HTML, Markdown, testo e immagini rispettando lo stile; da Word, Excel,
  PowerPoint, immagini, testo e Markdown a PDF; OCR, raddrizzamento, scala di grigi, PDF/A-2b, riduzione del peso.
  Per Word e LibreOffice scegli l'impaginazione: *scorrevole*
  (testo continuo, comodo da riscrivere), *fedele* (ogni riquadro al suo posto in caselle di testo, per manuali,
  cataloghi e volantini) oppure *automatica*, che guarda le pagine e decide.
- **Riduci il peso**: una finestra sola per uno o molti PDF. Preset pronti (Schermo, E-mail, Stampa, Massima qualità,
  Solo pulizia) che puoi cambiare, salvare con un nome, rinominare, eliminare e ripristinare; sotto, i parametri:
  risoluzione per immagini a colori, in grigio e in bianco e nero, qualità delle foto, scala di grigi, caratteri,
  dati del documento, miniature, oggetti inutili, struttura. Ogni file segue le impostazioni comuni oppure ha le
  sue: scegli uno o più file e il pannello regola solo quelli, l'elenco dice a parole chi è diverso e come, e le
  impostazioni si copiano da un file all'altro. Il peso nuovo è quello vero, ricalcolato a ogni scelta, con il
  risparmio per file e totale. C'è il peso massimo (per esempio il limite della posta), un consiglio per ogni
  documento e il confronto prima e dopo. Le foto usano jpegli e MozJPEG, con riduzione Lanczos in luce lineare;
  disegni, schermate e bianco e nero restano senza perdita; un JPEG già leggero non viene ricompresso; testo e
  disegni non diventano mai immagini; non esce mai un file più pesante dell'originale. Se vuoi, una **cartella
  sorvegliata**: ogni PDF che ci metti viene alleggerito da solo e la copia va nella sottocartella «Alleggeriti».
  È spenta finché non la accendi, mentre è accesa si vede nella barra in basso, e gli originali restano intatti.
- **Campi che si calcolano da soli**: in «Crea un modulo» scegli il campo del risultato, l'operazione e i campi da cui
  prendere i numeri. Il calcolo resta nel PDF e funziona anche in Acrobat. I numeri si scrivono con la virgola.
- **Da pagina web a PDF**: scrivi l'indirizzo e Pergamena fa aprire la pagina, senza finestra, al browser che hai già
  (Chrome, Edge, Chromium, Brave o Vivaldi), poi la stampa in PDF con testo vero e collegamenti. Niente browser
  incorporato, quindi niente centinaia di megabyte in più.
- **Stampa in Pergamena, senza driver**: su macOS, in qualsiasi finestra di stampa, il menu PDF in basso ha la voce
  «Apri in Pergamena» (la mette `install.sh`). Su Windows scegli la stampante «Microsoft Print to PDF», su Linux
  «Stampa su file», e apri il risultato: Pergamena non installa stampanti finte né driver.
- **Molti file insieme**: conversioni nei due sensi, OCR, riduzione del peso, PDF/A, password, filigrana, numeri di
  pagina, dividere, unire, controllo delle firme, firma e stampa. Aggiungi file o cartelle intere con le
  sottocartelle, scegli una volta le opzioni, la cartella dei risultati e come chiamarli. Un file che non va non
  ferma gli altri: ognuno ha il suo esito, c'è un riepilogo da salvare e si riprovano solo quelli non riusciti.
  Nessun file viene mai sovrascritto.
- **Fatture elettroniche**: apre XML e `.p7m` della FatturaPA in forma leggibile, con gli allegati.
- **Proteggi**: oscuramento reale, pulizia dei dati nascosti, AES-256.
- **Verifica le firme** di PDF, `.p7m`, `.p7s` e XML con il motore di
  [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader): integrità, catena di fiducia, Trusted List AgID, revoche,
  marche temporali, requisiti eIDAS, rapporto da salvare.
- **Confronta**: due versioni affiancate con l'elenco delle differenze di testo e grafica.

![Confronto tra due versioni](docs/confronto.png)

`Ctrl+K` trova ogni comando scrivendone il nome. `F1` elenca le scorciatoie.

## Accessibilità

Quattro temi con contrasto WCAG AA verificato dai test, interfaccia fino al 200%, colori della pagina a scelta,
righello di lettura, pannello **Lettura facile** (F7) con testo ingrandibile, lettura ad alta voce (F8) e nomi
dei controlli esposti agli screen reader. Ciò che si trascina si può fare anche con due tocchi, e gli strumenti di
disegno funzionano da tastiera: le frecce muovono il puntatore, Invio tocca.

## Limiti noti

- La modifica del testo lavora su testo orizzontale. Se servono lettere che il carattere incorporato non contiene,
  usa il più simile installato e lo segnala. Bordi di tabella e immagini non si spostano con il testo.
- Firma digitale: solo con un certificato in un file. Smart card, chiavette e firma remota dei provider non ci
  sono: per quelle serve il programma del provider, e Pergamena poi verifica il risultato. La firma a mano è solo un
  segno grafico.
- La verifica delle firme è tecnica: Pergamena non è un servizio di convalida qualificato (art. 33 eIDAS).
  Un commento aggiunto dopo la firma lascia intatti i byte firmati ma viene segnalato come modifica.
- macOS e Windows sono nuovi: vedi «Stato delle prove».
- Moduli: i calcoli già presenti in un PDF vengono eseguiti, e puoi crearne di semplici (somma, prodotto, media,
  minimo, massimo). Formule scritte a mano non si creano da qui. I moduli XFA di Adobe, quelli «dinamici» di certi
  enti, non sono supportati: Pergamena ti avvisa quando ne apri uno. I pulsanti che inviano dati o aprono finestre
  non fanno nulla.
- Da pagina web a PDF richiede un browser della famiglia di Chrome: con solo Firefox o Safari non funziona. Le pagine
  dietro un accesso escono come le vede chi non è entrato. La voce nel menu PDF del Mac non è stata provata su un
  Mac vero.
- I campi e i segnalibri creati da soli sono dedotti dall'aspetto della pagina: vanno controllati.
- La copia leggibile di una fattura è una comodità: fa fede l'XML.
- Un ritaglio nasconde soltanto: per eliminare dati usa l'oscuramento.
- Riduci il peso: il bianco e nero usa CCITT G4 e non JBIG2, che non ha un codificatore libero pronto per tutti e tre
  i sistemi. Le immagini in CMYK, JPEG 2000 o con colori speciali restano come sono. Una copia compressa di un PDF
  firmato non conserva la validità della firma, e la finestra lo ricorda.
  La cartella sorvegliata lavora solo mentre Pergamena è aperta.
- La conversione ricostruisce testo, stili, colonne, tabelle e immagini. I caratteri non installati vengono sostituiti,
  i grafici diventano immagini, nelle scansioni grassetto e corsivo possono perdersi. ODT e RTF richiedono LibreOffice.
- Il raddrizzamento e l'impaginazione creano un documento nuovo, senza collegamenti.
- L'interfaccia è solo in italiano.

## Rete

La rete serve solo a queste cose, e il documento non parte mai:

- la verifica delle firme scarica la Trusted List da AgID e dalla Commissione europea e chiede ai server delle CA se un
  certificato è revocato (OCSP, CRL) o chi lo ha emesso;
- la marca temporale, se indichi un servizio, riceve l'impronta della firma;
- «Da pagina web a PDF» fa scaricare la pagina al tuo browser, come se la aprissi tu, ma con un profilo vuoto e
  temporaneo: niente cronologia, niente accessi salvati;
- le lingue dell'OCR si scaricano da GitHub quando le chiedi.

La verifica in rete si spegne in Impostazioni; allora vale l'ultima lista scaricata o quella inclusa.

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
