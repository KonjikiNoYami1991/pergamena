package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.Buffer
import com.artifex.mupdf.fitz.ColorSpace
import com.artifex.mupdf.fitz.Document
import com.artifex.mupdf.fitz.DrawDevice
import com.artifex.mupdf.fitz.Image
import com.artifex.mupdf.fitz.Matrix
import com.artifex.mupdf.fitz.Outline
import com.artifex.mupdf.fitz.PDFAnnotation
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.PDFObject
import com.artifex.mupdf.fitz.PDFPage
import com.artifex.mupdf.fitz.PDFWidget
import com.artifex.mupdf.fitz.Page
import com.artifex.mupdf.fitz.Pixmap
import com.artifex.mupdf.fitz.Point
import com.artifex.mupdf.fitz.Quad
import com.artifex.mupdf.fitz.Rect
import com.artifex.mupdf.fitz.StructuredText
import java.io.Closeable
import java.io.File
import java.io.RandomAccessFile
import java.util.Locale

/** In coda MuPDF vuole -1: le versioni prima della 1.25 rifiutano il numero di pagine come posizione. */
internal fun PDFDocument.place(at: Int, page: PDFObject) = insertPage(if (at >= countPages()) -1 else at, page)

/** push(PDFObject) di MuPDF 1.24 libera l'oggetto una volta di troppo e prima o poi l'app cade: put in coda fa lo stesso senza danni. */
internal fun PDFObject.append(o: PDFObject) = put(size(), o)

/** Anche addObject ha lo stesso difetto, e in più non restituisce il riferimento al nuovo oggetto. */
internal fun PDFDocument.register(o: PDFObject): PDFObject = createObject().also { it.writeObject(o) }

/** Rettangolo in punti, con l'origine nell'angolo in alto a sinistra della pagina. */
data class Box(val x0: Float, val y0: Float, val x1: Float, val y1: Float) {
    val width get() = x1 - x0
    val height get() = y1 - y0

    fun contains(x: Float, y: Float, slack: Float = 0f) =
        x >= x0 - slack && x <= x1 + slack && y >= y0 - slack && y <= y1 + slack

    fun moved(dx: Float, dy: Float) = Box(x0 + dx, y0 + dy, x1 + dx, y1 + dy)

    fun union(o: Box) = Box(minOf(x0, o.x0), minOf(y0, o.y0), maxOf(x1, o.x1), maxOf(y1, o.y1))

    companion object {
        fun of(ax: Float, ay: Float, bx: Float, by: Float) = Box(minOf(ax, bx), minOf(ay, by), maxOf(ax, bx), maxOf(ay, by))
    }
}

class Paragraph(val page: Int, val text: String, val box: Box)

class PageLink(val box: Box, val uri: String, val page: Int, val y: Float)

class Hit(val page: Int, val boxes: List<Box>)

class Entry(val title: String, val level: Int, val page: Int, val y: Float, val uri: String)

class Selection(val page: Int, val boxes: List<Box>, val text: String)

class Note(
    val page: Int, val index: Int, val type: Int, val box: Box, val text: String, val color: Int,
    val movable: Boolean, val resizable: Boolean = false,
)

class Field(
    val page: Int, val index: Int, val type: Int, val box: Box, val label: String, val value: String,
    val readOnly: Boolean, val multiline: Boolean, val password: Boolean, val maxLength: Int, val options: List<String>,
) {
    val on get() = value.isNotEmpty() && value != "Off"
}

enum class Mark { HIGHLIGHT, UNDERLINE, STRIKE, REDACT }

enum class Shape { RECT, ELLIPSE, LINE, ARROW }

class PasswordNeeded(val wrong: Boolean) : Exception()

/**
 * Un documento aperto con MuPDF. Non è pensata per più thread: tutte le chiamate devono arrivare dallo stesso.
 */
class Engine private constructor(internal val doc: Document, val file: File) : Closeable {
    val pdf: PDFDocument? = doc as? PDFDocument
    val editable get() = pdf != null
    var pageCount = doc.countPages()
        private set

    /** Cambia a ogni modifica: chi disegna sa quando rifare le immagini. */
    var version = 0
        private set
    private var savedVersion = 0
    val dirty get() = version != savedVersion

    /** Con dati oscurati o password cambiata il file va riscritto per intero: niente deve restare nelle revisioni. */
    internal var rewrite = false

    internal class Loaded(val page: Page) {
        var text: StructuredText? = null
        var annots: List<PDFAnnotation>? = null
        var widgets: List<PDFWidget>? = null

        fun free() {
            text?.destroy()
            page.destroy()
        }
    }

    private val pages = object : LinkedHashMap<Int, Loaded>(16, .75f, true) {
        override fun removeEldestEntry(eldest: MutableMap.MutableEntry<Int, Loaded>): Boolean {
            if (size <= 8) return false
            eldest.value.free()
            return true
        }
    }

    init {
        pdf?.let {
            it.disableJs()
            it.enableJournal()
        }
    }

    internal fun loaded(i: Int): Loaded = pages.getOrPut(i) { Loaded(doc.loadPage(i)) }

    internal fun forget() {
        pages.values.forEach { it.free() }
        pages.clear()
        pageCount = doc.countPages()
    }

    private fun touched(page: Int? = null) {
        version++
        if (page == null) forget() else pages.remove(page)?.free()
    }

    override fun close() {
        pages.values.forEach { it.free() }
        pages.clear()
        doc.destroy()
    }

    // ---- lettura

    fun title(): String = doc.getMetaData(Document.META_INFO_TITLE)?.trim().orEmpty()

    fun info(): List<Pair<String, String>> = listOf(
        t("Titolo") to Document.META_INFO_TITLE, t("Autore") to Document.META_INFO_AUTHOR,
        t("Argomento") to Document.META_INFO_SUBJECT, t("Programma") to Document.META_INFO_CREATOR,
        t("Formato") to Document.META_FORMAT, t("Protezione") to Document.META_ENCRYPTION,
    ).mapNotNull { (name, key) -> doc.getMetaData(key)?.trim()?.takeIf(String::isNotEmpty)?.let { name to it } }

    val encrypted get() = pdf != null && doc.getMetaData(Document.META_ENCRYPTION).let { it != null && it != "None" }
    val hasXfa get() = pdf?.hasXFAForm() == true
    val signatures get() = pdf?.countSignatures() ?: 0

    fun size(i: Int): Pair<Float, Float> = bounds(i).let { it.x1 - it.x0 to it.y1 - it.y0 }

    internal fun bounds(i: Int): Rect = loaded(i).page.bounds

    internal fun Rect.box(o: Rect) = Box(x0 - o.x0, y0 - o.y0, x1 - o.x0, y1 - o.y0)

    internal fun Quad.box(o: Rect) = toRect().box(o)

    /** Disegna un riquadro della pagina; le coordinate sono pixel alla scala indicata. Restituisce pixel ARGB. */
    fun render(i: Int, scale: Float, x: Int, y: Int, w: Int, h: Int): IntArray {
        val page = loaded(i).page
        val o = page.bounds
        val pix = Pixmap(ColorSpace.DeviceBGR, x, y, w, h, true)
        try {
            pix.clear(255)
            val dev = DrawDevice(pix)
            try {
                page.run(dev, Matrix(scale, 0f, 0f, scale, -o.x0 * scale, -o.y0 * scale), null)
                dev.close()
            } finally {
                dev.destroy()
            }
            return pix.pixels
        } finally {
            pix.destroy()
        }
    }

    fun savePng(i: Int, scale: Float, out: File) {
        val page = loaded(i).page
        val pix = page.toPixmap(Matrix(scale, scale), ColorSpace.DeviceRGB, false, true)
        try {
            pix.saveAsPNG(out.path)
        } finally {
            pix.destroy()
        }
    }

    internal fun text(i: Int): StructuredText = loaded(i).let { l -> l.text ?: l.page.toStructuredText("").also { l.text = it } }

    fun paragraphs(i: Int): List<Paragraph> {
        val o = bounds(i)
        val out = ArrayList<Paragraph>()
        var last: Box? = null                                // l'ultima riga aggiunta
        for (block in text(i).blocks.orEmpty()) {
            var fresh = true
            for (line in block.lines.orEmpty()) {
                val s = String(line.chars.map { it.c }.toIntArray(), 0, line.chars.size).trim()
                if (s.isEmpty()) continue
                val b = line.bbox.box(o)
                val open = out.lastOrNull()
                if (open != null && (!fresh || last != null && continues(open.text, last, s, b))) {
                    out[out.size - 1] = Paragraph(i, join(open.text, s), open.box.union(b))
                } else {
                    out += Paragraph(i, s, b)
                }
                fresh = false
                last = b
            }
        }
        return out
    }

    /** Con le righe molto distanziate MuPDF fa di ognuna un blocco: qui si ricuce la frase lasciata a metà. */
    private fun continues(before: String, a: Box, after: String, b: Box): Boolean =
        after[0].isLowerCase() && before.last() !in ".!?:;" && b.y0 > a.y0 && b.y0 - a.y1 < a.height * .9f &&
            Math.abs(a.height - b.height) < a.height * .15f && a.x0 < b.x1 && b.x0 < a.x1

    private fun join(a: String, b: String): String =
        if (a.length > 1 && a.last() in "-\u00ad\u2010" && a[a.length - 2].isLetter() && b[0].isLowerCase()) a.dropLast(1) + b else "$a $b"

    fun plainText(): String = (0 until pageCount).joinToString("\n\n") { i -> paragraphs(i).joinToString("\n") { it.text } }

    fun find(i: Int, needle: String): List<Hit> {
        if (needle.isBlank()) return emptyList()
        val o = bounds(i)
        return loaded(i).page.search(needle).orEmpty().map { quads -> Hit(i, quads.map { it.box(o) }) }
    }

    fun links(i: Int): List<PageLink> {
        val o = bounds(i)
        return loaded(i).page.links.orEmpty().map { l ->
            val uri = l.uri.orEmpty()
            val (page, y) = if (external(uri)) -1 to 0f else target(uri)
            PageLink(l.bounds.box(o), uri, page, y)
        }
    }

    private fun external(uri: String) = Regex("^[A-Za-z][A-Za-z0-9+.-]*:").containsMatchIn(uri) && !uri.startsWith("file:")

    private fun target(uri: String): Pair<Int, Float> = try {
        val d = doc.resolveLinkDestination(uri)
        doc.pageNumberFromLocation(d) to (if (d.hasY()) d.y else 0f)
    } catch (_: RuntimeException) {
        -1 to 0f
    }

    fun outline(): List<Entry> {
        val out = ArrayList<Entry>()
        fun walk(items: Array<Outline>?, level: Int) {
            for (e in items.orEmpty()) {
                val uri = e.uri.orEmpty()
                val (page, y) = if (uri.isEmpty() || external(uri)) -1 to 0f else target(uri)
                out += Entry(e.title?.trim().orEmpty().ifEmpty { t("Senza titolo") }, level, page, y, uri)
                if (level < 12) walk(e.down, level + 1)
            }
        }
        walk(doc.loadOutline(), 0)
        return out
    }

    /** Testo tra due punti della pagina; con [words] la selezione si allarga alle parole intere. */
    fun select(i: Int, ax: Float, ay: Float, bx: Float, by: Float, words: Boolean = true): Selection? {
        val o = bounds(i)
        val a = Point(ax + o.x0, ay + o.y0)
        val b = Point(bx + o.x0, by + o.y0)
        val t = text(i)
        if (words) t.snapSelection(a, b, StructuredText.SELECT_WORDS)
        val quads = t.highlight(a, b).orEmpty()
        val s = t.copy(a, b).orEmpty().trim()
        return if (quads.isEmpty() || s.isEmpty()) null else Selection(i, quads.map { it.box(o) }, s)
    }

    // ---- annotazioni

    internal fun annots(i: Int): List<PDFAnnotation> = loaded(i).let { l ->
        l.annots ?: (l.page as? PDFPage)?.annotations.orEmpty().toList().also { l.annots = it }
    }

    fun notes(i: Int): List<Note> {
        val o = bounds(i)
        return annots(i).mapIndexedNotNull { n, a ->
            val type = a.type
            if (type == PDFAnnotation.TYPE_POPUP || type == PDFAnnotation.TYPE_LINK || a.flags and PDFAnnotation.IS_HIDDEN != 0) {
                null
            } else {
                Note(i, n, type, a.bounds.box(o), a.contents.orEmpty(), argb(a), type in MOVABLE, type in RESIZABLE)
            }
        }
    }

    private fun argb(a: PDFAnnotation): Int {
        val c = try {
            if (a.type == PDFAnnotation.TYPE_FREE_TEXT) a.defaultAppearance.color else a.color
        } catch (_: RuntimeException) {
            null
        } ?: return 0xff888888.toInt()
        fun v(f: Float) = (f.coerceIn(0f, 1f) * 255).toInt()
        return when (c.size) {
            1 -> 0xff shl 24 or (v(c[0]) * 0x10101)
            3 -> 0xff shl 24 or (v(c[0]) shl 16) or (v(c[1]) shl 8) or v(c[2])
            else -> 0xff888888.toInt()
        }
    }

    internal fun rgb(color: Int) =
        floatArrayOf((color shr 16 and 255) / 255f, (color shr 8 and 255) / 255f, (color and 255) / 255f)

    /** Una modifica annullabile per intero; se fallisce il documento resta com'era. */
    internal fun <T> edit(name: String, page: Int?, block: (PDFDocument) -> T): T {
        val d = pdf ?: throw IllegalStateException(t("Solo i PDF si possono modificare"))
        d.beginOperation(name)
        val out = try {
            block(d)
        } catch (e: Throwable) {
            d.abandonOperation()
            forget()
            throw e
        }
        d.endOperation()
        touched(page)
        return out
    }

    internal fun pdfPage(i: Int) = loaded(i).page as PDFPage

    internal fun create(i: Int, type: Int, name: String, block: (PDFAnnotation, Rect) -> Unit) = edit(name, i) {
        val page = pdfPage(i)
        val o = page.bounds
        val a = page.createAnnotation(type)
        block(a, o)
        a.update()
        page.update()
    }

    fun mark(sel: Selection, kind: Mark, color: Int) = when (kind) {
        Mark.HIGHLIGHT -> markup(sel, PDFAnnotation.TYPE_HIGHLIGHT, t("Evidenzia"), color)
        Mark.UNDERLINE -> markup(sel, PDFAnnotation.TYPE_UNDERLINE, t("Sottolinea"), color)
        Mark.STRIKE -> markup(sel, PDFAnnotation.TYPE_STRIKE_OUT, t("Barra"), color)
        Mark.REDACT -> markup(sel, PDFAnnotation.TYPE_REDACT, t("Segna da oscurare"), null)
    }

    private fun markup(sel: Selection, type: Int, name: String, color: Int?) = create(sel.page, type, name) { a, o ->
        if (color != null) a.color = rgb(color)
        a.quadPoints = sel.boxes.map { Quad(Rect(it.x0 + o.x0, it.y0 + o.y0, it.x1 + o.x0, it.y1 + o.y0)) }.toTypedArray()
    }

    fun redactArea(i: Int, b: Box) = create(i, PDFAnnotation.TYPE_REDACT, t("Segna da oscurare")) { a, o ->
        a.rect = Rect(b.x0 + o.x0, b.y0 + o.y0, b.x1 + o.x0, b.y1 + o.y0)
    }

    fun ink(i: Int, strokes: List<List<Pair<Float, Float>>>, color: Int, width: Float) =
        create(i, PDFAnnotation.TYPE_INK, t("Disegna")) { a, o ->
            a.color = rgb(color)
            a.borderWidth = width
            a.inkList = strokes.map { s -> s.map { Point(it.first + o.x0, it.second + o.y0) }.toTypedArray() }.toTypedArray()
        }

    fun shape(i: Int, kind: Shape, ax: Float, ay: Float, bx: Float, by: Float, color: Int, width: Float) {
        val type = when (kind) {
            Shape.RECT -> PDFAnnotation.TYPE_SQUARE
            Shape.ELLIPSE -> PDFAnnotation.TYPE_CIRCLE
            else -> PDFAnnotation.TYPE_LINE
        }
        create(i, type, t("Forma")) { a, o ->
            a.color = rgb(color)
            a.borderWidth = width
            if (type == PDFAnnotation.TYPE_LINE) {
                a.setLine(Point(ax + o.x0, ay + o.y0), Point(bx + o.x0, by + o.y0))
                if (kind == Shape.ARROW) a.setLineEndingStyles(PDFAnnotation.LINE_ENDING_NONE, PDFAnnotation.LINE_ENDING_OPEN_ARROW)
            } else {
                val b = Box.of(ax, ay, bx, by)
                a.rect = Rect(b.x0 + o.x0, b.y0 + o.y0, b.x1 + o.x0, b.y1 + o.y0)
            }
        }
    }

    fun textBox(i: Int, x: Float, y: Float, text: String, color: Int, size: Float) =
        create(i, PDFAnnotation.TYPE_FREE_TEXT, t("Casella di testo")) { a, o ->
            a.setDefaultAppearance("Helv", size, rgb(color))
            a.borderWidth = 0f
            a.rect = textRect(text, size, x + o.x0, y + o.y0, o)
            a.contents = text
        }

    /** Spazio per il testo: larghezza stimata per eccesso, senza uscire dalla pagina. */
    private fun textRect(text: String, size: Float, x: Float, y: Float, o: Rect): Rect {
        val lines = text.split('\n')
        val want = lines.maxOf { it.length } * size * .6f + size
        val w = want.coerceIn(size * 3, maxOf(size * 3, o.x1 - x - 4))
        val rows = lines.sumOf { maxOf(1, Math.ceil(((it.length * size * .6f + size) / w).toDouble()).toInt()) }
        return Rect(x, y, x + w, y + rows * size * 1.25f + size * .5f)
    }

    fun stickyNote(i: Int, x: Float, y: Float, text: String, color: Int) =
        create(i, PDFAnnotation.TYPE_TEXT, t("Nota")) { a, o ->
            a.color = rgb(color)
            a.rect = Rect(x + o.x0, y + o.y0, x + o.x0 + 20, y + o.y0 + 20)
            a.contents = text
        }

    private fun change(n: Note, name: String, block: (PDFAnnotation) -> Unit) = edit(name, n.page) {
        val a = annots(n.page)[n.index]
        block(a)
        a.update()
        pdfPage(n.page).update()
    }

    fun setText(n: Note, text: String) = change(n, t("Modifica nota")) { a ->
        if (a.type == PDFAnnotation.TYPE_FREE_TEXT) {
            val r = a.rect
            val size = a.defaultAppearance.size.let { if (it > 0) it else 12f }
            val need = textRect(text, size, r.x0, r.y0, pdfPage(n.page).bounds)
            a.rect = Rect(r.x0, r.y0, maxOf(r.x1, need.x1), maxOf(r.y1, need.y1))
        }
        a.contents = text
    }

    fun setColor(n: Note, color: Int) = change(n, t("Cambia colore")) { a ->
        if (a.type == PDFAnnotation.TYPE_FREE_TEXT) {
            val da = a.defaultAppearance
            a.setDefaultAppearance(da.font, da.size, rgb(color))
        } else {
            a.color = rgb(color)
        }
    }

    /** Sposta e ridimensiona: i punti dei disegni si riportano nel nuovo riquadro. */
    fun place(n: Note, to: Box) = change(n, t("Sposta")) { a ->
        val o = pdfPage(n.page).bounds
        val from = n.box
        val fx = if (from.width > 1) to.width / from.width else 1f
        val fy = if (from.height > 1) to.height / from.height else 1f
        fun at(p: Point) = Point(o.x0 + to.x0 + (p.x - o.x0 - from.x0) * fx, o.y0 + to.y0 + (p.y - o.y0 - from.y0) * fy)
        when (a.type) {
            PDFAnnotation.TYPE_INK -> a.inkList = a.inkList.map { s -> s.map(::at).toTypedArray() }.toTypedArray()
            PDFAnnotation.TYPE_LINE -> a.line.let { (p, q) -> a.setLine(at(p), at(q)) }
            PDFAnnotation.TYPE_STAMP -> frame(a, pdfPage(n.page), Rect(to.x0 + o.x0, to.y0 + o.y0, to.x1 + o.x0, to.y1 + o.y0))
            else -> a.rect = a.rect.let { r -> at(Point(r.x0, r.y0)).let { p -> at(Point(r.x1, r.y1)).let { q -> Rect(p.x, p.y, q.x, q.y) } } }
        }
    }

    /** I timbri tengono il loro disegno: si cambia solo il riquadro, senza che MuPDF lo rifaccia da capo. */
    internal fun frame(a: PDFAnnotation, page: PDFPage, r: Rect) {
        val m = page.transform.invert()
        val q = r.transform(m)
        val list = pdf!!.newArray()
        for (v in floatArrayOf(minOf(q.x0, q.x1), minOf(q.y0, q.y1), maxOf(q.x0, q.x1), maxOf(q.y0, q.y1))) list.push(v)
        a.`object`.put("Rect", list)
    }

    fun delete(n: Note) = edit(t("Elimina annotazione"), n.page) {
        pdfPage(n.page).deleteAnnotation(annots(n.page)[n.index])
    }

    /**
     * La gomma: toglie ciò che sta sotto il dito. Di un disegno a mano libera toglie solo il tratto toccato.
     * Restituisce falso se lì non c'è niente.
     */
    fun eraseAt(i: Int, x: Float, y: Float, slack: Float): Boolean {
        val o = bounds(i)
        val list = annots(i)
        for (k in list.indices.reversed()) {
            val a = list[k]
            if (a.type in KEPT || !a.bounds.box(o).contains(x, y, slack)) continue
            if (a.type != PDFAnnotation.TYPE_INK) {
                delete(Note(i, k, a.type, a.bounds.box(o), "", 0, false))
                return true
            }
            val strokes = a.inkList
            val hit = strokes.indexOfFirst { s -> near(s, x + o.x0, y + o.y0, slack + a.border / 2) }
            if (hit < 0) continue
            if (strokes.size == 1) delete(Note(i, k, a.type, a.bounds.box(o), "", 0, false)) else edit(t("Cancella tratto"), i) {
                a.inkList = strokes.filterIndexed { n, _ -> n != hit }.toTypedArray()
                a.update()
                pdfPage(i).update()
            }
            return true
        }
        return false
    }

    private fun near(s: Array<com.artifex.mupdf.fitz.Point>, x: Float, y: Float, reach: Float): Boolean = s.indices.any { n ->
        val a = s[maxOf(0, n - 1)]
        val b = s[n]
        val l = (b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y)
        val t = if (l == 0f) 0f else (((x - a.x) * (b.x - a.x) + (y - a.y) * (b.y - a.y)) / l).coerceIn(0f, 1f)
        Math.hypot((x - a.x - t * (b.x - a.x)).toDouble(), (y - a.y - t * (b.y - a.y)).toDouble()) <= reach
    }

    /** Il nome completo di un campo firma ancora vuoto; null se è già firmato. */
    fun emptySignature(f: Field): String? {
        val w = widgets(f.page)[f.index]
        if (w.isSigned) return null
        val names = ArrayList<String>()
        var o: PDFObject? = w.`object`
        while (o != null && !o.isNull && names.size < 20) {
            o.get("T")?.takeIf { it.isString }?.let { names += it.asString() }
            o = o.get("Parent")
        }
        return names.reversed().joinToString(".")
    }

    fun pendingRedactions(): Int = (0 until pageCount).sumOf { i -> annots(i).count { it.type == PDFAnnotation.TYPE_REDACT } }

    /** Toglie davvero testo, pixel e disegni sotto le aree segnate. Definitivo dal salvataggio, che riscrive il file. */
    fun applyRedactions(): Int {
        if (pdf == null) return 0
        var done = 0
        for (i in 0 until pageCount) {
            val n = annots(i).count { it.type == PDFAnnotation.TYPE_REDACT }
            if (n == 0) continue
            pdfPage(i).applyRedactions(true, PDFPage.REDACT_IMAGE_PIXELS, PDFPage.REDACT_LINE_ART_REMOVE_IF_TOUCHED, PDFPage.REDACT_TEXT_REMOVE)
            done += n
        }
        if (done > 0) {
            rewrite = true
            version++
            forget()
        }
        return done
    }

    // ---- moduli

    private fun widgets(i: Int): List<PDFWidget> = loaded(i).let { l ->
        l.widgets ?: (l.page as? PDFPage)?.widgets.orEmpty().toList().also { l.widgets = it }
    }

    fun fields(i: Int): List<Field> {
        val o = bounds(i)
        return widgets(i).mapIndexed { n, w ->
            val type = w.fieldType
            val options = if (w.isChoice) w.options.orEmpty().toList() else emptyList()
            Field(i, n, type, w.bounds.box(o), w.label.orEmpty(), w.value.orEmpty(), w.isReadOnly,
                w.isText && w.isMultiline, w.isText && w.isPassword, if (w.isText) w.maxLen else 0, options)
        }
    }

    fun fill(f: Field, value: String) = edit(t("Compila modulo"), null) {
        val w = widgets(f.page)[f.index]
        if (w.isChoice) w.setChoiceValue(value) else w.setTextValue(value)
        pdfPage(f.page).update()
    }

    fun toggle(f: Field) = edit(t("Compila modulo"), null) {
        widgets(f.page)[f.index].toggle()
        pdfPage(f.page).update()
    }

    // ---- pagine

    fun rotate(list: Collection<Int>, by: Int) = edit(t("Ruota pagine"), null) { d ->
        for (i in list) {
            val p = d.findPage(i)
            val now = p.getInheritable("Rotate")?.takeIf { it.isNumber }?.asInteger() ?: 0
            p.put("Rotate", ((now + by) % 360 + 360) % 360)
        }
    }

    fun deletePages(list: Collection<Int>) {
        val gone = list.toSet()
        val keep = (0 until pageCount).filter { it !in gone }
        require(keep.isNotEmpty()) { t("Almeno una pagina deve restare") }
        arrange(keep, t("Elimina pagine"))
    }

    /** Sposta le pagine scelte, in ordine, prima della pagina [before] (contata prima dello spostamento). */
    fun movePages(list: Collection<Int>, before: Int): Int {
        val moving = list.sorted()
        val rest = (0 until pageCount).filter { it !in moving }
        val at = rest.count { it < before }
        arrange(rest.take(at) + moving + rest.drop(at), t("Sposta pagine"))
        return at
    }

    private fun arrange(order: List<Int>, name: String) = edit(name, null) {
        forget()
        it.rearrangePages(order.toIntArray())
    }

    fun duplicate(list: Collection<Int>) = edit(t("Duplica pagine"), null) { d ->
        for (i in list.sortedDescending()) d.place(i + 1, d.register(copyPage(d, d.findPage(i))))
    }

    internal fun copyPage(d: PDFDocument, src: com.artifex.mupdf.fitz.PDFObject) = d.newDictionary().also { out ->
        out.put("Type", d.newName("Page"))
        for (k in listOf("Resources", "MediaBox", "CropBox", "Rotate")) {
            src.getInheritable(k)?.takeIf { !it.isNull }?.let { out.put(k, it) }
        }
        for (k in listOf("Contents", "Group", "UserUnit")) src.get(k)?.takeIf { !it.isNull }?.let { out.put(k, it) }
    }

    fun insertBlank(at: Int) {
        val (w, h) = size((at - 1).coerceIn(0, pageCount - 1))
        edit(t("Pagina vuota"), null) { d -> d.place(at, d.addPage(Rect(0f, 0f, w, h), 0, d.newDictionary(), "")) }
    }

    /** Inserisce un PDF o un'immagine prima della pagina [at]; restituisce quante pagine sono state aggiunte. */
    fun insertFile(at: Int, src: File, password: String? = null): Int = open(src, password).use { other ->
        edit(t("Inserisci file"), null) { d -> append(d, other, at) }
    }

    /** Copia le pagine scelte in un nuovo file. */
    fun extract(list: Collection<Int>, out: File) {
        val d = pdf ?: throw IllegalStateException(t("Solo i PDF si possono dividere"))
        val target = PDFDocument()
        try {
            val map = target.newPDFGraftMap()
            list.sorted().forEachIndexed { n, i -> map.graftPage(n, d, i) }
            map.destroy()
            target.save(out.path, CLEAN)
        } finally {
            target.destroy()
        }
    }

    // ---- cronologia e salvataggio

    val canUndo get() = pdf?.canUndo() == true
    val canRedo get() = pdf?.canRedo() == true

    fun undo() {
        pdf?.takeIf { it.canUndo() }?.let {
            forget()
            it.undo()
            touched()
        }
    }

    fun redo() {
        pdf?.takeIf { it.canRedo() }?.let {
            forget()
            it.redo()
            touched()
        }
    }

    /**
     * Scrive il documento in [out]. Quando si può aggiunge solo le modifiche in coda: così le firme già presenti
     * restano verificabili. Il file scritto viene riaperto per controllo prima di darlo per buono.
     */
    fun save(out: File, password: String? = null) {
        val d = pdf
        if (d == null) {
            file.copyTo(out, overwrite = true)
            return
        }
        if (!rewrite && !d.isRedacted && d.canBeSavedIncrementally()) {
            file.copyTo(out, overwrite = true)
            if (d.hasUnsavedChanges()) {
                d.save(out.path, "incremental")
                chain(out)
            }
        } else {
            compact(d, out, CLEAN)
        }
        verify(out, password)
    }

    /**
     * Dopo il primo salvataggio MuPDF 1.24 indica come tabella precedente quella del file che ha scritto lui, ma le modifiche si
     * aggiungono sempre all'originale: il secondo file risulterebbe illeggibile. Qui si rimette l'indirizzo giusto.
     */
    private fun chain(out: File) {
        val at = file.length()
        val start = RandomAccessFile(file, "r").use { f ->
            val b = ByteArray(minOf(2048, at).toInt())
            f.seek(at - b.size)
            f.readFully(b)
            Regex("startxref\\s+(\\d+)").findAll(String(b, Charsets.ISO_8859_1)).lastOrNull()?.groupValues?.get(1) ?: return
        }
        RandomAccessFile(out, "rw").use { f ->
            val b = ByteArray((f.length() - at).toInt())
            f.seek(at)
            f.readFully(b)
            val m = Regex("/Prev (\\d+)").findAll(String(b, Charsets.ISO_8859_1)).lastOrNull()?.groups?.get(1) ?: return
            if (m.value == start) return
            f.seek(at + m.range.first)
            f.write(start.toByteArray())
            f.write(b, m.range.last + 1, b.size - m.range.last - 1)
            f.setLength(f.filePointer)
        }
    }

    /**
     * Riscrive il file da capo passando da una copia: la pulizia rinumera gli oggetti, e farla sul documento aperto
     * lascerebbe la cronologia di annulla e ripeti con riferimenti sbagliati.
     */
    private fun compact(d: PDFDocument, out: File, options: String) {
        val plain = File(out.path + ".intero.pdf")
        try {
            d.save(plain.path, "decrypt")
            val copy = Document.openDocument(plain.path) as PDFDocument
            try {
                copy.save(out.path, options)
            } finally {
                copy.destroy()
            }
        } finally {
            plain.delete()
        }
    }

    /** Copia riscritta per intero, più leggera e senza residui delle versioni precedenti. */
    fun saveClean(out: File, password: String? = null) {
        compact(pdf ?: throw IllegalStateException(t("Solo i PDF")), out, CLEAN)
        verify(out, password)
    }

    /** Copia protetta con AES-256, oppure senza password se [user] è vuota. */
    fun saveProtected(out: File, user: String, owner: String, allowPrint: Boolean, allowCopy: Boolean, allowEdit: Boolean) {
        val d = pdf ?: throw IllegalStateException(t("Solo i PDF"))
        if (user.isEmpty()) {
            compact(d, out, "$CLEAN,decrypt")
            verify(out, null)
            return
        }
        checkPassword(user)?.let { throw IllegalArgumentException(it) }
        checkPassword(owner)?.let { throw IllegalArgumentException(it) }
        var p = -1 and 3.inv()                                    // bit riservati, ISO 32000-2 tabella 22
        if (!allowPrint) p = p and (4 or 2048).inv()
        if (!allowCopy) p = p and 16.inv()
        if (!allowEdit) p = p and (8 or 32 or 256 or 1024).inv()
        compact(d, out, "$ENCRYPTED,encrypt=aes-256,user-password=$user,owner-password=$owner,permissions=$p")
        verify(out, user)
    }

    fun markSaved() {
        savedVersion = version
    }

    /** Il documento prende il posto di un altro già mostrato: le immagini tenute da parte per quello non valgono più. */
    fun follow(before: Int) {
        version = before + 1
        savedVersion = version
    }

    fun markDraft() {
        savedVersion = version - 1
    }

    private fun verify(out: File, password: String?) {
        val d = Document.openDocument(out.path)
        try {
            // needsPassword() prova la password vuota e fa dimenticare quella giusta: si chiama una volta sola.
            if (d.needsPassword()) {
                if (password == null) return
                check(d.authenticatePassword(password)) { t("La password del file scritto non corrisponde") }
            }
            check(d.countPages() == pageCount) { t("Il file scritto non è completo") }
        } finally {
            d.destroy()
        }
    }

    companion object {
        const val PDF = "application/pdf"
        internal const val CLEAN = "garbage=3,compress,compress-fonts,objstms"

        /** Senza i flussi di oggetti: MuPDF 1.24 cifra male i file che li usano. */
        private const val ENCRYPTED = "garbage=3,compress,compress-fonts"
        private val MOVABLE = setOf(
            PDFAnnotation.TYPE_TEXT, PDFAnnotation.TYPE_FREE_TEXT, PDFAnnotation.TYPE_SQUARE, PDFAnnotation.TYPE_CIRCLE,
            PDFAnnotation.TYPE_LINE, PDFAnnotation.TYPE_INK, PDFAnnotation.TYPE_STAMP,
        )

        /** La gomma non tocca collegamenti, campi, aree da oscurare e allegati. */
        private val KEPT = setOf(PDFAnnotation.TYPE_REDACT, PDFAnnotation.TYPE_LINK, PDFAnnotation.TYPE_WIDGET, PDFAnnotation.TYPE_POPUP, PDFAnnotation.TYPE_FILE_ATTACHMENT)

        private val RESIZABLE = setOf(PDFAnnotation.TYPE_FREE_TEXT, PDFAnnotation.TYPE_SQUARE, PDFAnnotation.TYPE_CIRCLE, PDFAnnotation.TYPE_STAMP, PDFAnnotation.TYPE_INK,
            PDFAnnotation.TYPE_LINE)

        fun typeName(type: Int) = when (type) {
            PDFAnnotation.TYPE_TEXT -> t("Nota")
            PDFAnnotation.TYPE_FREE_TEXT -> t("Testo")
            PDFAnnotation.TYPE_LINE -> t("Linea")
            PDFAnnotation.TYPE_SQUARE -> t("Rettangolo")
            PDFAnnotation.TYPE_CIRCLE -> t("Ellisse")
            PDFAnnotation.TYPE_HIGHLIGHT -> t("Evidenziazione")
            PDFAnnotation.TYPE_UNDERLINE, PDFAnnotation.TYPE_SQUIGGLY -> t("Sottolineatura")
            PDFAnnotation.TYPE_STRIKE_OUT -> t("Testo barrato")
            PDFAnnotation.TYPE_REDACT -> t("Da oscurare")
            PDFAnnotation.TYPE_STAMP -> t("Timbro")
            PDFAnnotation.TYPE_INK -> t("Disegno")
            PDFAnnotation.TYPE_FILE_ATTACHMENT -> t("Allegato")
            else -> t("Annotazione")
        }

        /** MuPDF separa le opzioni con la virgola e usa al massimo 127 byte: meglio dirlo che salvare un'altra password. */
        fun checkPassword(p: String): String? = when {
            ',' in p -> t("La password non può contenere virgole")
            p.toByteArray().size > 120 -> t("La password è troppo lunga")
            else -> null
        }

        fun open(file: File, password: String? = null): Engine {
            // I documenti d'ufficio diventano prima una pagina XHTML: MuPDF li impagina come un libro.
            val office = Office.kind(file)
            val doc = Document.openDocument((office?.let { Office.convert(file, it) } ?: file).path)      // il tipo si riconosce dal contenuto e dall'estensione
            try {
                if (doc.needsPassword() && (password == null || !doc.authenticatePassword(password))) {
                    throw PasswordNeeded(password != null)
                }
                if (doc.isReflowable) if (office?.sheet == true) doc.layout(842f, 595f, 10f) else doc.layout(420f, 595f, 11f)
                check(doc.countPages() > 0) { t("Il documento non ha pagine") }
                return Engine(doc, file)
            } catch (e: Throwable) {
                doc.destroy()
                throw e
            }
        }

        /** Unisce PDF e immagini, nell'ordine dato, in un nuovo file. */
        fun merge(files: List<File>, out: File) {
            val d = PDFDocument()
            try {
                for (f in files) {
                    if (isImage(f)) addImage(d, f) else open(f).use { append(d, it, d.countPages()) }
                }
                check(d.countPages() > 0) { t("Nessuna pagina da unire") }
                d.save(out.path, CLEAN)
            } finally {
                d.destroy()
            }
        }

        /** Un'immagine diventa un PDF di una pagina, così si annota, si firma e soprattutto se ne riconosce il testo. */
        fun picture(f: File, out: File) = merge(listOf(Photos.usable(f)), out)

        private fun append(d: PDFDocument, other: Engine, at: Int): Int {
            val src = other.pdf ?: throw IllegalArgumentException(t("Si possono unire solo PDF e immagini"))
            val map = d.newPDFGraftMap()
            for (i in 0 until other.pageCount) map.graftPage(at + i, src, i)
            map.destroy()
            return other.pageCount
        }

        fun isImage(f: File): Boolean {
            val b = ByteArray(12)
            if (f.inputStream().use { it.read(b) } < 12) return false
            val s = String(b, Charsets.ISO_8859_1)
            return s.startsWith("\u00ff\u00d8\u00ff") || s.startsWith("\u0089PNG") || s.startsWith("GIF8") ||
                s.startsWith("BM") || s.startsWith("II*\u0000") || s.startsWith("MM\u0000*")
        }

        /** Una foto diventa una pagina larga al massimo come un A4, dritta secondo l'orientamento dello scatto. */
        private fun addImage(d: PDFDocument, f: File) {
            val img = Image(f.path)
            val iw = img.width.toFloat()
            val ih = img.height.toFloat()
            val o = img.orientation
            val scale = minOf(595f / minOf(iw, ih), 842f / maxOf(iw, ih))
            val w = iw * scale
            val h = ih * scale
            val res = d.newDictionary()
            val xo = d.newDictionary()
            xo.put("Im0", d.addImage(img))
            res.put("XObject", xo)
            val rotate = if (o in 1..8) (o - 1) % 4 * 90 else 0          // gradi in senso antiorario, come li indica MuPDF
            val content = String.format(Locale.ROOT, "q %.3f 0 0 %.3f 0 0 cm /Im0 Do Q", w, h)
            d.place(d.countPages(), d.addPage(Rect(0f, 0f, w, h), (360 - rotate) % 360, res, Buffer().apply { writeLine(content) }))
        }
    }
}
