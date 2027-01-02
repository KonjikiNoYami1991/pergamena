
"""Pergamena: lettore ed editor PDF per Linux, macOS e Windows, accessibile e senza pubblicità."""
APP_NAME = "Pergamena"
APP_ID = "io.github.pergamena_pdf.Pergamena"
__version__ = "0.16.0"
__build_date__ = "2027-01-02"
CHANGELOG = (
    ("0.16.0", "2027-01-02", (
        "Windows: un programma di installazione (setup) per tutto il computer o solo per te, che installa e "
        "aggiorna, e un pacchetto MSI per i criteri di gruppo",
        "Windows: setup e MSI registrano Pergamena tra i programmi che aprono i PDF e gli altri formati che legge",
        "Le immagini WebP, già proposte nella finestra Apri, ora si aprono davvero",
    )),
    ("0.15.0", "2027-01-02", (
        "Modifica del testo: le lettere che il carattere del documento non ha vengono scritte con la stessa "
        "famiglia installata sul computer, con lo stesso peso, corsivo e larghezza; se manca, con un carattere "
        "dalle stesse misure; altrimenti con il più simile",
        "Modifica del testo: mentre scrivi, e dopo, viene detto quali lettere cambiano carattere e quanto il "
        "sostituto somiglia all'originale",
        "Modifica del testo: con alcuni caratteri OpenType incorporati solo in parte le lettere nuove uscivano vuote",
    )),
    ("0.14.1", "2026-12-31", (
        "Firme: in un pannello stretto i testi non vengono più tagliati a destra dal titolo lungo di una casella",
    )),
    ("0.14.0", "2026-12-30", (
        "Firme: da ogni firma si va al suo punto nella pagina, si apre il documento com'era quando è stata messa, "
        "si vede e si salva il certificato con la catena contenuta nel file",
        "Firme: nel pannello i testi lunghi non vengono più tagliati",
    )),
    ("0.13.0", "2026-12-30", (
        "Modifica, nuovo strumento Oggetti: linee, riquadri, loghi vettoriali e immagini già nella pagina si "
        "scelgono (uno, tanti, un disegno intero), si spostano, si ridimensionano e si eliminano, con annulla",
        "Colore di riempimento, colore e spessore del contorno dei tracciati scelti",
    )),
    ("0.12.4", "2026-12-30", (
        "Riduci il peso, confronto prima e dopo: ingrandimento libero fino al 3200% con le due metà sullo stesso "
        "punto, e finestra che si allarga a tutto schermo",
    )),
    ("0.12.3", "2026-12-29", (
        "Riduci il peso e Molti file: il suffisso proposto e il pulsante «Su» seguono la lingua in uso",
    )),
    ("0.12.2", "2026-12-29", (
        "PowerPoint: le pagine molto disegnate, come manuali e cataloghi, tengono ogni testo e figura al suo posto",
        "Conversione in Word, LibreOffice e PowerPoint: a richiesta le pagine si adattano al formato A4",
    )),
    ("0.12.1", "2026-12-29", (
        "Su macOS la lingua segue davvero le «Lingue preferite» del Mac, anche quelle scelte per la sola Pergamena",
        "I dettagli della verifica delle firme anche in francese, tedesco, spagnolo e portoghese",
        "Riduci il peso: anche le immagini in quadricromia (CMYK) si alleggeriscono, restando in quadricromia",
    )),
    ("0.12.0", "2026-12-28", (
        "Pergamena parla sei lingue: italiano, inglese, francese, tedesco, spagnolo e portoghese",
        "La lingua segue quella del computer, con l'inglese di riserva; si cambia da Impostazioni",
        "La grandezza dei testi può seguire quella scelta nel computer, e così l'alto contrasto",
        "Intervalli di pagine: senza indicare nulla valgono tutte; due caselle «da» e «a» già su prima e ultima",
    )),
    ("0.11.0", "2026-12-28", (
        "OCR: le pagine storte, capovolte, coricate, in ombra o fotografate col telefono ora si leggono",
        "OCR: il testo invisibile resta sopra le parole anche quando la pagina è storta",
        "Da scansione a Word: le pagine storte o capovolte escono dritte",
    )),
    ("0.10.1", "2026-12-28", (
        "Riduci il peso: su Windows e macOS le immagini non venivano alleggerite, mancava una libreria",
        "Pacchetti Linux anche per processori ARM a 64 bit",
    )),
    ("0.10.0", "2026-12-28", (
        "Moduli: un campo può calcolarsi da solo (somma, prodotto, media, minimo, massimo di altri campi)",
        "Nei campi che entrano in un calcolo i numeri scritti con la virgola, come 12,5, ora contano",
    )),
    ("0.9.0", "2026-12-28", (
        "Da pagina web a PDF, con testo vero e collegamenti, usando il browser che hai già",
        "Su macOS la voce «Apri in Pergamena» nel menu PDF di ogni finestra di stampa",
    )),
    ("0.8.0", "2026-12-28", (
        "Tolta la firma con smart card, chiavetta e firma remota: resta quella con un certificato in un file",
        "Restano la firma di molti file insieme, la firma a mano e tutta la verifica delle firme",
    )),
    ("0.7.1", "2026-12-28", (
        "Cartella sorvegliata: i PDF che ci metti vengono alleggeriti da soli, in una sottocartella",
        "Si accende solo se lo chiedi, resta in vista nella barra in basso e non tocca gli originali",
    )),
    ("0.7.0", "2026-12-28", (
        "Riduci il peso, finestra nuova: uno o molti file, e per ognuno le sue impostazioni se le vuoi",
        "Preset pronti che puoi cambiare, salvare con un nome, rinominare, eliminare e ripristinare",
        "Il peso nuovo è calcolato davvero a ogni scelta; peso massimo, consiglio per ogni file, prima e dopo",
        "Motore nuovo: foto più leggere a pari qualità, disegni e bianco e nero senza perdita, mai un file più pesante",
    )),
    ("0.6.0", "2026-12-28", (
        "Molti file: anche filigrana, numeri di pagina, dividere, unire, controllare le firme, firmare e stampare",
        "Cartelle con le sottocartelle, risultati in una cartella o accanto agli originali, nome a scelta",
        "Un esito per ogni file, riepilogo da salvare, si riprovano solo i file non riusciti",
    )),
    ("0.5.0", "2026-12-28", (
        "Firma molti file insieme: password una volta sola, esito per ogni file, riprovi solo i non riusciti",
        "PDF firmato o busta .p7m, validità a lungo termine",
    )),
    ("0.4.2", "2026-12-28", (
        "Manuali, cataloghi e volantini in Word e LibreOffice restano identici: ogni riquadro al suo posto",
        "Scelta dell'impaginazione quando converti: automatica, fedele oppure scorrevole",
        "Fondi ritagliati o coperti, icone nelle righe e simboli speciali non si spostano e non si perdono più",
    )),
    ("0.4.1", "2026-12-28", (
        "Da PDF a Word e LibreOffice ogni pagina resta una pagina, anche se manca il carattere originale",
        "Da PDF anche a PowerPoint, OpenDocument (ODT, ODS, ODP), EPUB e ai vecchi DOC, XLS e PPT",
        "Apre tutti i formati di LibreOffice e Office, CSV compresi, con segnalibri e struttura per screen reader",
    )),
    ("0.4.0", "2026-12-27", (
        "Interfaccia nuova: tavolozza calda, strumenti in gruppi con nome, comandi accanto a ciò che scegli",
        "Editor dei testi rifatto: il paragrafo va a capo da solo, con stile, colore ed elenchi",
        "Da PDF a Word, Excel, HTML con titoli, colonne, tabelle, caratteri e colori dell'originale",
        "OCR con Tesseract già incluso, altre lingue da scaricare con un clic",
        "Firma e sigla a mano, spunte, croci e data sui moduli; campi trovati da soli",
        "Misure in scala, linee spezzate, poligoni, nuvole, richiami, istantanea",
        "Commenti con risposte, stato, filtro e riepilogo; segnalibri da riordinare o creare dai titoli",
        "Fatture elettroniche leggibili, lavori su molti file, ricerca in una cartella, divisione per segnalibri",
        "Vista doppia, avanti e indietro, scorrimento automatico, disegno anche da tastiera e con due tocchi",
        "Marca temporale RFC 3161 e correzioni al motore di verifica delle firme",
    )),
    ("0.3.0", "2026-12-26", (
        "Anche per macOS e Windows, con voce, caratteri, cartelle e menu del sistema",
        "Verifica delle firme con il motore di P7MReader: Trusted List AgID, revoche, marche temporali, eIDAS",
        "Apre e controlla i .p7m, i .p7s e gli XML firmati, anche con buste una dentro l'altra",
        "Rapporto di verifica in HTML o testo",
    )),
    ("0.2.0", "2026-12-26", (
        "Esporta in Word, Excel, HTML e Markdown; converte da Word, Excel e PowerPoint con LibreOffice",
        "Confronta due versioni di un documento e segna le differenze",
        "Più pagine per foglio, opuscolo, poster, pagine doppie, cambio formato, carta intestata",
        "Scala di grigi, PDF/A, raddrizzamento delle scansioni, copia di sole immagini",
        "Codici QR, estrazione di tutte le immagini, intestazioni, password sicure",
        "Tutti gli strumenti raccolti nella schermata iniziale",
    )),
    ("0.1.0", "2026-12-26", (
        "Prima versione: lettura a schede, ricerca, temi e lettura facile",
        "Annotazioni, moduli, gestione pagine, OCR, oscuramento e cifratura",
        "Modifica di testo e immagini già presenti nel documento",
        "Firma digitale con certificato PKCS#12 e controllo delle firme",
    )),
)
