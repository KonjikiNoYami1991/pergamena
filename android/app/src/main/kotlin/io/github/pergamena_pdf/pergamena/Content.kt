package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.Buffer
import com.artifex.mupdf.fitz.Font
import com.artifex.mupdf.fitz.Image
import com.artifex.mupdf.fitz.Matrix
import com.artifex.mupdf.fitz.PDFAnnotation
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.PDFObject
import com.artifex.mupdf.fitz.PDFPage
import com.artifex.mupdf.fitz.Point
import com.artifex.mupdf.fitz.Quad
import com.artifex.mupdf.fitz.Rect
import com.artifex.mupdf.fitz.StructuredTextWalker
import java.io.File
import java.util.Locale
import kotlin.math.abs

/** Aspetto di una lettera: carattere, corpo e colore. */
data class Look(val font: String, val size: Float, val color: Int)

internal class Glyph(val c: Int, val x: Float, val y: Float, val look: Look, val box: Box, val level: Boolean)

/** Un pezzo di testo scritto nella pagina, che si può riscrivere o spostare. Le righe conservano i loro a capo. */
class TextPiece internal constructor(val page: Int, internal val lines: List<List<Glyph>>, val box: Box, internal val looks: List<Look>, val text: String) {
    val color get() = looks.groupingBy { it.color }.eachCount().maxByOrNull { it.value }!!.key
    val size get() = looks.groupingBy { it.size }.eachCount().maxByOrNull { it.value }!!.key
}

/** Un'immagine della pagina; [index] è la sua posizione nell'elenco. */
class PagePicture internal constructor(val page: Int, val index: Int, val box: Box)

class Rewritten(val piece: TextPiece?, val sameFont: Boolean, val shrunk: Boolean)

private fun n(v: Float) = String.format(Locale.ROOT, "%.4f", v)

/**
 * Visita del testo di una pagina. Le versioni più recenti di MuPDF passano due parametri in più e segnalano la struttura:
 * i metodi in fondo servono a funzionare con entrambe.
 */
internal abstract class Walker : StructuredTextWalker {
    override fun onImageBlock(b: Rect, m: Matrix, image: Image) = Unit

    override fun beginTextBlock(b: Rect) = Unit

    override fun endTextBlock() = Unit

    override fun beginLine(b: Rect, mode: Int, dir: Point) = Unit

    override fun endLine() = Unit

    override fun onChar(c: Int, at: Point, font: Font, size: Float, q: Quad) = Unit

    @Suppress("unused")
    fun onChar(c: Int, at: Point, font: Font, size: Float, q: Quad, color: Int, flags: Int) = onChar(c, at, font, size, q)

    @Suppress("unused")
    fun beginStruct(standard: String?, raw: String?, index: Int) = Unit

    @Suppress("unused")
    fun endStruct() = Unit
}

/** Legge la pagina lettera per lettera, raggruppando le righe in paragrafi come li vede una persona. */
fun Engine.pieces(i: Int): List<TextPiece> {
    val o = bounds(i)
    val blocks = ArrayList<ArrayList<ArrayList<Glyph>>>()
    val names = HashMap<String, String>()
    text(i).walk(object : Walker() {
        override fun beginTextBlock(b: Rect) {
            blocks += ArrayList<ArrayList<Glyph>>()
        }
        override fun beginLine(b: Rect, mode: Int, dir: Point) {
            blocks.last() += ArrayList<Glyph>()
        }
        override fun onChar(c: Int, at: Point, font: Font, size: Float, q: Quad) {
            val level = abs(q.ul_y - q.ur_y) < .5f && q.ur_x >= q.ul_x
            blocks.last().last() += Glyph(c, at.x - o.x0, at.y - o.y0, Look(names.getOrPut(font.name) { font.name }, Math.round(size * 20) / 20f, 0), q.box(o), level)
        }
    })
    val out = ArrayList<TextPiece>()
    val lines = blocks.map { b -> b.map { line -> line.dropLastWhile { Character.isWhitespace(it.c) }.dropWhile { Character.isWhitespace(it.c) } }.filter { it.isNotEmpty() } }
    // Fin dove arriva la colonna di chi comincia a quell'altezza: serve a capire se una riga è finita o è andata a capo.
    val column = lines.flatten().groupBy { Math.round(it[0].box.x0) to it[0].look }.mapValues { (_, l) -> l.maxOf { it.last().box.x1 } }
    var open = ArrayList<List<Glyph>>()
    fun close() {
        if (open.isNotEmpty()) out += piece(i, open)
        open = ArrayList()
    }
    for (b in lines) {
        var fresh = true
        for (l in b) {
            val before = open.lastOrNull()
            if (before != null && fresh) {
                // Con le righe distanziate MuPDF fa di ognuna un blocco: si ricuce solo se la riga prima era piena.
                val size = before[0].look.size
                val gap = l[0].y - before[0].y
                val word = l.takeWhile { !Character.isWhitespace(it.c) }
                val edge = column[Math.round(l[0].box.x0) to l[0].look] ?: 0f
                val room = edge - before.last().box.x1
                val same = open.size == 1 || abs(gap - (before[0].y - open[open.size - 2][0].y)) < size * .15f
                if (l[0].look != before[0].look || abs(l[0].box.x0 - before[0].box.x0) > .8f || gap < size * .8f || gap > size * 1.9f || !same ||
                    word.last().box.x1 - word[0].box.x0 + size * .2f < room) close()
            }
            fresh = false
            if (before != null && open.isNotEmpty()) {
                val gap = l[0].y - before[0].y
                val size = before[0].look.size
                val short = open.size > 1 && before.last().box.x1 < open.dropLast(1).maxOf { it.last().box.x1 } - size * 6
                val bullet = String(Character.toChars(l[0].c)) in "•-–*▪◦" || Regex("^\\(?[0-9a-zA-Z]{1,2}[.)] ").containsMatchIn(l.take(5).joinToString("") { String(Character.toChars(it.c)) })
                if (gap < size * .5f || gap > size * 1.9f || abs(l[0].look.size - size) > size * .12f || short || bullet) close()
            }
            open += l
        }
    }
    close()
    return out
}

private fun Engine.piece(i: Int, lines: List<List<Glyph>>): TextPiece {
    val text = StringBuilder()
    val looks = ArrayList<Look>()
    lines.forEachIndexed { k, l ->
        // Il trattino a fine riga di una parola spezzata sparisce: la parola torna intera.
        val next = lines.getOrNull(k + 1)
        val split = next != null && l.size > 2 && l.last().c in intArrayOf(0x2d, 0xad, 0x2010) && Character.isLetter(l[l.size - 2].c) && Character.isLowerCase(next[0].c)
        for (g in if (split) l.dropLast(1) else l) {
            val s = String(Character.toChars(g.c))
            text.append(s)
            repeat(s.length) { looks += g.look }
        }
        if (next != null && !split) {
            text.append(' ')
            looks += l.last().look
        }
    }
    return TextPiece(i, lines, lines.flatten().map { it.box }.reduce(Box::union), looks, text.toString())
}

/** Il testo sotto il dito, con i colori veri presi dalla pagina disegnata. */
fun Engine.pieceAt(i: Int, x: Float, y: Float): TextPiece? =
    pieces(i).filter { it.box.contains(x, y, 4f) }.minByOrNull { it.box.width * it.box.height }?.let(::colored)

internal fun Engine.colored(p: TextPiece): TextPiece {
    val k = 3f
    val x0 = (p.box.x0 * k).toInt()
    val y0 = (p.box.y0 * k).toInt()
    val w = (p.box.width * k).toInt() + 2
    val h = (p.box.height * k).toInt() + 2
    val px = render(p.page, k, x0, y0, w, h)
    fun sample(boxes: List<Box>): Int {
        val seen = HashMap<Int, Int>()
        for (b in boxes) for (yy in ((b.y0 * k).toInt() - y0).coerceIn(0, h - 1)..((b.y1 * k).toInt() - y0).coerceIn(0, h - 1)) {
            for (xx in ((b.x0 * k).toInt() - x0).coerceIn(0, w - 1)..((b.x1 * k).toInt() - x0).coerceIn(0, w - 1)) seen.merge(px[yy * w + xx], 1, Int::plus)
        }
        val paper = seen.maxByOrNull { it.value }?.key ?: return 0xff000000.toInt()
        fun far(c: Int) = abs((c shr 16 and 255) - (paper shr 16 and 255)) + abs((c shr 8 and 255) - (paper shr 8 and 255)) + abs((c and 255) - (paper and 255))
        // Il colore pieno è quello più lontano dalla carta; i bordi sfumati stanno a metà strada.
        return seen.keys.maxByOrNull(::far)!! or 0xff000000.toInt()
    }
    val lines = p.lines.map { l ->
        val out = ArrayList<Glyph>()
        var a = 0
        while (a < l.size) {
            var b = a
            while (b < l.size && !Character.isWhitespace(l[b].c)) b++
            val word = l.subList(a, maxOf(b, a + 1))
            val c = if (b > a) sample(word.map { it.box }) else out.lastOrNull()?.look?.color ?: 0xff000000.toInt()
            word.forEach { out += Glyph(it.c, it.x, it.y, it.look.copy(color = c), it.box, it.level) }
            a = maxOf(b, a + 1)
        }
        out
    }
    return piece(p.page, lines)
}

// ---- scrivere nella pagina

/** Risorse proprie della pagina: spesso sono condivise con altre, e modificarle cambierebbe anche quelle. */
internal class PageWriter(private val d: PDFDocument, private val e: Engine, private val i: Int) {
    val page: PDFObject = d.findPage(i)
    private val o = e.bounds(i)
    private val out = StringBuilder()
    private val raw = StringBuilder()
    private var fonts: PdfFonts? = null
    private val res: PDFObject = copy(page.getInheritable("Resources")).also { page.put("Resources", it) }
    private val names = HashMap<Int, String>()

    private fun copy(o: PDFObject?): PDFObject = d.newDictionary().also { n ->
        if (o != null && o.isDictionary) for (k in o) n.put(k.asName(), o.get(k))
    }

    private fun name(kind: String, obj: PDFObject): String = names.getOrPut(obj.asIndirect()) {
        val group = copy(res.get(kind))
        res.put(kind, group)
        var n = 0
        while (group.get("Pg$n").let { it != null && !it.isNull }) n++
        group.put("Pg$n", obj)
        "Pg$n"
    }

    fun font(look: String, text: String) = (fonts ?: PdfFonts(d, page).also { fonts = it }).pick(look, text)

    fun rgb(c: Int) = listOf(c shr 16 and 255, c shr 8 and 255, c and 255).joinToString(" ") { n(it / 255f) }

    fun show(x: Float, y: Float, f: PdfFont, size: Float, color: Int, s: String, spacing: Float = 0f, slant: FloatArray? = null) {
        val (a, b) = slant?.let { it[0] to it[1] } ?: (1f to 0f)
        out.append("BT /${name("Font", f.obj)} ${n(size)} Tf ${n(spacing)} Tc ${rgb(color)} rg ${n(a)} ${n(b)} ${n(b)} ${n(-a)} ${n(x)} ${n(y)} Tm <${f.hex(s)}> Tj ET\n")
    }

    /** Testo che c'è ma non si vede: serve per cercare e copiare nelle pagine passate dall'OCR. */
    fun hidden(x: Float, y: Float, f: PdfFont, size: Float, stretch: Float, s: String, cos: Float = 1f, sin: Float = 0f) {
        out.append("BT 3 Tr /${name("Font", f.obj)} ${n(size)} Tf ${n(stretch * 100)} Tz ${n(cos)} ${n(sin)} ${n(sin)} ${n(-cos)} ${n(x)} ${n(y)} Tm <${f.hex(s)}> Tj ET\n")
    }

    fun image(obj: PDFObject, m: Matrix) {
        out.append("q ${n(m.a)} ${n(m.b)} ${n(m.c)} ${n(m.d)} ${n(m.e)} ${n(m.f)} cm /${name("XObject", obj)} Do Q\n")
    }

    /** Disegna un modulo nelle coordinate proprie del PDF, dove stanno i riquadri delle annotazioni. */
    fun form(obj: PDFObject, m: Matrix) {
        raw.append("q ${n(m.a)} ${n(m.b)} ${n(m.c)} ${n(m.d)} ${n(m.e)} ${n(m.f)} cm /${name("XObject", obj)} Do Q\n")
    }

    fun rect(b: Box, color: Int) {
        out.append("${rgb(color)} rg ${n(b.x0)} ${n(b.y0)} ${n(b.width)} ${n(b.height)} re f\n")
    }

    fun opacity(v: Float) {
        val g = d.newDictionary()
        g.put("ca", v)
        g.put("CA", v)
        out.append("/${name("ExtGState", d.register(g))} gs\n")
    }

    /** Aggiunge ciò che si è scritto sopra (o sotto) al contenuto che c'è già, isolandolo dal suo stato grafico. */
    fun finish(behind: Boolean = false) {
        if (out.isEmpty() && raw.isEmpty()) return
        val t = (e.loaded(i).page as PDFPage).transform            // da coordinate del PDF a pagina vista
        val m = t.concat(Matrix.Translate(-o.x0, -o.y0)).invert()
        val body = "q ${n(m.a)} ${n(m.b)} ${n(m.c)} ${n(m.d)} ${n(m.e)} ${n(m.f)} cm\n${out}Q\n$raw"
        val old = page.get("Contents")
        val list = d.newArray()
        fun stream(s: String) = d.addStream(Buffer().apply { writeBytes(s.toByteArray(Charsets.ISO_8859_1)) })
        if (behind) list.append(stream(body))
        list.append(stream("q\n"))
        if (old != null && old.isArray) for (k in 0 until old.size()) list.append(old.get(k)) else if (old != null && !old.isNull) list.append(old)
        list.append(stream(if (behind) "\nQ\n" else "\nQ\n$body"))
        page.put("Contents", list)
        out.clear()
        raw.clear()
    }
}

/** Una modifica al contenuto della pagina, che poi si ricarica da capo. */
internal fun <T> Engine.write(name: String, i: Int, block: (PageWriter) -> T): T = edit(name, i) { d ->
    val w = PageWriter(d, this, i)
    block(w).also { w.finish() }
}

/** Toglie il testo di certe righe e nient'altro: sfondi, linee e immagini restano. */
private fun Engine.erase(i: Int, bands: List<Box>, images: Boolean = false) {
    val page = pdfPage(i)
    val o = page.bounds
    val marks = bands.map { b ->
        page.createAnnotation(PDFAnnotation.TYPE_REDACT).also { a ->
            a.rect = Rect(b.x0 + o.x0, b.y0 + o.y0, b.x1 + o.x0, b.y1 + o.y0)
            a.update()
        }
    }
    // Una per volta: applyRedactions() eseguirebbe anche le aree segnate dalla persona e non ancora confermate.
    for (a in marks) {
        a.applyRedaction(false, if (images) PDFPage.REDACT_IMAGE_REMOVE else PDFPage.REDACT_IMAGE_NONE, PDFPage.REDACT_LINE_ART_NONE,
            if (images) PDFPage.REDACT_TEXT_NONE else PDFPage.REDACT_TEXT_REMOVE)
    }
    page.update()
}

private enum class Align { LEFT, CENTER, RIGHT, JUSTIFY }

private fun align(p: TextPiece): Align {
    if (p.lines.size < 2) return Align.LEFT
    val l = p.lines.map { it.first().box.x0 }
    val r = p.lines.map { it.last().box.x1 }
    val slack = p.size * .35f
    fun even(v: List<Float>) = v.max() - v.min() < slack
    return when {
        p.lines.size > 2 && even(l.drop(1)) && even(r.dropLast(1)) -> Align.JUSTIFY
        even(l.drop(1)) -> Align.LEFT
        even(r) -> Align.RIGHT
        even(l.zip(r) { a, b -> a + b }) -> Align.CENTER
        else -> Align.LEFT
    }
}

private class Bit(val s: String, val look: Look, val font: PdfFont, val width: Float)

/**
 * Riscrive un pezzo di testo. Le parole non toccate tengono carattere, corpo e colore, quelle nuove prendono l'aspetto
 * di ciò che le precede. Gli a capo si rifanno nella larghezza di prima, con lo stesso allineamento.
 */
fun Engine.rewrite(p: TextPiece, text: String, color: Int? = null, size: Float? = null, dx: Float = 0f, dy: Float = 0f, bold: Boolean? = null): Rewritten {
    require(p.lines.flatten().all { it.level }) { t("Il testo ruotato o in verticale non si può modificare") }
    val clean = text.replace("\r", "").trimEnd()
    val head = p.text.commonPrefixWith(clean).length
    val tail = minOf(p.text.commonSuffixWith(clean).length, minOf(p.text.length, clean.length) - head)
    val looks = clean.indices.map { k ->
        val base = when {
            k < head -> p.looks[k]
            k >= clean.length - tail -> p.looks[p.text.length - (clean.length - k)]
            else -> p.looks[(if (head > 0) head - 1 else 0).coerceIn(0, p.looks.size - 1)]
        }
        Look(if (bold == null) base.font else weight(base.font, bold), if (size == null) base.size else base.size * size / p.size, color ?: base.color)
    }
    var same = true
    var shrunk = false
    edit(if (clean == p.text && (dx != 0f || dy != 0f)) t("Sposta testo") else t("Modifica testo"), p.page) { d ->
        erase(p.page, p.lines.map { l ->
            // Una fascia sottile a metà delle lettere: le righe vicine, anche molto strette, non si toccano.
            val s = l[0].look.size
            Box(l.first().box.x0 + .2f, l[0].y - s * .36f, l.last().box.x1 - .2f, l[0].y - s * .2f)
        })
        forget()
        if (clean.isEmpty()) return@edit
        val w = PageWriter(d, this, p.page)
        val moved = dx != 0f || dy != 0f
        val lay = if (clean == p.text && size == null && bold == null) exact(p, w, color) else {
            val how = align(p)
            val pageWidth = size(p.page).first
            val wide = if (p.lines.size > 1) p.box.width + 1 else maxOf(p.box.width, pageWidth - p.box.x0 - minOf(p.box.x0, 40f))
            // Se sotto c'è altro testo, meglio stringere un poco che finirci sopra.
            val leading = if (p.lines.size > 1) (p.lines.last()[0].y - p.lines[0][0].y) / (p.lines.size - 1) else p.size * 1.25f
            val room = pieces(p.page).filter { it.box.y0 > p.box.y1 - p.size * .5f && it.box.x0 < p.box.x1 && it.box.x1 > p.box.x0 }.minOfOrNull { it.box.y0 }
                ?: size(p.page).second
            var k = 1f
            var rows = wrap(w, clean, looks, wide, k)
            val scale = (size ?: p.size) / p.size
            while (rows.size > p.lines.size && p.lines[0][0].y + (rows.size - 1) * leading * k * scale > room - p.size * .2f && k > .8f) {
                k -= .02f
                shrunk = true
                rows = wrap(w, clean, looks, wide, k)
            }
            place(p, rows, how, leading * k * scale, wide)
        }
        for ((x, y, b, extra) in lay) {
            if (!b.font.own) same = false
            w.show(x + dx, y + dy, b.font, b.look.size, b.look.color, b.s, extra)
        }
        w.finish()
        if (moved) shrunk = false
    }
    val again = if (clean.isEmpty()) null else pieces(p.page).filter { it.box.x0 < p.box.x1 + dx && it.box.x1 > p.box.x0 + dx }
        .minByOrNull { abs(it.lines[0][0].y - p.lines[0][0].y - dy) + abs(it.box.x0 - p.box.x0 - dx) / 10 }?.let(::colored)
    return Rewritten(again, same, shrunk)
}

private fun weight(font: String, bold: Boolean): String {
    val base = font.replace(Regex("(?i)[-,]?(semi|demi|extra)?bold"), "")
    return if (bold) "$base-Bold" else base
}

private data class Placed(val x: Float, val y: Float, val bit: Bit, val extra: Float)

/** Le stesse righe, allo stesso posto: per spostare o ricolorare senza rifare gli a capo. */
private fun exact(p: TextPiece, w: PageWriter, color: Int?): List<Placed> = p.lines.flatMap { line ->
    val out = ArrayList<Placed>()
    var a = 0
    while (a < line.size) {
        if (Character.isWhitespace(line[a].c)) {
            a++
            continue
        }
        var b = a
        while (b < line.size && !Character.isWhitespace(line[b].c) && line[b].look == line[a].look) b++
        val s = line.subList(a, b).joinToString("") { String(Character.toChars(it.c)) }
        val f = w.font(line[a].look.font, s)
        val natural = width(f, s, line[a].look.size)
        val real = line[b - 1].box.x1 - line[a].x
        out += Placed(line[a].x, line[a].y, Bit(s, line[a].look.copy(color = color ?: line[a].look.color), f, natural), if (s.length > 1) ((real - natural) / s.length).coerceIn(-1f, 1f) else 0f)
        a = b
    }
    out
}

private fun width(f: PdfFont, s: String, size: Float): Float {
    var w = 0f
    s.codePoints().forEach { w += f.width(it) }
    return w * size
}

/** Divide il testo in righe larghe al massimo [wide]. Ogni parola è un elenco di pezzi con lo stesso aspetto. */
private fun wrap(w: PageWriter, text: String, looks: List<Look>, wide: Float, scale: Float): List<List<List<Bit>>> {
    val rows = ArrayList<List<List<Bit>>>()
    var at = 0
    for (part in text.split('\n')) {
        var row = ArrayList<List<Bit>>()
        var used = 0f
        for (m in Regex("\\S+").findAll(part)) {
            val bits = ArrayList<Bit>()
            var a = m.range.first
            while (a <= m.range.last) {
                var b = a + 1
                while (b <= m.range.last && looks[at + b] == looks[at + a]) b++
                val l = looks[at + a].let { it.copy(size = it.size * scale) }
                val s = part.substring(a, b)
                val f = w.font(l.font, s)
                bits += Bit(s, l, f, width(f, s, l.size))
                a = b
            }
            val len = bits.sumOf { it.width.toDouble() }.toFloat()
            val space = bits[0].look.size * bits[0].font.width(32)
            if (row.isNotEmpty() && used + space + len > wide) {
                rows += row
                row = ArrayList()
                used = 0f
            }
            used += len + if (row.isEmpty()) 0f else space
            row += bits
        }
        rows += row
        at += part.length + 1
    }
    return rows
}

private fun place(p: TextPiece, rows: List<List<List<Bit>>>, how: Align, leading: Float, wide: Float): List<Placed> {
    val out = ArrayList<Placed>()
    val first = p.lines[0][0]
    val left = if (p.lines.size > 1) p.lines.drop(1).minOf { it[0].x } else first.x
    rows.forEachIndexed { r, row ->
        if (row.isEmpty()) return@forEachIndexed
        val spaces = row.map { it[0].look.size * it[0].font.width(32) }
        val len = row.sumOf { w -> w.sumOf { it.width.toDouble() } }.toFloat() + spaces.drop(1).sum()
        val indent = if (r == 0 && how != Align.CENTER && how != Align.RIGHT) first.x - left else 0f
        val free = wide - 1 - len - indent
        var x = when (how) {
            Align.CENTER -> p.box.x0 + (p.box.width - len) / 2
            Align.RIGHT -> p.box.x1 - len
            else -> left + indent
        }
        val more = if (how == Align.JUSTIFY && r < rows.size - 1 && row.size > 1) (free / (row.size - 1)).coerceIn(0f, p.size * 1.2f) else 0f
        row.forEachIndexed { k, word ->
            if (k > 0) x += spaces[k] + more
            for (b in word) {
                out += Placed(x, first.y + r * leading, b, 0f)
                x += b.width
            }
        }
    }
    return out
}

/** Testo nuovo dentro la pagina, non come annotazione. [y] è il bordo alto. */
fun Engine.addText(i: Int, x: Float, y: Float, text: String, font: String, size: Float, color: Int) = write(t("Aggiungi testo"), i) { w ->
    val looks = List(text.length) { Look(font, size, color) }
    wrap(w, text, looks, maxOf(size * 4, size(i).first - x - 12), 1f).forEachIndexed { r, row ->
        var cx = x
        for (word in row) {
            if (cx > x) cx += size * word[0].font.width(32)
            for (b in word) {
                w.show(cx, y + size * .95f + r * size * 1.25f, b.font, size, color, b.s)
                cx += b.width
            }
        }
    }
}

// ---- immagini

private class Placement(val box: Box, val m: Matrix, val image: Image)

private fun Engine.placements(i: Int): List<Placement> {
    val o = bounds(i)
    val out = ArrayList<Placement>()
    val t = loaded(i).page.toStructuredText("preserve-images")
    try {
        t.walk(object : Walker() {
            override fun onImageBlock(b: Rect, m: Matrix, image: Image) {
                out += Placement(b.box(o), m.concat(Matrix.Translate(-o.x0, -o.y0)), image)
            }
                })
    } finally {
        t.destroy()
    }
    return out
}

fun Engine.pictures(i: Int): List<PagePicture> = placements(i).mapIndexed { n, p -> PagePicture(i, n, p.box) }

fun Engine.pictureAt(i: Int, x: Float, y: Float): PagePicture? =
    pictures(i).filter { it.box.contains(x, y) }.minByOrNull { it.box.width * it.box.height }

/** Un punto che tocca solo quell'immagine: MuPDF toglie tutte quelle che incontra. */
private fun spot(all: List<Placement>, index: Int): Box? {
    val b = all[index].box
    for (fy in listOf(.5f, .1f, .9f, .3f, .7f)) for (fx in listOf(.5f, .1f, .9f, .3f, .7f)) {
        val x = b.x0 + b.width * fx
        val y = b.y0 + b.height * fy
        if (all.withIndex().none { (k, p) -> k != index && p.box.contains(x, y, 1f) }) return Box(x - .3f, y - .3f, x + .3f, y + .3f)
    }
    return null
}

private fun Engine.takeOut(p: PagePicture): Placement {
    val all = placements(p.page)
    val it = all.getOrNull(p.index)?.takeIf { x -> abs(x.box.x0 - p.box.x0) < 1 && abs(x.box.y0 - p.box.y0) < 1 }
        ?: throw IllegalStateException(t("L'immagine non c'è più"))
    val at = spot(all, p.index) ?: throw IllegalArgumentException(t("Questa immagine è coperta per intero da un'altra e non si può separare"))
    erase(p.page, listOf(at), images = true)
    forget()
    return it
}

fun Engine.deletePicture(p: PagePicture) = edit(t("Elimina immagine"), p.page) {
    takeOut(p)
    Unit
}

/** Sposta e ridimensiona; con [other] mette al suo posto un'altra immagine. [front] decide se sta sopra o sotto al testo. */
fun Engine.placePicture(p: PagePicture, to: Box, other: File? = null, front: Boolean? = null) = edit(if (other == null) t("Sposta immagine") else t("Sostituisci immagine"), p.page) { d ->
    val under = if (front != null) !front else pieces(p.page).any { t -> t.box.x0 < p.box.x1 && t.box.x1 > p.box.x0 && t.box.y0 < p.box.y1 && t.box.y1 > p.box.y0 }
    val old = takeOut(p)
    val w = PageWriter(d, this, p.page)
    if (other == null) {
        val fit = Matrix.Translate(-old.box.x0, -old.box.y0).concat(Matrix.Scale(to.width / old.box.width, to.height / old.box.height)).concat(Matrix.Translate(to.x0, to.y0))
        w.image(d.addImage(old.image), old.m.concat(fit))
    } else {
        w.picture(d, other, to)
    }
    // Una foto che stava sotto al testo deve restarci, altrimenti lo coprirebbe.
    w.finish(behind = under)
}

fun Engine.addPicture(i: Int, f: File, box: Box) = edit(t("Aggiungi immagine"), i) { d ->
    PageWriter(d, this, i).run {
        picture(d, f, box)
        finish()
    }
}

/** Le immagini di MuPDF occupano il quadrato unitario con l'origine in alto; quella dello scatto può essere ruotata. */
private fun PageWriter.picture(d: PDFDocument, f: File, b: Box) {
    val img = Image(f.path)
    image(d.addImage(img), Matrix(b.width, 0f, 0f, -b.height, b.x0, b.y1))
}

fun imageSize(f: File): Pair<Int, Int> = Image(f.path).let { it.width to it.height }
