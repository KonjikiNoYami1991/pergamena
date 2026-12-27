# Pergamena per Android

Lettore ed editor di PDF per telefoni e tablet, da Android 8 in poi. I documenti restano sul dispositivo: niente pubblicità, account o
raccolta di dati. L'unico permesso è la rete, usata solo per controllare se un certificato di firma è stato revocato, e solo se lo si chiede.

![Schermata iniziale, lettore, editor del testo, firma, scansione e strumenti su un telefono](docs/telefono.png)
![Schermata iniziale, editor e annotazioni su un tablet, chiaro e scuro](docs/tablet.png)

Versione 0.2.1. È stata provata con un Android simulato, **mai su un dispositivo vero**: vedi
[Che cosa è stato provato](#che-cosa-è-stato-provato).

## Che cosa fa

- **Leggi**: PDF, documenti firmati `.p7m`, EPUB, XPS e CBZ; una o due pagine, margini bianchi nascosti, indice e segnalibri da aggiungere e
  rinominare, ricerca, colori delle pagine. **Lettura facile** in colonna con Atkinson Hyperlegible, letta ad alta voce.
- **Annota**: evidenziare, sottolineare, barrare, penna, gomma, testo, note, forme e frecce, da spostare e ridimensionare.
- **Modifica**: si tocca un paragrafo e lo si riscrive, con l'anteprima direttamente nella pagina; corpo, grassetto, colore, posizione. Le parole
  vanno a capo da sole e tengono il carattere del documento quando ha le lettere che servono. Le immagini si spostano, ingrandiscono, sostituiscono,
  tolgono e aggiungono. Una sessione di scrittura si annulla con un tocco solo.
- **Compila e firma**: campi del modulo, firma disegnata col dito, testo, spunte, crocette, data, timbri, immagini.
- **Scansiona**: foto con l'app fotocamera del dispositivo, bordi del foglio trovati da soli e correggibili, carta ripulita, più fogli in un PDF.
- **Riconosci il testo** con Tesseract 5.5, italiano e inglese, senza internet. Solo su processori ARM a 64 bit.
- **Pagine**: riordinare, ruotare, eliminare, duplicare, estrarre, inserire, dividere, ritagliare, filigrana, numeri, 2 o 4 pagine per foglio, opuscolo.
- **Converti ed esporta**: Word, testo, immagini, copia più leggera, libri in PDF; confronto fra due versioni; unione di PDF e immagini.
- **Proteggi e verifica**: oscuramento vero, password AES-256, verifica delle firme con le regole di P7MReader, firma digitale con certificato `.p12`
  (PAdES nel PDF o CAdES in `.p7m`).
- **Accessibilità**: ogni paragrafo, campo e collegamento è un elemento per TalkBack; tutto ciò che si trascina si fa anche con pulsanti; comandi di
  almeno 48 dp; contrasto controllato dalle prove su tutti e quattro i temi; caratteri di sistema ingranditi; uso da tastiera; animazioni rispettose
  delle impostazioni del dispositivo.

Sui telefoni i lavori stanno in basso, sugli schermi larghi almeno 720 dp in una colonna di lato, con pagine, indice, note e firme accanto al documento.

## Che cosa manca, e perché

- **Aprire Word, Excel e PowerPoint**: la parte di MuPDF disponibile per Android non li legge. Li apre la versione per computer.
- **Word fedele**: qui passano testo, paragrafi e immagini, non le tabelle e le impaginazioni complesse. La conversione curata è sul computer.
- **Smart card, chiavette e firma a distanza**: ogni fornitore ha il suo programma chiuso, e molti non esistono per Android.
- **PDF/A, Excel, creazione di campi dei moduli, carta intestata, QR**: su uno schermo da toccare servono poco o non verrebbero bene.
- **Riconoscimento del testo su processori diversi da ARM a 64 bit** e in altre lingue.
- Il testo ruotato e quello dentro le foto non si riscrivono. L'interfaccia è solo in italiano.

La verifica firme non è lo stesso programma del computer: il motore di P7MReader è in Python e qui è stato riscritto in Kotlin.
Su 33 PDF e 7 buste `.p7m` firmati di prova dà gli stessi esiti di P7MReader.

## Compilare

Servono JDK 21, l'SDK di Android 36 e una connessione per scaricare le librerie.

```sh
cd android
./gradlew assembleDebug          # APK in app/build/outputs/apk/debug
./gradlew testDebugUnitTest      # prove
```

Le prove che aprono PDF hanno bisogno di MuPDF compilato per il computer (`libmupdf_java64.so` in `java.library.path`); senza, si saltano.

## Che cosa è stato provato

| | |
|---|---|
| Motore PDF, editor, firme, revoca, scansione, schermate | 63 prove, con Robolectric (Android 16 simulato) e MuPDF per computer; ripetute con AddressSanitizer |
| Firme create | confermate valide anche da Poppler (`pdfsig`) e OpenSSL |
| Riconoscimento del testo | provato con Tesseract per computer; la **libreria per Android non è mai stata eseguita** |
| APK di prova | costruito e firmato con strumenti alternativi, perché l'SDK di Google non era disponibile |
| Costruzione con Gradle e il plugin ufficiale | **non provata** |
| Telefono, tablet o emulatore veri, Android precedenti al 16 | **non provati** |
| Fotocamera, voce, stampa, penna, TalkBack in uso, revoca con autorità vere | **non provati** |

## Come è fatta

Kotlin e solo le classi di Android, senza AndroidX. In `app/src/main/kotlin`:

| File | Contenuto |
|---|---|
| `Engine.kt`, `Content.kt`, `PdfFonts.kt` | tutto ciò che tocca il PDF, con MuPDF; testo e immagini della pagina; caratteri |
| `Stamps.kt`, `PageTools.kt`, `Ocr.kt`, `Scan.kt`, `Photos.kt` | timbri e firme disegnate, strumenti per le pagine, riconoscimento del testo, fotografie |
| `Signatures.kt`, `Revisions.kt`, `TrustList.kt`, `Revocation.kt`, `Signer.kt` | verifica e creazione delle firme |
| `PageView.kt` | pagine: disegno, gesti, accessibilità |
| `ReaderActivity.kt`, `Dock.kt`, `SignFlow.kt`, `ToolSheet.kt`, `SidePanel.kt`, `Organizer.kt`, `EasyReading.kt` | documento aperto |
| `HomeActivity.kt`, `ScanActivity.kt` | schermata iniziale, unione, scansione |
| `Ui.kt`, `Common.kt`, `App.kt`, `Files.kt` | elementi grafici, preferenze, file |

`tools/icone.py` rifà le icone da quelle del computer; `tools/firme_di_prova.py` rifà i PDF firmati di prova e gli esiti attesi usando P7MReader.
Per aggiornare la Trusted List si sostituisce `app/src/main/assets/TSL-IT.xml`.

## Licenze

AGPL-3.0 o successiva, come il resto di Pergamena.

| Componente | Licenza | Uso |
|---|---|---|
| [MuPDF](https://mupdf.com) 1.24.9, dal pacchetto [net.timelegend.mupdf:fitz](https://central.sonatype.com/artifact/net.timelegend.mupdf/fitz) | AGPL-3.0 | lettura, disegno e modifica dei PDF |
| [libarchive](https://www.libarchive.org), nello stesso pacchetto | BSD | archivi CBZ |
| [Bouncy Castle](https://www.bouncycastle.org) | MIT | firme digitali, controllo e creazione |
| [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader) | GPL-3.0 | regole di verifica, riscritte in Kotlin |
| [Tesseract](https://github.com/tesseract-ocr/tesseract) 5.5, dal pacchetto [tesseract-android](https://central.sonatype.com/artifact/dev.ffmpegkit-maintained/tesseract-android) | Apache-2.0 | riconoscimento del testo |
| [Leptonica](http://www.leptonica.org), nello stesso pacchetto | BSD-2-Clause | immagini per Tesseract |
| [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast) | Apache-2.0 | dati per italiano e inglese |
| [Lucide](https://lucide.dev) | ISC | icone |
| Inter, Atkinson Hyperlegible Next | OFL-1.1 | caratteri |
| Kotlin | Apache-2.0 | linguaggio |

Il pacchetto di MuPDF è una ricompilazione non ufficiale. Quello di Artifex sta su `maven.ghostscript.com`: in `app/build.gradle.kts` è scritto come usarlo.
