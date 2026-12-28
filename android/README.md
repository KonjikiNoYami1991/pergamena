<div align="center">

# Pergamena for Android

**Read, annotate, edit, sign and scan PDFs on phones and tablets.**
Free software, no ads, no account, no data collection.

![Android 8+](https://img.shields.io/badge/Android-8%2B-3ddc84) ![License AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-a3341f) ![Languages](https://img.shields.io/badge/languages-IT%20·%20EN%20·%20FR%20·%20DE%20·%20ES%20·%20PT-1d5a9e)

[English](#english) · [Italiano](#italiano)

![Home screen, reader, text editor, signing, scanning and tools on a phone](docs/telefono.png)
![The home screen in English, French, German, Spanish and Portuguese](docs/lingue.png)
![Home screen, editor and annotations on a tablet, light and dark](docs/tablet.png)

</div>

## English

Version 0.4.1. Your documents stay on the device. The only permission is the network, used only when you ask: to check whether a signing
certificate was revoked, and to download extra OCR languages.

> [!WARNING]
> Pergamena for Android has been tested on a simulated Android only, **never on a real device**. See [What has been tested](#what-has-been-tested).

### What it does

| | |
|---|---|
| 📖 **Read** | PDF, signed `.p7m`, EPUB, XPS, CBZ, and **Microsoft Office and LibreOffice** documents (Word, Excel, PowerPoint, Writer, Calc, Impress, RTF, CSV), which can be saved as PDF. One or two pages, hidden white margins, contents and bookmarks, search, page colors. **Easy reading** in a single column with Atkinson Hyperlegible, read aloud. |
| 🖍️ **Annotate** | Highlight, underline, strike through, pen, eraser, text, notes, shapes and arrows. |
| ✏️ **Edit** | Tap a paragraph and rewrite it in place: size, bold, color, position. Move, resize, replace, remove and add images. |
| ✍️ **Fill in and sign** | Form fields, finger signature, text, check marks, date, stamps, images. |
| 📷 **Scan** | Photos from the device camera, sheet edges found automatically, cleaned paper, several sheets into one PDF. |
| 🔎 **Recognize text** | Tesseract 5.5, Italian and English offline, twelve more languages on request. Pages are straightened and cleaned first. 64-bit ARM only. |
| 📑 **Pages** | Reorder, rotate, delete, duplicate, extract, insert, split, crop, watermark, page numbers, 2 or 4 pages per sheet, booklet. |
| 🔁 **Convert and export** | Word with real paragraphs, headings, lists and tables; text; images; lighter copy; compare two versions; merge PDFs and images. |
| 🔐 **Protect and verify** | True redaction, AES-256 password, signature verification with the rules of [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader), digital signature with a `.p12` certificate (PAdES or CAdES `.p7m`). |
| 🌍 **Six languages** | Italian, English, French, German, Spanish, Portuguese (Brazil), with the same wording as the desktop app. The app follows the device language, and falls back to English. Change it in Settings or, from Android 13, in the system's per-app language setting. It also follows the device's light or dark theme and font size. |
| ♿ **Accessibility** | Every paragraph, field and link is an element for TalkBack; everything you can drag also has buttons; controls of at least 48 dp; contrast checked by tests on all four themes; keyboard use. |

Wherever you choose pages, leaving everything alone means **all pages**; "From… to…" offers two numbers already set to the first and last page.

### What is missing, and why

- **Office and LibreOffice files are read-only.** Charts, formulas and the old `.doc`, `.xls`, `.ppt` formats are not supported. Save as PDF to edit.
- **Smart cards, tokens and remote signing** are not there: every provider has its own rules and programs. Sign with a `.p12` certificate.
- **PDF/A, Excel export, creating form fields, letterhead, QR codes** are left out on purpose: Pergamena does not try to be a box of every tool.
- **Text recognition on processors other than 64-bit ARM.**
- Signature verification relies on the **Italian** Trusted List published by AgID.
- Translations were **not reviewed by native speakers**: corrections are welcome, each language is one plain file in `app/src/main/assets/lingue`.

### Build

You need JDK 21, the Android 36 SDK and a connection to download the libraries.

```sh
cd android
./gradlew assembleDebug          # APK in app/build/outputs/apk/debug
./gradlew testDebugUnitTest      # tests
```

### What has been tested

| | |
|---|---|
| PDF engine, editor, signatures, revocation, scanning, office documents, screens | 94 tests with Robolectric (simulated Android 16) and MuPDF built for the computer |
| Languages | every screen and dialog opened in each language on a narrow phone with enlarged fonts: no clipped text, nothing left in Italian |
| Text recognition | tested with desktop Tesseract; the **Android library has never been run** |
| Test APK | built and signed with alternative tools, because Google's SDK was not available |
| Build with Gradle and the official plugin | **not tested** |
| Real phone, tablet or emulator, Android older than 16 | **not tested** |
| Camera, voice, printing, stylus, TalkBack in use, revocation with real authorities | **not tested** |

Licenses and components are listed [at the end](#licenze--licenses).

---

## Italiano

Lettore ed editor di PDF per telefoni e tablet, da Android 8 in poi. Versione 0.4.1. I documenti restano sul dispositivo: niente pubblicità,
account o raccolta di dati. L'unico permesso è la rete, usata solo se lo si chiede: per controllare se un certificato di firma è stato revocato
e per scaricare altre lingue per il riconoscimento del testo.

> [!WARNING]
> È stata provata con un Android simulato, **mai su un dispositivo vero**: vedi [Che cosa è stato provato](#che-cosa-è-stato-provato).

### Che cosa fa

- **Leggi**: PDF, documenti firmati `.p7m`, EPUB, XPS e CBZ; i documenti di **Microsoft Office e di LibreOffice** (Word, Excel, PowerPoint, Writer,
  Calc, Impress, più RTF e CSV) con testo, titoli, elenchi, tabelle e immagini, da leggere e da salvare come PDF; una o due pagine, margini bianchi nascosti, indice e segnalibri da aggiungere e
  rinominare, ricerca, colori delle pagine. **Lettura facile** in colonna con Atkinson Hyperlegible, letta ad alta voce.
- **Annota**: evidenziare, sottolineare, barrare, penna, gomma, testo, note, forme e frecce, da spostare e ridimensionare.
- **Modifica**: si tocca un paragrafo e lo si riscrive, con l'anteprima direttamente nella pagina; corpo, grassetto, colore, posizione. Le parole
  vanno a capo da sole e tengono il carattere del documento quando ha le lettere che servono. Le immagini si spostano, ingrandiscono, sostituiscono,
  tolgono e aggiungono. Una sessione di scrittura si annulla con un tocco solo.
- **Compila e firma**: campi del modulo, firma disegnata col dito, testo, spunte, crocette, data, timbri, immagini.
- **Scansiona**: foto con l'app fotocamera del dispositivo, bordi del foglio trovati da soli e correggibili, carta ripulita, più fogli in un PDF.
- **Riconosci il testo** con Tesseract 5.5, italiano e inglese, senza internet. Prima di leggere, la pagina viene raddrizzata (anche se è coricata o capovolta), liberata da ombre e carta colorata e ripulita dai puntini dei fax: è lo stesso metodo della versione per computer, e il testo torna sopra le parole dell'originale anche quando era storto. Altre dodici lingue si scaricano a richiesta, una volta, e il file
  viene accettato solo se ha l'impronta attesa. Solo su processori ARM a 64 bit.
- **Pagine**: riordinare, ruotare, eliminare, duplicare, estrarre, inserire, dividere, ritagliare, filigrana, numeri, 2 o 4 pagine per foglio, opuscolo.
- **Converti ed esporta**: Word da correggere, con paragrafi interi, titoli, elenchi, **tabelle vere** e immagini, oppure uguale alla pagina; testo, immagini, copia più leggera, libri in PDF; confronto fra due versioni; unione di PDF e immagini.
- **Proteggi e verifica**: oscuramento vero, password AES-256, verifica delle firme con le regole di P7MReader, firma digitale con certificato `.p12`
  (PAdES nel PDF o CAdES in `.p7m`).
- **Sei lingue**: italiano, inglese, francese, tedesco, spagnolo e portoghese. L'app segue la lingua del dispositivo, e l'inglese quando la lingua
  non è tra queste; si cambia da Impostazioni oppure, da Android 13, dalla voce «Lingue delle app» del sistema. Segue anche tema chiaro o scuro e
  dimensione dei caratteri del dispositivo.
- **Intervalli di pagine**: dove si scelgono le pagine, senza toccare niente valgono tutte; «Da… a…» ha due numeri già messi sulla prima e
  sull'ultima, e un elenco come `1-3, 8` lasciato vuoto vale per tutte.
- **Accessibilità**: ogni paragrafo, campo e collegamento è un elemento per TalkBack; tutto ciò che si trascina si fa anche con pulsanti; comandi di
  almeno 48 dp; contrasto controllato dalle prove su tutti e quattro i temi; caratteri di sistema ingranditi; uso da tastiera; animazioni rispettose
  delle impostazioni del dispositivo.

Sui telefoni i lavori stanno in basso, sugli schermi larghi almeno 720 dp in una colonna di lato, con pagine, indice, note e firme accanto al documento.

### Che cosa manca, e perché

- **Office e LibreOffice si leggono, non si modificano**: l'impaginazione è quella di un libro, non quella del programma d'origine. Grafici, formule,
  forme disegnate e i vecchi `.doc`, `.xls` e `.ppt` non passano. Per modificarli si salva come PDF.
- **Le tabelle in Word** si riconoscono dall'allineamento del testo, non dalle linee: celle unite e tabelle senza colonne nette possono sfuggire.
- **Smart card, chiavette, CIE e firma a distanza**: non ci sono. Ogni fornitore ha regole e programmi suoi, e Android non ha i driver delle
  tessere. Si firma con un certificato `.p12`.
- **PDF/A, Excel, creazione di campi dei moduli, carta intestata, QR**: lasciati fuori di proposito. Pergamena non vuole essere una cassetta di
  tutti gli attrezzi: questi stanno meglio nella versione per computer o in programmi nati per quello.
- **Riconoscimento del testo su processori diversi da ARM a 64 bit**.
- Il testo ruotato e quello dentro le foto non si riscrivono.

La verifica firme non è lo stesso programma del computer: il motore di P7MReader è in Python e qui è stato riscritto in Kotlin.
Su 33 PDF e 7 buste `.p7m` firmati di prova dà gli stessi esiti di P7MReader.

### Compilare

Servono JDK 21, l'SDK di Android 36 e una connessione per scaricare le librerie.

```sh
cd android
./gradlew assembleDebug          # APK in app/build/outputs/apk/debug
./gradlew testDebugUnitTest      # prove
```

Le prove che aprono PDF hanno bisogno di MuPDF compilato per il computer (`libmupdf_java64.so` in `java.library.path`); senza, si saltano.

### Che cosa è stato provato

| | |
|---|---|
| Motore PDF, editor, firme, revoca, scansione, documenti d'ufficio, schermate | 94 prove, con Robolectric (Android 16 simulato) e MuPDF per computer; ripetute con AddressSanitizer |
| Firme create | confermate valide anche da Poppler (`pdfsig`) e OpenSSL |
| Documenti d'ufficio | file scritti da LibreOffice, python-docx, openpyxl e python-pptx; i caratteri per Android non sono quelli delle prove |
| Word esportato | riletto con python-docx e riaperto con LibreOffice |
| Lingue | tutte le schermate e le finestre aperte in ogni lingua su un telefono stretto con i caratteri ingranditi: nessun testo tagliato o rimasto in italiano. Le traduzioni **non sono state rilette da madrelingua** |
| Riconoscimento del testo | provato con Tesseract per computer; la **libreria per Android non è mai stata eseguita** |
| APK di prova | costruito e firmato con strumenti alternativi, perché l'SDK di Google non era disponibile |
| Costruzione con Gradle e il plugin ufficiale | **non provata** |
| Telefono, tablet o emulatore veri, Android precedenti al 16 | **non provati** |
| Fotocamera, voce, stampa, penna, TalkBack in uso, revoca con autorità vere | **non provati** |

### Come è fatta

Kotlin e solo le classi di Android, senza AndroidX. In `app/src/main/kotlin`:

| File | Contenuto |
|---|---|
| `Engine.kt`, `Content.kt`, `PdfFonts.kt` | tutto ciò che tocca il PDF, con MuPDF; testo e immagini della pagina; caratteri |
| `Stamps.kt`, `PageTools.kt`, `Ocr.kt`, `ScanPrep.kt`, `Scan.kt`, `Photos.kt` | timbri e firme disegnate, strumenti per le pagine, riconoscimento del testo, fotografie |
| `Office.kt`, `Word.kt` | lettura dei documenti di Office e LibreOffice; esportazione in Word con le tabelle |
| `Signatures.kt`, `Revisions.kt`, `TrustList.kt`, `Revocation.kt`, `Signer.kt` | verifica e creazione delle firme |
| `PageView.kt` | pagine: disegno, gesti, accessibilità |
| `ReaderActivity.kt`, `Dock.kt`, `SignFlow.kt`, `ToolSheet.kt`, `SidePanel.kt`, `Organizer.kt`, `EasyReading.kt` | documento aperto |
| `HomeActivity.kt`, `ScanActivity.kt` | schermata iniziale, unione, scansione |
| `Ui.kt`, `Common.kt`, `App.kt`, `Files.kt` | elementi grafici, preferenze, file |
| `Lang.kt`, `assets/lingue/*.tsv` | lingue: nel codice i testi sono in italiano e passano da `t(...)`; ogni file ha una riga per testo, italiano e traduzione |

`tools/icone.py` rifà le icone da quelle del computer; `tools/firme_di_prova.py` rifà i PDF firmati di prova e gli esiti attesi usando P7MReader.
Per aggiungere una lingua basta un nuovo file in `assets/lingue`, il suo codice in `Lang.ALL` e in `res/xml/locales_config.xml`: una prova controlla che non manchi nessun testo.
Per aggiornare la Trusted List si sostituisce `app/src/main/assets/TSL-IT.xml`.

---

## Licenze · Licenses

AGPL-3.0 or later, like the rest of Pergamena. · AGPL-3.0 o successiva, come il resto di Pergamena.

| Component · Componente | License · Licenza | Use · Uso |
|---|---|---|
| [MuPDF](https://mupdf.com) 1.24.9, dal pacchetto [net.timelegend.mupdf:fitz](https://central.sonatype.com/artifact/net.timelegend.mupdf/fitz) | AGPL-3.0 | lettura, disegno e modifica dei PDF |
| [libarchive](https://www.libarchive.org), nello stesso pacchetto | BSD | archivi CBZ |
| [Bouncy Castle](https://www.bouncycastle.org) | MIT | firme digitali, controllo e creazione |
| [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader) | GPL-3.0 | regole di verifica, riscritte in Kotlin |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) 5.5, dal pacchetto [tesseract-android](https://central.sonatype.com/artifact/dev.ffmpegkit-maintained/tesseract-android) | Apache-2.0 | riconoscimento del testo |
| [Leptonica](http://www.leptonica.org), nello stesso pacchetto | BSD-2-Clause | immagini per Tesseract |
| [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) 4.1.0 | Apache-2.0 | dati per italiano e inglese, nell'app; le altre lingue si scaricano da lì |
| [Lucide](https://lucide.dev) | ISC | icone |
| Inter, Atkinson Hyperlegible Next | OFL-1.1 | caratteri |
| Kotlin | Apache-2.0 | linguaggio |

Il pacchetto di MuPDF è una ricompilazione non ufficiale. Quello di Artifex sta su `maven.ghostscript.com`: in `app/build.gradle.kts` è scritto come usarlo.
