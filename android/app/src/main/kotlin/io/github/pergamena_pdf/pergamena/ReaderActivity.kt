package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.app.Dialog
import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Rect
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.ParcelFileDescriptor
import android.print.PageRange
import android.print.PrintAttributes
import android.print.PrintDocumentAdapter
import android.print.PrintDocumentInfo
import android.print.PrintManager
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.ActionMode
import android.view.Gravity
import android.view.KeyEvent
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageButton
import android.widget.LinearLayout
import android.widget.TextView
import com.artifex.mupdf.fitz.PDFAnnotation
import com.artifex.mupdf.fitz.PDFWidget
import java.io.File
import java.util.UUID

/** Un documento aperto: lettura, annotazioni, moduli, pagine e firme. */
class ReaderActivity : Activity(), PageView.Host, SidePanel.Host, Organizer.Host {
    private lateinit var ui: Ui
    override val worker = Worker("documento")
    private val checker = Worker("firme")
    override val engine get() = open
    override val thumbs = Thumbs(worker) { open }

    @Volatile
    private var open: Engine? = null
    override var state = DocState.EMPTY
        private set
    private var uri: Uri? = null
    private var name = "Documento"
    private var password: String? = null
    private var file: File? = null
    /** L'ultima versione scritta: è quella di cui si verificano le firme. */
    private var savedFile: File? = null
    private var draft: String? = null
    private var action: String? = null
    private var startPage = 0
    private var problem: Pair<String, (() -> Unit)?>? = null
    private var warned = false
    private var busy = false
    private var reports: Pair<File, List<SignatureReport>>? = null

    private lateinit var root: LinearLayout
    private lateinit var stage: FrameLayout
    private lateinit var top: LinearLayout
    private lateinit var body: LinearLayout
    private var bottom: View? = null
    private lateinit var tools: LinearLayout
    private lateinit var search: LinearLayout
    private lateinit var searchField: EditText
    private lateinit var searchCount: TextView
    private lateinit var view: PageView
    private lateinit var title: TextView
    private lateinit var place: TextView
    private lateinit var undoButton: ImageButton
    private lateinit var redoButton: ImageButton
    private lateinit var saveButton: ImageButton
    private var panel: SidePanel? = null
    private var sheet: Dialog? = null
    private var overlay: View? = null
    private var overlayName: String? = null
    private var mode: ActionMode? = null
    private var annotating = false
    private var searchTurn = 0
    private var waiting: ((Intent) -> Unit)? = null

    // ---- ciclo di vita

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        ui = Ui(this)
        if (Build.VERSION.SDK_INT >= 33) onBackInvokedDispatcher.registerOnBackInvokedCallback(0) { back() }
        build()
        read(intent, saved)
    }

    private fun inside(path: String?): File? = path?.let(::File)?.canonicalFile?.takeIf { f ->
        // L'attività si apre anche da altre app: i percorsi interni valgono solo dentro le due cartelle di lavoro.
        listOf(Files.workDir(this), Files.draftDir(this)).any { f.path.startsWith(it.canonicalPath + File.separator) } && f.isFile
    }

    @Suppress("DEPRECATION")
    private fun read(i: Intent, saved: Bundle?) {
        action = if (saved == null) i.getStringExtra(ACTION) else null
        startPage = saved?.getInt("page") ?: i.getIntExtra(PAGE, -1)
        val address = i.getStringExtra(URI)?.toUri() ?: i.data ?: if (i.action == Intent.ACTION_SEND) i.getParcelableExtra(Intent.EXTRA_STREAM) else null
        val asDraft = saved?.getString("draft") ?: i.getStringExtra(DRAFT)
        val ready = inside(asDraft) ?: inside(i.getStringExtra(PATH))
        name = i.getStringExtra(NAME) ?: address?.let { Files.name(contentResolver, it) } ?: name
        uri = address
        if (asDraft != null && ready != null) draft = ready.path
        if (startPage < 0) startPage = ui.prefs.recents().firstOrNull { it.uri == address?.toString() }?.page ?: 0
        title.text = name
        show("Apro il documento…")
        if (ready == null && address == null) return show("Nessun documento da aprire")
        worker.run(Worker.EDIT, {
            // Si lavora sempre su una copia: l'originale cambia solo quando si salva.
            if (ready != null) Files.newWorkFile(this, name).also { ready.copyTo(it) } else Files.copyIn(this, address!!, name)
        }) { r ->
            r.onSuccess { load(it, null) }.onFailure { show("Non riesco ad aprire il documento.\n${it.readable()}") }
        }
    }

    private fun load(f: File, pass: String?) {
        file = f
        worker.run(Worker.EDIT, {
            val e = Engine.open(f, pass)
            open = e
            // Una bozza o un documento appena composto non sono ancora salvati da nessuna parte.
            if (draft != null || uri == null) e.markDraft()
            snap(e, null)
        }) { r ->
            r.onSuccess {
                password = pass
                savedFile = f
                show(null)
                update(it, false)
                view.goTo(startPage, 0f, false)
                opened()
            }.onFailure {
                if (it is PasswordNeeded) askPassword(f, it.wrong) else show("Non riesco ad aprire il documento.\n${it.readable()}")
            }
        }
    }

    private fun askPassword(f: File, wrong: Boolean) {
        show("Il documento è protetto da una password.") { askPassword(f, false) }
        ui.ask("Documento protetto", "", "Password", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD, ok = "Apri",
            note = if (wrong) "La password non è giusta. Riprova." else "Scrivi la password per aprirlo.") {
            load(f, it)
            null
        }
    }

    private fun opened() {
        remember()
        if (state.xfa) ui.message("Modulo particolare", "Questo documento usa un modulo XFA, che si vede solo con Adobe Acrobat. Qui appare la pagina di riserva.")
        when (action) {
            "signatures" -> panel(SidePanel.Tab.SIGNATURES)
            "organize" -> organize()
            "protect" -> protect()
            "read" -> easyReading()
        }
        action = null
        if (state.signatures > 0) invalidatePanel()
    }

    private fun remember() {
        val u = uri ?: return
        if (state.sizes.isNotEmpty()) ui.prefs.addRecent(Recent(u.toString(), name, view.page, state.sizes.size))
    }

    /** Copre le pagine con un messaggio finché il documento non è pronto. */
    private fun show(message: String?, retry: (() -> Unit)? = null) {
        problem = message?.let { it to retry }
        stage.findViewWithTag<View>("message")?.let(stage::removeView)
        if (message == null) return
        stage.addView(ui.vbox(24).apply {
            tag = "message"
            gravity = Gravity.CENTER
            setBackgroundColor(ui.p.canvas)
            isClickable = true
            add(ui.icon(R.drawable.ic_file_text, ui.p.muted, 48), ui.text(message, 17f).apply {
                gravity = Gravity.CENTER
                setPadding(0, ui.dp(16), 0, ui.dp(16))
                accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            })
            if (retry != null) addView(ui.button("Scrivi la password", true, R.drawable.ic_key_round, retry), LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
        }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    }

    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        out.putInt("page", view.page)
        out.putString("draft", draft)
    }

    override fun onPause() {
        super.onPause()
        view.flushInk()
    }

    override fun onStop() {
        super.onStop()
        remember()
        (overlay as? EasyReading)?.pause()
        if (!isFinishing) keepDraft()
    }

    /** Le modifiche non salvate finiscono in una bozza, così non si perdono se Android chiude l'app. */
    private fun keepDraft() {
        if (!state.dirty) return
        val f = File(draft ?: File(Files.draftDir(this), UUID.randomUUID().toString() + ".pdf").path)
        draft = f.path
        val page = view.page
        worker.run(Worker.EDIT, {
            val part = File(f.path + ".parte")
            open?.save(part, password)
            if (part.exists()) part.renameTo(f)
            if (f.exists()) ui.prefs.addDraft(Draft(f.path, name, uri?.toString().orEmpty(), page))
        }) { }
    }

    private fun dropDraft() {
        draft?.let(ui.prefs::removeDraft)
        draft = null
    }

    override fun onDestroy() {
        super.onDestroy()
        (overlay as? EasyReading)?.close()
        sheet?.dismiss()
        val work = file?.parentFile
        checker.close { }
        worker.close {
            open?.close()
            open = null
            work?.deleteRecursively()
        }
    }

    override fun onConfigurationChanged(new: Configuration) {
        super.onConfigurationChanged(new)
        rebuild()
    }

    private fun rebuild() {
        val over = overlayName
        val page = view.page
        val query = searchField.text.toString().takeIf { search.visibility == View.VISIBLE }
        val message = problem
        view.flushInk()
        closeOverlay()
        mode?.finish()
        ui.reload()
        build()
        title.text = name
        if (message != null) show(message.first, message.second)
        if (state.sizes.isNotEmpty()) {
            update(state, false)
            view.goTo(page, 0f, false)
        }
        if (query != null) search(query)
        if (annotating) annotate(true)
        when (over) {
            "organize" -> organize()
            "read" -> easyReading()
        }
    }

    // ---- struttura della schermata

    private fun build() {
        awake(ui)
        root = ui.vbox().apply { setBackgroundColor(ui.p.surface) }
        view = PageView(this, ui, this).apply {
            colors = ui.prefs.pageColors
            twoPages = when (ui.prefs.layout) {
                "one" -> false
                "two" -> true
                else -> ui.wide && resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE && resources.configuration.screenWidthDp >= 1000
            }
        }
        val wide = ui.wide
        title = ui.text(name, 16.5f, weight = 600).apply {
            maxLines = 1
            ellipsize = android.text.TextUtils.TruncateAt.MIDDLE
        }
        place = ui.text("", 13f, ui.p.muted).apply { maxLines = 1 }
        undoButton = ui.iconButton(R.drawable.ic_undo_2, "Annulla l'ultima modifica") { undo() }
        redoButton = ui.iconButton(R.drawable.ic_redo_2, "Ripeti la modifica") { redo() }
        saveButton = ui.iconButton(R.drawable.ic_save, "Salva") { save() }
        top = ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(ui.dp(4), ui.dp(4), ui.dp(4), ui.dp(4))
            addView(ui.iconButton(R.drawable.ic_arrow_left, "Chiudi il documento") { back(true) })
            if (wide) addView(ui.iconButton(R.drawable.ic_panel_left, "Mostra o nascondi il pannello") { togglePanel() })
            addView(ui.vbox().apply {
                setPadding(ui.dp(8), ui.dp(4), ui.dp(8), ui.dp(4))
                background = ui.touch(0, 12)
                isFocusable = true
                setOnClickListener { goToPage() }
                ui.role(this, "android.widget.Button")
                add(title, place)
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            add(undoButton, redoButton)
            if (wide) for (c in main()) addView(ui.iconButton(c.icon, c.name) { c.run() })
            addView(saveButton)
            if (wide) addView(ui.iconButton(R.drawable.ic_command, "Tutti i comandi") { commands() })
        }
        search = searchBar()
        tools = ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(ui.dp(4), ui.dp(4), ui.dp(4), ui.dp(4))
        }
        val toolStrip = ui.strip(tools).apply {
            tag = "tools"
            visibility = View.GONE
            isFillViewport = false
        }
        root.add(top, search)
        if (wide) root.addView(toolStrip)
        root.add(ui.line())
        body = ui.hbox()
        panel = null
        if (wide) {
            panel = SidePanel(ui, this).also { it.visibility = if (ui.prefs.sidePanel) View.VISIBLE else View.GONE }
            body.addView(panel, LinearLayout.LayoutParams(ui.dp(300), MATCH_PARENT))
        }
        body.addView(view, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f))
        root.addView(body, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        bottom = null
        if (!wide) {
            root.add(ui.line(), toolStrip)
            bottom = ui.hbox().apply {
                setPadding(ui.dp(4), ui.dp(2), ui.dp(4), ui.dp(2))
                val items = listOf(Command("Pannello", R.drawable.ic_panel_left) { panel(SidePanel.Tab.PAGES) }) + main() +
                    Command("Altro", R.drawable.ic_command) { commands() }
                for (c in items) addView(ui.tile(c.icon, c.short, c.name) { c.run() }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            }
            root.addView(bottom)
        }
        stage = FrameLayout(this).apply { addView(root, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT)) }
        stage.setBackgroundColor(ui.p.surface)
        setContentView(stage)
        ui.window({ l, t, r, b -> stage.setPadding(l, t, r, b) }, stage)
        buttons()
    }

    private class Command(val name: String, val icon: Int, val short: String = name, val group: String = "", val run: () -> Unit)

    private fun main() = listOf(
        Command("Cerca nel testo", R.drawable.ic_search, "Cerca") { search("") },
        Command("Annota", R.drawable.ic_pen_line) { annotate(!annotating) },
        Command("Lettura facile", R.drawable.ic_book_open, "Leggi") { easyReading() },
    )

    private fun buttons() {
        undoButton.isEnabled = state.canUndo
        redoButton.isEnabled = state.canRedo
        saveButton.isEnabled = state.dirty
        val v = if (state.editable) View.VISIBLE else View.GONE
        undoButton.visibility = v
        redoButton.visibility = if (state.editable && (ui.wide || state.canRedo)) View.VISIBLE else View.GONE
        saveButton.visibility = v
        if (state.sizes.isNotEmpty()) place.text = "Pagina ${view.page + 1} di ${state.sizes.size}" + if (state.dirty) " · da salvare" else ""
    }

    private fun snap(e: Engine, sizes: List<Pair<Float, Float>>?) = DocState(
        sizes ?: (0 until e.pageCount).map(e::size), e.version, e.dirty, e.canUndo, e.canRedo, e.editable, e.signatures, e.encrypted, e.hasXfa,
    )

    private fun update(s: DocState, keep: Boolean = true) {
        val pages = s.sizes != state.sizes
        state = s
        view.setDocument(s.sizes, s.version, keep)
        buttons()
        invalidatePanel(pages)
        (overlay as? Organizer)?.update()
    }

    private fun invalidatePanel(pages: Boolean = true) {
        val p = panel ?: return
        // La verifica delle firme riguarda il file salvato: rifarla a ogni tratto di penna non serve.
        if (p.visibility == View.VISIBLE && state.sizes.isNotEmpty() && (pages || p.tab != SidePanel.Tab.SIGNATURES)) p.refresh()
    }

    // ---- modifiche

    override fun <T> change(block: (Engine) -> T, done: (T) -> Unit) = edit(true, block, done)

    private fun <T> edit(structure: Boolean, block: (Engine) -> T, done: (T) -> Unit = {}) {
        if (!state.editable) return ui.toast("Questo tipo di documento si può solo leggere")
        if (state.signatures > 0 && !warned) {
            return ui.confirm("Il documento è firmato", "Le modifiche si aggiungono in fondo e la firma resta, ma chi la verifica vedrà che il documento " +
                "è cambiato dopo. Se ti serve intatto, salva con un altro nome.", "Modifica lo stesso") {
                warned = true
                edit(structure, block, done)
            }
        }
        val sizes = if (structure) null else state.sizes
        worker.run(Worker.EDIT, {
            val e = open ?: throw IllegalStateException("Documento chiuso")
            val r = runCatching { block(e) }
            snap(e, sizes) to r
        }) { r ->
            r.onSuccess { (s, v) ->
                update(s)
                v.onSuccess(done).onFailure(::onError)
            }.onFailure(::onError)
        }
    }

    override fun onError(e: Throwable) {
        if (!isFinishing) ui.message("Qualcosa non ha funzionato", e.readable())
    }

    override fun undo() = edit(true, { it.undo() })

    private fun redo() = edit(true, { it.redo() })

    // ---- salvataggio

    private fun save(then: () -> Unit = {}) {
        view.flushInk()
        if (busy) return
        // Quando ci sono aree segnate ma non oscurate il testo sotto è ancora leggibile: meglio chiedere.
        worker.run(Worker.EDIT, { open?.pendingRedactions() ?: 0 }) { r ->
            val n = r.getOrDefault(0)
            if (n == 0) write(then) else ui.confirm("Aree non ancora oscurate",
                (if (n == 1) "C'è un'area segnata" else "Ci sono $n aree segnate") + ", ma il contenuto sotto è ancora leggibile.", "Oscura e salva",
                other = "Salva così" to { write(then) }) { redact { write(then) } }
        }
    }

    private fun write(then: () -> Unit) {
        val u = uri ?: return saveAs(then)
        busy = true
        worker.run(Worker.EDIT, {
            val e = open ?: throw IllegalStateException("Documento chiuso")
            val out = File(file!!.parentFile, "salvato-${System.nanoTime()}.pdf")
            e.save(out, password)
            val sent = runCatching { Files.copyOut(this, out, u) }
            if (sent.isSuccess) e.markSaved()
            Triple(snap(e, state.sizes), out, sent.exceptionOrNull())
        }) { r ->
            busy = false
            r.onSuccess { (s, out, e) ->
                if (e == null) {
                    saved(out)
                    update(s)
                    ui.toast("Salvato")
                    then()
                } else {
                    ui.confirm("Qui non si può scrivere", "La posizione del documento non accetta modifiche. Scegli dove salvarne una copia.", "Scegli dove") { saveAs(then) }
                }
            }.onFailure(::onError)
        }
    }

    private fun saved(out: File) {
        savedFile = out
        reports = null
        dropDraft()
        remember()
    }

    private fun saveAs(then: () -> Unit = {}) = create(Engine.PDF.takeIf { state.editable } ?: Files.mime(name), name) { u ->
        contentResolver.runCatching { takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION) }
        worker.run(Worker.EDIT, {
            val e = open ?: throw IllegalStateException("Documento chiuso")
            val out = File(file!!.parentFile, "copia-${System.nanoTime()}.pdf")
            e.save(out, password)
            Files.copyOut(this, out, u)
            e.markSaved()
            Triple(snap(e, state.sizes), out, Files.name(contentResolver, u))
        }) { r ->
            r.onSuccess { (s, out, n) ->
                uri = u
                name = n
                title.text = n
                saved(out)
                update(s)
                ui.toast("Salvato come $n")
                then()
            }.onFailure(::onError)
        }
    }

    /** Prepara un file e lo scrive dove sceglie la persona, senza cambiare il documento aperto. */
    private fun export(suggested: String, mime: String, make: (Engine, File) -> Unit) = create(mime, suggested) { u ->
        worker.run(Worker.EDIT, {
            val out = File(file!!.parentFile, "esporta-${System.nanoTime()}")
            try {
                make(open!!, out)
                Files.copyOut(this, out, u)
            } finally {
                out.delete()
            }
        }) { r -> r.onSuccess { ui.toast("Fatto") }.onFailure(::onError) }
    }

    @Suppress("DEPRECATION")
    private fun create(mime: String, suggested: String, done: (Uri) -> Unit) =
        launch(Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(mime).putExtra(Intent.EXTRA_TITLE, suggested)) { d ->
            d.data?.let(done)
        }

    @Suppress("DEPRECATION")
    private fun launch(i: Intent, done: (Intent) -> Unit) {
        waiting = done
        try {
            startActivityForResult(i, 1)
        } catch (_: ActivityNotFoundException) {
            waiting = null
            ui.message("Scelta dei file non disponibile", "Su questo dispositivo manca l'app che permette di scegliere i file.")
        }
    }

    @Deprecated("Senza AndroidX è l'unica strada")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        val f = waiting
        waiting = null
        if (result == RESULT_OK && data != null) f?.invoke(data)
    }

    private val stem get() = name.substringBeforeLast('.')

    private fun shareCopy() {
        view.flushInk()
        worker.run(Worker.EDIT, {
            File(file!!.parentFile, "condividi.pdf").also { open!!.save(it, password) }
        }) { r ->
            r.onSuccess {
                Files.share(this, it, name, if (state.editable) Engine.PDF else Files.mime(name))
                it.delete()
            }.onFailure(::onError)
        }
    }

    private fun print() {
        val manager = getSystemService(Context.PRINT_SERVICE) as PrintManager
        val out = File(file!!.parentFile, "stampa.pdf")
        worker.run(Worker.EDIT, {
            // Il servizio di stampa non sa chiedere la password: riceve una copia aperta, che resta sul dispositivo.
            open!!.let { if (it.encrypted) it.saveProtected(out, "", "", true, true, true) else it.save(out) }
        }) { r ->
            r.onSuccess {
                manager.print(name, object : PrintDocumentAdapter() {
                    override fun onLayout(a: PrintAttributes?, b: PrintAttributes, c: CancellationSignal, done: LayoutResultCallback, x: Bundle?) {
                        if (c.isCanceled) return done.onLayoutCancelled()
                        done.onLayoutFinished(PrintDocumentInfo.Builder(name).setContentType(PrintDocumentInfo.CONTENT_TYPE_DOCUMENT)
                            .setPageCount(state.sizes.size).build(), a != b)
                    }

                    override fun onWrite(pages: Array<PageRange>, fd: ParcelFileDescriptor, c: CancellationSignal, done: WriteResultCallback) {
                        try {
                            ParcelFileDescriptor.AutoCloseOutputStream(fd).use { o -> out.inputStream().use { it.copyTo(o) } }
                            done.onWriteFinished(arrayOf(PageRange.ALL_PAGES))
                        } catch (e: java.io.IOException) {
                            done.onWriteFailed(e.readable())
                        }
                    }

                    override fun onFinish() {
                        out.delete()
                    }
                }, null)
            }.onFailure(::onError)
        }
    }

    // ---- protezione e oscuramento

    private fun protect() {
        if (!state.editable) return ui.toast("Si possono proteggere solo i PDF")
        if (state.encrypted) return ui.confirm("Togliere la password?", "Salvo una copia che si apre senza password. Il documento di partenza resta com'è.", "Salva la copia") {
            export("$stem senza password.pdf", Engine.PDF) { e, f -> e.saveProtected(f, "", "", true, true, true) }
        }
        lateinit var d: Dialog
        val type = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        val a = ui.field("", "Password per aprire", type)
        val b = ui.field("", "Ripeti la password", type)
        val print = ui.check("Permetti di stampare", true)
        val copy = ui.check("Permetti di copiare il testo", true)
        val edit = ui.check("Permetti di modificare", true)
        val error = ui.text("", 14f, ui.p.bad).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
        val box = ui.vbox().apply {
            addView(ui.text("Salvo una copia cifrata con AES-256. Se perdi la password non si può recuperare.", 15f, ui.p.muted))
            addView(a, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(12) })
            addView(b, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(8) })
            add(print, copy, edit)
            addView(ui.text("I tre permessi sono una richiesta: molti programmi la rispettano, non tutti.", 13.5f, ui.p.muted))
            addView(error)
        }
        d = ui.sheet("Proteggi con una password", box, listOf(ui.button("Salva la copia", true, R.drawable.ic_lock) {
            val p = a.text.toString()
            error.text = when {
                p.isEmpty() -> "Scrivi una password"
                p != b.text.toString() -> "Le due password sono diverse"
                else -> Engine.checkPassword(p).orEmpty()
            }
            if (error.text.isEmpty()) {
                val (x, y, z) = Triple(print.isChecked, copy.isChecked, edit.isChecked)
                d.dismiss()
                // La password dei permessi è casuale: con quella di apertura chiunque potrebbe toglierli.
                export("$stem protetto.pdf", Engine.PDF) { e, f -> e.saveProtected(f, p, UUID.randomUUID().toString(), x, y, z) }
            }
        }))
    }

    private fun redact(then: () -> Unit = {}) = edit(false, { it.applyRedactions() }) { n ->
        if (n == 0) ui.toast("Non ci sono aree segnate") else {
            ui.toast(if (n == 1) "Un'area oscurata" else "$n aree oscurate")
            then()
        }
    }

    private fun confirmRedact() = ui.confirm("Oscurare le aree segnate?",
        "Testo, immagini e disegni sotto le aree vengono tolti davvero e, dopo il salvataggio, non si recuperano. Se il documento è firmato, la firma non sarà più valida.",
        "Oscura") { redact() }

    // ---- pannello, organizzatore, lettura

    private fun togglePanel() {
        val p = panel ?: return
        val on = p.visibility != View.VISIBLE
        p.visibility = if (on) View.VISIBLE else View.GONE
        ui.prefs.sidePanel = on
        if (on && state.sizes.isNotEmpty()) p.refresh()
    }

    private fun panel(t: SidePanel.Tab) {
        if (state.sizes.isEmpty()) return
        panel?.let {
            if (it.visibility != View.VISIBLE) togglePanel()
            return it.show(t)
        }
        val p = SidePanel(ui, this)
        val h = (resources.displayMetrics.heightPixels * .66f).toInt()
        sheet?.dismiss()
        sheet = ui.sheet("Documento", FrameLayout(this).apply { addView(p, FrameLayout.LayoutParams(MATCH_PARENT, h)) }, scrolls = false)
        p.show(t)
    }

    override val currentPage get() = view.page

    override fun jump(page: Int, y: Float) {
        sheet?.dismiss()
        view.goTo(page, y)
    }

    override fun openNote(n: Note) {
        sheet?.dismiss()
        view.reveal(n.page, n.box)
        view.pick(n)
    }

    override fun outline(done: (List<Entry>) -> Unit) = worker.run(Worker.INFO, { open?.outline().orEmpty() }) { done(it.getOrDefault(emptyList())) }

    override fun allNotes(done: (List<Note>) -> Unit) = worker.run(Worker.INFO, {
        open?.let { e -> (0 until e.pageCount).flatMap(e::notes) }.orEmpty()
    }) { done(it.getOrDefault(emptyList())) }

    override fun checkSignatures(done: (Result<List<SignatureReport>>) -> Unit) {
        val f = savedFile ?: return
        reports?.takeIf { it.first == f }?.let { return done(Result.success(it.second)) }
        if (state.signatures == 0) return done(Result.success(emptyList()))
        val pass = password
        checker.run(Worker.VIEW, { Verifier(Trust.list(this), Trust.systemRoots(), password = pass).verify(f, pass) }) { r ->
            r.getOrNull()?.let { reports = f to it }
            done(r)
        }
    }

    private fun over(v: View, name: String) {
        closeOverlay()
        overlay = v
        overlayName = name
        root.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS
        stage.addView(v, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
    }

    private fun closeOverlay() {
        val v = overlay ?: return
        (v as? EasyReading)?.close()
        overlay = null
        overlayName = null
        root.importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_AUTO
        stage.removeView(v)
    }

    override fun close() = closeOverlay()

    override fun organize() {
        if (!state.editable) return ui.toast("Si possono organizzare solo i PDF")
        sheet?.dismiss()
        view.flushInk()
        over(Organizer(ui, this), "organize")
    }

    override fun extract(pages: List<Int>) = export("$stem pagine scelte.pdf", Engine.PDF) { e, f -> e.extract(pages, f) }

    @Suppress("DEPRECATION")
    override fun insertFile(at: Int) = launch(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(Engine.PDF)) { d ->
        val u = d.data ?: return@launch
        edit(true, { e ->
            val f = Files.copyIn(this, u, "inserito.pdf")
            try {
                e.insertFile(at, f)
            } catch (_: PasswordNeeded) {
                throw IllegalArgumentException("Il documento da inserire è protetto da una password. Toglila prima di unirlo.")
            } finally {
                f.parentFile?.deleteRecursively()
            }
        }) { n -> ui.toast(if (n == 1) "Una pagina inserita" else "$n pagine inserite") }
    }

    private fun easyReading() {
        if (state.sizes.isEmpty()) return
        val total = state.sizes.size
        val v = EasyReading(ui, view.page, { closeOverlay() }) { if (it != view.page) view.goTo(it, 0f, false) }
        over(v, "read")
        fun next(i: Int) {
            worker.run(Worker.INFO, { if (overlay === v) open?.paragraphs(i).orEmpty() else emptyList() }) { r ->
                if (overlay !== v) return@run
                v.append(r.getOrDefault(emptyList()), i + 1, total)
                if (i + 1 < total) next(i + 1)
            }
        }
        next(0)
    }

    // ---- ricerca

    private fun searchBar() = ui.hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        visibility = View.GONE
        setPadding(ui.dp(12), ui.dp(4), ui.dp(4), ui.dp(8))
        searchField = ui.field("", "Cerca nel documento").apply {
            imeOptions = EditorInfo.IME_ACTION_SEARCH
            setOnEditorActionListener { _, _, _ -> hit(1); hideKeyboard(); true }
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
                override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
                override fun afterTextChanged(s: Editable) {
                    searchTurn++
                    val t = searchTurn
                    view.postDelayed({ if (t == searchTurn) find(s.toString()) }, 300)
                }
            })
        }
        searchCount = ui.text("", 14f, ui.p.muted).apply {
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
            setPadding(ui.dp(8), 0, ui.dp(4), 0)
        }
        addView(searchField, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        add(searchCount, ui.iconButton(R.drawable.ic_chevron_up, "Risultato precedente") { hit(-1) },
            ui.iconButton(R.drawable.ic_chevron_down, "Risultato successivo") { hit(1) },
            ui.iconButton(R.drawable.ic_x, "Chiudi la ricerca") { closeSearch() })
    }

    private fun search(s: String) {
        search.visibility = View.VISIBLE
        searchField.setText(s)
        searchField.setSelection(s.length)
        searchField.requestFocus()
        if (s.isEmpty()) (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).showSoftInput(searchField, 0)
    }

    private fun hideKeyboard() {
        (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(stage.windowToken, 0)
        view.requestFocus()
    }

    private fun closeSearch() {
        searchTurn++
        search.visibility = View.GONE
        searchField.setText("")
        view.hits = emptyList()
        view.currentHit = -1
        hideKeyboard()
    }

    private fun find(s: String) {
        val t = ++searchTurn
        view.hits = emptyList()
        view.currentHit = -1
        searchCount.text = ""
        if (s.isBlank()) return
        val n = state.sizes.size
        val from = view.page
        val all = sortedMapOf<Int, List<Hit>>()
        fun next(k: Int) {
            val p = (from + k) % n
            worker.run(Worker.INFO, { if (t == searchTurn) open?.find(p, s).orEmpty() else emptyList() }) { r ->
                if (t != searchTurn) return@run
                val h = r.getOrDefault(emptyList())
                if (h.isNotEmpty()) {
                    val now = view.hits.getOrNull(view.currentHit) ?: h.first()
                    val first = view.currentHit < 0
                    all[p] = h
                    view.hits = all.values.flatten()
                    view.currentHit = view.hits.indexOf(now)
                    if (first) view.reveal(p, now.boxes.first())
                }
                if (k + 1 < n) next(k + 1)
                if (h.isNotEmpty() || k + 1 == n) count(k + 1 < n)
            }
        }
        next(0)
    }

    private fun count(more: Boolean = false) {
        searchCount.text = if (view.hits.isEmpty()) "Nessuno" else "${view.currentHit + 1} di ${view.hits.size}" + if (more) "…" else ""
    }

    private fun hit(by: Int) {
        val n = view.hits.size
        if (n == 0) return
        view.currentHit = (view.currentHit + by + n) % n
        view.hits[view.currentHit].let { view.reveal(it.page, it.boxes.first()) }
        view.invalidate()
        count()
    }

    // ---- barra per annotare

    private val inks = listOf(0xffc62828 to "Rosso", 0xffef6c00 to "Arancio", 0xff2e7d32 to "Verde", 0xff1565c0 to "Blu", 0xff6a1b9a to "Viola", 0xff1a1a1a to "Nero")
        .map { it.first.toInt() to it.second }
    private val marks = listOf(0xffffd43b to "Giallo", 0xffa5e887 to "Verde", 0xff8fd3ff to "Azzurro", 0xffffb3cf to "Rosa", 0xffffbe7a to "Arancio")
        .map { it.first.toInt() to it.second }

    private val Tool.markup get() = this == Tool.HIGHLIGHT || this == Tool.UNDERLINE || this == Tool.STRIKE

    private fun annotate(on: Boolean) {
        if (on && !state.editable) return ui.toast("Questo tipo di documento si può solo leggere")
        annotating = on
        stage.findViewWithTag<View>("tools").visibility = if (on) View.VISIBLE else View.GONE
        if (on) pickTool(if (view.tool == Tool.READ) Tool.HIGHLIGHT else view.tool) else view.tool = Tool.READ
    }

    private fun pickTool(t: Tool) {
        view.tool = t
        view.inkColor = ui.prefs.inkColor
        view.inkWidth = ui.prefs.inkWidth.toFloat()
        tools.removeAllViews()
        for ((k, icon, label) in listOf(
            Triple(Tool.READ, R.drawable.ic_mouse_pointer_2, "Scorri e scegli"), Triple(Tool.HIGHLIGHT, R.drawable.ic_highlighter, "Evidenzia"),
            Triple(Tool.UNDERLINE, R.drawable.ic_underline, "Sottolinea"), Triple(Tool.STRIKE, R.drawable.ic_strikethrough, "Barra"),
            Triple(Tool.INK, R.drawable.ic_pencil, "Disegna a mano libera"), Triple(Tool.TEXT, R.drawable.ic_type, "Scrivi sulla pagina"),
            Triple(Tool.NOTE, R.drawable.ic_sticky_note, "Aggiungi una nota"), Triple(Tool.RECT, R.drawable.ic_square, "Rettangolo"),
            Triple(Tool.ELLIPSE, R.drawable.ic_circle, "Ellisse"), Triple(Tool.LINE, R.drawable.ic_minus, "Linea"),
            Triple(Tool.ARROW, R.drawable.ic_arrow_up_right, "Freccia"), Triple(Tool.REDACT, R.drawable.ic_eraser, "Segna da oscurare"),
        )) tools.addView(ui.iconButton(icon, label) { pickTool(k) }.apply {
            isSelected = k == t
            tag = k
        })
        if (t == Tool.READ) return
        tools.addView(View(this).apply { setBackgroundColor(ui.p.border) }.lp(ui.dp(1), ui.dp(32)) { setMargins(ui.dp(6), 0, ui.dp(6), 0) })
        if (t == Tool.REDACT) {
            tools.addView(ui.button("Oscura le aree segnate", icon = R.drawable.ic_check) { confirmRedact() })
            return
        }
        val now = if (t.markup) ui.prefs.markColor else ui.prefs.inkColor
        for ((c, label) in if (t.markup) marks else inks) tools.addView(swatch(c, label, c == now) {
            if (t.markup) ui.prefs.markColor = c else ui.prefs.inkColor = c
            pickTool(t)
        })
        if (!t.markup && t != Tool.TEXT && t != Tool.NOTE) tools.addView(ui.iconButton(R.drawable.ic_spline, "Spessore del tratto") {
            val w = listOf(1, 2, 4, 8)
            ui.choose("Spessore del tratto", listOf("Sottile", "Medio", "Spesso", "Molto spesso"), w.indexOf(ui.prefs.inkWidth)) {
                ui.prefs.inkWidth = w[it]
                pickTool(t)
            }
        })
        val strip = tools.parent as android.widget.HorizontalScrollView
        strip.post { tools.findViewWithTag<View>(t)?.let { if (it.right > strip.scrollX + strip.width || it.left < strip.scrollX) strip.smoothScrollTo(it.left - ui.dp(48), 0) } }
    }

    private fun swatch(c: Int, label: String, on: Boolean, click: () -> Unit) = ImageButton(this).apply {
        background = ui.touch(0, 24)
        setImageDrawable(ui.box(c, 16, if (on) ui.p.text else ui.p.control, if (on) 3 else 1).apply { setSize(ui.dp(28), ui.dp(28)) })
        contentDescription = label
        isSelected = on
        layoutParams = LinearLayout.LayoutParams(ui.dp(48), ui.dp(48))
        setOnClickListener { click() }
    }

    // ---- ciò che arriva dalla pagina

    override fun onPage(page: Int) {
        if (!::view.isInitialized) return
        buttons()
        panel?.follow(page)
    }

    override fun onTap() {
        if (annotating) return
        val v = if (top.visibility == View.VISIBLE) View.GONE else View.VISIBLE
        top.visibility = v
        bottom?.visibility = v
    }

    override fun onLink(l: PageLink) = if (l.page >= 0) view.goTo(l.page, l.y) else openLink(ui, l.uri)

    override fun onField(f: Field) {
        if (f.type == PDFWidget.TYPE_SIGNATURE) return panel(SidePanel.Tab.SIGNATURES)
        if (f.readOnly) return ui.toast("Questo campo non si può cambiare")
        val label = f.label.ifEmpty { "Compila il campo" }
        when (f.type) {
            PDFWidget.TYPE_CHECKBOX, PDFWidget.TYPE_RADIOBUTTON -> edit(false, { it.toggle(f) })
            PDFWidget.TYPE_COMBOBOX, PDFWidget.TYPE_LISTBOX -> ui.choose(label, f.options, f.options.indexOf(f.value)) { i -> edit(false, { it.fill(f, f.options[i]) }) }
            PDFWidget.TYPE_TEXT -> {
                val type = InputType.TYPE_CLASS_TEXT or when {
                    f.password -> InputType.TYPE_TEXT_VARIATION_PASSWORD
                    f.multiline -> InputType.TYPE_TEXT_FLAG_MULTI_LINE
                    else -> 0
                }
                ui.ask(label, f.value, "Testo", type, if (f.multiline) 4 else 1, "Scrivi") { s ->
                    if (f.maxLength in 1 until s.length) "Al massimo ${f.maxLength} caratteri" else {
                        edit(false, { it.fill(f, s) })
                        null
                    }
                }
            }
        }
    }

    override fun onPlace(page: Int, x: Float, y: Float) {
        val note = view.tool == Tool.NOTE
        val c = ui.prefs.inkColor
        ui.ask(if (note) "Nuova nota" else "Scrivi sulla pagina", "", "Testo", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or
            InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, 3, "Aggiungi") { s ->
            if (s.isBlank()) "Scrivi qualcosa" else {
                edit(false, { if (note) it.stickyNote(page, x, y, s, c) else it.textBox(page, x, y, s, c, 12f) })
                null
            }
        }
    }

    override fun onShape(page: Int, ax: Float, ay: Float, bx: Float, by: Float) {
        val c = ui.prefs.inkColor
        val w = ui.prefs.inkWidth.toFloat()
        val kind = when (view.tool) {
            Tool.REDACT -> return edit(false, { it.redactArea(page, Box.of(ax, ay, bx, by)) })
            Tool.ELLIPSE -> Shape.ELLIPSE
            Tool.LINE -> Shape.LINE
            Tool.ARROW -> Shape.ARROW
            else -> Shape.RECT
        }
        edit(false, { it.shape(page, kind, ax, ay, bx, by, c, w) })
    }

    override fun onInk(page: Int, strokes: List<List<Pair<Float, Float>>>) {
        val c = view.inkColor
        val w = view.inkWidth
        edit(false, { it.ink(page, strokes, c, w) })
    }

    override fun onMark(s: Selection) = mark(s, when (view.tool) {
        Tool.UNDERLINE -> Mark.UNDERLINE
        Tool.STRIKE -> Mark.STRIKE
        else -> Mark.HIGHLIGHT
    })

    private fun mark(s: Selection, m: Mark) {
        // Un giallo da evidenziatore, usato per una riga sottile, sul bianco non si vedrebbe.
        val c = if (m == Mark.HIGHLIGHT) ui.prefs.markColor else ui.prefs.inkColor
        edit(false, { it.mark(s, m, c) })
    }

    override fun onFrame(t: Target, to: Box) { val n = view.note ?: return; edit(false, { it.place(n, to) }) }

    override fun onEdit(page: Int, x: Float, y: Float) = Unit

    override fun onErase(page: Int, x: Float, y: Float) = Unit

    override fun onSelection(s: Selection?) {
        if (s == null) return finishMode()
        val list = ArrayList<Pair<String, () -> Unit>>()
        list += "Copia" to { copy(s.text) }
        if (state.editable) {
            list += "Evidenzia" to { mark(s, Mark.HIGHLIGHT) }
            list += "Sottolinea" to { mark(s, Mark.UNDERLINE) }
            list += "Barra" to { mark(s, Mark.STRIKE) }
            list += "Segna da oscurare" to { mark(s, Mark.REDACT) }
        }
        list += "Cerca" to { search(s.text.lineSequence().first().take(80)) }
        list += "Condividi" to {
            startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, s.text), "Condividi il testo"))
        }
        floating(list) { view.clearSelection() }
    }

    override fun onNote(n: Note?) {
        if (n == null) return finishMode()
        val list = ArrayList<Pair<String, () -> Unit>>()
        if (state.editable) {
            if (n.type != PDFAnnotation.TYPE_REDACT) list += (if (n.text.isEmpty()) "Commenta" else "Modifica testo") to {
                ui.ask(Engine.typeName(n.type), n.text, "Testo", InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE, 3, "Salva") { s ->
                    edit(false, { it.setText(n, s) })
                    null
                }
            }
            if (n.type != PDFAnnotation.TYPE_REDACT && n.type != PDFAnnotation.TYPE_STAMP) list += "Colore" to {
                val c = if (n.type == PDFAnnotation.TYPE_HIGHLIGHT) marks else inks
                ui.choose("Colore", c.map { it.second }, c.indexOfFirst { it.first == n.color }) { i -> edit(false, { it.setColor(n, c[i].first) }) }
            }
            list += "Elimina" to { edit(false, { it.delete(n) }) }
        }
        if (n.text.isNotEmpty()) list += "Copia testo" to { copy(n.text) }
        if (n.type == PDFAnnotation.TYPE_TEXT && n.text.isNotEmpty()) list += "Leggi" to { ui.message("Nota", n.text) }
        floating(list) { if (view.note != null) view.pick(null) }
    }

    private fun copy(s: String) {
        (getSystemService(CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Pergamena", s))
        if (Build.VERSION.SDK_INT < 33) ui.toast("Copiato")
    }

    private fun finishMode() {
        mode?.let {
            mode = null
            it.finish()
        }
    }

    private fun floating(items: List<Pair<String, () -> Unit>>, closed: () -> Unit) {
        finishMode()
        if (items.isEmpty()) return
        mode = view.startActionMode(object : ActionMode.Callback2() {
            override fun onCreateActionMode(m: ActionMode, menu: Menu): Boolean {
                items.forEachIndexed { i, (s, _) -> menu.add(0, i, i, s).setShowAsAction(MenuItem.SHOW_AS_ACTION_IF_ROOM) }
                return true
            }

            override fun onPrepareActionMode(m: ActionMode, menu: Menu) = false

            override fun onActionItemClicked(m: ActionMode, item: MenuItem): Boolean {
                val f = items[item.itemId].second
                m.finish()
                f()
                return true
            }

            override fun onDestroyActionMode(m: ActionMode) {
                if (mode === m) {
                    mode = null
                    closed()
                }
            }

            override fun onGetContentRect(m: ActionMode, v: View, out: Rect) = view.selectionBounds(out)
        }, ActionMode.TYPE_FLOATING)
    }

    // ---- tutti i comandi

    private fun goToPage() {
        val n = state.sizes.size
        if (n == 0) return
        ui.ask("Vai a pagina", "${view.page + 1}", "Da 1 a $n", InputType.TYPE_CLASS_NUMBER, ok = "Vai") { s ->
            val p = s.toIntOrNull()
            if (p == null || p !in 1..n) "Serve un numero da 1 a $n" else {
                view.goTo(p - 1, 0f, false)
                null
            }
        }
    }

    private fun colorsMenu() = PageView.COLOR_NAMES.let { l ->
        ui.choose("Colori delle pagine", l.map { it.second }, l.indexOfFirst { it.first == ui.prefs.pageColors }) {
            ui.prefs.pageColors = l[it].first
            view.colors = l[it].first
        }
    }

    private fun properties() = worker.run(Worker.INFO, { open?.info().orEmpty() }) { r ->
        val extra = listOf("Pagine" to "${state.sizes.size}", "Peso" to android.text.format.Formatter.formatFileSize(this, savedFile?.length() ?: 0),
            "Cifrato" to if (state.encrypted) "sì" else "no", "Firme" to "${state.signatures}")
        val all = listOf("Nome" to name) + r.getOrDefault(emptyList()).filter { it.second.isNotBlank() } + extra
        ui.message("Proprietà", all.joinToString("\n") { "${it.first}: ${it.second}" })
    }

    private fun allCommands(): List<Command> {
        val e = state.editable
        val list = ArrayList<Command>()
        fun c(group: String, name: String, icon: Int, on: Boolean = true, run: () -> Unit) {
            if (on) list += Command(name, icon, group = group, run = run)
        }
        c("Documento", "Salva", R.drawable.ic_save, e) { save() }
        c("Documento", "Salva con nome", R.drawable.ic_save_all, e) { view.flushInk(); saveAs() }
        c("Documento", "Condividi", R.drawable.ic_upload) { shareCopy() }
        c("Documento", "Stampa", R.drawable.ic_printer, e) { print() }
        c("Documento", "Proprietà", R.drawable.ic_info) { properties() }
        c("Leggere", "Lettura facile e voce", R.drawable.ic_volume_2) { easyReading() }
        c("Leggere", "Cerca nel testo", R.drawable.ic_search) { search("") }
        c("Leggere", "Vai a pagina", R.drawable.ic_hash) { goToPage() }
        c("Leggere", "Indice", R.drawable.ic_list) { panel(SidePanel.Tab.INDEX) }
        c("Leggere", "Colori delle pagine", R.drawable.ic_contrast) { colorsMenu() }
        c("Leggere", if (view.twoPages) "Una pagina per riga" else "Due pagine affiancate", R.drawable.ic_columns_2) {
            ui.prefs.layout = if (view.twoPages) "one" else "two"
            view.twoPages = !view.twoPages
        }
        c("Leggere", "Ingrandisci", R.drawable.ic_zoom_in) { view.zoomTo(view.zoom * 1.5f) }
        c("Leggere", "Riduci", R.drawable.ic_zoom_out) { view.zoomTo(view.zoom / 1.5f) }
        c("Modificare", "Annota", R.drawable.ic_pen_line, e) { annotate(true) }
        c("Modificare", "Elenco delle note", R.drawable.ic_message_square) { panel(SidePanel.Tab.NOTES) }
        c("Modificare", "Organizza le pagine", R.drawable.ic_layout_grid, e) { organize() }
        c("Modificare", "Inserisci un PDF in fondo", R.drawable.ic_file_plus_2, e) { insertFile(state.sizes.size) }
        c("Modificare", "Oscura le aree segnate", R.drawable.ic_eraser, e) { confirmRedact() }
        c("Sicurezza", "Verifica le firme", R.drawable.ic_shield_check, e) { panel(SidePanel.Tab.SIGNATURES) }
        c("Sicurezza", if (state.encrypted) "Togli la password" else "Proteggi con una password", if (state.encrypted) R.drawable.ic_lock_open else R.drawable.ic_lock, e) { protect() }
        c("Esportare", "Testo del documento", R.drawable.ic_file_type) { export("$stem.txt", "text/plain") { x, f -> f.writeText(x.plainText()) } }
        val p = view.page
        c("Esportare", "Questa pagina come immagine", R.drawable.ic_file_image) { export("$stem pagina ${p + 1}.png", "image/png") { x, f -> x.savePng(p, 200 / 72f, f) } }
        c("Esportare", "Copia più leggera", R.drawable.ic_minimize_2, e) { export("$stem leggero.pdf", Engine.PDF) { x, f -> x.saveClean(f, password) } }
        c("App", "Impostazioni", R.drawable.ic_settings) { settings(ui) { rebuild() } }
        return list
    }

    private fun commands() {
        if (state.sizes.isEmpty()) return
        lateinit var d: Dialog
        val all = allCommands()
        val rows = ui.vbox()
        fun fill(q: String) {
            rows.removeAllViews()
            val words = q.lowercase().split(' ').filter(String::isNotEmpty)
            val found = all.filter { c -> words.all { it in "${c.name} ${c.group}".lowercase() } }
            for ((g, l) in found.groupBy { it.group }) {
                rows.addView(ui.section(g))
                val columns = if (ui.wide) 2 else 1
                l.chunked(columns).forEach { pair ->
                    rows.addView(ui.hbox().apply {
                        for (c in pair) addView(ui.row(c.icon, c.name) { d.dismiss(); c.run() }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                        if (pair.size < columns) addView(View(context), LinearLayout.LayoutParams(0, 1, 1f))
                    })
                }
            }
            if (found.isEmpty()) rows.addView(ui.text("Nessun comando con queste parole", 15f, ui.p.muted).apply { setPadding(ui.dp(4), ui.dp(20), 0, ui.dp(20)) })
        }
        val filter = ui.field("", "Cerca un comando").apply {
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
                override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
                override fun afterTextChanged(s: Editable) = fill(s.toString())
            })
        }
        fill("")
        d = ui.sheet("Tutti i comandi", ui.vbox().apply {
            isFocusableInTouchMode = true
            addView(filter, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(rows)
        })
        sheet = d
    }

    // ---- tasti e ritorno

    override fun onKeyDown(code: Int, e: KeyEvent): Boolean {
        if (e.isCtrlPressed && state.sizes.isNotEmpty()) when (code) {
            KeyEvent.KEYCODE_S -> return true.also { if (e.isShiftPressed) saveAs() else if (state.dirty) save() }
            KeyEvent.KEYCODE_F -> return true.also { search("") }
            KeyEvent.KEYCODE_G -> return true.also { goToPage() }
            KeyEvent.KEYCODE_K -> return true.also { commands() }
            KeyEvent.KEYCODE_P -> return true.also { if (state.editable) print() }
            KeyEvent.KEYCODE_Z -> return true.also { if (e.isShiftPressed) redo() else undo() }
            KeyEvent.KEYCODE_Y -> return true.also { redo() }
        }
        return super.onKeyDown(code, e)
    }

    @Deprecated("Serve prima di Android 13")
    @Suppress("DEPRECATION")
    override fun onBackPressed() = back()

    private fun back(leave: Boolean = false) {
        when {
            mode != null -> finishMode().also { view.clearSelection(); view.pick(null) }
            overlay != null -> closeOverlay()
            !leave && search.visibility == View.VISIBLE -> closeSearch()
            !leave && annotating -> annotate(false)
            !leave && top.visibility != View.VISIBLE -> onTap()
            else -> leave()
        }
    }

    private fun leave() {
        view.flushInk()
        // Un tratto appena consegnato aggiorna lo stato solo dopo il passaggio dal thread del documento.
        worker.run(Worker.EDIT, { open?.dirty == true }) { r ->
            if (r.getOrDefault(false)) ui.confirm("Salvare le modifiche?", "«$name» ha modifiche non salvate.", "Salva", "Continua",
                other = "Non salvare" to { dropDraft(); finish() }) { save { finish() } }
            else {
                dropDraft()
                finish()
            }
        }
    }

    companion object {
        const val URI = "io.github.pergamena_pdf.uri"
        const val PATH = "io.github.pergamena_pdf.path"
        const val DRAFT = "io.github.pergamena_pdf.draft"
        const val NAME = "io.github.pergamena_pdf.name"
        const val PAGE = "io.github.pergamena_pdf.page"
        const val ACTION = "io.github.pergamena_pdf.action"
    }
}
