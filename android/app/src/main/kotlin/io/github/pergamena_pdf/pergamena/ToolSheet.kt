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
    t("Annota"), t("Modifica") -> Hue.EDIT
    t("Compila e firma") -> Hue.SIGN
    t("Pagine") -> Hue.PAGES
    t("Converti ed esporta") -> Hue.CONVERT
    t("Proteggi e verifica") -> Hue.PROTECT
    else -> Hue.READ
}

internal fun ReaderActivity.commands(): List<Command> {
    val e = state.editable
    val list = ArrayList<Command>()
    fun c(group: String, name: String, icon: Int, on: Boolean = true, words: String = "", run: () -> Unit) {
        if (on) list += Command(group, name, icon, words, run)
    }
    c(t("Documento"), t("Salva"), R.drawable.ic_save, e && state.dirty) { save() }
    c(t("Documento"), t("Salva con nome"), R.drawable.ic_save_all, e, t("copia")) { view.flushInk(); saveAs() }
    c(t("Documento"), t("Condividi"), R.drawable.ic_upload, words = t("invia manda")) { shareCopy() }
    c(t("Documento"), t("Stampa"), R.drawable.ic_printer, e) { print() }
    c(t("Documento"), t("Proprietà"), R.drawable.ic_info, words = t("titolo autore metadati peso")) { properties() }

    c(t("Leggi"), t("Lettura facile e voce"), R.drawable.ic_volume_2, words = t("ascolta dislessia")) { easyReading() }
    c(t("Leggi"), t("Cerca nel testo"), R.drawable.ic_search, words = t("trova")) { search("") }
    c(t("Leggi"), t("Vai a pagina"), R.drawable.ic_hash) { goToPage() }
    c(t("Leggi"), t("Indice e segnalibri"), R.drawable.ic_bookmark) { panel(SidePanel.Tab.INDEX) }
    c(t("Leggi"), t("Colori delle pagine"), R.drawable.ic_contrast, words = t("scuro notte seppia")) { colorsMenu() }
    c(t("Leggi"), if (trimmed) t("Mostra i margini") else t("Nascondi i margini"), R.drawable.ic_maximize, words = t("bianchi ritaglia")) {
        trim(!trimmed)
        if (trimmed) ui.toast(t("Tolgo i margini bianchi dallo schermo: il documento non cambia"))
    }
    c(t("Leggi"), if (view.twoPages) t("Una pagina per riga") else t("Due pagine affiancate"), R.drawable.ic_columns_2) { twoPages(!view.twoPages) }
    c(t("Leggi"), t("Riconosci il testo"), R.drawable.ic_scan_text, e, t("ocr scansione tesseract")) { readScans() }
    c(t("Leggi"), t("Elenco delle note"), R.drawable.ic_message_square, words = t("annotazioni commenti")) { panel(SidePanel.Tab.NOTES) }

    c(t("Annota"), t("Annota"), R.drawable.ic_highlighter, e, t("evidenzia disegna")) { toWork("ANNOTATE") }
    c(t("Annota"), t("Fissa le annotazioni"), R.drawable.ic_layers, e, t("appiattisci moduli")) { flattenAll() }

    c(t("Compila e firma"), t("Compila e firma"), R.drawable.ic_signature, e, t("modulo timbro data")) { toWork("SIGN") }
    c(t("Compila e firma"), t("Firma digitale"), R.drawable.ic_badge_check, e, t("certificato p12 pades")) { signDigitally() }
    c(t("Compila e firma"), t("Firma in un .p7m"), R.drawable.ic_archive, e, t("cades busta")) { signEnvelope() }

    c(t("Modifica"), t("Modifica testo e immagini"), R.drawable.ic_text_cursor_input, e, t("editor riscrivi")) { toWork("EDIT") }

    c(t("Pagine"), t("Organizza le pagine"), R.drawable.ic_layout_grid, e, t("sposta ruota elimina estrai")) { organize() }
    c(t("Pagine"), t("Aggiungi un PDF in fondo"), R.drawable.ic_file_plus_2, e, t("unisci inserisci")) { insertFile(state.sizes.size) }
    c(t("Pagine"), t("Dividi il documento"), R.drawable.ic_scissors, e && state.sizes.size > 1, t("separa")) { splitAll() }
    c(t("Pagine"), t("Ritaglia i margini"), R.drawable.ic_crop, e) { cropPages() }
    c(t("Pagine"), t("Filigrana"), R.drawable.ic_droplets, e, t("bozza riservato")) { watermark() }
    c(t("Pagine"), t("Numeri di pagina"), R.drawable.ic_hash, e, t("intestazione piè")) { numbers() }
    c(t("Pagine"), t("Più pagine per foglio"), R.drawable.ic_grid_2x2, e, t("opuscolo libretto")) { impose() }

    c(t("Converti ed esporta"), t("Documento Word"), R.drawable.ic_file_text, words = "docx") { word() }
    c(t("Converti ed esporta"), t("Solo testo"), R.drawable.ic_file_type, words = "txt") { export("$stem.txt", "text/plain") { x, f -> f.writeText(x.plainText()) } }
    c(t("Converti ed esporta"), t("Pagine come immagini"), R.drawable.ic_images, words = t("png foto")) { pictures() }
    c(t("Converti ed esporta"), t("Salva come PDF"), R.drawable.ic_file_output, !e, t("converti epub word excel writer")) { export("$stem.pdf", Engine.PDF) { x, f -> x.convert(f, "pdf") } }
    c(t("Converti ed esporta"), t("Copia più leggera"), R.drawable.ic_minimize_2, e, t("comprimi riduci")) { lighter() }

    c(t("Proteggi e verifica"), t("Verifica le firme"), R.drawable.ic_shield_check, words = t("digitale")) { panel(SidePanel.Tab.SIGNATURES) }
    c(t("Proteggi e verifica"), if (state.encrypted) t("Togli la password") else t("Metti una password"), if (state.encrypted) R.drawable.ic_lock_open else R.drawable.ic_lock, e, t("proteggi cifra")) { protect() }
    c(t("Proteggi e verifica"), t("Confronta con un altro"), R.drawable.ic_git_compare, e, t("differenze versioni")) { compareWith() }
    c(t("Proteggi e verifica"), t("Oscura le aree segnate"), R.drawable.ic_eraser, e, t("censura redazione")) { confirmRedact() }

    c("App", t("Impostazioni"), R.drawable.ic_settings) { settings(ui) { restyle() } }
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
        if (found.isEmpty()) rows.addView(ui.text(t("Nessuno strumento con queste parole"), 15f, ui.p.muted).apply { setPadding(ui.dp(4), ui.dp(20), 0, ui.dp(20)) })
    }
    val filter = ui.field("", t("Cerca uno strumento"))
    filter.addTextChangedListener(object : TextWatcher {
        override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
        override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
        override fun afterTextChanged(s: Editable) = fill(s.toString())
    })
    fill("")
    d = ui.sheet(t("Strumenti"), ui.vbox().apply {
        isFocusableInTouchMode = true
        addView(filter, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        addView(rows)
    }, broad = true)
    sheet = d
}

// ---- pezzi comuni alle finestre

/**
 * Quali pagine: tutte, questa, da una pagina a un'altra, o un elenco come «1-3, 8». Senza toccare niente valgono tutte; i due
 * numeri partono dalla prima e dall'ultima pagina, e un campo lasciato vuoto non è mai un errore.
 */
private class Which(private val a: ReaderActivity, first: Int = 0) {
    private val ui = a.ui
    private val n = a.state.sizes.size
    private var way = first
    private var from = 1
    private var to = n
    private val span = ui.vbox().apply {
        addView(ui.number(t("Dalla pagina"), 1, 1..n) { from = it })
        addView(ui.number(t("Alla pagina"), n, 1..n) { to = it })
    }
    private val field: EditText = ui.field("", t("Per esempio 1-3, 8. Vuoto: tutte")).apply { contentDescription = t("Elenco di pagine") }
    private val error = ui.text("", 14f, ui.p.bad).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
    val view: View = ui.vbox().apply {
        addView(ui.text(t("Pagine"), 14f, ui.p.muted, 600).apply { setPadding(ui.dp(4), ui.dp(12), 0, ui.dp(6)) })
        addView(ui.chips(listOf(t("Tutte"), t("Questa"), t("Da… a…"), t("Elenco")), way, t("Pagine")) {
            way = it
            span.visibility = if (it == 2) View.VISIBLE else View.GONE
            field.visibility = if (it == 3) View.VISIBLE else View.GONE
            if (it == 3) field.requestFocus()
            error.text = ""
        })
        span.visibility = View.GONE
        field.visibility = View.GONE
        addView(span)
        addView(field, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(8) })
        addView(error)
    }

    fun get(): List<Int>? {
        val l = when (way) {
            0 -> (0 until n).toList()
            1 -> listOf(a.view.page)
            2 -> (minOf(from, to) - 1 until maxOf(from, to)).toList()
            else -> if (field.text.isBlank()) (0 until n).toList() else pageRange(field.text.toString(), n)
        }
        error.text = if (l == null) t("Scrivi numeri da 1 a {0}, per esempio 1-3, 8", n) else ""
        return l
    }
}

private fun ReaderActivity.dialog(title: String, verb: String, parts: List<View>, go: () -> Boolean) {
    lateinit var d: Dialog
    d = ui.sheet(title, ui.vbox().apply { parts.forEach { addView(it, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT)) } },
        listOf(ui.button(t("Annulla")) { d.dismiss() }, ui.button(verb, true) { if (go()) d.dismiss() }))
}

private fun Ui.note(s: String) = text(s, 14.5f, p.muted).apply { setPadding(dp(4), 0, dp(4), dp(8)) }

private fun ReaderActivity.colorsMenu() = PageView.COLOR_NAMES.let { l ->
    ui.choose(t("Colori delle pagine"), l.map { it.second }, l.indexOfFirst { it.first == ui.prefs.pageColors }) {
        ui.prefs.pageColors = l[it].first
        view.colors = l[it].first
    }
}

private fun ReaderActivity.properties() = worker.run(Worker.INFO, { engine?.let { e -> e.info() to META.map { (n, k) -> Triple(n, k, e.meta(k)) } } }) { r ->
    val (info, meta) = r.getOrNull() ?: return@run
    val extra = listOf(t("Pagine") to "${state.sizes.size}", t("Peso") to Formatter.formatFileSize(this, savedFile?.length() ?: 0),
        t("Cifrato") to if (state.encrypted) t("sì") else t("no"), t("Firme") to "${state.signatures}")
    val shown = listOf(t("Nome") to name) + info.filter { i -> i.second.isNotBlank() && i.second != "None" && (!state.editable || META.none { it.first == i.first }) } + extra
    val facts = ui.text(shown.joinToString("\n") { "${it.first}: ${it.second}" }, 15.5f).apply { setTextIsSelectable(true) }
    if (!state.editable) return@run ui.sheet(t("Proprietà"), facts).let { }
    val fields = meta.map { (n, k, v) -> Triple(n, k, ui.field(v, "")) }
    dialog(t("Proprietà"), t("Salva i dati"), listOf(facts) + fields.map { ui.labeled(it.first, it.third) }) {
        val changed = fields.associate { it.second to it.third.text.toString().trim() }.filter { (k, v) -> v != meta.first { it.second == k }.third }
        if (changed.isNotEmpty()) edit(false, { it.setMeta(changed) })
        true
    }
}

// ---- pagine

private fun ReaderActivity.cropPages() {
    val which = Which(this)
    val mm = IntArray(4)
    val names = listOf(t("Da sinistra"), "Dall'alto", t("Da destra"), t("Dal basso"))
    dialog(t("Ritaglia i margini"), t("Ritaglia"), listOf(ui.note(t("Quanto togliere da ogni lato. Il contenuto tagliato resta nel file, nascosto: per cancellarlo davvero serve «Oscura»."))) +
        names.mapIndexed { i, n -> ui.stepper(n, 0, 0..120, 5, { t("{0} mm", it) }) { mm[i] = it } } +
        listOf(ui.button(t("Rimetti i margini originali"), icon = R.drawable.ic_undo_2) { which.get()?.let { l -> edit(true, { it.uncrop(l) }) { ui.toast(t("Margini originali rimessi")) } } }, which.view)) {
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
    val text = ui.field("BOZZA", t("Testo"), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS)
    var strength = 20
    var color = 0xff6b7280.toInt()
    var diagonal = true
    var behind = false
    val colors = listOf(0xff6b7280.toInt() to t("Grigio"), 0xffc62828.toInt() to t("Rosso"), 0xff1565c0.toInt() to t("Blu"))
    dialog(t("Filigrana"), t("Aggiungi"), listOf(ui.labeled(t("Testo"), text),
        ui.colors(colors, color) { color = it },
        ui.stepper(t("Intensità"), strength, 10..100, 10, { "$it%" }) { strength = it },
        ui.check(t("In diagonale"), true) { diagonal = it }, ui.check(t("Dietro al contenuto"), false) { behind = it }, which.view)) {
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
    dialog(t("Numeri di pagina"), t("Aggiungi"), listOf(
        ui.labeled(t("Che cosa scrivere"), text), ui.note(t("# diventa il numero della pagina e ## il totale, per esempio «Pagina # di ##».")),
        ui.chips(Spot.entries.map { it.label }, 0, t("Posizione")) { spot = Spot.entries[it] },
        ui.stepper(t("Primo numero"), 1, 1..9999, 1, { "$it" }) { first = it }, ui.stepper(t("Corpo"), size, 6..24, 1, { "$it" }) { size = it }, which.view)) {
        val l = which.get()
        val s = text.text.toString()
        if (l != null && s.isNotBlank()) edit(true, { it.pageLine(l, s, spot, size.toFloat(), 0xff333333.toInt(), first) })
        l != null
    }
}

private fun ReaderActivity.impose() {
    ui.choose(t("Più pagine per foglio"), Imposition.entries.map { it.label }, -1) { i ->
        val how = Imposition.entries[i]
        export(t("{0} {1}.pdf", stem, if (how == Imposition.BOOKLET) t("opuscolo") else t("impaginato")), Engine.PDF) { e, f -> e.impose(how, f) }
    }
}

private fun ReaderActivity.flattenAll() = ui.confirm(t("Fissare annotazioni e campi?"),
    t("Evidenziazioni, scritte, timbri e campi compilati diventano parte della pagina: si vedono ovunque allo stesso modo ma non si cambiano più."), t("Fissa")) {
    edit(false, { it.flatten() }) { n -> ui.toast(if (n == 0) t("Non c'era niente da fissare") else t("Fatto: {0} elementi fissati", n)) }
}

private fun ReaderActivity.splitAll() = outline { index ->
    val total = state.sizes.size
    val parts = chapters(index, total)
    var way = 0
    var n = 1
    val step = ui.stepper(t("Pagine per file"), 1, 1..maxOf(1, total - 1), 1, { "$it" }) { n = it }
    val options = listOf(t("Ogni tot pagine")) + if (parts.size > 1) listOf(t("Per capitoli ({0})", parts.size)) else emptyList()
    dialog(t("Dividi il documento"), t("Scegli la cartella"), listOf(ui.note(t("Ogni parte diventa un nuovo PDF. Questo documento non cambia.")),
        ui.chips(options, 0, t("Modo")) { way = it; step.visibility = if (it == 0) View.VISIBLE else View.GONE }, step)) {
        val groups = if (way == 1) parts.mapIndexed { i, (t, l) -> "%02d %s".format(i + 1, t.take(60)) to l }
            else every(n, total).map { l -> (if (l.size == 1) t("{0} pagina {1}", stem, l[0] + 1) else t("{0} pagine {1}-{2}", stem, l.first() + 1, l.last() + 1)) to l }
        folder { tree ->
            many(t("Divido il documento"), tree, groups.size) { e, k, dir ->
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
            return ui.toast(if (stop) t("Interrotto: {0} file già scritti", k) else if (k == 1) t("Un file scritto") else t("{0} file scritti", k))
        }
        wait.at(k, count, t("File {0} di {1}", k + 1, count))
        worker.run(Worker.EDIT, {
            val (f, n) = make(engine!!, k, file!!.parentFile!!)
            try {
                val u = DocumentsContract.createDocument(contentResolver, parent, Files.mime(n), n) ?: throw IOException(t("La cartella scelta non accetta nuovi file"))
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
        note.text = if (easy) t("Paragrafi interi con il loro carattere e colore, titoli, tabelle vere e immagini, in ordine di lettura. È il documento più comodo da correggere.")
        else t("Ogni riga resta dov'era nella pagina, dentro riquadri di testo. Somiglia di più all'originale ma si corregge peggio, e le tabelle non sono tabelle.")
    }
    tell()
    dialog(t("Esporta in Word"), t("Esporta"), listOf(ui.chips(listOf(t("Da modificare"), t("Uguale alla pagina")), 0, t("Tipo di documento")) { easy = it == 0; tell() }, note)) {
        export("$stem.docx", Files.mime("a.docx")) { e, f -> if (easy) e.word(f) else e.convert(f, "docx") }
        true
    }
}

private fun ReaderActivity.pictures() {
    val which = Which(this, 1)
    var dpi = 200
    val sizes = listOf(100 to t("Piccole"), 200 to t("Medie"), 300 to t("Grandi"))
    dialog(t("Pagine come immagini"), t("Esporta"), listOf(ui.chips(sizes.map { it.second }, 1, t("Grandezza")) { dpi = sizes[it].first }, which.view)) {
        val l = which.get()
        if (l != null && l.size == 1) export(t("{0} pagina {1}.png", stem, l[0] + 1), "image/png") { e, f -> e.savePng(l[0], dpi / 72f, f) }
        else if (l != null) folder { tree ->
            many(t("Esporto le pagine"), tree, l.size) { e, k, dir -> File(dir, "pagina.png").also { e.savePng(l[k], dpi / 72f, it) } to Files.safe(t("{0} pagina {1}.png", stem, l[k] + 1)) }
        }
        l != null
    }
}

private fun ReaderActivity.lighter() = ui.choose(t("Copia più leggera"), Weight.entries.map { it.label }, -1) { i ->
    var before = 0L
    var after = 0L
    export(t("{0} leggero.pdf", stem), Engine.PDF) { e, f ->
        e.shrink(f, Weight.entries[i], password)
        before = savedFile?.length() ?: 0
        after = f.length()
        runOnUiThread { ui.toast(t("Da {0} a {1}", Formatter.formatFileSize(this, before), Formatter.formatFileSize(this, after))) }
    }
}

private fun ReaderActivity.compareWith() = ui.confirm(t("Confronta con un altro documento"),
    t("Scegli la versione di prima. Qui sopra segno in verde le parole nuove e metto una nota rossa dove manca qualcosa. Sono annotazioni: si possono annullare."), t("Scegli il file")) {
    launch(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(Engine.PDF)) { d ->
        val u = d.data ?: return@launch
        val wait = ui.progress(t("Confronto"), null)
        edit(false, { e ->
            runCatching {
                val f = Files.copyIn(this, u, "prima.pdf")
                try {
                    Engine.open(f).use(e::compare)
                } catch (_: PasswordNeeded) {
                    throw IllegalArgumentException(t("L'altro documento è protetto da una password: toglila prima di confrontarlo."))
                } finally {
                    f.parentFile?.deleteRecursively()
                }
            }
        }) { r ->
            wait.close()
            r.onSuccess {
                ui.message(t("Confronto finito"), if (it.added + it.removed == 0) t("Il testo dei due documenti è uguale.") else
                    t("Parole nuove: {0}\nParole tolte: {1}\n\nLe trovi una per una nell'elenco delle note.", it.added, it.removed))
            }.onFailure(::onError)
        }
    }
}

// ---- riconoscimento del testo

/** [auto] parte da solo su tutte le pagine senza testo: serve dopo una scansione. */
internal fun ReaderActivity.readScans(auto: Boolean = false) {
    if (!Tesseract.available) return ui.message(t("Riconoscimento non disponibile"),
        t("Il motore Tesseract incluso funziona sui processori ARM a 64 bit, cioè su quasi tutti i telefoni e tablet dal 2017 in poi. Questo dispositivo ne ha un altro."))
    if (auto) return recognize((0 until state.sizes.size).toList(), Tesseract.preferred(this), true)
    val which = Which(this)
    val languages = Tesseract.choices(this)
    var language = languages.indexOfFirst { it.first == Tesseract.preferred(this) }.coerceAtLeast(0)
    var skip = true
    lateinit var d: Dialog
    d = ui.sheet(t("Riconosci il testo"), ui.vbox().apply {
        addView(ui.note(t("Legge le parole nelle pagine scansionate, così si cercano, si copiano e si ascoltano. Lavora sul dispositivo, senza internet. Qualche secondo per pagina.")))
        addView(ui.chips(languages.map { it.second }, language, t("Lingua")) { language = it })
        Tesseract.toDownload(this@readScans)?.let { addView(ui.note(t("La lingua dell'interfaccia non è ancora stata scaricata: {0}. La trovi in «Altre lingue».", it.label))) }
        addView(ui.button(t("Altre lingue"), icon = R.drawable.ic_download) { d.dismiss(); ocrLanguages { readScans() } }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = ui.dp(8) })
        addView(which.view)
        addView(ui.check(t("Salta le pagine che hanno già il testo"), true) { skip = it })
    }, listOf(ui.button(t("Annulla")) { d.dismiss() }, ui.button(t("Comincia"), true) {
        which.get()?.let {
            d.dismiss()
            Tesseract.remember(this, languages[language].first)
            recognize(it, languages[language].first, skip)
        }
    }))
}

private fun megabytes(n: Int) = "%.1f MB".format(Lang.locale, n / 1048576f)

/** Elenco delle lingue da aggiungere: ognuna si scarica una volta, a richiesta, e si può togliere. */
internal fun ReaderActivity.ocrLanguages(done: () -> Unit) {
    lateinit var d: Dialog
    val box = ui.vbox()
    fun fill() {
        box.removeAllViews()
        box.addView(ui.note(t("Italiano e inglese sono già nell'app. Le altre lingue si scaricano dal deposito pubblico di Tesseract su GitHub: arriva solo il file della lingua, le tue pagine restano sul dispositivo.")))
        val have = Tesseract.installed(this)
        for (l in Tesseract.EXTRA) {
            val here = l in have
            box.addView(ui.row(if (here) R.drawable.ic_check else R.drawable.ic_download, l.label, if (here) t("Già scaricata: tocca per toglierla") else t("Scarica, {0}", megabytes(l.size)), if (here) ui.p.ok else ui.p.accent) {
                if (here) {
                    Tesseract.remove(this, l)
                    fill()
                } else {
                    var stop = false
                    val wait = ui.progress(t("Scarico {0}", l.label)) { stop = true }
                    Thread {
                        val r = runCatching { Tesseract.download(this, l, { stop }) { p -> runOnUiThread { wait.at(p, 100, t("{0} per cento", p)) } } }
                        runOnUiThread {
                            wait.close()
                            r.onFailure { if (!stop) ui.message(t("Lingua non scaricata"), if (it is java.net.UnknownHostException || it is java.net.SocketTimeoutException) t("Non riesco a raggiungere internet.") else it.readable()) }
                            if (d.isShowing) fill()
                        }
                    }.start()
                }
            })
        }
    }
    fill()
    d = ui.sheet(t("Altre lingue"), box, listOf(ui.button(t("Fatto"), true) { d.dismiss() }))
    d.setOnDismissListener { done() }
}

private fun ReaderActivity.recognize(pages: List<Int>, languages: String, skip: Boolean) {
    var stop = false
    var words = 0
    var read = 0
    var tool: Recognizer? = null
    val wait = ui.progress(t("Riconosco il testo")) { stop = true }
    fun end(e: Throwable? = null) {
        wait.close()
        worker.run(Worker.EDIT, { tool?.close() }) { }
        if (e != null) return onError(e)
        ui.toast(when {
            read == 0 -> t("Nessuna pagina da riconoscere: il testo c'è già")
            words == 0 -> t("Non ho trovato parole leggibili")
            else -> t("{0} parole riconosciute in ", words) + if (read == 1) t("una pagina") else t("{0} pagine", read)
        })
    }
    fun next(k: Int) {
        if (stop || k == pages.size) return end()
        wait.at(k, pages.size, t("Pagina {0}, {1} di {2}", pages[k] + 1, k + 1, pages.size))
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
