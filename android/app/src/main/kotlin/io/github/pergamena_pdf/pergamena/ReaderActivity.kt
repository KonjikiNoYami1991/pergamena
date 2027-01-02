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
    internal lateinit var ui: Ui
        private set
    override val worker = Worker("documento")
    private val checker = Worker("firme")
    override val engine get() = open
    override val thumbs = Thumbs(worker) { open }

    @Volatile
    private var open: Engine? = null
    override var state = DocState.EMPTY
        private set
    private var uri: Uri? = null
    /** Da dove viene il documento, anche quando non ci si può riscrivere sopra perché era chiuso in una busta .p7m. */
    private var source: Uri? = null
    private var envelope: Envelope? = null
    internal var name = t("Documento")
        private set
    internal var password: String? = null
        private set
    internal var file: File? = null
        private set
    /** L'ultima versione scritta: è quella di cui si verificano le firme. */
    internal var savedFile: File? = null
        private set
    private var draft: String? = null
    private var action: String? = null
    private var startPage = 0
    private var problem: Triple<String, String, (() -> Unit)?>? = null
    private var warned = false
    private var busy = false
    private var reports: Pair<File, List<SignatureReport>>? = null
    override var checkedOnline = false
        private set

    private lateinit var root: LinearLayout
    private lateinit var stage: FrameLayout
    private lateinit var top: LinearLayout
    private lateinit var body: LinearLayout
    private lateinit var desk: FrameLayout
    private lateinit var nav: LinearLayout
    private lateinit var toolbox: LinearLayout
    private lateinit var dockPlace: FrameLayout
    private lateinit var backChip: android.widget.Button
    private lateinit var search: LinearLayout
    private lateinit var searchField: EditText
    private lateinit var searchCount: TextView
    internal lateinit var view: PageView
        private set
    private lateinit var title: TextView
    private lateinit var place: TextView
    private lateinit var undoButton: ImageButton
    private lateinit var redoButton: ImageButton
    private lateinit var saveButton: ImageButton
    private lateinit var searchButton: ImageButton
    private lateinit var readButton: ImageButton
    private var panel: SidePanel? = null
    internal var sheet: Dialog? = null
    private var overlay: View? = null
    private var overlayName: String? = null
    private var mode: ActionMode? = null
    private var job = Job.READ
    private var picked = ""
    private var placing: Placing? = null
    internal var dock: Dock? = null
        private set
    private var erasing = false
    private var returnTo = -1
    internal var trimmed = false
        private set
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
        var picture: String? = null
        action = if (saved == null) i.getStringExtra(ACTION) else null
        startPage = saved?.getInt("page") ?: i.getIntExtra(PAGE, -1)
        // Più immagini condivise insieme diventano un solo documento, una pagina ciascuna.
        val many = if (i.action == Intent.ACTION_SEND_MULTIPLE) i.getParcelableArrayListExtra<Uri>(Intent.EXTRA_STREAM).orEmpty().take(200) else emptyList()
        val address = i.getStringExtra(URI)?.toUri() ?: i.data ?: if (i.action == Intent.ACTION_SEND) i.getParcelableExtra(Intent.EXTRA_STREAM) else many.firstOrNull()
        val asDraft = saved?.getString("draft") ?: i.getStringExtra(DRAFT)
        val ready = inside(asDraft) ?: inside(i.getStringExtra(PATH))
        name = i.getStringExtra(NAME) ?: address?.let { Files.name(contentResolver, it) } ?: name
        uri = address
        source = address
        if (asDraft != null && ready != null) draft = ready.path
        if (startPage < 0) startPage = ui.prefs.recents().firstOrNull { it.uri == address?.toString() }?.page ?: 0
        title.text = name
        show(t("Apro il documento…"))
        if (ready == null && address == null) return show(t("Nessun documento da aprire"))
        worker.run(Worker.EDIT, {
            // Si lavora sempre su una copia: l'originale cambia solo quando si salva.
            var f = if (ready != null) Files.newWorkFile(this, name).also { ready.copyTo(it) } else Files.copyIn(this, address!!, name)
            // Un'immagine diventa un PDF di una pagina: così si annota, si firma e se ne riconosce il testo. L'originale non cambia.
            if (many.size > 1 || Photos.isPicture(f)) {
                val parts = listOf(f) + many.drop(1).map { Files.copyIn(this, it, Files.name(contentResolver, it)) }
                val pdf = Files.newWorkFile(this, (if (many.size > 1) t("Immagini") else name.substringBeforeLast('.')) + ".pdf")
                Engine.merge(parts.map(Photos::usable), pdf)
                picture = pdf.name
                f = pdf
            }
            if (name.endsWith(".p7m", true) || name.endsWith(".p7s", true)) f to Verifier(Trust.list(this), Trust.systemRoots()).verify(f.readBytes()) else f to null
        }) { r ->
            r.onSuccess { (f, e) ->
                picture?.let {
                    // Il PDF nato dall'immagine è un documento nuovo: salvarlo chiede dove, e non tocca la foto.
                    name = it
                    uri = null
                    title.text = name
                }
                if (e == null) load(f, null) else unwrap(f, e)
            }.onFailure { show(t("Non riesco ad aprire il documento.\n{0}", it.readable())) }
        }
    }

    /** Un .p7m è una busta firmata: si mostra il documento che contiene, e le firme sono quelle della busta. */
    private fun unwrap(f: File, e: Envelope) {
        envelope = e
        uri = null
        val inside = e.content
        while (name.endsWith(".p7m", true) || name.endsWith(".p7s", true)) name = name.dropLast(4)
        title.text = name
        if (inside == null) return show(t("Questa busta contiene solo le firme, non il documento: quello è in un file a parte."), t("Vedi le firme")) { panel(SidePanel.Tab.SIGNATURES) }
        val out = File(f.parentFile, Files.safe(name))
        out.writeBytes(inside)
        val known = String(inside, 0, minOf(inside.size, 1024), Charsets.ISO_8859_1).contains("%PDF") || name.substringAfterLast('.').lowercase() in setOf("epub", "xps", "oxps", "cbz")
        if (known) return load(out, null)
        savedFile = out
        show(t("La busta contiene «{0}», che non è un documento da sfogliare.", name), t("Vedi le firme")) { panel(SidePanel.Tab.SIGNATURES) }
        stage.findViewWithTag<LinearLayout>("message")?.addView(ui.button(t("Salva il contenuto"), icon = R.drawable.ic_save) {
            create(Files.mime(name), name) { u ->
                worker.run(Worker.EDIT, { Files.copyOut(this, out, u) }) { r -> r.onSuccess { ui.toast(t("Salvato")) }.onFailure(::onError) }
            }
        }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = ui.dp(10) })
    }

    /** [fresh] vale per un documento appena prodotto, per esempio firmato: è aperto ma non ancora salvato da nessuna parte. */
    private fun load(f: File, pass: String?, fresh: Boolean = false, then: () -> Unit = {}) {
        file = f
        worker.run(Worker.EDIT, {
            val e = Engine.open(f, pass)
            val old = open
            if (old != null) e.follow(old.version)
            open = e
            old?.close()
            // Una bozza o un documento appena composto non sono ancora salvati da nessuna parte.
            if (fresh || draft != null || uri == null && envelope == null) e.markDraft()
            snap(e, null)
        }) { r ->
            r.onSuccess {
                password = pass
                savedFile = f
                reports = null
                show(null)
                val at = if (fresh) view.page else startPage
                update(it, false)
                view.goTo(at, 0f, false)
                if (!fresh) opened()
                then()
            }.onFailure {
                if (it is PasswordNeeded) askPassword(f, it.wrong) else show(t("Non riesco ad aprire il documento.\n{0}", it.readable()))
            }
        }
    }

    internal fun reload(f: File, then: () -> Unit) = load(f, password, true, then)

    private fun askPassword(f: File, wrong: Boolean) {
        show(t("Il documento è protetto da una password."), t("Scrivi la password")) { askPassword(f, false) }
        ui.ask(t("Documento protetto"), "", t("Password"), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD, ok = t("Apri"),
            note = if (wrong) t("La password non è giusta. Riprova.") else t("Scrivi la password per aprirlo.")) {
            load(f, it)
            null
        }
    }

    private fun opened() {
        remember()
        if (state.xfa) ui.message(t("Modulo particolare"), t("Questo documento usa un modulo XFA, che si vede solo con Adobe Acrobat. Qui appare la pagina di riserva."))
        when (action) {
            "signatures" -> panel(SidePanel.Tab.SIGNATURES)
            "organize" -> organize()
            "protect" -> protect()
            "read" -> easyReading()
            "sign" -> work(Job.SIGN)
            "edit" -> work(Job.EDIT)
            "ocr" -> readScans(true)
            null -> Unit
            else -> commands().firstOrNull { it.name == action }?.run?.invoke() ?: ui.toast(t("Questo strumento non si può usare con questo documento"))
        }
        action = null
        if (state.signatures > 0 || envelope != null) invalidatePanel()
        if (ui.prefs.trim) trim(true)
    }

    private fun remember() {
        val u = source ?: return
        if (state.sizes.isEmpty()) return
        ui.prefs.addRecent(Recent(u.toString(), if (envelope == null) name else "$name.p7m", view.page, state.sizes.size))
        // La copertina dei documenti protetti non si conserva: si vedrebbe senza password.
        val f = Covers.file(this, u.toString())
        if (state.encrypted) return f.delete().let { }
        worker.run(Worker.IDLE, { open?.let { Covers.write(it, f) } }) { }
    }

    /** Copre le pagine con un messaggio finché il documento non è pronto. */
    private fun show(message: String?, verb: String = "", retry: (() -> Unit)? = null) {
        problem = message?.let { Triple(it, verb, retry) }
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
            if (retry != null) addView(ui.button(verb, true, click = retry), LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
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
        val task = job
        view.flushInk()
        closeDock(true)
        closeOverlay()
        mode?.finish()
        ui.reload()
        build()
        title.text = name
        if (message != null) show(message.first, message.second, message.third)
        if (state.sizes.isNotEmpty()) {
            update(state, false)
            view.goTo(page, 0f, false)
        }
        if (query != null) search(query)
        if (trimmed) trim(true)
        job = Job.READ
        if (task != Job.READ && message == null) work(task)
        when (over) {
            "organize" -> organize()
            "read" -> easyReading()
        }
    }

    // ---- struttura della schermata

    private fun build() {
        awake(ui)
        val wide = ui.wide
        root = ui.vbox().apply { setBackgroundColor(ui.p.surface) }
        view = PageView(this, ui, this).apply {
            colors = ui.prefs.pageColors
            twoPages = when (ui.prefs.layout) {
                "one" -> false
                "two" -> true
                else -> wide && resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE && resources.configuration.screenWidthDp >= 1000
            }
            // Quando la tastiera restringe la pagina, ciò che si sta scrivendo deve restare in vista.
            addOnLayoutChangeListener { _, _, t, _, b, _, ot, _, ob -> if (b - t < ob - ot) target?.let { post { reveal(it.page, it.box) } } }
        }
        title = ui.text(name, 16.5f, weight = 600).apply {
            maxLines = 1
            ellipsize = android.text.TextUtils.TruncateAt.MIDDLE
        }
        place = ui.text("", 13f, ui.p.muted).apply {
            maxLines = 1
            ellipsize = android.text.TextUtils.TruncateAt.END
        }
        undoButton = ui.iconButton(R.drawable.ic_undo_2, t("Annulla l'ultima modifica")) { undo() }
        redoButton = ui.iconButton(R.drawable.ic_redo_2, t("Ripeti la modifica")) { redo() }
        saveButton = ui.iconButton(R.drawable.ic_save, t("Salva"), ui.p.accent) { save() }
        searchButton = ui.iconButton(R.drawable.ic_search, t("Cerca nel testo")) { search("") }
        readButton = ui.iconButton(R.drawable.ic_book_open, t("Lettura facile")) { easyReading() }
        top = ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(ui.dp(4), ui.dp(4), ui.dp(4), ui.dp(4))
            addView(ui.iconButton(R.drawable.ic_arrow_left, t("Chiudi il documento")) { back(true) })
            addView(ui.vbox().apply {
                setPadding(ui.dp(8), ui.dp(4), ui.dp(8), ui.dp(4))
                background = ui.touch(0, 12)
                isFocusable = true
                minimumHeight = ui.dp(48)
                gravity = Gravity.CENTER_VERTICAL
                setOnClickListener { goToPage() }
                ui.role(this, "android.widget.Button")
                add(title, place)
            }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            add(undoButton, redoButton, searchButton, readButton, saveButton)
        }
        search = searchBar()
        toolbox = ui.vbox().apply {
            setBackgroundColor(ui.p.surface)
            visibility = View.GONE
        }
        dockPlace = FrameLayout(this).apply { visibility = View.GONE }
        backChip = ui.button("", icon = R.drawable.ic_undo_2) { goBack() }.apply {
            visibility = View.GONE
            elevation = ui.dpf(4f)
        }
        desk = FrameLayout(this).apply {
            addView(view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            addView(backChip, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply { bottomMargin = ui.dp(16) })
        }
        nav = if (wide) ui.vbox(4) else ui.hbox().apply { setPadding(ui.dp(4), ui.dp(2), ui.dp(4), ui.dp(2)) }
        root.add(top, search, ui.line())
        body = ui.hbox()
        panel = null
        val column = ui.vbox()
        if (wide) {
            body.addView(ui.scroll(nav), LinearLayout.LayoutParams(ui.dp(92), MATCH_PARENT))
            body.addView(View(this).apply { setBackgroundColor(ui.p.border) }, LinearLayout.LayoutParams(maxOf(1, ui.dp(1)), MATCH_PARENT))
            panel = SidePanel(ui, this).also { it.visibility = if (ui.prefs.sidePanel) View.VISIBLE else View.GONE }
            body.addView(panel, LinearLayout.LayoutParams(ui.dp(300), MATCH_PARENT))
            column.addView(toolbox)
        }
        column.addView(desk, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        if (!wide) column.addView(toolbox)
        column.addView(dockPlace)
        body.addView(column, LinearLayout.LayoutParams(0, MATCH_PARENT, 1f))
        root.addView(body, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        if (!wide) root.add(ui.line(), nav)
        stage = FrameLayout(this).apply { addView(root, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT)) }
        stage.setBackgroundColor(ui.p.surface)
        setContentView(stage)
        ui.window({ l, t, r, b -> stage.setPadding(l, t, r, b) }, stage)
        chooser()
        buttons()
    }

    /** I lavori che si possono fare sul documento: in basso sui telefoni, di lato sui tablet, sempre nello stesso ordine. */
    private fun chooser() {
        nav.removeAllViews()
        fun item(icon: Int, label: String, name: String, on: Boolean = false, run: () -> Unit) = nav.addView(ui.tile(icon, label, name, true, run).apply { isSelected = on },
            if (ui.wide) LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { setMargins(0, ui.dp(4), 0, ui.dp(4)) } else LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        fun task(j: Job, icon: Int, label: String, name: String) = item(icon, label, name, job == j) { work(if (job == j) Job.READ else j) }
        if (state.editable || state.sizes.isEmpty()) {
            task(Job.ANNOTATE, R.drawable.ic_highlighter, t("Annota"), t("Annota"))
            task(Job.SIGN, R.drawable.ic_signature, t("Firma"), t("Compila e firma"))
            task(Job.EDIT, R.drawable.ic_text_cursor_input, t("Modifica"), t("Modifica testo e immagini"))
        }
        item(R.drawable.ic_files, t("Pagine"), t("Pagine, indice, note e firme"), ui.wide && panel?.visibility == View.VISIBLE) { if (ui.wide) togglePanel() else panel(SidePanel.Tab.PAGES) }
        item(R.drawable.ic_layout_grid, t("Strumenti"), t("Tutti gli strumenti")) { toolSheet() }
    }

    private fun buttons() {
        val e = state.editable
        fun show(v: View, on: Boolean) { v.visibility = if (on) View.VISIBLE else View.GONE }
        show(undoButton, e && (state.canUndo || ui.wide))
        undoButton.isEnabled = state.canUndo
        show(redoButton, e && (state.canRedo || ui.wide))
        redoButton.isEnabled = state.canRedo
        show(saveButton, e && state.dirty)
        // Sui telefoni, mentre si lavora, lo spazio in alto serve ad annullare, ripetere e salvare.
        show(searchButton, ui.wide || job == Job.READ)
        show(readButton, ui.wide || job == Job.READ && !(state.canUndo && state.canRedo))
        if (state.sizes.isNotEmpty()) place.text = t("Pagina {0} di {1}", view.page + 1, state.sizes.size) + if (state.dirty) t(" · da salvare") else ""
    }

    private fun snap(e: Engine, sizes: List<Pair<Float, Float>>?) = DocState(
        sizes ?: (0 until e.pageCount).map(e::size), e.version, e.dirty, e.canUndo, e.canRedo, e.editable, e.signatures, e.encrypted, e.hasXfa,
    )

    private fun update(s: DocState, keep: Boolean = true) {
        val pages = s.sizes != state.sizes
        state = s
        view.setDocument(s.sizes, s.version, keep)
        buttons()
        if (pages) chooser()
        if (pages && trimmed) trim(true)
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

    internal fun <T> edit(structure: Boolean, block: (Engine) -> T, done: (T) -> Unit = {}) {
        if (!state.editable) return ui.toast(t("Questo documento si può solo leggere. Per modificarlo apri Strumenti e scegli «Salva come PDF»."))
        if (state.signatures > 0 && !warned) {
            return ui.confirm(t("Il documento è firmato"), t("Le modifiche si aggiungono in fondo e la firma resta, ma chi la verifica vedrà che il documento ") +
                t("è cambiato dopo. Se ti serve intatto, salva con un altro nome."), t("Modifica lo stesso")) {
                warned = true
                edit(structure, block, done)
            }
        }
        val sizes = if (structure) null else state.sizes
        worker.run(Worker.EDIT, {
            val e = open ?: throw IllegalStateException(t("Documento chiuso"))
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
        if (!isFinishing) ui.message(t("Qualcosa non ha funzionato"), e.readable())
    }

    override fun undo() {
        if (dock != null) closeDock(false) else edit(true, { it.undo() })
    }

    private fun redo() = edit(true, { it.redo() })

    // ---- salvataggio

    internal fun save(then: () -> Unit = {}) {
        closeDock(true)
        view.flushInk()
        if (busy) return
        // Quando ci sono aree segnate ma non oscurate il testo sotto è ancora leggibile: meglio chiedere.
        worker.run(Worker.EDIT, { open?.pendingRedactions() ?: 0 }) { r ->
            val n = r.getOrDefault(0)
            if (n == 0) write(then) else ui.confirm(t("Aree non ancora oscurate"),
                (if (n == 1) t("C'è un'area segnata") else t("Ci sono {0} aree segnate", n)) + t(", ma il contenuto sotto è ancora leggibile."), t("Oscura e salva"),
                other = t("Salva così") to { write(then) }) { redact { write(then) } }
        }
    }

    private fun write(then: () -> Unit) {
        val u = uri ?: return saveAs(then)
        busy = true
        worker.run(Worker.EDIT, {
            val e = open ?: throw IllegalStateException(t("Documento chiuso"))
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
                    ui.toast(t("Salvato"))
                    then()
                } else {
                    ui.confirm(t("Qui non si può scrivere"), t("La posizione del documento non accetta modifiche. Scegli dove salvarne una copia."), t("Scegli dove")) { saveAs(then) }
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

    internal fun saveAs(then: () -> Unit = {}) = create(Engine.PDF.takeIf { state.editable } ?: Files.mime(name), name) { u ->
        contentResolver.runCatching { takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION) }
        worker.run(Worker.EDIT, {
            val e = open ?: throw IllegalStateException(t("Documento chiuso"))
            val out = File(file!!.parentFile, "copia-${System.nanoTime()}.pdf")
            e.save(out, password)
            Files.copyOut(this, out, u)
            e.markSaved()
            Triple(snap(e, state.sizes), out, Files.name(contentResolver, u))
        }) { r ->
            r.onSuccess { (s, out, n) ->
                uri = u
                source = u
                envelope = null
                name = n
                title.text = n
                saved(out)
                update(s)
                ui.toast(t("Salvato come {0}", n))
                then()
            }.onFailure(::onError)
        }
    }

    /** Prepara un file e lo scrive dove sceglie la persona, senza cambiare il documento aperto. */
    internal fun export(suggested: String, mime: String, make: (Engine, File) -> Unit) = create(mime, suggested) { u ->
        val wait = ui.progress(t("Preparo il file"), null)
        worker.run(Worker.EDIT, {
            val out = File(file!!.parentFile, "esporta-${System.nanoTime()}")
            try {
                make(open!!, out)
                Files.copyOut(this, out, u)
            } finally {
                out.delete()
            }
        }) { r ->
            wait.close()
            r.onSuccess { ui.toast(t("Fatto")) }.onFailure(::onError)
        }
    }

    @Suppress("DEPRECATION")
    internal fun create(mime: String, suggested: String, done: (Uri) -> Unit) =
        launch(Intent(Intent.ACTION_CREATE_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(mime).putExtra(Intent.EXTRA_TITLE, suggested)) { d ->
            d.data?.let(done)
        }

    @Suppress("DEPRECATION")
    internal fun launch(i: Intent, done: (Intent) -> Unit) {
        waiting = done
        try {
            startActivityForResult(i, 1)
        } catch (_: ActivityNotFoundException) {
            waiting = null
            ui.message(t("Scelta dei file non disponibile"), t("Su questo dispositivo manca l'app che permette di scegliere i file."))
        }
    }

    @Deprecated("Senza AndroidX è l'unica strada")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        val f = waiting
        waiting = null
        if (result == RESULT_OK && data != null) f?.invoke(data)
    }

    internal val stem get() = name.substringBeforeLast('.')

    internal fun shareCopy() {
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

    internal fun print() {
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

    internal fun protect() {
        if (!state.editable) return ui.toast(t("Si possono proteggere solo i PDF"))
        if (state.encrypted) return ui.confirm(t("Togliere la password?"), t("Salvo una copia che si apre senza password. Il documento di partenza resta com'è."), t("Salva la copia")) {
            export(t("{0} senza password.pdf", stem), Engine.PDF) { e, f -> e.saveProtected(f, "", "", true, true, true) }
        }
        lateinit var d: Dialog
        val type = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        val a = ui.field("", t("Password per aprire"), type)
        val b = ui.field("", t("Ripeti la password"), type)
        val print = ui.check(t("Permetti di stampare"), true)
        val copy = ui.check(t("Permetti di copiare il testo"), true)
        val edit = ui.check(t("Permetti di modificare"), true)
        val error = ui.text("", 14f, ui.p.bad).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
        val box = ui.vbox().apply {
            addView(ui.text(t("Salvo una copia cifrata con AES-256. Se perdi la password non si può recuperare."), 15f, ui.p.muted))
            addView(a, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(12) })
            addView(b, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(8) })
            add(print, copy, edit)
            addView(ui.text(t("I tre permessi sono una richiesta: molti programmi la rispettano, non tutti."), 13.5f, ui.p.muted))
            addView(error)
        }
        d = ui.sheet(t("Proteggi con una password"), box, listOf(ui.button(t("Salva la copia"), true, R.drawable.ic_lock) {
            val p = a.text.toString()
            error.text = when {
                p.isEmpty() -> t("Scrivi una password")
                p != b.text.toString() -> t("Le due password sono diverse")
                else -> Engine.checkPassword(p).orEmpty()
            }
            if (error.text.isEmpty()) {
                val (x, y, z) = Triple(print.isChecked, copy.isChecked, edit.isChecked)
                d.dismiss()
                // La password dei permessi è casuale: con quella di apertura chiunque potrebbe toglierli.
                export(t("{0} protetto.pdf", stem), Engine.PDF) { e, f -> e.saveProtected(f, p, UUID.randomUUID().toString(), x, y, z) }
            }
        }))
    }

    private fun redact(then: () -> Unit = {}) = edit(false, { it.applyRedactions() }) { n ->
        if (n == 0) ui.toast(t("Non ci sono aree segnate")) else {
            ui.toast(if (n == 1) t("Un'area oscurata") else t("{0} aree oscurate", n))
            then()
        }
    }

    internal fun confirmRedact() = ui.confirm(t("Oscurare le aree segnate?"),
        t("Testo, immagini e disegni sotto le aree vengono tolti davvero e, dopo il salvataggio, non si recuperano. Se il documento è firmato, la firma non sarà più valida."),
        t("Oscura")) { redact() }

    // ---- pannello, organizzatore, lettura

    internal fun togglePanel() {
        val p = panel ?: return
        val on = p.visibility != View.VISIBLE
        p.visibility = if (on) View.VISIBLE else View.GONE
        ui.prefs.sidePanel = on
        chooser()
        if (on && state.sizes.isNotEmpty()) p.refresh()
    }

    internal fun panel(t: SidePanel.Tab) {
        if (state.sizes.isEmpty() && envelope == null) return
        panel?.let {
            if (it.visibility != View.VISIBLE) togglePanel()
            return it.show(t)
        }
        val p = SidePanel(ui, this)
        val h = (resources.displayMetrics.heightPixels * .66f).toInt()
        sheet?.dismiss()
        sheet = ui.sheet(t("Documento"), FrameLayout(this).apply { addView(p, FrameLayout.LayoutParams(MATCH_PARENT, h)) }, scrolls = false)
        p.show(t)
    }

    override val currentPage get() = view.page

    override fun jump(page: Int, y: Float) {
        sheet?.dismiss()
        leaving(page)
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

    override fun checkSignatures(online: Boolean, done: (Result<List<SignatureReport>>) -> Unit) {
        val f = savedFile ?: file ?: return
        val again = online && !checkedOnline
        if (!again) {
            reports?.takeIf { it.first == f }?.let { return done(Result.success(it.second)) }
            envelope?.takeIf { !ui.prefs.revocation }?.let { return done(Result.success(it.signatures)) }
        }
        if (state.signatures == 0 && envelope == null) return done(Result.success(emptyList()))
        val pass = password
        val net = online || ui.prefs.revocation
        val busta = envelope != null
        checker.run(Worker.VIEW, {
            val v = Verifier(Trust.list(this), Trust.systemRoots(), password = pass, online = if (net) Revocation() else null)
            if (busta) v.verify(sealed(f)).signatures else v.verify(f, pass)
        }) { r ->
            r.getOrNull()?.let {
                reports = f to it
                checkedOnline = net
            }
            done(r)
        }
    }

    private fun sealed(f: File): ByteArray = f.parentFile!!.listFiles().orEmpty().first { it.name.endsWith(".p7m", true) || it.name.endsWith(".p7s", true) }.readBytes()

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

    override fun bookmark(block: (Engine) -> Unit) = edit(true, block) { panel?.refresh() }

    override fun organize() {
        if (!state.editable) return ui.toast(t("Si possono organizzare solo i PDF"))
        sheet?.dismiss()
        view.flushInk()
        over(Organizer(ui, this), "organize")
    }

    override fun extract(pages: List<Int>) = export(t("{0} pagine scelte.pdf", stem), Engine.PDF) { e, f -> e.extract(pages, f) }

    @Suppress("DEPRECATION")
    override fun insertFile(at: Int) = launch(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType(Engine.PDF)) { d ->
        val u = d.data ?: return@launch
        edit(true, { e ->
            val f = Files.copyIn(this, u, "inserito.pdf")
            try {
                e.insertFile(at, f)
            } catch (_: PasswordNeeded) {
                throw IllegalArgumentException(t("Il documento da inserire è protetto da una password. Toglila prima di unirlo."))
            } finally {
                f.parentFile?.deleteRecursively()
            }
        }) { n -> ui.toast(if (n == 1) t("Una pagina inserita") else t("{0} pagine inserite", n)) }
    }

    internal fun easyReading() {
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
        searchField = ui.field("", t("Cerca nel documento")).apply {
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
        add(searchCount, ui.iconButton(R.drawable.ic_chevron_up, t("Risultato precedente")) { hit(-1) },
            ui.iconButton(R.drawable.ic_chevron_down, t("Risultato successivo")) { hit(1) },
            ui.iconButton(R.drawable.ic_x, t("Chiudi la ricerca")) { closeSearch() })
    }

    internal fun search(s: String) {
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
        searchCount.text = if (view.hits.isEmpty()) t("Nessuno") else t("{0} di {1}", view.currentHit + 1, view.hits.size) + if (more) "…" else ""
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

    // ---- annotare, modificare, compilare

    private enum class Job { READ, ANNOTATE, EDIT, SIGN }

    /** Che cosa lasciare dove si tocca. [again] tiene lo strumento in mano dopo il primo tocco. */
    internal class Placing(val key: String, val hint: String, val again: Boolean, val run: (Int, Float, Float) -> Unit)

    private class Brush(val key: String, val icon: Int, val label: String, val name: String, val pick: () -> Unit)

    private val Tool.markup get() = this == Tool.HIGHLIGHT || this == Tool.UNDERLINE || this == Tool.STRIKE

    private fun work(j: Job) {
        if (j != Job.READ && !state.editable) return ui.toast(t("Questo documento si può solo leggere. Per modificarlo apri Strumenti e scegli «Salva come PDF»."))
        closeDock(true)
        finishMode()
        job = j
        placing = null
        if (top.visibility != View.VISIBLE) onTap()
        when (j) {
            Job.READ -> {
                view.tool = Tool.READ
                toolbox.visibility = View.GONE
            }
            Job.ANNOTATE -> take(Tool.HIGHLIGHT, Tool.HIGHLIGHT.name)
            Job.EDIT -> take(Tool.EDIT, Tool.EDIT.name)
            Job.SIGN -> take(Tool.READ, Tool.READ.name)
        }
        chooser()
        buttons()
    }

    private fun take(t: Tool, key: String = t.name, p: Placing? = null) {
        closeDock(true)
        finishMode()
        view.inkColor = ui.prefs.inkColor
        view.inkWidth = ui.prefs.inkWidth.toFloat()
        view.tool = t
        placing = p
        picked = key
        strips()
    }

    /** Prende in mano qualcosa da appoggiare con un tocco sulla pagina. */
    internal fun hold(p: Placing) {
        if (job == Job.READ) {
            job = Job.SIGN
            chooser()
            buttons()
        }
        take(Tool.PLACE, p.key, p)
    }

    private fun brushes(): List<Brush> {
        fun t(t: Tool, icon: Int, label: String, name: String) = Brush(t.name, icon, label, name) { take(t) }
        return when (job) {
            Job.READ -> emptyList()
            Job.ANNOTATE -> listOf(
                t(Tool.READ, R.drawable.ic_hand, t("Scorri"), t("Scorri e scegli")), t(Tool.HIGHLIGHT, R.drawable.ic_highlighter, t("Evidenzia"), t("Evidenzia")),
                t(Tool.INK, R.drawable.ic_pencil, t("Penna"), t("Disegna a mano libera")), t(Tool.ERASER, R.drawable.ic_eraser, t("Gomma"), t("Gomma")),
                t(Tool.TEXT, R.drawable.ic_type, t("Testo"), t("Scrivi sulla pagina")), t(Tool.NOTE, R.drawable.ic_sticky_note, t("Nota"), t("Aggiungi una nota")),
                t(Tool.UNDERLINE, R.drawable.ic_underline, t("Sottolinea"), t("Sottolinea")), t(Tool.STRIKE, R.drawable.ic_strikethrough, t("Barra"), t("Barra il testo")),
                t(Tool.RECT, R.drawable.ic_square, t("Rettangolo"), t("Rettangolo")), t(Tool.ELLIPSE, R.drawable.ic_circle, t("Ellisse"), t("Ellisse")),
                t(Tool.LINE, R.drawable.ic_minus, t("Linea"), t("Linea")), t(Tool.ARROW, R.drawable.ic_arrow_up_right, t("Freccia"), t("Freccia")))
            Job.EDIT -> listOf(
                t(Tool.EDIT, R.drawable.ic_text_cursor_input, t("Cambia"), t("Cambia testo e immagini")),
                Brush("testo", R.drawable.ic_type, t("Testo nuovo"), t("Aggiungi testo")) {
                    hold(Placing("testo", t("Tocca il punto dove scrivere."), false) { p, x, y -> newText(p, x, y) })
                },
                Brush("immagine", R.drawable.ic_image_plus, t("Immagine"), t("Aggiungi un'immagine")) { newPicture() },
                t(Tool.REDACT, R.drawable.ic_scan_line, t("Oscura"), t("Segna da oscurare")))
            Job.SIGN -> signBrushes().map { (key, icon, label, name, run) -> Brush(key, icon, label, name, run) }.let {
                listOf(t(Tool.READ, R.drawable.ic_hand, t("Scorri"), t("Scorri e scegli"))) + it
            }
        }
    }

    private fun strips() {
        val old = (toolbox.getChildAt(0) as? android.widget.HorizontalScrollView)?.scrollX ?: 0
        toolbox.removeAllViews()
        toolbox.visibility = if (dock != null && !ui.wide) View.GONE else View.VISIBLE
        val row = ui.hbox().apply { setPadding(ui.dp(4), ui.dp(4), ui.dp(4), 0) }
        for (b in brushes()) row.addView(ui.tile(b.icon, b.label, b.name, click = b.pick).apply { isSelected = b.key == picked })
        val strip = ui.strip(row)
        val options = options()
        if (!ui.wide) toolbox.addView(ui.line())
        toolbox.addView(strip, if (ui.wide) 0 else 1)
        if (options != null) toolbox.addView(options)
        if (ui.wide) toolbox.addView(ui.line())
        strip.post {
            strip.scrollTo(old, 0)
            val v = (0 until row.childCount).map(row::getChildAt).firstOrNull { it.isSelected } ?: return@post
            if (v.right > strip.scrollX + strip.width || v.left < strip.scrollX) strip.scrollTo(v.left - ui.dp(48), 0)
        }
    }

    /** Colori, spessore e spiegazioni dello strumento in mano. */
    private fun options(): View? {
        val t = view.tool
        val row = ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            minimumHeight = ui.dp(48)
            setPadding(ui.dp(8), 0, ui.dp(8), ui.dp(2))
        }
        fun hint(s: String) = row.addView(ui.text(s, 14f, ui.p.muted).apply {
            setPadding(ui.dp(8), ui.dp(4), ui.dp(8), ui.dp(8))
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
        val p = placing
        when {
            job == Job.SIGN -> {
                if (p == null) {
                    hint(t("Scegli che cosa mettere, poi tocca la pagina. I campi del modulo si toccano e si compilano."))
                    return row
                }
                row.addView(ui.colors(SIGN_COLORS, ui.prefs.signColor) { ui.prefs.signColor = it })
                hint(p.hint)
                return row
            }
            p != null -> hint(p.hint)
            t == Tool.EDIT -> hint(t("Tocca un testo o un'immagine per cambiarli."))
            t == Tool.REDACT -> {
                row.addView(ui.button(t("Oscura le aree segnate"), icon = R.drawable.ic_check) { confirmRedact() })
                hint(t("Trascina sopra ciò che non si deve leggere."))
            }
            t == Tool.READ -> return null
            t == Tool.ERASER -> hint(t("Passa sopra le tue annotazioni per cancellarle."))
            else -> {
                val list = if (t.markup) MARKS else INKS
                row.addView(ui.colors(list, if (t.markup) ui.prefs.markColor else ui.prefs.inkColor) {
                    if (t.markup) ui.prefs.markColor = it else ui.prefs.inkColor = it
                    view.flushInk()
                    view.inkColor = ui.prefs.inkColor
                })
                if (!t.markup && t != Tool.TEXT && t != Tool.NOTE) {
                    val names = listOf(t("sottile"), t("medio"), t("spesso"), t("molto spesso"))
                    val w = listOf(1, 2, 4, 8)
                    row.addView(View(this).apply { setBackgroundColor(ui.p.border) }.lp(ui.dp(1), ui.dp(28)) { setMargins(ui.dp(6), 0, ui.dp(6), 0) })
                    row.addView(ui.stepper(t("Tratto"), w.indexOf(ui.prefs.inkWidth).coerceAtLeast(0), 0..3, 1, { names[it] }) {
                        ui.prefs.inkWidth = w[it]
                        view.flushInk()
                        view.inkWidth = w[it].toFloat()
                    }.apply { (getChildAt(0).layoutParams as LinearLayout.LayoutParams).apply { width = WRAP_CONTENT; weight = 0f } })
                }
                return ui.strip(row)
            }
        }
        return row
    }

    // ---- la barra di ciò che si sta cambiando

    internal fun openDock(d: Dock, t: Target?) {
        closeDock(true)
        finishMode()
        dock = d
        dockPlace.removeAllViews()
        dockPlace.addView(d.bar)
        dockPlace.visibility = View.VISIBLE
        if (!ui.wide) {
            nav.visibility = View.GONE
            toolbox.visibility = View.GONE
        }
        if (Build.VERSION.SDK_INT >= 28) d.bar.accessibilityPaneTitle = t("Modifica in corso")
        if (t != null) {
            view.target = t
            view.post { view.reveal(t.page, t.box) }
        }
    }

    internal fun closeDock(keep: Boolean) {
        val d = dock ?: return
        dock = null
        if (keep) d.done() else d.cancel()
        dockPlace.removeAllViews()
        dockPlace.visibility = View.GONE
        nav.visibility = View.VISIBLE
        if (job != Job.READ) toolbox.visibility = View.VISIBLE
        view.target = null
        hideKeyboard()
    }

    private fun keyboard(v: View) {
        v.requestFocus()
        v.post { (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).showSoftInput(v, 0) }
    }

    private fun newText(p: Int, x: Float, y: Float) {
        // Il dito indica la metà della riga, non il suo bordo alto.
        val d = TextDock(this, ui, p, null, x, maxOf(0f, y - ui.prefs.textSize * .7f))
        take(Tool.EDIT)
        openDock(d, null)
        keyboard(d.field)
    }

    private fun newPicture() = pickImage { f ->
        val p = view.page
        val (w, h) = state.sizes[p]
        take(Tool.EDIT)
        edit(false, { e ->
            val (iw, ih) = imageSize(f)
            val to = PictureDock.fit(Box(w * .2f, h * .25f, w * .8f, h * .75f), iw.toFloat() / ih)
            e.addPicture(p, f, to)
            f.delete()
            e.pictures(p).minByOrNull { Math.abs(it.box.x0 - to.x0) + Math.abs(it.box.y0 - to.y0) + Math.abs(it.box.x1 - to.x1) }
        }) { pic -> if (pic != null) openDock(PictureDock(this, ui, pic, true), Target(p, pic.box, true, true)) }
    }

    @Suppress("DEPRECATION")
    internal fun pickImage(done: (File) -> Unit) = launch(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("image/*")) { d ->
        val u = d.data ?: return@launch
        worker.run(Worker.EDIT, { Photos.usable(Files.copyIn(this, u, "immagine")) }) { r -> r.onSuccess(done).onFailure(::onError) }
    }

    // ---- ciò che arriva dalla pagina

    override fun onPage(page: Int) {
        if (!::view.isInitialized) return
        buttons()
        panel?.follow(page)
    }

    override fun onTap() {
        if (job != Job.READ) return
        val v = if (top.visibility == View.VISIBLE) View.GONE else View.VISIBLE
        top.visibility = v
        if (!ui.wide) nav.visibility = v
    }

    override fun onLink(l: PageLink) {
        if (l.page < 0) return openLink(ui, l.uri)
        leaving(l.page)
        view.goTo(l.page, l.y)
    }

    override fun onField(f: Field) {
        if (f.type == PDFWidget.TYPE_SIGNATURE) return worker.run(Worker.INFO, { open?.emptySignature(f) }) { r ->
            val empty = r.getOrNull()
            if (empty == null) panel(SidePanel.Tab.SIGNATURES) else signDigitally(empty)
        }
        if (f.readOnly) return ui.toast(t("Questo campo non si può cambiare"))
        val label = f.label.ifEmpty { t("Compila il campo") }
        when (f.type) {
            PDFWidget.TYPE_CHECKBOX, PDFWidget.TYPE_RADIOBUTTON -> edit(false, { it.toggle(f) })
            PDFWidget.TYPE_COMBOBOX, PDFWidget.TYPE_LISTBOX -> ui.choose(label, f.options, f.options.indexOf(f.value)) { i -> edit(false, { it.fill(f, f.options[i]) }) }
            PDFWidget.TYPE_TEXT -> {
                val type = InputType.TYPE_CLASS_TEXT or when {
                    f.password -> InputType.TYPE_TEXT_VARIATION_PASSWORD
                    f.multiline -> InputType.TYPE_TEXT_FLAG_MULTI_LINE
                    else -> 0
                }
                ui.ask(label, f.value, t("Testo"), type, if (f.multiline) 4 else 1, t("Scrivi")) { s ->
                    if (f.maxLength in 1 until s.length) t("Al massimo {0} caratteri", f.maxLength) else {
                        edit(false, { it.fill(f, s) })
                        null
                    }
                }
            }
        }
    }

    override fun onPlace(page: Int, x: Float, y: Float) {
        (dock as? FrameDock)?.let { return it.moveTo(page, x, y) }
        // Toccare qualcosa che c'è già serve a sceglierlo, non a metterci sopra un'altra cosa.
        val slack = 2f
        view.info(page)?.fields?.lastOrNull { job == Job.SIGN && it.box.contains(x, y, slack) }?.let { return onField(it) }
        view.info(page)?.notes?.lastOrNull { it.movable && it.box.contains(x, y, slack) }?.let { return view.pick(it) }
        placing?.let {
            if (!it.again) take(Tool.READ)
            return it.run(page, x, y)
        }
        val note = view.tool == Tool.NOTE
        val c = ui.prefs.inkColor
        ui.ask(if (note) t("Nuova nota") else t("Scrivi sulla pagina"), "", t("Testo"), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or
            InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, 3, t("Aggiungi")) { s ->
            if (s.isBlank()) t("Scrivi qualcosa") else {
                put(page) { if (note) it.stickyNote(page, x, y, s, c) else it.textBox(page, x, y, s, c, ui.prefs.textSize.toFloat()) }
                null
            }
        }
    }

    /** Aggiunge qualcosa alla pagina e lo lascia scelto, con le maniglie pronte per sistemarlo. */
    internal fun put(page: Int, block: (Engine) -> Unit) = edit(false, { e ->
        block(e)
        e.notes(page).lastOrNull()
    }) { n -> if (n != null && n.movable) view.pick(n) }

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

    override fun onFrame(t: Target, to: Box) {
        dock?.let { return it.frame(t, to) }
        val n = view.note ?: return
        if (n.type == PDFAnnotation.TYPE_STAMP && n.text in Symbol.entries.map { it.label }) ui.prefs.symbolSize = to.height.toInt().coerceIn(6, 60)
        edit(false, { e ->
            e.place(n, to)
            e.notes(n.page).firstOrNull { it.index == n.index }
        }) { if (it != null) view.pick(it) }
    }

    override fun onEdit(page: Int, x: Float, y: Float) {
        (dock as? FrameDock)?.let { return it.moveTo(page, x, y) }
        // Un secondo tocco sullo stesso testo apre la tastiera.
        (dock as? TextDock)?.let { d -> if (view.target?.let { it.page == page && it.box.contains(x, y) } == true) return keyboard(d.field) }
        closeDock(true)
        worker.run(Worker.VIEW, {
            open?.let { e -> e.pieceAt(page, x, y) ?: e.pictureAt(page, x, y) }
        }) { r ->
            if (view.tool != Tool.EDIT) return@run
            when (val it = r.getOrNull()) {
                is TextPiece -> openDock(TextDock(this, ui, page, it), Target(page, it.box, false, true))
                is PagePicture -> {
                    val (w, h) = state.sizes[page]
                    if (it.box.width > w * .92f && it.box.height > h * .92f) scanned(page) else openDock(PictureDock(this, ui, it), Target(page, it.box, true, true))
                }
                else -> r.exceptionOrNull()?.let(::onError)
            }
        }
    }

    private fun scanned(page: Int) = ui.message(t("Questa pagina è una foto"),
        t("Le parole fanno parte dell'immagine, quindi non si possono riscrivere. Puoi coprirle con «Oscura», aggiungere testo nuovo sopra, oppure usare ") +
            t("«Riconosci il testo» negli strumenti per cercarle e copiarle."))

    override fun onErase(page: Int, x: Float, y: Float) {
        if (erasing) return
        // Prima si guarda se lì sotto c'è davvero qualcosa: passare la gomma sul bianco non è una modifica.
        if (view.info(page)?.notes?.none { it.box.contains(x, y, 6f) } == true) return
        erasing = true
        edit(false, { it.eraseAt(page, x, y, 6f) }) { }
        worker.run(Worker.EDIT, { }) { erasing = false }
    }

    override fun onSelection(s: Selection?) {
        if (s == null) return finishMode()
        val list = ArrayList<Pair<String, () -> Unit>>()
        list += t("Copia") to { copy(s.text) }
        if (state.editable) {
            list += t("Evidenzia") to { mark(s, Mark.HIGHLIGHT) }
            list += t("Sottolinea") to { mark(s, Mark.UNDERLINE) }
            list += t("Barra") to { mark(s, Mark.STRIKE) }
            list += t("Segna da oscurare") to { mark(s, Mark.REDACT) }
        }
        list += t("Cerca") to { search(s.text.lineSequence().first().take(80)) }
        list += t("Condividi") to {
            startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, s.text), t("Condividi il testo")))
        }
        floating(list) { view.clearSelection() }
    }

    override fun onNote(n: Note?) {
        if (n == null) return finishMode()
        val list = ArrayList<Pair<String, () -> Unit>>()
        if (state.editable) {
            if (n.type != PDFAnnotation.TYPE_REDACT && n.type != PDFAnnotation.TYPE_STAMP) list += (if (n.text.isEmpty()) t("Commenta") else t("Modifica testo")) to {
                ui.ask(Engine.typeName(n.type), n.text, t("Testo"), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE, 3, t("Salva")) { s ->
                    edit(false, { it.setText(n, s) })
                    null
                }
            }
            if (n.type != PDFAnnotation.TYPE_REDACT && n.type != PDFAnnotation.TYPE_STAMP) list += t("Colore") to {
                val c = if (n.type == PDFAnnotation.TYPE_HIGHLIGHT) MARKS else INKS
                ui.choose(t("Colore"), c.map { it.second }, c.indexOfFirst { it.first == n.color }) { i -> edit(false, { it.setColor(n, c[i].first) }) }
            }
            if (n.movable) list += t("Sposta") to { openDock(NoteDock(this, ui, n), Target(n.page, n.box, n.resizable, n.type == PDFAnnotation.TYPE_STAMP)) }
            list += t("Elimina") to { edit(false, { it.delete(n) }) }
        }
        if (n.text.isNotEmpty()) list += t("Copia testo") to { copy(n.text) }
        if (n.type == PDFAnnotation.TYPE_TEXT && n.text.isNotEmpty()) list += t("Leggi") to { ui.message(t("Nota"), n.text) }
        floating(list) { if (view.note != null) view.pick(null) }
    }

    private fun copy(s: String) {
        (getSystemService(CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Pergamena", s))
        if (Build.VERSION.SDK_INT < 33) ui.toast(t("Copiato"))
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

    /** Dopo un salto si può tornare dove si stava leggendo. */
    private fun leaving(to: Int) {
        if (to == view.page) return
        returnTo = view.page
        backChip.text = t("Torna a pagina {0}", returnTo + 1)
        backChip.visibility = View.VISIBLE
    }

    private fun goBack() {
        backChip.visibility = View.GONE
        if (returnTo in state.sizes.indices) view.goTo(returnTo, 0f, false)
    }

    internal fun goToPage() {
        val n = state.sizes.size
        if (n == 0) return
        ui.ask(t("Vai a pagina"), "${view.page + 1}", t("Da 1 a {0}", n), InputType.TYPE_CLASS_NUMBER, ok = t("Vai")) { s ->
            val p = s.toIntOrNull()
            if (p == null || p !in 1..n) t("Serve un numero da 1 a {0}", n) else {
                leaving(p - 1)
                view.goTo(p - 1, 0f, false)
                null
            }
        }
    }

    /** Toglie dallo schermo i margini bianchi, senza toccare il documento. */
    internal fun trim(on: Boolean) {
        trimmed = on
        ui.prefs.trim = on
        if (!on) return view.crop(null)
        val sizes = state.sizes
        if (sizes.isEmpty()) return
        worker.run(Worker.IDLE, { open?.let { e -> trims(sizes, sizes.indices.map { if (it < 400) e.inked(it) else null }) } }) { r ->
            if (trimmed && state.sizes == sizes) r.getOrNull()?.let(view::crop)
        }
    }

    internal fun twoPages(on: Boolean) {
        ui.prefs.layout = if (on) "two" else "one"
        view.twoPages = on
    }

    internal fun restyle() = rebuild()

    internal fun toWork(name: String) = work(Job.valueOf(name))

    // ---- tasti e ritorno

    override fun onKeyDown(code: Int, e: KeyEvent): Boolean {
        if (e.isCtrlPressed && state.sizes.isNotEmpty()) when (code) {
            KeyEvent.KEYCODE_S -> return true.also { if (e.isShiftPressed) saveAs() else if (state.dirty) save() }
            KeyEvent.KEYCODE_F -> return true.also { search("") }
            KeyEvent.KEYCODE_G -> return true.also { goToPage() }
            KeyEvent.KEYCODE_K -> return true.also { toolSheet() }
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
            dock != null -> closeDock(false)
            mode != null -> finishMode().also { view.clearSelection(); view.pick(null) }
            overlay != null -> closeOverlay()
            !leave && search.visibility == View.VISIBLE -> closeSearch()
            !leave && job != Job.READ -> work(Job.READ)
            !leave && top.visibility != View.VISIBLE -> onTap()
            else -> leave()
        }
    }

    private fun leave() {
        closeDock(true)
        view.flushInk()
        // Un tratto appena consegnato aggiorna lo stato solo dopo il passaggio dal thread del documento.
        worker.run(Worker.EDIT, { open?.dirty == true }) { r ->
            if (r.getOrDefault(false)) ui.confirm(t("Salvare le modifiche?"), t("«{0}» ha modifiche non salvate.", name), t("Salva"), t("Continua"),
                other = t("Non salvare") to { dropDraft(); finish() }) { save { finish() } }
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
        val INKS get() = listOf(0xffc62828 to t("Rosso"), 0xffef6c00 to t("Arancio"), 0xff2e7d32 to t("Verde"), 0xff1565c0 to t("Blu"), 0xff6a1b9a to t("Viola"), 0xff1a1a1a to t("Nero"))
            .map { it.first.toInt() to it.second }
        val MARKS get() = listOf(0xffffd43b to t("Giallo"), 0xffa5e887 to t("Verde"), 0xff8fd3ff to t("Azzurro"), 0xffffb3cf to t("Rosa"), 0xffffbe7a to t("Arancio"))
            .map { it.first.toInt() to it.second }
        val SIGN_COLORS get() = listOf(0xff14307a.toInt() to t("Blu penna"), 0xff111111.toInt() to t("Nero"), 0xffb3261e.toInt() to t("Rosso"))

        const val ACTION = "io.github.pergamena_pdf.action"
    }
}
