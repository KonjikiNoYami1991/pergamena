package io.github.pergamena_pdf.pergamena

import android.app.Dialog
import android.content.Intent
import android.net.Uri
import android.provider.DocumentsContract
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.text.format.Formatter
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.EditText
import android.widget.LinearLayout
import com.artifex.mupdf.fitz.PDFDocument
import java.io.File
import java.io.IOException

internal class Command(val group: String, val name: String, val icon: Int, val words: String, val run: () -> Unit)

/** La tinta di ogni gruppo di comandi. */
internal fun hueOf(group: String) = when (group) {
    "Annota", "Modifica" -> Hue.EDIT
    "Compila e firma" -> Hue.SIGN
    "Pagine" -> Hue.PAGES
    "Converti ed esporta" -> Hue.CONVERT
    "Proteggi e verifica" -> Hue.PROTECT
    else -> Hue.READ
}

internal fun ReaderActivity.commands(): List<Command> {
    val e = state.editable
    val list = ArrayList<Command>()
    fun c(group: String, name: String, icon: Int, on: Boolean = true, words: String = "", run: () -> Unit) {
        if (on) list += Command(group, name, icon, words, run)
    }
    c("Documento", "Salva", R.drawable.ic_save, e && state.dirty) { save() }
    c("Documento", "Salva con nome", R.drawable.ic_save_all, e, "copia") { view.flushInk(); saveAs() }
    c("Documento", "Condividi", R.drawable.ic_upload, words = "invia manda") { shareCopy() }
    c("Documento", "Stampa", R.drawable.ic_printer, e) { print() }
    c("Documento", "Proprietà", R.drawable.ic_info, words = "titolo autore metadati peso") { properties() }

    c("Leggi", "Lettura facile e voce", R.drawable.ic_volume_2, words = "ascolta dislessia") { easyReading() }
    c("Leggi", "Cerca nel testo", R.drawable.ic_search, words = "trova") { search("") }
    c("Leggi", "Vai a pagina", R.drawable.ic_hash) { goToPage() }
    c("Leggi", "Indice e segnalibri", R.drawable.ic_bookmark) { panel(SidePanel.Tab.INDEX) }
    c("Leggi", "Colori delle pagine", R.drawable.ic_contrast, words = "scuro notte seppia") { colorsMenu() }
    c("Leggi", if (trimmed) "Mostra i margini" else "Nascondi i margini", R.drawable.ic_maximize, words = "bianchi ritaglia") {
        trim(!trimmed)
        if (trimmed) ui.toast("Tolgo i margini bianchi dallo schermo: il documento non cambia")
    }
    c("Leggi", if (view.twoPages) "Una pagina per riga" else "Due pagine affiancate", R.drawable.ic_columns_2) { twoPages(!view.twoPages) }
    c("Leggi", "Riconosci il testo", R.drawable.ic_scan_text, e, "ocr scansione tesseract") { readScans() }
    c("Leggi", "Elenco delle note", R.drawable.ic_message_square, words = "annotazioni commenti") { panel(SidePanel.Tab.NOTES) }

    c("Annota", "Annota", R.drawable.ic_highlighter, e, "evidenzia disegna") { toWork("ANNOTATE") }
    c("Annota", "Fissa le annotazioni", R.drawable.ic_layers, e, "appiattisci moduli") { flattenAll() }

    c("Compila e firma", "Compila e firma", R.drawable.ic_signature, e, "modulo timbro data") { toWork("SIGN") }
    c("Compila e firma", "Firma digitale", R.drawable.ic_badge_check, e, "certificato p12 pades") { signDigitally() }
    c("Compila e firma", "Firma in un .p7m", R.drawable.ic_archive, e, "cades busta") { signEnvelope() }

    c("Modifica", "Modifica testo e immagini", R.drawable.ic_text_cursor_input, e, "editor riscrivi") { toWork("EDIT") }

    c("Pagine", "Organizza le pagine", R.drawable.ic_layout_grid, e, "sposta ruota elimina estrai") { organize() }
    c("Pagine", "Aggiungi un PDF in fondo", R.drawable.ic_file_plus_2, e, "unisci inserisci") { insertFile(state.sizes.size) }
    c("Pagine", "Dividi il documento", R.drawable.ic_scissors, e && state.sizes.size > 1, "separa") { splitAll() }
    c("Pagine", "Ritaglia i margini", R.drawable.ic_crop, e) { cropPages() }
    c("Pagine", "Filigrana", R.drawable.ic_droplets, e, "bozza riservato") { watermark() }
    c("Pagine", "Numeri di pagina", R.drawable.ic_hash, e, "intestazione piè") { numbers() }
    c("Pagine", "Più pagine per foglio", R.drawable.ic_grid_2x2, e, "opuscolo libretto") { impose() }

    c("Converti ed esporta", "Documento Word", R.drawable.ic_file_text, words = "docx") { word() }
    c("Converti ed esporta", "Solo testo", R.drawable.ic_file_type, words = "txt") { export("$stem.txt", "text/plain") { x, f -> f.writeText(x.plainText()) } }
    c("Converti ed esporta", "Pagine come immagini", R.drawable.ic_images, words = "png foto") { pictures() }
    c("Converti ed esporta", "Salva come PDF", R.drawable.ic_file_output, !e, "converti epub word excel writer") { export("$stem.pdf", Engine.PDF) { x, f -> x.convert(f, "pdf") } }
    c("Converti ed esporta", "Copia più leggera", R.drawable.ic_minimize_2, e, "comprimi riduci") { lighter() }

    c("Proteggi e verifica", "Verifica le firme", R.drawable.ic_shield_check, words = "digitale") { panel(SidePanel.Tab.SIGNATURES) }
    c("Proteggi e verifica", if (state.encrypted) "Togli la password" else "Metti una password", if (state.encrypted) R.drawable.ic_lock_open else R.drawable.ic_lock, e, "proteggi cifra") { protect() }
    c("Proteggi e verifica", "Confronta con un altro", R.drawable.ic_git_compare, e, "differenze versioni") { compareWith() }
    c("Proteggi e verifica", "Oscura le aree segnate", R.drawable.ic_eraser, e, "censura redazione") { confirmRedact() }

    c("App", "Impostazioni", R.drawable.ic_settings) { settings(ui) { restyle() } }
    return list
}

/** Tutti gli strumenti in una griglia, divisi per scopo, con una ricerca che capisce anche altri nomi. */
internal fun ReaderActivity.toolSheet() {
    if (state.sizes.isEmpty()) return
    closeDock(true)
    lateinit var d: Dialog
    val all = commands()
    val rows = ui.vbox()
    val width = if (ui.wide) 640 else resources.configuration.screenWidthDp
    fun fill(q: String) {
        rows.removeAllViews()
        val words = q.lowercase().split(' ').filter(String::isNotEmpty)
        val found = all.filter { c -> words.all { it in "${c.name} ${c.group} ${c.words}".lowercase() } }
        for ((g, l) in found.groupBy { it.group }) {
            rows.addView(ui.section(g))
            rows.addView(ui.grid(l.map { c -> ui.card(c.icon, c.name, hueOf(g)) { d.dismiss(); c.run() } }, width - 40))
        }
        if (found.isEmpty()) rows.addView(ui.text("Nessuno strumento con queste parole", 15f, ui.p.muted).apply { setPadding(ui.dp(4), ui.dp(20), 0, ui.dp(20)) })
    }
    val filter = ui.field("", "Cerca uno strumento")
    filter.addTextChangedListener(object : TextWatcher {
        override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
        override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
        override fun afterTextChanged(s: Editable) = fill(s.toString())
    })
    fill("")
    d = ui.sheet("Strumenti", ui.vbox().apply {
        isFocusableInTouchMode = true
        addView(filter, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        addView(rows)
    }, broad = true)
    sheet = d
}

// ---- pezzi comuni alle finestre

/** Quali pagine: tutte, questa, o un elenco come «1-3, 8». */
private class Which(private val a: ReaderActivity, first: Int = 0) {
    private val ui = a.ui
    private var way = first
    private val field: EditText = ui.field("", "Per esempio 1-3, 8")
    private val error = ui.text("", 14f, ui.p.bad).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
    val view: View = ui.vbox().apply {
        addView(ui.text("Pagine", 14f, ui.p.muted, 600).apply { setPadding(ui.dp(4), ui.dp(12), 0, ui.dp(6)) })
        addView(ui.chips(listOf("Tutte", "Questa", "Scegli"), way, "Pagine") {
            way = it
            field.visibility = if (it == 2) View.VISIBLE else View.GONE
            if (it == 2) field.requestFocus()
        })
        field.visibility = View.GONE
        addView(field, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(8) })
        addView(error)
    }

    fun get(): List<Int>? {
        val n = a.state.sizes.size
        val l = when (way) {
            0 -> (0 until n).toList()
            1 -> listOf(a.view.page)
            else -> pageRange(field.text.toString(), n)?.ifEmpty { null }
        }
        error.text = if (l == null) "Scrivi numeri da 1 a $n, per esempio 1-3, 8" else ""
        return l
    }
}

private fun ReaderActivity.dialog(title: String, verb: String, parts: List<View>, go: () -> Boolean) {
    lateinit var d: Dialog
    d = ui.sheet(title, ui.vbox().apply { parts.forEach { addView(it, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT)) } },
        listOf(ui.button("Annulla") { d.dismiss() }, ui.button(verb, true) { if (go()) d.dismiss() }))
}

private fun Ui.note(s: String) = text(s, 14.5f, p.muted).apply { setPadding(dp(4), 0, dp(4), dp(8)) }

private fun ReaderActivity.colorsMenu() = PageView.COLOR_NAMES.let { l ->
    ui.choose("Colori delle pagine", l.map { it.second }, l.indexOfFirst { it.first == ui.prefs.pageColors }) {
        ui.prefs.pageColors = l[it].first
        view.colors = l[it].first
    }
}

private fun ReaderActivity.properties() = worker.run(Worker.INFO, { engine?.let { e -> e.info() to META.map { (n, k) -> Triple(n, k, e.meta(k)) } } }) { r ->
    val (info, meta) = r.getOrNull() ?: return@run
    val extra = listOf("Pagine" to "${state.sizes.size}", "Peso" to Formatter.formatFileSize(this, savedFile?.length() ?: 0),
        "Cifrato" to if (state.encrypted) "sì" else "no", "Firme" to "${state.signatures}")
    val shown = listOf("Nome" to name) + info.filter { i -> i.second.isNotBlank() && i.second != "None" && (!state.editable || META.none { it.first == i.first }) } + extra
    val facts = ui.text(shown.joinToString("\n") { "${it.first}: ${it.second}" }, 15.5f).apply { setTextIsSelectable(true) }
    if (!state.editable) return@run ui.sheet("Proprietà", facts).let { }
    val fields = meta.map { (n, k, v) -> Triple(n, k, ui.field(v, "")) }
    dialog("Proprietà", "Salva i dati", listOf(facts) + fields.map { ui.labeled(it.first, it.third) }) {
        val changed = fields.associate { it.second to it.third.text.toString().trim() }.filter { (k, v) -> v != meta.first { it.second == k }.third }
        if (changed.isNotEmpty()) edit(false, { it.setMeta(changed) })
        true
    }
}

// ---- pagine

private fun ReaderActivity.cropPages() {
    val which = Which(this)
    val mm = IntArray(4)
    val names = listOf("Da sinistra", "Dall'alto", "Da destra", "Dal basso")
    dialog("Ritaglia i margini", "Ritaglia", listOf(ui.note("Quanto togliere da ogni lato. Il contenuto tagliato resta nel file, nascosto: per cancellarlo davvero serve «Oscura».")) +
        names.mapIndexed { i, n -> ui.stepper(n, 0, 0..120, 5, { "$it mm" }) { mm[i] = it } } +
        listOf(ui.button("Rimetti i margini originali", icon = R.drawable.ic_undo_2) { which.get()?.let { l -> edit(true, { it.uncrop(l) }) { ui.toast("Margini originali rimessi") } } }, which.view)) {
        val l = which.get()
        if (l != null && mm.any { it > 0 }) {
            val p = mm.map { it * 72 / 25.4f }
            edit(true, { it.crop(l, p[0], p[1], p[2], p[3]) })
        }
        l != null
    }
}

private fun ReaderActivity.watermark() {
    val which = Which(this)
    val text = ui.field("BOZZA", "Testo", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS)
    var strength = 20
    var color = 0xff6b7280.toInt()
    var diagonal = true
    var behind = false
    val colors = listOf(0xff6b7280.toInt() to "Grigio", 0xffc62828.toInt() to "Rosso", 0xff1565c0.toInt() to "Blu")
    dialog("Filigrana", "Aggiungi", listOf(ui.labeled("Testo", text),
        ui.colors(colors, color) { color = it },
        ui.stepper("Intensità", strength, 10..100, 10, { "$it%" }) { strength = it },
        ui.check("In diagonale", true) { diagonal = it }, ui.check("Dietro al contenuto", false) { behind = it }, which.view)) {
        val l = which.get()
        val s = text.text.toString().trim()
        if (l != null && s.isNotEmpty()) edit(true, { it.watermark(l, s, color, strength / 100f, diagonal, behind) })
        l != null
    }
}

private fun ReaderActivity.numbers() {
    val which = Which(this)
    var spot = Spot.BOTTOM_CENTER
    var size = 10
    var first = 1
    val text = ui.field("#", "")
    dialog("Numeri di pagina", "Aggiungi", listOf(
        ui.labeled("Che cosa scrivere", text), ui.note("# diventa il numero della pagina e ## il totale, per esempio «Pagina # di ##»."),
        ui.chips(Spot.entries.map { it.label }, 0, "Posizione") { spot = Spot.entries[it] },
        ui.stepper("Primo numero", 1, 1..9999, 1, { "$it" }) { first = it }, ui.stepper("Corpo", size, 6..24, 1, { "$it" }) { size = it }, which.view)) {
        val l = which.get()
        val s = text.text.toString()
        if (l != null && s.isNotBlank()) edit(true, { it.pageLine(l, s, spot, size.toFloat(), 0xff333333.toInt(), first) })
        l != null
    }
}

private fun ReaderActivity.impose() {
    ui.choose("Più pagine per foglio", Imposition.entries.map { it.label }, -1) { i ->
        val how = Imposition.entries[i]
        export("$stem ${if (how == Imposition.BOOKLET) "opuscolo" else "impaginato"}.pdf", Engine.PDF) { e, f -> e.impose(how, f) }
    }
}

private fun ReaderActivity.flattenAll() = ui.confirm("Fissare annotazioni e campi?",
    "Evidenziazioni, scritte, timbri e campi compilati diventano parte della pagina: si vedono ovunque allo stesso modo ma non si cambiano più.", "Fissa") {
    edit(false, { it.flatten() }) { n -> ui.toast(if (n == 0) "Non c'era niente da fissare" else "Fatto: $n elementi fissati") }
}

private fun ReaderActivity.splitAll() = outline { index ->
    val total = state.sizes.size
    val parts = chapters(index, total)
    var way = 0
    var n = 1
    val step = ui.stepper("Pagine per file", 1, 1..maxOf(1, total - 1), 1, { "$it" }) { n = it }
    val options = listOf("Ogni tot pagine") + if (parts.size > 1) listOf("Per capitoli (${parts.size})") else emptyList()
    dialog("Dividi il documento", "Scegli la cartella", listOf(ui.note("Ogni parte diventa un nuovo PDF. Questo documento non cambia."),
        ui.chips(options, 0, "Modo") { way = it; step.visibility = if (it == 0) View.VISIBLE else View.GONE }, step)) {
        val groups = if (way == 1) parts.mapIndexed { i, (t, l) -> "%02d %s".format(i + 1, t.take(60)) to l }
            else every(n, total).map { l -> (if (l.size == 1) "$stem pagina ${l[0] + 1}" else "$stem pagine ${l.first() + 1}-${l.last() + 1}") to l }
        folder { tree ->
            many("Divido il documento", tree, groups.size) { e, k, dir ->
                val (t, l) = groups[k]
                File(dir, "parte.pdf").also { e.extract(l, it) } to Files.safe("$t.pdf")
            }
        }
        true
    }
}

/** Chiede una cartella e dà il permesso di scriverci dentro. */
private fun ReaderActivity.folder(done: (Uri) -> Unit) = launch(Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)) { d -> d.data?.let(done) }

/** Produce [count] file uno per volta nella cartella scelta, mostrando a che punto è. */
private fun ReaderActivity.many(title: String, tree: Uri, count: Int, make: (Engine, Int, File) -> Pair<File, String>) {
    var stop = false
    val wait = ui.progress(title) { stop = true }
    val parent = DocumentsContract.buildDocumentUriUsingTree(tree, DocumentsContract.getTreeDocumentId(tree))
    fun next(k: Int) {
        if (stop || k == count) {
            wait.close()
            return ui.toast(if (stop) "Interrotto: $k file già scritti" else if (k == 1) "Un file scritto" else "$k file scritti")
        }
        wait.at(k, count, "File ${k + 1} di $count")
        worker.run(Worker.EDIT, {
            val (f, n) = make(engine!!, k, file!!.parentFile!!)
            try {
                val u = DocumentsContract.createDocument(contentResolver, parent, Files.mime(n), n) ?: throw IOException("La cartella scelta non accetta nuovi file")
                Files.copyOut(this, f, u)
            } finally {
                f.delete()
            }
        }) { r ->
            r.onSuccess { next(k + 1) }.onFailure { wait.close(); onError(it) }
        }
    }
    next(0)
}

// ---- conversioni

private fun ReaderActivity.word() {
    var easy = true
    val note = ui.note("")
    fun tell() {
        note.text = if (easy) "Paragrafi interi con il loro carattere e colore, titoli, tabelle vere e immagini, in ordine di lettura. È il documento più comodo da correggere."
        else "Ogni riga resta dov'era nella pagina, dentro riquadri di testo. Somiglia di più all'originale ma si corregge peggio, e le tabelle non sono tabelle."
    }
    tell()
    dialog("Esporta in Word", "Esporta", listOf(ui.chips(listOf("Da modificare", "Uguale alla pagina"), 0, "Tipo di documento") { easy = it == 0; tell() }, note)) {
        export("$stem.docx", Files.mime("a.docx")) { e, f -> if (easy) e.word(f) else e.convert(f, "docx") }
        true
    }
}

private fun ReaderActivity.pictures() {
    val which = Which(this, 1)
    var dpi = 200
    val sizes = listOf(100 to "Piccole", 200 to "Medie", 300 to "Grandi")
    dialog("Pagine come immagini", "Esporta", listOf(ui.chips(sizes.map { it.second }, 1, "Grandezza") { dpi = sizes[it].first }, which.view)) {
        val l = which.get()
        if (l != null && l.size == 1) export("$stem pagina ${l[0] + 1}.png", "image/png") { e, f -> e.savePng(l[0], dpi / 72f, f) }
        else if (l != null) folder { tree ->
            many("Esporto le pagine", tree, l.size) { e, k, dir -> File(dir, "pagina.png").also { e.savePng(l[k], dpi / 72f, it) } to Files.safe("$stem pagina ${l[k] + 1}.png") }
        }
        l != null
    }
}

private fun ReaderActivity.lighter() = ui.choose("Copia più leggera", Weight.entries.map { it.label }, -1) { i ->
    var before = 0L
    var after = 0L
    export("$stem leggero.pdf", Engine.PDF) { e, f ->
        e.shrink(f, Weight.entries[i], password)
        before = savedFile?.length() ?: 0
        after = f.length()
        runOnUiThread { ui.toast("Da ${Formatter.formatFileSize(this, before)} a ${Formatter.formatFileSize(this, after)}") }
    }
}

private fun ReaderActivity.compareWith() = ui.confirm("Confronta con un altro documento",
    "Scegli la versione di prima. Qui sopra segno in verde le parole nuove e metto una nota rossa dove manca qualcosa. Sono annotazioni: si possono annullare.", "Scegli il file") {
    launch(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(Engine.PDF)) { d ->
        val u = d.data ?: return@launch
        val wait = ui.progress("Confronto", null)
        edit(false, { e ->
            runCatching {
                val f = Files.copyIn(this, u, "prima.pdf")
                try {
                    Engine.open(f).use(e::compare)
                } catch (_: PasswordNeeded) {
                    throw IllegalArgumentException("L'altro documento è protetto da una password: toglila prima di confrontarlo.")
                } finally {
                    f.parentFile?.deleteRecursively()
                }
            }
        }) { r ->
            wait.close()
            r.onSuccess {
                ui.message("Confronto finito", if (it.added + it.removed == 0) "Il testo dei due documenti è uguale." else
                    "Parole nuove: ${it.added}\nParole tolte: ${it.removed}\n\nLe trovi una per una nell'elenco delle note.")
            }.onFailure(::onError)
        }
    }
}

// ---- riconoscimento del testo

/** [auto] parte da solo su tutte le pagine senza testo: serve dopo una scansione. */
internal fun ReaderActivity.readScans(auto: Boolean = false) {
    if (!Tesseract.available) return ui.message("Riconoscimento non disponibile",
        "Il motore Tesseract incluso funziona sui processori ARM a 64 bit, cioè su quasi tutti i telefoni e tablet dal 2017 in poi. Questo dispositivo ne ha un altro.")
    if (auto) return recognize((0 until state.sizes.size).toList(), Tesseract.LANGUAGES[0].first, true)
    val which = Which(this)
    var language = 0
    var skip = true
    val languages = Tesseract.LANGUAGES + Tesseract.installed(this).map { it.code to it.label }
    lateinit var d: Dialog
    d = ui.sheet("Riconosci il testo", ui.vbox().apply {
        addView(ui.note("Legge le parole nelle pagine scansionate, così si cercano, si copiano e si ascoltano. Lavora sul dispositivo, senza internet. Qualche secondo per pagina."))
        addView(ui.chips(languages.map { it.second }, 0, "Lingua") { language = it })
        addView(ui.button("Altre lingue", icon = R.drawable.ic_download) { d.dismiss(); ocrLanguages { readScans() } }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = ui.dp(8) })
        addView(which.view)
        addView(ui.check("Salta le pagine che hanno già il testo", true) { skip = it })
    }, listOf(ui.button("Annulla") { d.dismiss() }, ui.button("Comincia", true) {
        which.get()?.let {
            d.dismiss()
            recognize(it, languages[language].first, skip)
        }
    }))
}

private fun megabytes(n: Int) = "%.1f MB".format(java.util.Locale.ITALY, n / 1048576f)

/** Elenco delle lingue da aggiungere: ognuna si scarica una volta, a richiesta, e si può togliere. */
internal fun ReaderActivity.ocrLanguages(done: () -> Unit) {
    lateinit var d: Dialog
    val box = ui.vbox()
    fun fill() {
        box.removeAllViews()
        box.addView(ui.note("Italiano e inglese sono già nell'app. Le altre lingue si scaricano dal deposito pubblico di Tesseract su GitHub: arriva solo il file della lingua, le tue pagine restano sul dispositivo."))
        val have = Tesseract.installed(this)
        for (l in Tesseract.EXTRA) {
            val here = l in have
            box.addView(ui.row(if (here) R.drawable.ic_check else R.drawable.ic_download, l.label, if (here) "Già scaricata: tocca per toglierla" else "Scarica, ${megabytes(l.size)}", if (here) ui.p.ok else ui.p.accent) {
                if (here) {
                    Tesseract.remove(this, l)
                    fill()
                } else {
                    var stop = false
                    val wait = ui.progress("Scarico ${l.label}") { stop = true }
                    Thread {
                        val r = runCatching { Tesseract.download(this, l, { stop }) { p -> runOnUiThread { wait.at(p, 100, "$p per cento") } } }
                        runOnUiThread {
                            wait.close()
                            r.onFailure { if (!stop) ui.message("Lingua non scaricata", if (it is java.net.UnknownHostException || it is java.net.SocketTimeoutException) "Non riesco a raggiungere internet." else it.readable()) }
                            if (d.isShowing) fill()
                        }
                    }.start()
                }
            })
        }
    }
    fill()
    d = ui.sheet("Altre lingue", box, listOf(ui.button("Fatto", true) { d.dismiss() }))
    d.setOnDismissListener { done() }
}

private fun ReaderActivity.recognize(pages: List<Int>, languages: String, skip: Boolean) {
    var stop = false
    var words = 0
    var read = 0
    var tool: Recognizer? = null
    val wait = ui.progress("Riconosco il testo") { stop = true }
    fun end(e: Throwable? = null) {
        wait.close()
        worker.run(Worker.EDIT, { tool?.close() }) { }
        if (e != null) return onError(e)
        ui.toast(when {
            read == 0 -> "Nessuna pagina da riconoscere: il testo c'è già"
            words == 0 -> "Non ho trovato parole leggibili"
            else -> "$words parole riconosciute in " + if (read == 1) "una pagina" else "$read pagine"
        })
    }
    fun next(k: Int) {
        if (stop || k == pages.size) return end()
        wait.at(k, pages.size, "Pagina ${pages[k] + 1}, ${k + 1} di ${pages.size}")
        edit(false, { e ->
            runCatching {
                if (skip && !e.needsOcr(pages[k])) -1 else e.recognize(pages[k], tool ?: Tesseract(this, languages).also { tool = it })
            }
        }) { r ->
            r.onSuccess { n ->
                if (n >= 0) {
                    read++
                    words += n
                }
                next(k + 1)
            }.onFailure(::end)
        }
    }
    next(0)
}
