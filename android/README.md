# Pergamena for Android

[English](#english) · [Italiano](#italiano)

A PDF reader and editor for phones and tablets, part of [Pergamena](../README.md).
Un lettore ed editor di PDF per telefoni e tablet, parte di [Pergamena](../README.md).

![Home screen, reader, text editor, signing, scanning and tools on a phone](docs/telefono.png)
![Home screen, editor and annotations on a tablet, light and dark](docs/tablet.png)
![The home screen in English, French, German, Spanish and Portuguese](docs/lingue.png)

## English

Version 0.5.0, for Android 8 and later. It is an early version: it has been tested on a simulated Android and on emulators, but
**never on a real device**, so expect rough edges. The section [What has been tested](#what-has-been-tested) lists what was checked and what was not.

Documents stay on the device. There are no ads, accounts or data collection. The only permission is network access, used
only on request: to check whether a signing certificate was revoked, and to download extra languages for text recognition.

### What it does

| | |
|---|---|
| Read | PDF, signed `.p7m`, EPUB, XPS and CBZ. Microsoft Office and LibreOffice documents (docx, xlsx, pptx, odt, ods, odp, rtf, csv, and the older doc, xls, ppt) open read-only and can be saved as PDF. One or two pages per row, contents and bookmarks, search, page colours, a single-column reading mode that can be read aloud. |
| Annotate | Highlight, underline, strike through, pen, eraser, text, notes, shapes and arrows. |
| Edit | Rewrite a paragraph in place and change its size, weight, colour and position. Move, resize, replace, remove and add images. |
| Fill in and sign | Form fields, a signature drawn with the finger, text, tick marks, date, stamps, images. |
| Scan | Photos taken with the device camera app; sheet edges are detected and can be corrected; several sheets go into one PDF. |
| Recognise text | Tesseract 5.5, working offline. Italian and English are included, twelve more languages can be downloaded. The language of the interface is proposed first when it is available, and the last choice is remembered. 64-bit ARM only. |
| Pages | Reorder, rotate, delete, duplicate, extract, insert, split, crop, watermark, page numbers, 2 or 4 pages per sheet, booklet. |
| Convert and export | Word (paragraphs, headings, lists, tables, images), plain text, images, a lighter copy, comparison of two versions, merging PDFs and images. |
| Protect and verify | Redaction that removes the content, AES-256 password, signature verification with the rules of [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader), digital signature with a `.p12` certificate (PAdES, or CAdES in a `.p7m`). |
| Languages | Italian, English, French, German, Spanish, Portuguese (Brazil). The app follows the device language and uses English for any other. It can be changed in Settings or, from Android 13, in the system's per-app language setting. Light or dark theme and font size also follow the device. |
| Accessibility | Paragraphs, fields and links are exposed to TalkBack; anything that can be dragged also has buttons; controls are at least 48 dp; colour contrast is checked by the tests on all four themes. |

Where a tool asks for pages, the default is all pages. "From… to…" shows two numbers set to the first and last page; a list such as `1-3, 8` is also accepted.

### Install

There is no published release yet and the app is not in any store. For now the way to get it is to build it, or to take the
debug APK that GitHub Actions attaches to each run of the "Android" workflow (visible to those who can sign in to the repository):

```sh
cd android
./gradlew assembleDebug          # APK in app/build/outputs/apk/debug
./gradlew testDebugUnitTest      # tests
```

You need JDK 21, the Android 36 SDK and a connection to download the libraries. The tests that open PDFs need MuPDF built for
the computer: `tools/mupdf-host.sh <folder>` builds it, then add `-Pmupdf=<folder>/build/java/release`. Without it they are skipped.

### Limits

- Office and LibreOffice files can be read but not edited. The layout is that of a book, not of the original program. Charts are redrawn
  from their numbers (bars, lines, areas, pies, points; up to seven series) and do not look like the original. Formulas are written
  on one line, for example `x = (−b ± √(b² − 4ac))/2a`. Drawn shapes are not shown.
- From the older `.doc`, `.xls` and `.ppt` only text, headings, tables and cells are read: no images, charts, bold or bullet lists.
  They were tested only with files written by LibreOffice.
- Tables in the Word export are found from text alignment, not from lines: merged cells and loosely aligned tables can be missed.
- No smart cards, tokens or remote signing. Signing works with a `.p12` certificate file.
- No PDF/A, Excel export, form field creation, letterhead or QR codes. These are left to the desktop version or to other programs.
- Text recognition does not run on processors other than 64-bit ARM.
- Rotated text and text inside photos cannot be rewritten.
- Signature verification uses the Italian Trusted List published by AgID. It is a Kotlin rewrite of the P7MReader rules: on 33 signed PDFs and
  7 `.p7m` test files it gives the same results as P7MReader.
- The translations were not reviewed by native speakers. Corrections are welcome: each language is one text file in `app/src/main/assets/lingue`.

### What has been tested

| | |
|---|---|
| PDF engine, editor, signatures, revocation, scanning, office documents, screens | 105 tests with Robolectric (simulated Android 16) and MuPDF built for the computer |
| Signatures created by the app | also accepted by Poppler (`pdfsig`) and OpenSSL |
| Languages | every screen and dialog opened in each language on a narrow phone with enlarged fonts, checking for clipped text and text left in Italian |
| Text recognition | with desktop Tesseract; the Android library has **not** been run (it exists only for ARM, the emulators are x86_64) |
| Test APK | built and signed with alternative tools, because Google's SDK was not available where the app is developed |
| Build with Gradle and the official plugin | on GitHub Actions at every change to `android/`: the debug APK is built and the tests above are run (six are skipped there: they need desktop Tesseract, a sample file or the network) |
| Emulators with Android 8 and Android 15 (x86_64), on GitHub Actions | six tests: MuPDF's native library, office documents, charts, signing and verifying, device language, opening a PDF in the reader |
| Real phone or tablet; Android versions other than 8, 15 and the simulated 16 | **not tested** |
| Camera, voice, printing, stylus, TalkBack in use, revocation with real authorities | **not tested** |

Source layout and licences are described [further down](#come-è-fatta), in Italian, and in the [licence table](#licenses--licenze).

## Italiano

Versione 0.5.0, per Android 8 e successivi. È una versione iniziale: è stata provata con un Android simulato e su emulatori, ma
**mai su un dispositivo vero**, quindi qualche spigolo c'è di sicuro. La sezione [Che cosa è stato provato](#che-cosa-è-stato-provato) dice che cosa è stato controllato e che cosa no.

I documenti restano sul dispositivo. Non ci sono pubblicità, account o raccolta di dati. L'unico permesso è la rete, usata
solo su richiesta: per controllare se un certificato di firma è stato revocato e per scaricare altre lingue per il riconoscimento del testo.

### Che cosa fa

| | |
|---|---|
| Leggi | PDF, `.p7m` firmati, EPUB, XPS e CBZ. I documenti di Microsoft Office e LibreOffice (docx, xlsx, pptx, odt, ods, odp, rtf, csv e i vecchi doc, xls, ppt) si aprono in sola lettura e si possono salvare come PDF. Una o due pagine per riga, indice e segnalibri, ricerca, colori delle pagine, lettura in colonna che si può ascoltare. |
| Annota | Evidenziare, sottolineare, barrare, penna, gomma, testo, note, forme e frecce. |
| Modifica | Riscrivere un paragrafo nella pagina e cambiarne corpo, grassetto, colore e posizione. Spostare, ridimensionare, sostituire, togliere e aggiungere immagini. |
| Compila e firma | Campi dei moduli, firma disegnata col dito, testo, spunte, data, timbri, immagini. |
| Scansiona | Foto fatte con l'app fotocamera del dispositivo; i bordi del foglio vengono trovati e si possono correggere; più fogli in un PDF. |
| Riconosci il testo | Tesseract 5.5, senza internet. Italiano e inglese sono inclusi, altre dodici lingue si scaricano. Viene proposta la lingua dell'interfaccia, se c'è, e l'ultima scelta viene ricordata. Solo su ARM a 64 bit. |
| Pagine | Riordinare, ruotare, eliminare, duplicare, estrarre, inserire, dividere, ritagliare, filigrana, numeri di pagina, 2 o 4 pagine per foglio, opuscolo. |
| Converti ed esporta | Word (paragrafi, titoli, elenchi, tabelle, immagini), solo testo, immagini, copia più leggera, confronto fra due versioni, unione di PDF e immagini. |
| Proteggi e verifica | Oscuramento che toglie il contenuto, password AES-256, verifica delle firme con le regole di [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader), firma digitale con certificato `.p12` (PAdES, oppure CAdES in un `.p7m`). |
| Lingue | Italiano, inglese, francese, tedesco, spagnolo, portoghese (Brasile). L'app segue la lingua del dispositivo e usa l'inglese per le altre. Si cambia da Impostazioni oppure, da Android 13, dalla voce «Lingue delle app» del sistema. Anche tema chiaro o scuro e dimensione dei caratteri seguono il dispositivo. |
| Accessibilità | Paragrafi, campi e collegamenti sono elementi per TalkBack; ciò che si trascina ha anche dei pulsanti; i comandi misurano almeno 48 dp; il contrasto dei colori è controllato dalle prove sui quattro temi. |

Dove uno strumento chiede le pagine, senza indicazioni valgono tutte. «Da… a…» mostra due numeri messi sulla prima e sull'ultima pagina; si accetta anche un elenco come `1-3, 8`.

### Installare

Non c'è ancora una versione pubblicata e l'app non è in nessun negozio. Per ora si ottiene compilandola, oppure prendendo l'APK
di prova che GitHub Actions allega a ogni esecuzione del workflow «Android» (visibile a chi può accedere al repository):

```sh
cd android
./gradlew assembleDebug          # APK in app/build/outputs/apk/debug
./gradlew testDebugUnitTest      # prove
```

Servono JDK 21, l'SDK di Android 36 e una connessione per scaricare le librerie. Le prove che aprono PDF hanno bisogno di MuPDF
compilato per il computer: lo prepara `tools/mupdf-host.sh <cartella>`, poi si aggiunge `-Pmupdf=<cartella>/build/java/release`. Senza, vengono saltate.

### Limiti

- I documenti di Office e LibreOffice si leggono ma non si modificano. L'impaginazione è quella di un libro, non quella del programma d'origine.
  I grafici vengono ridisegnati dai loro numeri (barre, linee, aree, torte, punti; fino a sette serie) e non somigliano all'originale.
  Le formule sono scritte su una riga, per esempio `x = (−b ± √(b² − 4ac))/2a`. Le forme disegnate non si vedono.
- Dei vecchi `.doc`, `.xls` e `.ppt` si leggono solo testo, titoli, tabelle e celle: niente immagini, grafici, grassetti o elenchi puntati.
  Sono stati provati solo con file scritti da LibreOffice.
- Nell'esportazione in Word le tabelle si riconoscono dall'allineamento del testo, non dalle linee: celle unite e tabelle poco allineate possono sfuggire.
- Niente smart card, chiavette o firma a distanza. Si firma con un file di certificato `.p12`.
- Niente PDF/A, esportazione in Excel, creazione di campi dei moduli, carta intestata o QR. Sono lasciati alla versione per computer o ad altri programmi.
- Il riconoscimento del testo non funziona su processori diversi da ARM a 64 bit.
- Il testo ruotato e quello dentro le foto non si riscrivono.
- La verifica delle firme usa la Trusted List italiana pubblicata da AgID. È una riscrittura in Kotlin delle regole di P7MReader: su 33 PDF firmati e
  7 buste `.p7m` di prova dà gli stessi esiti di P7MReader.
- Le traduzioni non sono state rilette da madrelingua. Le correzioni sono benvenute: ogni lingua è un file di testo in `app/src/main/assets/lingue`.

### Che cosa è stato provato

| | |
|---|---|
| Motore PDF, editor, firme, revoca, scansione, documenti d'ufficio, schermate | 105 prove, con Robolectric (Android 16 simulato) e MuPDF compilato per il computer |
| Firme create dall'app | accettate anche da Poppler (`pdfsig`) e OpenSSL |
| Lingue | ogni schermata e finestra aperta in ogni lingua su un telefono stretto con i caratteri ingranditi, cercando testi tagliati o rimasti in italiano |
| Riconoscimento del testo | con Tesseract per computer; la libreria per Android **non** è stata eseguita (esiste solo per ARM, gli emulatori sono x86_64) |
| APK di prova | costruito e firmato con strumenti alternativi, perché l'SDK di Google non era disponibile dove l'app viene sviluppata |
| Costruzione con Gradle e il plugin ufficiale | su GitHub Actions a ogni modifica di `android/`: si costruisce l'APK di prova e si eseguono le prove qui sopra (sei lì vengono saltate: richiedono Tesseract per computer, un file d'esempio o la rete) |
| Emulatori con Android 8 e Android 15 (x86_64), su GitHub Actions | sei prove: la libreria nativa di MuPDF, documenti d'ufficio, grafici, firma e verifica, lingua del dispositivo, apertura di un PDF nel lettore |
| Telefono o tablet veri; versioni di Android diverse da 8, 15 e dal 16 simulato | **non provati** |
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

## Licenses · Licenze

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
