package io.github.pergamena_pdf.pergamena

import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import java.io.File

/**
 * La barra in basso che accompagna ciò che si sta cambiando nella pagina. Tutto quello che si fa trascinando si può fare
 * anche con le frecce, un tocco alla volta.
 */
abstract class Dock(protected val a: ReaderActivity, protected val ui: Ui, title: String, finish: String = t("Fatto")) {
    protected val content: LinearLayout = ui.vbox()
    protected val status: TextView = ui.text("", 13.5f, ui.p.muted).apply {
        accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        visibility = View.GONE
        setPadding(ui.dp(12), 0, ui.dp(12), ui.dp(4))
    }
    val bar: LinearLayout = ui.vbox().apply {
        setBackgroundColor(ui.p.surface)
        add(ui.line())
        addView(ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(ui.dp(4), ui.dp(4), ui.dp(8), ui.dp(2))
            addView(ui.iconButton(R.drawable.ic_x, t("Annulla e chiudi")) { a.closeDock(false) })
            addView(ui.heading(title, 16f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(4) })
            addView(ui.button(finish, true, R.drawable.ic_check) { a.closeDock(true) })
        })
        add(status, content)
    }

    /** Il riquadro è stato trascinato o ridimensionato col dito. */
    abstract fun frame(t: Target, to: Box)
    abstract fun nudge(dx: Float, dy: Float)
    open fun scale(k: Float) = Unit
    open fun done() = Unit
    open fun cancel() = Unit
    open val canCancel get() = true

    protected fun say(s: String) {
        status.text = s
        status.visibility = if (s.isEmpty()) View.GONE else View.VISIBLE
    }

    protected fun strip(vararg v: View) = ui.strip(ui.hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        setPadding(ui.dp(4), 0, ui.dp(4), ui.dp(4))
        add(*v)
    })

    protected fun gap() = View(a).apply { setBackgroundColor(ui.p.border) }.lp(ui.dp(1), ui.dp(32)) { setMargins(ui.dp(6), 0, ui.dp(6), 0) }

    protected fun arrows(sizes: Boolean): List<View> = listOfNotNull(
        ui.iconButton(R.drawable.ic_arrow_left, t("Sposta a sinistra")) { nudge(-STEP, 0f) },
        ui.iconButton(R.drawable.ic_arrow_up, t("Sposta in su")) { nudge(0f, -STEP) },
        ui.iconButton(R.drawable.ic_arrow_down, t("Sposta in giù")) { nudge(0f, STEP) },
        ui.iconButton(R.drawable.ic_arrow_right, t("Sposta a destra")) { nudge(STEP, 0f) },
        if (sizes) ui.iconButton(R.drawable.ic_zoom_out, t("Rimpicciolisci")) { scale(1 / 1.1f) } else null,
        if (sizes) ui.iconButton(R.drawable.ic_zoom_in, t("Ingrandisci")) { scale(1.1f) } else null,
    )

    companion object {
        const val STEP = 3f

        fun scaled(b: Box, k: Float): Box {
            val w = maxOf(8f, b.width * k)
            val h = b.height * (w / b.width)
            val x = (b.x0 + b.x1) / 2
            val y = (b.y0 + b.y1) / 2
            return Box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        }
    }
}

/**
 * Cambia un testo della pagina, o ne scrive uno nuovo se [piece] manca. L'anteprima è la pagina stessa: a ogni pausa la
 * modifica di prima si disfa e si rifà con tutto ciò che è cambiato, così alla fine resta un solo passo da annullare.
 */
class TextDock(a: ReaderActivity, ui: Ui, private val page: Int, private val piece: TextPiece?, private val x: Float = 0f, private val y: Float = 0f) :
    Dock(a, ui, if (piece == null) t("Testo nuovo") else t("Modifica testo")) {

    private class Want(val text: String, val color: Int?, val size: Float?, val dx: Float, val dy: Float, val bold: Boolean?)

    private class Shown(val box: Box?, val same: Boolean, val shrunk: Boolean)

    private var color: Int? = if (piece == null) ui.prefs.textColor else null
    private var size: Float? = if (piece == null) ui.prefs.textSize.toFloat() else null
    private var bold: Boolean? = null
    private var dx = 0f
    private var dy = 0f
    private var gone = false

    /** Vero quando la pagina contiene già l'anteprima. Si tocca solo dal thread del documento. */
    private var applied = false
    private var turn = 0
    private var pending = false

    val field: EditText = ui.field(piece?.text.orEmpty(), t("Scrivi qui"),
        InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, 1).apply {
        maxLines = 4
        gravity = Gravity.TOP
        contentDescription = null
        addTextChangedListener(object : TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
            override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
            override fun afterTextChanged(s: Editable) = later()
        })
    }
    private val value = ui.text("", 15f, weight = 600).apply {
        gravity = Gravity.CENTER
        minWidth = ui.dp(36)
    }
    private val now get() = size ?: piece!!.size
    private lateinit var boldButton: View

    init {
        content.addView(field, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { setMargins(ui.dp(12), ui.dp(4), ui.dp(12), ui.dp(4)) })
        val thick = piece?.looks?.all { it.font.contains("bold", true) || it.font.contains("black", true) } == true
        boldButton = ui.iconButton(R.drawable.ic_bold, t("Grassetto")) {
            bold = !(bold ?: thick)
            boldButton.isSelected = bold!!
            push()
        }.apply { isSelected = thick }
        val swatches = ui.colors(listOfNotNull(piece?.let { it.color to t("Colore di adesso") }) + COLORS.filter { it.first != piece?.color }, color ?: piece!!.color) {
            color = it.takeIf { c -> c != piece?.color }
            if (piece == null) ui.prefs.textColor = it
            push()
        }
        content.addView(strip(ui.iconButton(R.drawable.ic_minus, t("Carattere più piccolo")) { grow(-1) }, value,
            ui.iconButton(R.drawable.ic_plus, t("Carattere più grande")) { grow(1) }, boldButton, gap(), swatches, gap(), *arrows(false).toTypedArray(),
            gap(), ui.iconButton(R.drawable.ic_trash_2, t("Elimina il testo"), ui.p.bad) { gone = true; push(); a.closeDock(true) }))
        show()
    }

    private fun show() {
        value.text = if (now % 1 < .05f || now % 1 > .95f) "${Math.round(now)}" else String.format(Lang.locale, "%.1f", now)
        value.contentDescription = t("Corpo {0}", value.text)
    }

    private fun grow(by: Int) {
        val s = now
        val step = if (s < 20) 1f else if (s < 40) 2f else 4f
        size = (Math.round(s + by * step).toFloat()).coerceIn(4f, 200f)
        if (piece == null) ui.prefs.textSize = size!!.toInt()
        show()
        push()
    }

    private fun later() {
        val t = ++turn
        pending = true
        field.postDelayed({ if (t == turn) push() }, 250)
    }

    override fun nudge(dx: Float, dy: Float) {
        this.dx += dx
        this.dy += dy
        push()
    }

    override fun frame(t: Target, to: Box) = nudge(to.x0 - t.box.x0, to.y0 - t.box.y0)

    private fun push() {
        turn++
        pending = false
        val w = Want(if (gone) "" else field.text.toString(), color, size, dx, dy, bold)
        val t = turn
        a.edit(false, { e -> runCatching { apply(e, w) } }) { r ->
            r.onSuccess { s ->
                if (t != turn) return@onSuccess
                if (a.dock === this) a.view.target = s.box?.let { Target(page, it, false, true) }
                say(when {
                    !s.same -> t("Il carattere del documento non ha tutte queste lettere: quelle nuove ne usano uno simile.")
                    s.shrunk -> t("Per non coprire ciò che c'è sotto ho stretto un poco il testo.")
                    else -> ""
                })
            }.onFailure { say(it.readable()) }
        }
    }

    private fun apply(e: Engine, w: Want): Shown {
        if (applied) {
            e.undo()
            applied = false
        }
        if (piece == null) {
            if (w.text.isBlank()) return Shown(null, true, false)
            val s = w.size!!
            e.addText(page, x + w.dx, y + w.dy, w.text.trimEnd(), if (w.bold == true) "Helvetica-Bold" else "Helvetica", s, w.color!!)
            applied = true
            val all = e.pieces(page).filter { it.box.x0 > x + w.dx - s && it.box.y0 > y + w.dy - s && it.text.trim() in w.text.replace(Regex("\\s+"), " ") }
            return Shown(all.map { it.box }.reduceOrNull(Box::union), true, false)
        }
        if (w.text == piece.text && w.color == null && w.size == null && w.bold == null && w.dx == 0f && w.dy == 0f) return Shown(piece.box, true, false)
        val r = e.rewrite(piece, w.text, w.color, w.size, w.dx, w.dy, w.bold)
        applied = true
        return Shown(r.piece?.box, r.sameFont, r.shrunk)
    }

    override fun done() {
        if (pending) push()
    }

    override fun cancel() {
        turn++
        a.edit(false, { if (applied) { it.undo(); applied = false } })
    }

    companion object {
        val COLORS get() = listOf(0xff000000.toInt() to t("Nero"), 0xff5f6368.toInt() to t("Grigio"), 0xffc62828.toInt() to t("Rosso"), 0xff1565c0.toInt() to t("Blu"),
            0xff2e7d32.toInt() to t("Verde"), 0xffef6c00.toInt() to t("Arancio"), 0xffffffff.toInt() to t("Bianco"))
    }
}

/** Sposta, ingrandisce, sostituisce o toglie un'immagine della pagina. Ogni gesto è un passo da annullare. */
class PictureDock(a: ReaderActivity, ui: Ui, private var picture: PagePicture, private var front: Boolean? = null) : Dock(a, ui, t("Immagine")) {
    private var steps = 0

    init {
        content.addView(strip(ui.tile(R.drawable.ic_replace, t("Sostituisci"), t("Sostituisci l'immagine")) { a.pickImage { change(picture.box, it) } },
            ui.tile(R.drawable.ic_trash_2, t("Elimina"), t("Elimina l'immagine")) {
                val p = picture
                a.edit(false, { it.deletePicture(p) }) { ui.toast(t("Immagine tolta, si può annullare")) }
                a.closeDock(true)
            }, ui.tile(R.drawable.ic_layers, t("Davanti"), t("Metti davanti al testo")) { front = true; change(picture.box) },
            ui.tile(R.drawable.ic_layers, t("Dietro"), t("Metti dietro al testo")) { front = false; change(picture.box) },
            gap(), *arrows(true).toTypedArray()))
        say(t("Trascinala per spostarla, tira un angolo per ingrandirla."))
    }

    override fun frame(t: Target, to: Box) = change(to)
    override fun nudge(dx: Float, dy: Float) = change(picture.box.moved(dx, dy))
    override fun scale(k: Float) = change(scaled(picture.box, k))

    private fun change(to: Box, other: File? = null) {
        val p = picture
        a.edit(false, { e ->
            val box = if (other == null) to else imageSize(other).let { (w, h) -> fit(to, w.toFloat() / h) }
            e.placePicture(p, box, other, front)
            other?.delete()
            e.pictures(p.page).minByOrNull { Math.abs(it.box.x0 - box.x0) + Math.abs(it.box.y0 - box.y0) + Math.abs(it.box.x1 - box.x1) + Math.abs(it.box.y1 - box.y1) }
        }) { now ->
            steps++
            if (now == null) a.closeDock(true) else {
                picture = now
                if (a.dock === this) a.view.target = Target(now.page, now.box, true, true)
            }
        }
    }

    override fun cancel() {
        val n = steps
        if (n > 0) a.edit(false, { e -> repeat(n) { e.undo() } })
    }

    companion object {
        /** Il riquadro più grande con le proporzioni date che sta dentro [b], allo stesso centro. */
        fun fit(b: Box, ratio: Float): Box {
            val w = minOf(b.width, b.height * ratio)
            val h = w / ratio
            val x = (b.x0 + b.x1) / 2
            val y = (b.y0 + b.y1) / 2
            return Box(x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        }
    }
}

/** Le stesse mosse per annotazioni, timbri e firme disegnate. */
class NoteDock(a: ReaderActivity, ui: Ui, private var note: Note) : Dock(a, ui, Engine.typeName(note.type)) {
    init {
        content.addView(strip(*arrows(note.resizable).toTypedArray(), gap(), ui.iconButton(R.drawable.ic_trash_2, t("Elimina"), ui.p.bad) {
            val n = note
            a.edit(false, { it.delete(n) })
            a.closeDock(true)
        }))
    }

    override fun frame(t: Target, to: Box) = change(to)
    override fun nudge(dx: Float, dy: Float) = change(note.box.moved(dx, dy))
    override fun scale(k: Float) = change(scaled(note.box, k))

    private fun change(to: Box) {
        val n = note
        a.edit(false, { e ->
            e.place(n, to)
            e.notes(n.page).firstOrNull { it.index == n.index }
        }) { now ->
            if (now == null) a.closeDock(true) else {
                note = now
                if (a.dock === this) a.view.target = Target(now.page, now.box, now.resizable, now.type == com.artifex.mupdf.fitz.PDFAnnotation.TYPE_STAMP)
            }
        }
    }
}

/** Un riquadro da mettere al posto giusto prima di fare qualcosa, per esempio la firma digitale. */
class FrameDock(a: ReaderActivity, ui: Ui, title: String, verb: String, hint: String, private var page: Int, private var box: Box, private val run: (Int, Box) -> Unit) :
    Dock(a, ui, title, verb) {
    init {
        content.addView(strip(*arrows(true).toTypedArray()))
        say(hint)
    }

    fun show() {
        a.view.target = Target(page, box, true, false)
        a.view.reveal(page, box)
    }

    fun moveTo(p: Int, x: Float, y: Float) {
        val (w, h) = a.state.sizes[p]
        page = p
        val x0 = (x - box.width / 2).coerceIn(0f, maxOf(0f, w - box.width))
        val y0 = (y - box.height / 2).coerceIn(0f, maxOf(0f, h - box.height))
        box = Box(x0, y0, x0 + box.width, y0 + box.height)
        show()
    }

    override fun frame(t: Target, to: Box) {
        box = to
        show()
    }

    override fun nudge(dx: Float, dy: Float) {
        val (w, h) = a.state.sizes[page]
        box = box.moved(dx.coerceIn(-box.x0, maxOf(-box.x0, w - box.x1)), dy.coerceIn(-box.y0, maxOf(-box.y0, h - box.y1)))
        show()
    }

    override fun scale(k: Float) {
        box = scaled(box, k)
        show()
    }

    override fun done() = run(page, box)
}
