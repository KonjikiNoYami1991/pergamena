package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.graphics.Bitmap
import android.util.LruCache
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.BaseAdapter
import android.widget.FrameLayout
import android.widget.GridView
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.TextView
import com.artifex.mupdf.fitz.PDFDocument
import org.bouncycastle.cert.X509CertificateHolder
import java.security.KeyStore
import java.security.cert.X509Certificate

/** Miniature disegnate a richiesta, dopo tutto ciò che è più urgente. */
class Thumbs(private val worker: Worker, private val engine: () -> Engine?) {
    private val cache = object : LruCache<Long, Bitmap>(24 shl 20) {
        override fun sizeOf(key: Long, value: Bitmap) = value.allocationByteCount
    }

    fun into(view: ImageView, page: Int, version: Int, width: Int) {
        val key = version.toLong() shl 32 or page.toLong()
        view.tag = key
        val have = cache.get(key)
        view.setImageBitmap(have)
        if (have != null) return
        worker.run(Worker.THUMB, {
            val e = engine()
            if (view.tag != key || e == null || e.version != version || page >= e.pageCount) null else {
                val (w, h) = e.size(page)
                val k = minOf(width / w, width * 1.34f / h)
                val bw = maxOf(1, (w * k).toInt())
                val bh = maxOf(1, (h * k).toInt())
                Bitmap.createBitmap(e.render(page, k, 0, 0, bw, bh), bw, bh, Bitmap.Config.ARGB_8888)
            }
        }) { r ->
            r.getOrNull()?.let {
                cache.put(key, it)
                if (view.tag == key) view.setImageBitmap(it)
            }
        }
    }
}

/** Le fonti di fiducia si leggono una volta sola: la Trusted List pesa qualche megabyte. */
object Trust {
    @Volatile
    private var list: TrustList? = null

    @Synchronized
    fun list(ctx: Activity): TrustList = list ?: ctx.assets.open("TSL-IT.xml").use(TrustList::read).also { list = it }

    /** Solo le autorità fornite con il sistema: quelle aggiunte a mano sul dispositivo non fanno testo. */
    fun systemRoots(): List<X509CertificateHolder> = try {
        val k = KeyStore.getInstance("AndroidCAStore").apply { load(null) }
        k.aliases().toList().filter { it.startsWith("system:") }
            .mapNotNull { a -> (k.getCertificate(a) as? X509Certificate)?.let { runCatching { X509CertificateHolder(it.encoded) }.getOrNull() } }
    } catch (_: java.security.GeneralSecurityException) {
        emptyList()
    }
}

/** Pagine, indice, note e firme. Lo stesso contenuto sta di fianco sui tablet e in un foglio sui telefoni. */
class SidePanel(private val ui: Ui, private val host: Host) : LinearLayout(ui.ctx) {
    interface Host {
        val thumbs: Thumbs
        val state: DocState
        val currentPage: Int
        fun jump(page: Int, y: Float)
        fun openNote(n: Note)
        val checkedOnline: Boolean
        fun organize()
        fun outline(done: (List<Entry>) -> Unit)
        fun allNotes(done: (List<Note>) -> Unit)
        fun bookmark(block: (Engine) -> Unit)
        fun checkSignatures(online: Boolean, done: (Result<List<SignatureReport>>) -> Unit)
    }

    enum class Tab(private val text: String, val icon: Int) {
        PAGES(k("Pagine"), R.drawable.ic_files), INDEX(k("Indice"), R.drawable.ic_list), NOTES(k("Note"), R.drawable.ic_message_square),
        SIGNATURES(k("Firme"), R.drawable.ic_shield_check);

        val label get() = t(text)
    }

    var tab = Tab.PAGES
        private set
    private val tabs = ui.hbox()
    private val body = FrameLayout(ui.ctx)
    private var grid: GridView? = null

    init {
        orientation = VERTICAL
        tabs.setPadding(ui.dp(8), ui.dp(4), ui.dp(8), ui.dp(4))
        for (t in Tab.entries) {
            val b = ui.vbox().apply {
                gravity = Gravity.CENTER
                background = ui.touch(0, 14)
                minimumHeight = ui.dp(56)
                add(ui.icon(t.icon, ui.p.text, 22), ui.text(t.label, 12.5f, weight = 600).apply {
                    gravity = Gravity.CENTER
                    maxLines = 1
                })
                isFocusable = true
                ui.role(this, "android.widget.TabWidget")
                contentDescription = t.label
                setOnClickListener { show(t) }
            }
            tabs.addView(b, LayoutParams(0, WRAP_CONTENT, 1f))
        }
        add(tabs, ui.line())
        addView(body, LayoutParams(MATCH_PARENT, 0, 1f))
    }

    fun show(t: Tab) {
        tab = t
        for (i in 0 until tabs.childCount) {
            val on = i == t.ordinal
            val c = tabs.getChildAt(i) as ViewGroup
            c.isSelected = on
            (c.getChildAt(0) as ImageView).imageTintList = android.content.res.ColorStateList.valueOf(if (on) ui.p.accent else ui.p.muted)
            (c.getChildAt(1) as TextView).setTextColor(if (on) ui.p.accent else ui.p.muted)
        }
        grid = null
        body.removeAllViews()
        when (t) {
            Tab.PAGES -> pages()
            Tab.INDEX -> wait { host.outline { if (tab == t) index(it) } }
            Tab.NOTES -> wait { host.allNotes { if (tab == t) notes(it) } }
            Tab.SIGNATURES -> wait { host.checkSignatures(false) { if (tab == t) signatures(it) } }
        }
    }

    fun refresh() = show(tab)

    fun follow(page: Int) {
        val g = grid ?: return
        (g.adapter as BaseAdapter).notifyDataSetChanged()
        if (page < g.firstVisiblePosition || page > g.lastVisiblePosition) g.setSelection(page)
    }

    private fun wait(start: () -> Unit) {
        body.removeAllViews()
        body.addView(ui.text(t("Un momento…"), 15f, ui.p.muted).apply {
            gravity = Gravity.CENTER
            setPadding(ui.dp(16), ui.dp(32), ui.dp(16), 0)
        })
        start()
    }

    private fun empty(icon: Int, title: String, sub: String) {
        body.removeAllViews()
        body.addView(ui.scroll(ui.vbox(24).apply {
            gravity = Gravity.CENTER_HORIZONTAL
            add(ui.icon(icon, ui.p.muted, 40),
                ui.text(title, 17f, weight = 600).apply { gravity = Gravity.CENTER; setPadding(0, ui.dp(12), 0, ui.dp(4)) },
                ui.text(sub, 14.5f, ui.p.muted).apply { gravity = Gravity.CENTER })
        }))
    }

    private fun pages() {
        val s = host.state
        val box = ui.vbox()
        val g = GridView(ui.ctx).apply {
            numColumns = GridView.AUTO_FIT
            columnWidth = ui.dp(112)
            horizontalSpacing = ui.dp(4)
            verticalSpacing = ui.dp(4)
            setPadding(ui.dp(8), ui.dp(8), ui.dp(8), ui.dp(8))
            clipToPadding = false
            stretchMode = GridView.STRETCH_COLUMN_WIDTH
            adapter = PageAdapter(ui, host.thumbs, { host.state }, t("in vista")) { it == host.currentPage }
            setOnItemClickListener { _, _, i, _ -> host.jump(i, 0f) }
            contentDescription = t("Miniature delle pagine")
        }
        grid = g
        box.addView(g, LayoutParams(MATCH_PARENT, 0, 1f))
        if (s.editable) box.addView(ui.button(t("Organizza le pagine"), icon = R.drawable.ic_layout_grid) { host.organize() },
            LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { setMargins(ui.dp(12), ui.dp(6), ui.dp(12), ui.dp(12)) })
        body.addView(box)
        g.setSelection(host.currentPage)
    }

    private fun index(list: List<Entry>) {
        if (list.isEmpty()) {
            empty(R.drawable.ic_list, t("Nessun indice"), t("Chi ha creato il documento non ha aggiunto i segnalibri.") + if (host.state.editable) t(" Puoi metterne di tuoi.") else "")
            return mark()
        }
        val rows = list(list.size, { list[it].let { e -> if (e.page >= 0) t("{0}, pagina {1}", e.title, e.page + 1) else e.title } }) { i ->
            val e = list[i]
            ui.hbox().apply {
                gravity = Gravity.CENTER_VERTICAL
                minimumHeight = ui.dp(48)
                setPadding(ui.dp(16 + 16 * minOf(e.level, 5)), ui.dp(6), ui.dp(16), ui.dp(6))
                addView(ui.text(e.title, 15.5f, weight = if (e.level == 0) 600 else 400), LayoutParams(0, WRAP_CONTENT, 1f))
                if (e.page >= 0) addView(ui.text("${e.page + 1}", 14f, ui.p.muted).apply { setPadding(ui.dp(10), 0, 0, 0) })
                if (host.state.editable) addView(ui.iconButton(R.drawable.ic_pencil, t("Cambia {0}", e.title), ui.p.muted) { change(i, e) }.apply { isFocusable = false })
            }
        }
        rows.setOnItemClickListener { _, _, i, _ -> list[i].let { if (it.page >= 0) host.jump(it.page, it.y) } }
        mark()
    }

    private fun change(i: Int, e: Entry) = ui.choose(e.title, listOf(t("Rinomina"), t("Elimina")), -1) { k ->
        if (k == 0) ui.ask(t("Rinomina segnalibro"), e.title, t("Titolo"), ok = t("Salva")) { s ->
            if (s.isBlank()) t("Scrivi un titolo") else {
                host.bookmark { it.renameBookmark(i, s.trim()) }
                null
            }
        } else ui.confirm(t("Eliminare il segnalibro?"), t("Se ha dei sottotitoli spariscono anche quelli. Le pagine non cambiano."), t("Elimina")) { host.bookmark { it.deleteBookmark(i) } }
    }

    /** Il pulsante in fondo all'indice. */
    private fun mark() {
        if (!host.state.editable) return
        val p = host.currentPage
        val top = body.getChildAt(0)
        body.removeAllViews()
        body.addView(ui.vbox().apply {
            addView(top, LayoutParams(MATCH_PARENT, 0, 1f))
            addView(ui.button(t("Segnalibro a pagina {0}", p + 1), icon = R.drawable.ic_bookmark) {
                ui.ask(t("Nuovo segnalibro"), t("Pagina {0}", p + 1), t("Titolo"), ok = t("Aggiungi")) { s ->
                    if (s.isBlank()) t("Scrivi un titolo") else {
                        host.bookmark { it.addBookmark(s.trim(), p) }
                        null
                    }
                }
            }, LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { setMargins(ui.dp(12), ui.dp(6), ui.dp(12), ui.dp(12)) })
        })
    }

    private fun notes(list: List<Note>) {
        if (list.isEmpty()) return empty(R.drawable.ic_message_square, t("Nessuna annotazione"),
            t("Tocca Annota per evidenziare, scrivere, disegnare o aggiungere una nota."))
        list(list.size, { list[it].let { n -> t("{0}, pagina {1}. {2}", Engine.typeName(n.type), n.page + 1, n.text) } }) { i ->
            val n = list[i]
            ui.hbox().apply {
                minimumHeight = ui.dp(56)
                gravity = Gravity.CENTER_VERTICAL
                setPadding(ui.dp(16), ui.dp(8), ui.dp(16), ui.dp(8))
                addView(View(context).apply { background = ui.box(n.color or 0xff000000.toInt(), 8, ui.p.control) }.lp(ui.dp(16), ui.dp(16)))
                addView(ui.vbox().apply {
                    addView(ui.text(t("{0} · pagina {1}", Engine.typeName(n.type), n.page + 1), 14f, ui.p.muted))
                    if (n.text.isNotBlank()) addView(ui.text(n.text, 15.5f).apply { maxLines = 4 })
                }, LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(12) })
            }
        }.setOnItemClickListener { _, _, i, _ -> host.openNote(list[i]) }
    }

    private fun list(count: Int, describe: (Int) -> String, make: (Int) -> View): ListView {
        body.removeAllViews()
        return ListView(context).apply {
            divider = null
            selector = ui.touch(0, 12)
            adapter = object : BaseAdapter() {
                override fun getCount() = count
                override fun getItem(i: Int) = i
                override fun getItemId(i: Int) = i.toLong()
                override fun getView(i: Int, old: View?, parent: ViewGroup) = make(i).apply { contentDescription = describe(i) }
            }
            body.addView(this)
        }
    }

    private fun signatures(r: Result<List<SignatureReport>>) {
        r.exceptionOrNull()?.let {
            return empty(R.drawable.ic_triangle_alert, t("Verifica non riuscita"), it.message ?: t("Il documento non si riesce a esaminare."))
        }
        val list = r.getOrThrow()
        if (list.isEmpty()) return empty(R.drawable.ic_signature, t("Nessuna firma digitale"), t("Questo documento non contiene firme elettroniche da verificare."))
        body.removeAllViews()
        body.addView(ui.scroll(ui.vbox(12).apply {
            if (host.state.dirty) addView(notice(t("La verifica riguarda il file com'era all'ultimo salvataggio, non le modifiche in corso.")))
            list.forEach { addView(card(it), LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = ui.dp(12) }) }
            if (!host.checkedOnline) {
                addView(ui.button(t("Controlla la revoca su internet"), icon = R.drawable.ic_shield_check) { wait { host.checkSignatures(true) { if (tab == Tab.SIGNATURES) signatures(it) } } },
                    LayoutParams(MATCH_PARENT, WRAP_CONTENT))
                addView(notice(t("Un certificato si può annullare prima della scadenza: per saperlo bisogna chiederlo a chi l'ha emesso, che vedrà il numero del certificato ") +
                    t("e il tuo indirizzo di rete, mai il documento.")).apply { setPadding(ui.dp(4), ui.dp(8), ui.dp(4), ui.dp(12)) })
            }
            addView(notice(t("Stesse regole di P7MReader, con la Trusted List italiana inclusa nell'app.")))
        }))
    }

    private fun notice(s: String) = ui.text(s, 13.5f, ui.p.muted).apply { setPadding(ui.dp(4), 0, ui.dp(4), ui.dp(12)) }

    private fun color(s: State) = when (s) {
        State.OK -> ui.p.ok
        State.WARN -> ui.p.warn
        State.ERROR -> ui.p.bad
        State.NONE -> ui.p.muted
    }

    private fun icon(s: State) = when (s) {
        State.OK -> R.drawable.ic_badge_check
        State.WARN -> R.drawable.ic_badge_alert
        State.ERROR -> R.drawable.ic_badge_x
        State.NONE -> R.drawable.ic_info
    }

    private fun card(r: SignatureReport): View = ui.vbox(14).apply {
        background = ui.box(ui.p.raised, 18, ui.p.border)
        val title = when (r.state) {
            State.OK -> if (host.checkedOnline) t("Verificata") else t("Verificata, revoca non controllata")
            State.WARN -> t("Da valutare")
            State.ERROR -> t("Non valida")
            State.NONE -> t("Non determinabile")
        }
        addView(ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(ui.icon(icon(r.state), color(r.state), 30))
            addView(ui.vbox().apply {
                addView(ui.heading(title, 16f).apply { setTextColor(color(r.state)) })
                addView(ui.text(r.signer, 16f, weight = 600))
                val sub = listOf(if (r.timestamp) t("Marca temporale") else "", r.organization, r.date?.let { Verifier.dateTime(it) }.orEmpty(),
                    if (r.issuer.isEmpty()) "" else t("Emesso da {0}", r.issuer)).filter(String::isNotEmpty)
                if (sub.isNotEmpty()) addView(ui.text(sub.joinToString("\n"), 13.5f, ui.p.muted))
            }, LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(12) })
        })
        if (r.outcome.isNotEmpty()) addView(ui.text(r.outcome, 14.5f).apply { setPadding(0, ui.dp(10), 0, 0) })
        val details = ui.vbox().apply { visibility = View.GONE }
        for (c in r.checks) details.addView(ui.hbox().apply {
            setPadding(0, ui.dp(8), 0, 0)
            addView(ui.icon(icon(c.state), color(c.state), 20))
            addView(ui.vbox().apply {
                addView(ui.text(c.name, 14f, weight = 600))
                addView(ui.text(c.detail, 13.5f, ui.p.muted))
            }, LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(10) })
            val said = when (c.state) {
                State.OK -> t("in regola")
                State.WARN -> t("attenzione")
                State.ERROR -> t("errore")
                State.NONE -> t("informazione")
            }
            contentDescription = "${c.name}, $said. ${c.detail}"
            isFocusable = true
        })
        val etsi = listOf(r.indication, r.subIndication).filter(String::isNotEmpty).joinToString(" / ")
        val extra = listOf(t("Motivo") to r.reason, t("Luogo") to r.place, t("Codice") to r.signerId, t("Campo") to r.field, t("Indicazione ETSI") to etsi)
            .filter { it.second.isNotEmpty() }.joinToString("\n") { "${it.first}: ${it.second}" }
        details.addView(ui.text(extra, 13.5f, ui.p.muted).apply { setPadding(0, ui.dp(12), 0, 0) })
        lateinit var more: android.widget.Button
        more = ui.button(t("Tutti i controlli"), icon = R.drawable.ic_chevron_down) {
            val open = details.visibility == View.GONE
            details.visibility = if (open) View.VISIBLE else View.GONE
            more.text = if (open) t("Nascondi i controlli") else t("Tutti i controlli")
        }
        addView(details)
        addView(more, LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(12) })
    }
}

/** Fotografia del documento presa sul suo thread, che l'interfaccia può leggere quando vuole. */
class DocState(
    val sizes: List<Pair<Float, Float>>, val version: Int, val dirty: Boolean, val canUndo: Boolean, val canRedo: Boolean,
    val editable: Boolean, val signatures: Int, val encrypted: Boolean, val xfa: Boolean,
) {
    companion object {
        val EMPTY = DocState(emptyList(), 0, false, false, false, false, 0, false, false)
    }
}

/** Celle con miniatura e numero, per il pannello e per l'organizzatore. */
class PageAdapter(private val ui: Ui, private val thumbs: Thumbs, private val state: () -> DocState, private val word: String,
    private val tall: Int = 128, private val marked: (Int) -> Boolean) : BaseAdapter() {
    override fun getCount() = state().sizes.size
    override fun getItem(i: Int) = i
    override fun getItemId(i: Int) = i.toLong()

    override fun getView(i: Int, old: View?, parent: ViewGroup): View {
        val cell = old as? LinearLayout ?: ui.vbox(8).apply {
            gravity = Gravity.CENTER_HORIZONTAL
            background = ui.touch(0, 14)
            addView(ImageView(ui.ctx).apply {
                scaleType = ImageView.ScaleType.FIT_CENTER
                importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
            }, LinearLayout.LayoutParams(MATCH_PARENT, ui.dp(tall)))
            addView(ui.text("", 14f, weight = 600).apply {
                gravity = Gravity.CENTER
                setPadding(ui.dp(10), ui.dp(4), ui.dp(10), ui.dp(4))
            }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = ui.dp(6) })
        }
        val on = marked(i)
        cell.isSelected = on
        cell.contentDescription = t("Pagina {0}", i + 1) + if (on) ", $word" else ""
        (cell.getChildAt(1) as TextView).apply {
            text = "${i + 1}"
            setTextColor(if (on) ui.p.onFill else ui.p.text)
            background = if (on) ui.box(ui.p.fill, 12) else null
        }
        thumbs.into(cell.getChildAt(0) as ImageView, i, state().version, ui.dp(tall * 3 / 4))
        return cell
    }
}

fun Verifier.verify(file: java.io.File, password: String?): List<SignatureReport> = Engine.open(file, password).use { e ->
    val pdf: PDFDocument = e.pdf ?: return emptyList()
    verify(file, pdf)
}
