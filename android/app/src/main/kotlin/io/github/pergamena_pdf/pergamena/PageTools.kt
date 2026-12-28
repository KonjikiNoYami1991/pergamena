package io.github.pergamena_pdf.pergamena

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.artifex.mupdf.fitz.Buffer
import com.artifex.mupdf.fitz.Document
import com.artifex.mupdf.fitz.DocumentWriter
import com.artifex.mupdf.fitz.Matrix
import com.artifex.mupdf.fitz.OutlineIterator
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.PDFObject
import com.artifex.mupdf.fitz.Rect
import java.io.ByteArrayOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.util.Locale

/** «1-3, 5, 8-» diventa un elenco di indici. Restituisce null se non si capisce. */
fun pageRange(s: String, total: Int): List<Int>? {
    val out = ArrayList<Int>()
    for (part in s.split(',', ';').map(String::trim).filter(String::isNotEmpty)) {
        val m = Regex("(\\d+)?\\s*(-|–)?\\s*(\\d+)?").matchEntire(part) ?: return null
        val a = m.groupValues[1].toIntOrNull()
        val b = m.groupValues[3].toIntOrNull()
        if (a == null && b == null) return null
        val from = a ?: 1
        val to = if (m.groupValues[2].isEmpty()) from else b ?: total
        if (from !in 1..total || to !in 1..total) return null
        out += if (from <= to) (from - 1..to - 1).toList() else (to - 1..from - 1).reversed()
    }
    return out.takeIf { it.isNotEmpty() }
}

// ---- aspetto delle pagine

/** Taglia i margini, in punti. Il contenuto tagliato resta nel file: [uncrop] lo fa tornare. */
fun Engine.crop(pages: Collection<Int>, left: Float, top: Float, right: Float, bottom: Float) = edit(t("Ritaglia pagine"), null) { d ->
    for (i in pages) {
        val p = pdfPage(i)
        val o = p.bounds
        require(left + right < o.x1 - o.x0 - 20 && top + bottom < o.y1 - o.y0 - 20) { t("I margini da tagliare sono più grandi della pagina {0}", i + 1) }
        val r = Rect(o.x0 + left, o.y0 + top, o.x1 - right, o.y1 - bottom).transform(p.transform.invert())
        d.findPage(i).put("CropBox", Rect(minOf(r.x0, r.x1), minOf(r.y0, r.y1), maxOf(r.x0, r.x1), maxOf(r.y0, r.y1)))
    }
}

fun Engine.uncrop(pages: Collection<Int>) = edit(t("Ripristina margini"), null) { d ->
    for (i in pages) d.findPage(i).let { p -> p.getInheritable("MediaBox")?.let { p.put("CropBox", it) } }
}

/** Riquadro che contiene tutto ciò che è stampato nella pagina, o null se è bianca. */
fun Engine.inked(i: Int): Box? {
    val (w, h) = size(i)
    val k = 160f / maxOf(w, h)
    val pw = maxOf(1, (w * k).toInt())
    val ph = maxOf(1, (h * k).toInt())
    val px = render(i, k, 0, 0, pw, ph)
    var x0 = pw
    var y0 = ph
    var x1 = -1
    var y1 = -1
    for (y in 0 until ph) for (x in 0 until pw) {
        val c = px[y * pw + x]
        if ((c and 255) < 245 || (c shr 8 and 255) < 245 || (c shr 16 and 255) < 245) {
            x0 = minOf(x0, x)
            x1 = maxOf(x1, x)
            y0 = minOf(y0, y)
            y1 = maxOf(y1, y)
        }
    }
    return if (x1 < 0) null else Box((x0 - 1) / k, (y0 - 1) / k, (x1 + 2) / k, (y1 + 2) / k)
}

/** Un ritaglio uguale per tutte le pagine dello stesso formato, abbastanza largo da non nascondere mai niente. */
fun trims(sizes: List<Pair<Float, Float>>, ink: List<Box?>): List<Box> {
    val groups = sizes.indices.groupBy { Math.round(sizes[it].first) to Math.round(sizes[it].second) }
    val out = arrayOfNulls<Box>(sizes.size)
    for (g in groups.values) {
        val all = g.mapNotNull { ink[it] }.reduceOrNull(Box::union)
        for (i in g) {
            val (w, h) = sizes[i]
            val b = all ?: Box(0f, 0f, w, h)
            out[i] = Box(maxOf(0f, b.x0 - 6), maxOf(0f, b.y0 - 6), minOf(w, b.x1 + 6), minOf(h, b.y1 + 6)).let { if (it.width < 60 || it.height < 60) Box(0f, 0f, w, h) else it }
        }
    }
    return out.map { it!! }
}

fun Engine.watermark(pages: Collection<Int>, text: String, color: Int, opacity: Float, diagonal: Boolean, behind: Boolean) = edit(t("Filigrana"), null) { d ->
    for (i in pages) {
        val (w, h) = size(i)
        val p = PageWriter(d, this, i)
        val f = p.font("Helvetica-Bold", text)
        val unit = text.codePoints().toArray().sumOf { f.width(it).toDouble() }.toFloat()
        val room = if (diagonal) Math.hypot(w.toDouble(), h.toDouble()).toFloat() * .72f else w * .8f
        val size = minOf(room / unit, h * .25f)
        val angle = if (diagonal) Math.atan2(h.toDouble(), w.toDouble()) else 0.0
        val cos = Math.cos(angle).toFloat()
        val sin = Math.sin(angle).toFloat()
        val half = unit * size / 2
        val drop = size * .35f
        p.opacity(opacity)
        p.show(w / 2 - half * cos + drop * sin, h / 2 + half * sin + drop * cos, f, size, color, text, slant = floatArrayOf(cos, -sin))
        p.finish(behind)
        forget()
    }
}

enum class Spot(private val text: String, val top: Boolean, val side: Int) {
    BOTTOM_CENTER(k("In basso al centro"), false, 0), BOTTOM_RIGHT(k("In basso a destra"), false, 1), BOTTOM_LEFT(k("In basso a sinistra"), false, -1),
    TOP_CENTER(k("In alto al centro"), true, 0), TOP_RIGHT(k("In alto a destra"), true, 1), TOP_LEFT(k("In alto a sinistra"), true, -1);

    val label get() = t(text)
}

/** Scrive su ogni pagina una riga: «#» è il numero della pagina e «##» il totale. */
fun Engine.pageLine(pages: List<Int>, template: String, spot: Spot, size: Float, color: Int, first: Int) = edit(t("Numera pagine"), null) { d ->
    val last = first + pages.size - 1
    pages.forEachIndexed { k, i ->
        val s = template.replace("##", "$last").replace("#", "${first + k}")
        val (w, h) = size(i)
        val p = PageWriter(d, this, i)
        val f = p.font("Helvetica", s)
        val len = s.codePoints().toArray().sumOf { f.width(it).toDouble() }.toFloat() * size
        val x = when (spot.side) {
            0 -> (w - len) / 2
            1 -> w - len - 36
            else -> 36f
        }
        p.show(x, if (spot.top) 24f + size * .4f else h - 24f + size * .3f, f, size, color, s)
        p.finish()
        forget()
    }
}

// ---- nuovi documenti da questo

/** Gruppi di pagine per dividere il documento ogni [n] pagine. */
fun every(n: Int, total: Int) = (0 until total).chunked(n)

/** Un gruppo per ogni capitolo dell'indice; ciò che precede il primo capitolo fa gruppo a sé. */
fun chapters(outline: List<Entry>, total: Int): List<Pair<String, List<Int>>> {
    val starts = outline.filter { it.level == 0 && it.page in 0 until total }.sortedBy { it.page }.distinctBy { it.page }
    if (starts.isEmpty()) return emptyList()
    val out = ArrayList<Pair<String, List<Int>>>()
    if (starts[0].page > 0) out += t("Inizio") to (0 until starts[0].page).toList()
    starts.forEachIndexed { k, e -> out += e.title to (e.page until (starts.getOrNull(k + 1)?.page ?: total)).toList() }
    return out
}

enum class Imposition(private val text: String) {
    TWO(k("2 pagine per foglio")), FOUR(k("4 pagine per foglio")), BOOKLET(k("Opuscolo da piegare a metà"));

    val label get() = t(text)
}

/** Più pagine per foglio A4, senza trasformarle in immagini: testo e disegni restano nitidi. */
fun Engine.impose(how: Imposition, out: File) {
    val copy = File(out.path + ".base.pdf")
    save(copy)
    val base = Engine.open(copy, null)
    val target = PDFDocument()
    try {
        base.flatten()
        val src = base.pdf!!
        val graft = target.newPDFGraftMap()
        val n = base.pageCount
        val forms = (0 until n).map { form(target, graft, src, base, it) }
        val order: List<List<Int>> = when (how) {
            Imposition.BOOKLET -> {
                // Si stampa fronte e retro sul lato corto: l'ultima pagina accanto alla prima, e così via.
                val total = (n + 3) / 4 * 4
                (0 until total / 2).map { k -> if (k % 2 == 0) listOf(total - 1 - k, k) else listOf(k, total - 1 - k) }
            }
            Imposition.TWO -> (0 until n).chunked(2)
            Imposition.FOUR -> (0 until n).chunked(4)
        }
        val wide = how != Imposition.FOUR
        val w = if (wide) 842f else 595f
        val h = if (wide) 595f else 842f
        for (sheet in order) {
            val res = target.newDictionary()
            val group = target.newDictionary()
            res.put("XObject", group)
            val body = StringBuilder()
            val rows = if (wide) 1 else 2
            val margin = if (how == Imposition.BOOKLET) 0f else 14f
            val cw = (w - margin * 3) / 2
            val ch = (h - margin * (rows + 1)) / rows
            sheet.forEachIndexed { k, p ->
                val f = forms.getOrNull(p) ?: return@forEachIndexed
                val (pw, ph) = base.size(p)
                val s = minOf(cw / pw, ch / ph)
                val x = margin + (k % 2) * (cw + margin) + (cw - pw * s) / 2
                val y = h - (margin + (k / 2) * (ch + margin)) - ch + (ch - ph * s) / 2
                group.put("P$k", f)
                body.append(String.format(Locale.ROOT, "q %.5f 0 0 %.5f %.3f %.3f cm /P$k Do Q\n", s, s, x, y))
            }
            target.insertPage(-1, target.addPage(Rect(0f, 0f, w, h), 0, res, Buffer().apply { writeLine(body.toString()) }))
        }
        graft.destroy()
        target.save(out.path, Engine.CLEAN)
    } finally {
        target.destroy()
        base.close()
        copy.delete()
    }
}

/** La pagina come modulo riutilizzabile, dritta e con l'angolo in basso a sinistra nell'origine. */
private fun form(target: PDFDocument, graft: com.artifex.mupdf.fitz.PDFGraftMap, src: PDFDocument, base: Engine, i: Int): PDFObject {
    val page = src.findPage(i)
    val all = ByteArrayOutputStream()
    fun read(o: PDFObject?) {
        when {
            o == null || o.isNull -> Unit
            o.isArray -> for (k in 0 until o.size()) read(o.get(k))
            o.isStream -> {
                all.write(o.readStream())
                all.write('\n'.code)
            }
        }
    }
    read(page.get("Contents"))
    val p = base.pdfPage(i)
    val o = p.bounds
    val m = p.transform
    m.concat(Matrix(1f, 0f, 0f, -1f, -o.x0, o.y1))          // da coordinate del PDF a pagina vista, con l'asse verso l'alto
    val r = o.transform(p.transform.invert())
    val f = target.newDictionary()
    f.put("Type", target.newName("XObject"))
    f.put("Subtype", target.newName("Form"))
    f.put("BBox", Rect(minOf(r.x0, r.x1), minOf(r.y0, r.y1), maxOf(r.x0, r.x1), maxOf(r.y0, r.y1)))
    f.put("Matrix", m)
    page.getInheritable("Resources")?.takeIf { !it.isNull }?.let { f.put("Resources", graft.graftObject(it)) }
    page.get("Group")?.takeIf { !it.isNull }?.let { f.put("Group", graft.graftObject(it)) }
    return target.addStream(Buffer().apply { writeBytes(all.toByteArray()) }, f)
}

enum class Weight(private val text: String, val dpi: Int, val quality: Int) {
    SMALL(k("Minimo: per la posta elettronica"), 96, 55), MEDIUM(k("Medio: si legge bene a schermo"), 144, 68), GOOD(k("Leggero: adatto alla stampa"), 220, 80);

    val label get() = t(text)
}

/** Rimpicciolisce le immagini più dense del necessario. Quelle con un formato particolare restano come sono. */
fun Engine.shrink(out: File, w: Weight, password: String? = null): Int {
    val copy = File(out.path + ".base.pdf")
    save(copy, password)
    var done = 0
    try {
        val e = Engine.open(copy, password)
        try {
            val d = e.pdf!!
            val side = (0 until e.pageCount).maxOf { i -> e.size(i).let { maxOf(it.first, it.second) } }
            val limit = (side / 72 * w.dpi).toInt().coerceIn(600, 6000)
            e.edit(t("Alleggerisci"), null) {
                for (k in 1 until d.countObjects()) if (runCatching { lighter(d, d.newIndirect(k, 0), limit, w.quality) }.getOrDefault(false)) done++
            }
            e.saveClean(out, password)
        } finally {
            e.close()
        }
    } finally {
        copy.delete()
    }
    return done
}

private fun lighter(d: PDFDocument, o: PDFObject, limit: Int, quality: Int): Boolean {
    if (!o.isStream || o.get("Subtype")?.takeIf { it.isName }?.asName() != "Image") return false
    fun has(k: String) = o.get(k).let { it != null && !it.isNull }
    if (has("ImageMask") || has("Decode") || has("Mask")) return false
    val w = o.get("Width").asInteger()
    val h = o.get("Height").asInteger()
    if (w * h < 40000) return false
    val filter = o.get("Filter")?.let { if (it.isArray && it.size() == 1) it.get(0) else it }?.takeIf { it.isName }?.asName()
    val cs = o.get("ColorSpace") ?: return false
    val parts = when {
        cs.isName && cs.asName() == "DeviceRGB" -> 3
        cs.isName && cs.asName() == "DeviceGray" -> 1
        cs.isArray && cs.get(0).asName() == "ICCBased" -> cs.get(1).get("N").asInteger()
        cs.isArray && cs.get(0).asName() == "CalRGB" -> 3
        cs.isArray && cs.get(0).asName() == "CalGray" -> 1
        else -> return false
    }
    if (parts != 1 && parts != 3) return false
    val before = o.readRawStream().size
    val b: Bitmap = if (filter == "DCTDecode") {
        val raw = o.readRawStream()
        val opts = BitmapFactory.Options()
        while (maxOf(w, h) / (opts.inSampleSize.coerceAtLeast(1) * 2) >= limit) opts.inSampleSize = opts.inSampleSize.coerceAtLeast(1) * 2
        BitmapFactory.decodeByteArray(raw, 0, raw.size, opts) ?: return false
    } else {
        if (o.get("BitsPerComponent")?.asInteger() != 8 || w.toLong() * h > 40_000_000) return false
        val raw = o.readStream()
        if (raw.size < w * h * parts) return false
        val px = ByteBuffer.allocate(w * h * 4)
        for (i in 0 until w * h) for (c in 0..3) px.put(if (c == 3) -1 else raw[i * parts + if (parts == 1) 0 else c])
        px.rewind()
        Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888).apply { copyPixelsFromBuffer(px) }
    }
    val k = minOf(1f, limit.toFloat() / maxOf(w, h))
    val nw = maxOf(1, Math.round(w * k))
    val nh = maxOf(1, Math.round(h * k))
    val small = if (b.width == nw && b.height == nh) b else Bitmap.createScaledBitmap(b, nw, nh, true)
    val buf = ByteArrayOutputStream()
    small.compress(Bitmap.CompressFormat.JPEG, quality, buf)
    if (small !== b) small.recycle()
    b.recycle()
    if (buf.size() > before * .9f) return false
    o.writeRawStream(Buffer().apply { writeBytes(buf.toByteArray()) })
    o.put("Filter", d.newName("DCTDecode"))
    o.delete("DecodeParms")
    o.put("Width", nw)
    o.put("Height", nh)
    o.put("BitsPerComponent", 8)
    // Android scrive sempre JPEG a colori, anche quando l'originale era in grigio.
    if (parts == 1) o.put("ColorSpace", d.newName("DeviceRGB"))
    return true
}

/** Scrive le pagine in un altro formato con le classi di MuPDF: «docx» oppure «pdf» per libri e fumetti. */
fun Engine.convert(out: File, format: String) {
    val w = DocumentWriter(out.path, format, "")
    try {
        for (i in 0 until pageCount) {
            val p = loaded(i).page
            val b = p.bounds
            val dev = w.beginPage(b)
            p.run(dev, Matrix())
            w.endPage()
        }
        w.close()
    } finally {
        w.destroy()
    }
}

// ---- dati e indice

val META get() = listOf(t("Titolo") to Document.META_INFO_TITLE, t("Autore") to Document.META_INFO_AUTHOR, t("Argomento") to Document.META_INFO_SUBJECT,
    t("Parole chiave") to Document.META_INFO_KEYWORDS)

fun Engine.meta(key: String) = doc.getMetaData(key).orEmpty()

fun Engine.setMeta(values: Map<String, String>) = edit(t("Proprietà"), null) { d -> values.forEach { (k, v) -> d.setMetaData(k, v) } }

private fun Engine.walk(d: PDFDocument, at: Int, block: (OutlineIterator) -> Unit) {
    val it = d.outlineIterator()
    try {
        var n = 0
        fun visit(): Boolean {
            do {
                if (n == at) {
                    block(it)
                    return true
                }
                n++
                // «down» risponde 1 se entra in un livello vuoto, -1 se non si è mosso.
                val inside = it.down()
                if (inside == 0 && visit()) return true
                if (inside >= 0) it.up()
            } while (it.next() == 0)
            return false
        }
        if (visit().not()) throw IllegalStateException(t("Il segnalibro non c'è più"))
    } finally {
        it.destroy()
    }
}

/** Aggiunge un segnalibro di primo livello, in ordine di pagina. */
fun Engine.addBookmark(title: String, page: Int) = edit(t("Aggiungi segnalibro"), null) { d ->
    val before = outline().filter { it.level == 0 }.count { it.page in 0..page }
    val it = d.outlineIterator()
    try {
        repeat(before) { _ -> it.next() }
        it.insert(title, "#page=${page + 1}", false)
    } finally {
        it.destroy()
    }
    Unit
}

fun Engine.renameBookmark(index: Int, title: String) = edit(t("Rinomina segnalibro"), null) { d ->
    walk(d, index) { it.item().let { o -> it.update(title, o.uri.orEmpty(), o.is_open) } }
}

fun Engine.deleteBookmark(index: Int) = edit(t("Elimina segnalibro"), null) { d -> walk(d, index) { it.delete() } }

// ---- confronto

private class Word(val text: String, val page: Int, val box: Box)

private fun Engine.words(): List<Word> = (0 until pageCount).flatMap { i ->
    pieces(i).flatMap { p ->
        p.lines.flatMap { l ->
            val out = ArrayList<Word>()
            var a = 0
            for (b in 0..l.size) if (b == l.size || Character.isWhitespace(l[b].c)) {
                if (b > a) out += Word(l.subList(a, b).joinToString("") { String(Character.toChars(it.c)) }, i, l.subList(a, b).map { it.box }.reduce(Box::union))
                a = b + 1
            }
            out
        }
    }
}

class Differences(val added: Int, val removed: Int)

/**
 * Segna in questo documento le differenze rispetto a [old]: il nuovo è evidenziato e sottolineato, dove manca qualcosa c'è una nota
 * con il testo di prima.
 */
fun Engine.compare(old: Engine): Differences {
    val a = old.words()
    val b = words()
    require(a.isNotEmpty() && b.isNotEmpty()) { t("Per confrontare serve del testo: se è una scansione, prima riconoscilo con l'OCR") }
    val keep = common(a.map { it.text }, b.map { it.text })
    val gone = ArrayList<Pair<Int, List<Word>>>()                 // posizione nel nuovo, parole tolte
    var i = 0
    for ((x, y) in keep + (a.size to b.size)) {
        if (x > i) gone += y to a.subList(i, x)
        i = x + 1
    }
    val same = keep.map { it.second }.toSet()
    val runs = ArrayList<List<Word>>()
    var run = ArrayList<Word>()
    b.forEachIndexed { k, w ->
        if (k !in same && (run.isEmpty() || run.last().page == w.page)) run += w else {
            if (run.isNotEmpty()) runs += run
            run = ArrayList()
            if (k !in same) run += w
        }
    }
    if (run.isNotEmpty()) runs += run
    for (r in runs) {
        val lines = r.map { it.box }.fold(ArrayList<Box>()) { l, x ->
            l.also { if (it.isNotEmpty() && Math.abs(it.last().y0 - x.y0) < 3 && x.x0 >= it.last().x0) it[it.size - 1] = it.last().union(x) else it += x }
        }
        val s = Selection(r[0].page, lines, r.joinToString(" ") { it.text })
        mark(s, Mark.HIGHLIGHT, 0xffa5e887.toInt())
        mark(s, Mark.UNDERLINE, 0xff2e7d32.toInt())
    }
    for ((at, l) in gone) {
        val w = b.getOrNull(at) ?: b.last()
        stickyNote(w.page, maxOf(0f, w.box.x0 - 8), maxOf(0f, w.box.y0 - 14), t("Qui c'era: ") + l.joinToString(" ") { it.text }.let { if (it.length > 600) it.take(600) + "…" else it }, 0xffc62828.toInt())
    }
    return Differences(runs.sumOf { it.size }, gone.sumOf { it.second.size })
}

/** Coppie di parole uguali nelle due sequenze (algoritmo di Myers, a pezzi per non consumare memoria). */
internal fun common(a: List<String>, b: List<String>): List<Pair<Int, Int>> {
    val out = ArrayList<Pair<Int, Int>>()
    fun go(a0: Int, a1: Int, b0: Int, b1: Int) {
        var x = a0
        var y = b0
        while (x < a1 && y < b1 && a[x] == b[y]) out += x++ to y++
        var u = a1
        var v = b1
        val tail = ArrayList<Pair<Int, Int>>()
        while (u > x && v > y && a[u - 1] == b[v - 1]) tail += --u to --v
        if (u > x && v > y) {
            // Le parole che compaiono una volta sola in entrambi i pezzi sono punti d'appoggio sicuri.
            val ca = (x until u).groupBy { a[it] }
            val cb = (y until v).groupBy { b[it] }
            val unique = ca.filter { it.value.size == 1 && cb[it.key]?.size == 1 }.map { it.value[0] to cb.getValue(it.key)[0] }.sortedBy { it.first }
            val chain = longest(unique)
            if (chain.isNotEmpty()) {
                var px = x
                var py = y
                for ((cx, cy) in chain) {
                    if (cx < px || cy < py) continue
                    go(px, cx, py, cy)
                    out += cx to cy
                    px = cx + 1
                    py = cy + 1
                }
                go(px, u, py, v)
            } else if ((u - x).toLong() * (v - y) <= 4_000_000) table(a, b, x, u, y, v, out)
        }
        out += tail.reversed()
    }
    go(0, a.size, 0, b.size)
    return out
}

private fun longest(l: List<Pair<Int, Int>>): List<Pair<Int, Int>> {
    val tails = ArrayList<Int>()
    val prev = IntArray(l.size) { -1 }
    for (i in l.indices) {
        var lo = 0
        var hi = tails.size
        while (lo < hi) {
            val m = (lo + hi) / 2
            if (l[tails[m]].second < l[i].second) lo = m + 1 else hi = m
        }
        if (lo > 0) prev[i] = tails[lo - 1]
        if (lo == tails.size) tails += i else tails[lo] = i
    }
    val out = ArrayList<Pair<Int, Int>>()
    var k = tails.lastOrNull() ?: -1
    while (k >= 0) {
        out += l[k]
        k = prev[k]
    }
    return out.reversed()
}

private fun table(a: List<String>, b: List<String>, x: Int, u: Int, y: Int, v: Int, out: ArrayList<Pair<Int, Int>>) {
    val n = u - x
    val m = v - y
    val t = Array(n + 1) { IntArray(m + 1) }
    for (i in n - 1 downTo 0) for (j in m - 1 downTo 0) t[i][j] = if (a[x + i] == b[y + j]) t[i + 1][j + 1] + 1 else maxOf(t[i + 1][j], t[i][j + 1])
    var i = 0
    var j = 0
    while (i < n && j < m) when {
        a[x + i] == b[y + j] -> out += x + i++ to y + j++
        t[i + 1][j] >= t[i][j + 1] -> i++
        else -> j++
    }
}
