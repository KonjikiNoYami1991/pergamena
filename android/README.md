# Pergamena per Android

Lettore ed editor di PDF per telefoni e tablet, da Android 8 in poi. Nessun permesso richiesto, nemmeno la rete:
i documenti restano sul dispositivo. Niente pubblicità, account o raccolta di dati.

![Schermata iniziale, lettore, lettura facile e verifica firme su un telefono](docs/telefono.png)
![Lettore e annotazioni su un tablet, chiaro e scuro](docs/tablet.png)

È la prima versione (0.1.0). È stata provata con un Android simulato, **mai su un dispositivo vero**: vedi
[Che cosa è stato provato](#che-cosa-è-stato-provato).

## Che cosa fa

- **Leggere** PDF, EPUB, XPS e CBZ: una o due pagine, zoom, indice, miniature, ricerca, collegamenti, colori delle pagine
  (originali, seppia, notte, giallo su nero).
- **Lettura facile**: il testo in colonna, con carattere Atkinson Hyperlegible, grandezza e spazio a scelta, letto ad alta voce.
- **Annotare**: evidenziare, sottolineare, barrare, disegnare anche con la penna, scrivere, note, forme e frecce.
- **Moduli** PDF da compilare.
- **Pagine**: riordinare anche trascinando, ruotare, eliminare, duplicare, estrarre, inserire pagine bianche o altri PDF.
- **Unire** PDF e immagini in un solo file.
- **Oscurare** davvero: testo e immagini sotto le aree vengono tolti dal file.
- **Password** AES-256: metterla e toglierla.
- **Verificare le firme** digitali, con le regole di P7MReader e la Trusted List italiana inclusa.
- **Salvare, stampare, condividere**, esportare il testo e le pagine come immagini. Le modifiche non salvate si ritrovano come bozza.
- **Accessibilità**: ogni paragrafo, campo e collegamento è un elemento per TalkBack, tema ad alto contrasto, comandi di almeno
  48 dp, uso completo da tastiera, caratteri di sistema ingranditi.

Sugli schermi larghi almeno 720 dp il pannello con pagine, indice, note e firme resta di fianco al documento; sui telefoni si apre dal basso.

## Che cosa manca rispetto al computer

Riconoscimento del testo (OCR), modifica del testo e delle immagini già nella pagina, firma digitale dei documenti, controllo della
revoca dei certificati, file `.p7m`, conversioni da e verso Office, confronto di documenti, stampa a più pagine per foglio,
carta intestata, PDF/A, QR. L'interfaccia è solo in italiano.

La verifica firme non è lo stesso programma del computer: il motore di P7MReader è in Python e qui è stato riscritto in Kotlin.
Su 28 PDF firmati di prova dà gli stessi esiti di P7MReader con il controllo della revoca spento.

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
| Motore PDF, verifica firme, schermate | 29 prove, con Robolectric (Android 16 simulato) e MuPDF per computer |
| APK di prova | costruito e firmato con strumenti alternativi, perché l'SDK di Google non era disponibile |
| Costruzione con Gradle e il plugin ufficiale | **non provata** |
| Telefono, tablet o emulatore veri | **non provati** |
| Voce, stampa, penna, TalkBack in uso | **non provati** |

## Come è fatta

Kotlin e solo le classi di Android, senza AndroidX. In `app/src/main/kotlin`:

| File | Contenuto |
|---|---|
| `Engine.kt` | tutto ciò che tocca il PDF, con MuPDF |
| `Signatures.kt`, `Revisions.kt`, `TrustList.kt` | verifica firme |
| `PageView.kt` | pagine: disegno, gesti, accessibilità |
| `ReaderActivity.kt`, `SidePanel.kt`, `Organizer.kt`, `EasyReading.kt` | documento aperto |
| `HomeActivity.kt` | schermata iniziale e unione |
| `Ui.kt`, `Common.kt`, `App.kt`, `Files.kt` | elementi grafici, preferenze, file |

`tools/icone.py` rifà le icone da quelle del computer; `tools/firme_di_prova.py` rifà i PDF firmati di prova e gli esiti attesi usando P7MReader.
Per aggiornare la Trusted List si sostituisce `app/src/main/assets/TSL-IT.xml`.

## Licenze

AGPL-3.0 o successiva, come il resto di Pergamena.

| Componente | Licenza | Uso |
|---|---|---|
| [MuPDF](https://mupdf.com) 1.27, dal pacchetto [net.timelegend.mupdf:fitz](https://central.sonatype.com/artifact/net.timelegend.mupdf/fitz) | AGPL-3.0 | lettura, disegno e modifica dei PDF |
| [libarchive](https://www.libarchive.org), nello stesso pacchetto | BSD | archivi CBZ |
| [Bouncy Castle](https://www.bouncycastle.org) | MIT | firme digitali |
| [P7MReader](https://github.com/KonjikiNoYami1991/p7mreader) | GPL-3.0 | regole di verifica, riscritte in Kotlin |
| [Lucide](https://lucide.dev) | ISC | icone |
| Inter, Atkinson Hyperlegible Next | OFL-1.1 | caratteri |
| Kotlin | Apache-2.0 | linguaggio |

Il pacchetto di MuPDF è una ricompilazione non ufficiale. Quello di Artifex sta su `maven.ghostscript.com`: in `app/build.gradle.kts` è scritto come usarlo.
