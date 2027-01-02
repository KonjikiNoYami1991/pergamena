<h1 align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/art/banner-dark.svg">
  <img src="docs/art/banner-light.svg" width="900" alt="Pergamena for Android, a PDF reader and editor for phones and tablets. Pergamena per Android, un lettore ed editor PDF per telefoni e tablet.">
</picture>
</h1>

<div align="center">

A PDF reader and editor for phones and tablets, part of [Pergamena](../README.md). No ads, no account.<br>
Un lettore ed editor PDF per telefoni e tablet, parte di [Pergamena](../README.md). Senza pubblicità, senza account.

**[English](#english)** · **[Italiano](#italiano)**

![Android 8 and later](https://img.shields.io/badge/Android-8%20and%20later-1d6b3d)
![Six languages](https://img.shields.io/badge/languages-it%20·%20en%20·%20fr%20·%20de%20·%20es%20·%20pt-1c5fd1)
![No ads, no account](https://img.shields.io/badge/ads%20%26%20accounts-none-1d7040)
![License AGPL-3.0-or-later](https://img.shields.io/badge/license-AGPL--3.0--or--later-6b4fa0)

</div>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/art/divider-dark.svg">
  <img src="../docs/art/divider-light.svg" width="900" alt="">
</picture>
</p>

<a name="english"></a>

## English

Version 0.6.0, for Android 8 and later. It is an early version by a single author: it has been tested on a simulated
Android and on emulators, and installed on one real phone, where most functions have not been checked yet, so expect
rough edges. Read [Limits](#limits) and [What has been tested](#what-has-been-tested) before relying on it.

There is no version for iPhone or iPad; the main README explains [why](../README.md#iphone-and-ipad).

Documents stay on the device. There is no data collection. The only permission is network access, used only on request:
to check whether a signing certificate was revoked, and to download extra languages for text recognition.

<p align="center"><a href="#main-features">Features</a> · <a href="#a-closer-look">A closer look</a> · <a href="#install">Install</a> · <a href="#limits">Limits</a> · <a href="#what-has-been-tested">Tested on</a></p>

<p align="center">
<img src="docs/en/home.png" width="250" alt="The start screen: a search box for tools, a large button to open a document, six shortcuts and the recent documents">
<img src="docs/en/reader.png" width="250" alt="The reader with a page of a document and the bar with Annotate, Sign, Edit, Pages and Tools">
<img src="docs/en/tools.png" width="250" alt="The list of tools, grouped as Document and Read, with a search box">
</p>

<a name="main-features"></a>

### <img src="../docs/art/features.svg" width="28" height="28" alt=""> Main features

<table>
<tr>
<td width="50%" valign="top"><img src="../docs/art/read.svg" width="40" height="40" alt=""><br><b>Reading</b><br>PDF, signed <code>.p7m</code>, EPUB, XPS and CBZ. One or two pages per row, contents and bookmarks, search, page colours, a single-column reading mode that can be read aloud.</td>
<td width="50%" valign="top"><img src="docs/art/office.svg" width="40" height="40" alt=""><br><b>Office documents</b><br>Microsoft Office and LibreOffice files (docx, xlsx, pptx, odt, ods, odp, rtf, csv, and the older doc, xls, ppt) open read-only and can be saved as PDF.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="../docs/art/annotate.svg" width="40" height="40" alt=""><br><b>Annotating and filling in</b><br>Highlight, underline, strike through, pen, eraser, text, notes, shapes and arrows. Form fields, tick marks, date, stamps.</td>
<td width="50%" valign="top"><img src="../docs/art/edit.svg" width="40" height="40" alt=""><br><b>Editing</b><br>Rewrite a paragraph in place and change its size, weight, colour and position. Move, resize, replace, remove and add images.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/scan.svg" width="40" height="40" alt=""><br><b>Scanning</b><br>Photos taken with the device camera app; sheet edges are detected and can be corrected; several sheets go into one PDF, and you move between them by swiping or with the arrows. Images (JPEG, PNG, WebP, HEIC, AVIF, GIF, BMP, TIFF) open as one-page PDFs.</td>
<td width="50%" valign="top"><img src="../docs/art/ocr.svg" width="40" height="40" alt=""><br><b>Recognising text</b><br>Tesseract 5.5, offline. Italian and English are included, twelve more languages can be downloaded. 64-bit ARM only.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/pages.svg" width="40" height="40" alt=""><br><b>Pages</b><br>Reorder, rotate, delete, duplicate, extract, insert, split, crop, watermark, page numbers, 2 or 4 pages per sheet, booklet.</td>
<td width="50%" valign="top"><img src="../docs/art/convert.svg" width="40" height="40" alt=""><br><b>Converting and exporting</b><br>Word (paragraphs, headings, lists, tables, images), plain text, images, a lighter copy, comparison of two versions, merging PDFs and images.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="../docs/art/sign.svg" width="40" height="40" alt=""><br><b>Signing and verifying</b><br>Signature drawn with the finger. Digital signature with a <code>.p12</code> certificate (PAdES, or CAdES in a <code>.p7m</code>). Verification with the rules of <a href="https://github.com/KonjikiNoYami1991/p7mreader">P7MReader</a>.</td>
<td width="50%" valign="top"><img src="docs/art/protect.svg" width="40" height="40" alt=""><br><b>Protecting</b><br>Redaction that removes the content, AES-256 password.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="../docs/art/language.svg" width="40" height="40" alt=""><br><b>Languages</b><br>Italian, English, French, German, Spanish, Portuguese (Brazil). Follows the device language and uses English for any other.</td>
<td width="50%" valign="top"><img src="../docs/art/access.svg" width="40" height="40" alt=""><br><b>Accessibility</b><br>Paragraphs, fields and links are exposed to TalkBack; anything that can be dragged also has buttons; controls are at least 48 dp; contrast is checked by the tests on all four themes.</td>
</tr>
</table>

Where a tool asks for pages, the default is all pages. "From… to…" shows two numbers set to the first and last page; a list such as `1-3, 8` is also accepted.

<a name="a-closer-look"></a>

### <img src="../docs/art/look.svg" width="28" height="28" alt=""> A closer look

#### <img src="../docs/art/edit.svg" width="24" height="24" alt=""> Editing and annotating

Tap a paragraph to rewrite it where it is; the page keeps its fonts where they allow it. Annotations have their own bar, with colours.

<p align="center">
<img src="docs/en/edit.png" width="250" alt="Edit mode: the paragraphs of the page are outlined and can be tapped, with the buttons Change, New text, Image and Redact">
<img src="docs/en/annotate.png" width="250" alt="Annotate mode: Scroll, Highlight, Pen, Eraser, Text and Note, with five colours">
</p>

#### <img src="../docs/art/sign.svg" width="24" height="24" alt=""> Signing and pages

Place a drawn signature, text, tick marks or the date, or sign digitally with a certificate file. Pages are reordered, rotated and duplicated from a grid.

<p align="center">
<img src="docs/en/sign.png" width="250" alt="Sign mode: Scroll, Sign, Text, Tick, Cross and Date">
<img src="docs/en/pages.png" width="250" alt="Six page thumbnails selected, with the buttons Rotate, Back, Forward, Move to and Duplicate">
</p>

#### <img src="../docs/art/read.svg" width="24" height="24" alt=""> Easy reading

The text of the document in a single column, with adjustable size, that can be read aloud paragraph by paragraph.

<p align="center">
<img src="docs/en/reading.png" width="250" alt="The text of a page in one large column, with the playback buttons at the bottom">
</p>

#### <img src="docs/art/office.svg" width="24" height="24" alt=""> Charts and formulas in office documents

Charts are redrawn from the numbers saved in the document: they are readable, but do not look like the original. Formulas are written on one line.

<p align="center"><img src="docs/charts.png" width="620" alt="A spreadsheet shown as a table, followed by a bar chart redrawn with two series and its title"></p>

#### <img src="../docs/art/android.svg" width="24" height="24" alt=""> On a tablet

On wide screens the modes move to the side and the page thumbnails stay in view.

<p align="center"><img src="docs/en/tablet.png" width="820" alt="On a tablet: the modes in a column on the left, the page thumbnails next to them and two pages side by side in edit mode"></p>

#### <img src="../docs/art/language.svg" width="24" height="24" alt=""> Languages

The app follows the device language. It can be changed in Settings or, from Android 13, in the per-app language setting of the system. Light or dark theme and font size also follow the device. The translations were not reviewed by native speakers.

<p align="center"><img src="docs/lingue.png" width="860" alt="The start screen in English, French, German, Spanish and Portuguese"></p>

<a name="install"></a>

### <img src="../docs/art/install.svg" width="28" height="28" alt=""> Install

**There is nothing ready to download yet.** No APK has been published and the app is not in any store. When a version is
published, it will be on the [releases page](https://github.com/KonjikiNoYami1991/pergamena/releases) under a name that starts
with "Pergamena per Android", as `pergamena-android-…-arm64.apk`: download it on the device, open it and allow the browser or
file manager to install unknown apps when Android asks.

Until then, installing it means building it yourself on a computer. That takes about half an hour the first time and some
familiarity with developer tools.

#### 1. Build the APK

You need a computer (Linux, macOS or Windows) with:

- [Git](https://git-scm.com/), to download the source;
- [Android Studio](https://developer.android.com/studio), which brings the JDK and the Android SDK with it. Without Android Studio:
  JDK 21 and the Android SDK with platform 36, and the `ANDROID_HOME` variable pointing to the SDK;
- an internet connection: the first build downloads the libraries.

```sh
git clone https://github.com/KonjikiNoYami1991/pergamena
cd pergamena/android
./gradlew assembleDebug
```

On Windows the last line is `gradlew.bat assembleDebug`. With Android Studio you can instead open the `android` folder and press Run.

The APKs appear in `app/build/outputs/apk/debug`. Take the one with `arm64-v8a` in its name (`app-arm64-v8a-debug.apk`), which fits almost every phone and tablet
from 2017 onwards and is the only one with text recognition; the one with `universal` in its name works on every processor but is larger.

#### 2. Put it on the device

Either of the two:

- **With a cable.** On the device turn on Developer options and USB debugging, connect it and run
  `adb install app/build/outputs/apk/debug/app-arm64-v8a-debug.apk` (`adb` comes with the Android SDK).
- **Without a cable.** Copy the APK to the device, open it from the file manager and allow that app to install unknown apps
  when Android asks.

This is a debug build signed with a key made on your computer: it works, but it is not a published version, and an APK built
on another computer cannot update it (uninstall first). Installing on a real device has **not been tested** by the author.

#### For developers: run the tests

Not needed to use the app.

```sh
./gradlew testDebugUnitTest
```

The tests that open PDFs need MuPDF built for the computer: `tools/mupdf-host.sh <folder>` builds it (Linux, with a C compiler
and the FreeType and OpenSSL headers), then add `-Pmupdf=<folder>/build/java/release` to the line above. Without it those tests are skipped.
`./gradlew connectedDebugAndroidTest` runs seven more tests on a connected device or emulator.

<a name="limits"></a>

### <img src="../docs/art/limits.svg" width="28" height="28" alt=""> Limits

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

<a name="what-has-been-tested"></a>

### <img src="../docs/art/tested.svg" width="28" height="28" alt=""> What has been tested

| | |
|---|---|
| PDF engine, editor, signatures, revocation, scanning, office documents, screens | 110 tests with Robolectric (simulated Android 16) and MuPDF built for the computer |
| Signatures created by the app | also accepted by Poppler (`pdfsig`) and OpenSSL |
| Languages | every screen and dialog opened in each language on a narrow phone with enlarged fonts, checking for clipped text and text left in Italian |
| Text recognition | with desktop Tesseract; the Android library has **not** been run (it exists only for ARM, the emulators are x86_64) |
| Test APK | built and signed with alternative tools, because Google's SDK was not available where the app is developed |
| Build with Gradle and the official plugin | on GitHub Actions at every change to `android/`: the debug APK is built and the tests above are run (some are skipped there: they need desktop Tesseract, a sample file or the network) |
| Emulators with Android 8 and Android 15 (x86_64), on GitHub Actions | seven tests: MuPDF's native library, office documents, charts, signing and verifying, device language, opening a PDF in the reader, images |
| Sheet edge detection | ten synthetic photos (wood, tiles, shadows, paper almost the colour of the table, sheet leaving the frame); not measured on real photos |
| Real phone | version 0.5.0 installed and opened on one phone; there, images did not open, which 0.6.0 fixes; the fix has not been confirmed on the phone yet |
| Tablets; Android versions other than 8, 15 and the simulated 16; HEIC and AVIF files (only WebP was decoded in tests) | **not tested** |
| Camera, voice, printing, stylus, TalkBack in use, revocation with real authorities | **not tested** |

The source layout is described [further down](#come-è-fatta), in Italian; the licences are in the [table at the end](#licenses--licenze).

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/art/divider-dark.svg">
  <img src="../docs/art/divider-light.svg" width="900" alt="">
</picture>
</p>

<a name="italiano"></a>

## Italiano

Versione 0.6.0, per Android 8 e successivi. È una versione iniziale, di un solo autore: è stata provata con un Android
simulato e su emulatori, e installata su un solo telefono vero, dove quasi tutte le funzioni restano da verificare, quindi
qualche spigolo c'è di sicuro. Prima di farci affidamento conviene leggere [Limiti](#limiti) e
[Che cosa è stato provato](#che-cosa-è-stato-provato).

Non esiste una versione per iPhone o iPad; il README principale spiega [perché](../README.md#iphone-e-ipad).

I documenti restano sul dispositivo. Non c'è raccolta di dati. L'unico permesso è la rete, usata solo su richiesta:
per controllare se un certificato di firma è stato revocato e per scaricare altre lingue per il riconoscimento del testo.

<p align="center"><a href="#funzioni-principali">Funzioni</a> · <a href="#più-da-vicino">Più da vicino</a> · <a href="#installare">Installare</a> · <a href="#limiti">Limiti</a> · <a href="#che-cosa-è-stato-provato">Prove</a></p>

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/it/home-dark.png">
  <img src="docs/it/home.png" width="250" alt="La schermata iniziale: una casella per cercare gli strumenti, un pulsante grande per aprire un documento, sei scorciatoie e i documenti recenti">
</picture>
<img src="docs/it/reader.png" width="250" alt="Il lettore con una pagina di un documento e la barra con Annota, Firma, Modifica, Pagine e Strumenti">
<img src="docs/it/tools.png" width="250" alt="L'elenco degli strumenti, raggruppati in Documento e Leggi, con una casella di ricerca">
</p>

<a name="funzioni-principali"></a>

### <img src="../docs/art/features.svg" width="28" height="28" alt=""> Funzioni principali

<table>
<tr>
<td width="50%" valign="top"><img src="../docs/art/read.svg" width="40" height="40" alt=""><br><b>Leggere</b><br>PDF, <code>.p7m</code> firmati, EPUB, XPS e CBZ. Una o due pagine per riga, indice e segnalibri, ricerca, colori delle pagine, lettura in colonna che si può ascoltare.</td>
<td width="50%" valign="top"><img src="docs/art/office.svg" width="40" height="40" alt=""><br><b>Documenti d'ufficio</b><br>I file di Microsoft Office e LibreOffice (docx, xlsx, pptx, odt, ods, odp, rtf, csv e i vecchi doc, xls, ppt) si aprono in sola lettura e si possono salvare come PDF.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="../docs/art/annotate.svg" width="40" height="40" alt=""><br><b>Annotare e compilare</b><br>Evidenziare, sottolineare, barrare, penna, gomma, testo, note, forme e frecce. Campi dei moduli, spunte, data, timbri.</td>
<td width="50%" valign="top"><img src="../docs/art/edit.svg" width="40" height="40" alt=""><br><b>Modificare</b><br>Riscrivere un paragrafo nella pagina e cambiarne corpo, grassetto, colore e posizione. Spostare, ridimensionare, sostituire, togliere e aggiungere immagini.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/scan.svg" width="40" height="40" alt=""><br><b>Scansionare</b><br>Foto fatte con l'app fotocamera del dispositivo; i bordi del foglio vengono trovati e si possono correggere; più fogli in un PDF, e fra l'uno e l'altro si passa strisciando o con le frecce. Le immagini (JPEG, PNG, WebP, HEIC, AVIF, GIF, BMP, TIFF) si aprono come PDF di una pagina.</td>
<td width="50%" valign="top"><img src="../docs/art/ocr.svg" width="40" height="40" alt=""><br><b>Riconoscere il testo</b><br>Tesseract 5.5, senza internet. Italiano e inglese sono inclusi, altre dodici lingue si scaricano. Solo su ARM a 64 bit.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="docs/art/pages.svg" width="40" height="40" alt=""><br><b>Pagine</b><br>Riordinare, ruotare, eliminare, duplicare, estrarre, inserire, dividere, ritagliare, filigrana, numeri di pagina, 2 o 4 pagine per foglio, opuscolo.</td>
<td width="50%" valign="top"><img src="../docs/art/convert.svg" width="40" height="40" alt=""><br><b>Convertire ed esportare</b><br>Word (paragrafi, titoli, elenchi, tabelle, immagini), solo testo, immagini, copia più leggera, confronto fra due versioni, unione di PDF e immagini.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="../docs/art/sign.svg" width="40" height="40" alt=""><br><b>Firmare e verificare</b><br>Firma disegnata col dito. Firma digitale con certificato <code>.p12</code> (PAdES, oppure CAdES in un <code>.p7m</code>). Verifica con le regole di <a href="https://github.com/KonjikiNoYami1991/p7mreader">P7MReader</a>.</td>
<td width="50%" valign="top"><img src="docs/art/protect.svg" width="40" height="40" alt=""><br><b>Proteggere</b><br>Oscuramento che toglie il contenuto, password AES-256.</td>
</tr>
<tr>
<td width="50%" valign="top"><img src="../docs/art/language.svg" width="40" height="40" alt=""><br><b>Lingue</b><br>Italiano, inglese, francese, tedesco, spagnolo, portoghese (Brasile). Segue la lingua del dispositivo e usa l'inglese per le altre.</td>
<td width="50%" valign="top"><img src="../docs/art/access.svg" width="40" height="40" alt=""><br><b>Accessibilità</b><br>Paragrafi, campi e collegamenti sono elementi per TalkBack; ciò che si trascina ha anche dei pulsanti; i comandi misurano almeno 48 dp; il contrasto è controllato dalle prove sui quattro temi.</td>
</tr>
</table>

Dove uno strumento chiede le pagine, senza indicazioni valgono tutte. «Da… a…» mostra due numeri messi sulla prima e sull'ultima pagina; si accetta anche un elenco come `1-3, 8`.

<a name="più-da-vicino"></a>

### <img src="../docs/art/look.svg" width="28" height="28" alt=""> Più da vicino

#### <img src="../docs/art/edit.svg" width="24" height="24" alt=""> Modificare e annotare

Si tocca un paragrafo e lo si riscrive dov'è; la pagina tiene i suoi caratteri dove lo permettono. Le annotazioni hanno una barra loro, con i colori.

<p align="center">
<img src="docs/it/edit.png" width="250" alt="Modifica: i paragrafi della pagina sono contornati e si possono toccare, con i pulsanti Cambia, Nuovo testo, Immagine e Oscura">
<img src="docs/it/annotate.png" width="250" alt="Annota: Scorri, Evidenzia, Penna, Gomma, Testo e Nota, con cinque colori">
</p>

#### <img src="../docs/art/sign.svg" width="24" height="24" alt=""> Firmare e riordinare le pagine

Si mettono una firma disegnata, testo, spunte o la data, oppure si firma digitalmente con un file di certificato. Le pagine si riordinano, ruotano e duplicano da una griglia.

<p align="center">
<img src="docs/it/sign.png" width="250" alt="Firma: Scorri, Firma, Testo, Spunta, Croce e Data">
<img src="docs/it/pages.png" width="250" alt="Sei miniature di pagina selezionate, con i pulsanti Ruota, Indietro, Avanti, Sposta e Duplica">
</p>

#### <img src="../docs/art/read.svg" width="24" height="24" alt=""> Lettura facilitata

Il testo del documento in una sola colonna, con il corpo regolabile, che si può ascoltare paragrafo per paragrafo.

<p align="center">
<img src="docs/it/reading.png" width="250" alt="Il testo di una pagina in una colonna grande, con i pulsanti di ascolto in basso">
</p>

#### <img src="docs/art/office.svg" width="24" height="24" alt=""> Grafici e formule nei documenti d'ufficio

I grafici vengono ridisegnati dai numeri salvati nel documento: si leggono, ma non somigliano all'originale. Le formule sono scritte su una riga.

<p align="center"><img src="docs/charts.png" width="620" alt="Un foglio di calcolo mostrato come tabella, seguito da un grafico a barre ridisegnato con due serie e il suo titolo"></p>

#### <img src="../docs/art/android.svg" width="24" height="24" alt=""> Su un tablet

Sugli schermi larghi le modalità passano di lato e le miniature delle pagine restano in vista.

<p align="center"><img src="docs/it/tablet.png" width="820" alt="Su un tablet: le modalità in colonna a sinistra, accanto le miniature delle pagine e due pagine affiancate in modifica"></p>

#### <img src="../docs/art/language.svg" width="24" height="24" alt=""> Lingue

L'app segue la lingua del dispositivo. Si cambia da Impostazioni oppure, da Android 13, dalla voce «Lingue delle app» del sistema. Anche tema chiaro o scuro e dimensione dei caratteri seguono il dispositivo. Le traduzioni non sono state rilette da madrelingua.

<p align="center"><img src="docs/lingue.png" width="860" alt="La schermata iniziale in inglese, francese, tedesco, spagnolo e portoghese"></p>

<a name="installare"></a>

### <img src="../docs/art/install.svg" width="28" height="28" alt=""> Installare

**Per ora non c'è niente di pronto da scaricare.** Nessun APK è stato pubblicato e l'app non è in nessun negozio. Quando una
versione sarà pubblicata, si troverà nella [pagina delle versioni](https://github.com/KonjikiNoYami1991/pergamena/releases) sotto
un nome che comincia con «Pergamena per Android», come `pergamena-android-…-arm64.apk`: si scarica sul dispositivo, si apre e si
permette al browser o al gestore dei file di installare app sconosciute quando Android lo chiede.

Fino ad allora, installarla vuol dire compilarla da sé su un computer. La prima volta serve una mezz'ora e un po' di confidenza
con gli strumenti da sviluppatore.

#### 1. Costruire l'APK

Serve un computer (Linux, macOS o Windows) con:

- [Git](https://git-scm.com/), per scaricare i sorgenti;
- [Android Studio](https://developer.android.com/studio), che porta con sé il JDK e l'SDK di Android. Senza Android Studio:
  JDK 21 e l'SDK di Android con la piattaforma 36, e la variabile `ANDROID_HOME` che indica l'SDK;
- una connessione a internet: la prima costruzione scarica le librerie.

```sh
git clone https://github.com/KonjikiNoYami1991/pergamena
cd pergamena/android
./gradlew assembleDebug
```

Su Windows l'ultima riga è `gradlew.bat assembleDebug`. Con Android Studio si può invece aprire la cartella `android` e premere Run.

Gli APK compaiono in `app/build/outputs/apk/debug`. Va preso quello con `arm64-v8a` nel nome (`app-arm64-v8a-debug.apk`), adatto a quasi tutti i telefoni e tablet
dal 2017 in poi e l'unico con il riconoscimento del testo; quello con `universal` nel nome funziona su ogni processore ma pesa di più.

#### 2. Metterlo sul dispositivo

Uno dei due modi:

- **Con il cavo.** Sul dispositivo si attivano le Opzioni sviluppatore e il Debug USB, lo si collega e si lancia
  `adb install app/build/outputs/apk/debug/app-arm64-v8a-debug.apk` (`adb` fa parte dell'SDK di Android).
- **Senza cavo.** Si copia l'APK sul dispositivo, lo si apre dal gestore dei file e si permette a quell'app di installare
  app sconosciute quando Android lo chiede.

È una versione di prova firmata con una chiave creata sul tuo computer: funziona, ma non è una versione pubblicata, e un APK
costruito su un altro computer non la può aggiornare (va prima disinstallata). L'installazione su un dispositivo vero **non è stata provata** dall'autore.

#### Per chi sviluppa: eseguire le prove

Non serve per usare l'app.

```sh
./gradlew testDebugUnitTest
```

Le prove che aprono PDF hanno bisogno di MuPDF compilato per il computer: lo prepara `tools/mupdf-host.sh <cartella>` (Linux, con un
compilatore C e i file di sviluppo di FreeType e OpenSSL), poi si aggiunge `-Pmupdf=<cartella>/build/java/release` alla riga qui sopra.
Senza, quelle prove vengono saltate. `./gradlew connectedDebugAndroidTest` esegue altre sette prove su un dispositivo collegato o un emulatore.

<a name="limiti"></a>

### <img src="../docs/art/limits.svg" width="28" height="28" alt=""> Limiti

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

<a name="che-cosa-è-stato-provato"></a>

### <img src="../docs/art/tested.svg" width="28" height="28" alt=""> Che cosa è stato provato

| | |
|---|---|
| Motore PDF, editor, firme, revoca, scansione, documenti d'ufficio, schermate | 110 prove, con Robolectric (Android 16 simulato) e MuPDF compilato per il computer |
| Firme create dall'app | accettate anche da Poppler (`pdfsig`) e OpenSSL |
| Lingue | ogni schermata e finestra aperta in ogni lingua su un telefono stretto con i caratteri ingranditi, cercando testi tagliati o rimasti in italiano |
| Riconoscimento del testo | con Tesseract per computer; la libreria per Android **non** è stata eseguita (esiste solo per ARM, gli emulatori sono x86_64) |
| APK di prova | costruito e firmato con strumenti alternativi, perché l'SDK di Google non era disponibile dove l'app viene sviluppata |
| Costruzione con Gradle e il plugin ufficiale | su GitHub Actions a ogni modifica di `android/`: si costruisce l'APK di prova e si eseguono le prove qui sopra (alcune lì vengono saltate: richiedono Tesseract per computer, un file d'esempio o la rete) |
| Emulatori con Android 8 e Android 15 (x86_64), su GitHub Actions | sette prove: la libreria nativa di MuPDF, documenti d'ufficio, grafici, firma e verifica, lingua del dispositivo, apertura di un PDF nel lettore, immagini |
| Ricerca dei bordi del foglio | dieci foto sintetiche (legno, piastrelle, ombre, carta quasi del colore del tavolo, foglio che esce dalla foto); non misurata su foto vere |
| Telefono vero | versione 0.5.0 installata e aperta su un telefono; lì le immagini non si aprivano, cosa che la 0.6.0 corregge; la correzione non è ancora stata confermata sul telefono |
| Tablet; versioni di Android diverse da 8, 15 e dal 16 simulato; file HEIC e AVIF (nelle prove è stato decodificato solo WebP) | **non provati** |
| Fotocamera, voce, stampa, penna, TalkBack in uso, revoca con autorità vere | **non provati** |

<a name="come-è-fatta"></a>

### <img src="../docs/art/develop.svg" width="28" height="28" alt=""> Come è fatta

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

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../docs/art/divider-dark.svg">
  <img src="../docs/art/divider-light.svg" width="900" alt="">
</picture>
</p>

<a name="licenses--licenze"></a>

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
