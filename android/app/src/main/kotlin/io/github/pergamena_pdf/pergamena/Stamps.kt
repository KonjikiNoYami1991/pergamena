package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.Buffer
import com.artifex.mupdf.fitz.Image
import com.artifex.mupdf.fitz.Matrix
import com.artifex.mupdf.fitz.PDFAnnotation
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.PDFObject
import com.artifex.mupdf.fitz.PDFPage
import com.artifex.mupdf.fitz.Rect
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.Locale

private fun n(v: Float) = String.format(Locale.ROOT, "%.3f", v)

/** Una firma fatta col dito: tratti in proporzione all'altezza, che vale 1. Ogni punto ha x, y e spessore. */
class Autograph(val strokes: List<List<FloatArray>>, val width: Float) {
    fun json(): JSONObject = JSONObject().put("w", width.toDouble())
        .put("s", JSONArray(strokes.map { s -> JSONArray(s.flatMap { p -> p.map { Math.round(it * 10000) / 10000.0 } }) }))

    companion object {
        fun of(o: JSONObject): Autograph {
            val a = o.getJSONArray("s")
            return Autograph((0 until a.length()).map { i ->
                val s = a.getJSONArray(i)
                (0 until s.length() / 3).map { k -> FloatArray(3) { s.getDouble(k * 3 + it).toFloat() } }
            }, o.getDouble("w").toFloat())
        }

        /** Ritaglia il disegno al suo ingombro e rende lo spessore dipendente dalla velocità, come fa una penna vera. */
        fun from(raw: List<List<FloatArray>>, pen: Float): Autograph? {
            val all = raw.flatten()
            if (all.size < 2) return null
            val x0 = all.minOf { it[0] } - pen
            val y0 = all.minOf { it[1] } - pen
            val h = maxOf(all.maxOf { it[1] } + pen - y0, pen * 6)
            val w = all.maxOf { it[0] } + pen - x0
            return Autograph(raw.map { s -> weigh(s, pen).map { floatArrayOf((it[0] - x0) / h, (it[1] - y0) / h, it[2] / h) } }, w / h)
        }

        /** Punti x, y, tempo in ms: più si va veloci più il tratto si assottiglia. */
        fun weigh(s: List<FloatArray>, pen: Float): List<FloatArray> {
            var now = pen
            return s.mapIndexed { i, p ->
                if (i > 0) {
                    val q = s[i - 1]
                    val v = Math.hypot((p[0] - q[0]).toDouble(), (p[1] - q[1]).toDouble()).toFloat() / maxOf(1f, p[2] - q[2]) / pen
                    now += ((pen * (1.25f - v * 1.1f).coerceIn(.45f, 1.25f)) - now) * .35f
                }
                floatArrayOf(p[0], p[1], now)
            }
        }
    }
}

enum class Symbol(private val text: String) {
    CHECK(k("Segno di spunta")), CROSS(k("Crocetta")), DOT(k("Pallino")), LINE(k("Barra"));

    val label get() = t(text)
}

private fun PDFDocument.numbers(vararg v: Float): PDFObject = newArray().also { a -> v.forEach { a.push(it) } }

/** Il disegno del timbro va contro-ruotato, così sulle pagine girate si legge dritto. */
private fun Engine.stamp(i: Int, b: Box, name: String, w: Float, h: Float, body: String, label: String) =
    edit(name, i) { d -> stamp(d, i, b, w, h, null, body, label) }

private fun Engine.stamp(d: PDFDocument, i: Int, b: Box, w: Float, h: Float, resources: PDFObject?, body: String, label: String) {
    val page = pdfPage(i)
    val o = page.bounds
    val a = page.createAnnotation(PDFAnnotation.TYPE_STAMP)
    a.rect = Rect(b.x0 + o.x0, b.y0 + o.y0, b.x1 + o.x0, b.y1 + o.y0)
    a.contents = label
    a.update()
    // MuPDF adatta il riquadro al suo timbro predefinito: si rimette quello voluto.
    frame(a, page, Rect(b.x0 + o.x0, b.y0 + o.y0, b.x1 + o.x0, b.y1 + o.y0))
    val ap = d.newDictionary()
    ap.put("N", upright(d, d.findPage(i), w, h, resources, body))
    a.`object`.put("AP", ap)
    page.update()
}

/** Un disegno largo [w] e alto [h] che si legge dritto anche sulle pagine girate. */
internal fun upright(d: PDFDocument, page: PDFObject, w: Float, h: Float, resources: PDFObject?, body: String): PDFObject {
    val turn = ((page.getInheritable("Rotate")?.takeIf { it.isNumber }?.asInteger() ?: 0) % 360 + 360) % 360
    val f = d.newDictionary()
    f.put("Type", d.newName("XObject"))
    f.put("Subtype", d.newName("Form"))
    f.put("BBox", d.numbers(0f, 0f, w, h))
    f.put("Matrix", when (turn) {
        90 -> d.numbers(0f, 1f, -1f, 0f, 0f, 0f)
        180 -> d.numbers(-1f, 0f, 0f, -1f, 0f, 0f)
        270 -> d.numbers(0f, -1f, 1f, 0f, 0f, 0f)
        else -> d.numbers(1f, 0f, 0f, 1f, 0f, 0f)
    })
    f.put("Resources", resources ?: d.newDictionary())
    return d.addStream(Buffer().apply { writeBytes(body.toByteArray(Charsets.ISO_8859_1)) }, f)
}

private fun ink(c: Int) = listOf(c shr 16 and 255, c shr 8 and 255, c and 255).joinToString(" ") { n(it / 255f) }

fun Engine.stampAutograph(i: Int, b: Box, s: Autograph, color: Int) = stamp(i, b, t("Firma"), s.width * 100, 100f, autograph(s, 100f, color), t("Firma"))

internal fun autograph(s: Autograph, h: Float, color: Int): String {
    val body = StringBuilder("1 J 1 j ${ink(color)} RG\n")
    for (line in s.strokes) line.forEachIndexed { k, p ->
        if (line.size == 1) body.append("${n(p[2] * h)} w ${n(p[0] * h)} ${n(h - p[1] * h)} m ${n(p[0] * h + .1f)} ${n(h - p[1] * h)} l S\n")
        else if (k > 0) {
            val q = line[k - 1]
            body.append("${n((p[2] + q[2]) / 2 * h)} w ${n(q[0] * h)} ${n(h - q[1] * h)} m ${n(p[0] * h)} ${n(h - p[1] * h)} l S\n")
        }
    }
    return body.toString()
}

fun Engine.stampSymbol(i: Int, b: Box, s: Symbol, color: Int) {
    val c = ink(color)
    val body = when (s) {
        Symbol.CHECK -> "1 J 1 j 13 w $c RG 14 48 m 40 20 l 88 82 l S"
        Symbol.CROSS -> "1 J 13 w $c RG 18 18 m 82 82 l 82 18 m 18 82 l S"
        Symbol.LINE -> "1 J 12 w $c RG 8 50 m 92 50 l S"
        Symbol.DOT -> "$c rg 80 50 m 80 66.6 66.6 80 50 80 c 33.4 80 20 66.6 20 50 c 20 33.4 33.4 20 50 20 c 66.6 20 80 33.4 80 50 c f"
    }
    stamp(i, b, s.label, 100f, 100f, body, s.label)
}

/** Timbro di testo con il bordo arrotondato, su una o due righe; restituisce il rapporto tra larghezza e altezza. */
fun Engine.stampText(i: Int, x: Float, y: Float, title: String, sub: String, color: Int) = edit(t("Timbro"), i) { d ->
    val fonts = PdfFonts(d, d.findPage(i))
    val big = fonts.pick("Helvetica-Bold", title)
    val small = fonts.pick("Helvetica", sub)
    fun wide(f: PdfFont, s: String, size: Float) = s.codePoints().toArray().sumOf { f.width(it).toDouble() }.toFloat() * size
    val a = wide(big, title, 22f)
    val b = wide(small, sub, 10f)
    val w = maxOf(a, b) + 28
    val h = if (sub.isEmpty()) 38f else 52f
    val res = d.newDictionary()
    val group = d.newDictionary()
    group.put("F0", big.obj)
    group.put("F1", small.obj)
    res.put("Font", group)
    val c = ink(color)
    val r = 7f
    val k = r * .45f
    val e = 1.5f
    val frame = "${n(e + r)} $e m ${n(w - e - r)} $e l ${n(w - e - k)} $e ${n(w - e)} ${n(e + k)} ${n(w - e)} ${n(e + r)} c ${n(w - e)} ${n(h - e - r)} l " +
        "${n(w - e)} ${n(h - e - k)} ${n(w - e - k)} ${n(h - e)} ${n(w - e - r)} ${n(h - e)} c ${n(e + r)} ${n(h - e)} l ${n(e + k)} ${n(h - e)} $e ${n(h - e - k)} $e ${n(h - e - r)} c " +
        "$e ${n(e + r)} l $e ${n(e + k)} ${n(e + k)} $e ${n(e + r)} $e c h S"
    val body = "2.5 w $c RG $c rg $frame\nBT /F0 22 Tf ${n((w - a) / 2)} ${n(if (sub.isEmpty()) 11.5f else 23f)} Td <${big.hex(title)}> Tj ET\n" +
        if (sub.isEmpty()) "" else "BT /F1 10 Tf ${n((w - b) / 2)} 9.5 Td <${small.hex(sub)}> Tj ET\n"
    val (pw, ph) = size(i)
    val fit = minOf(1f, (pw - 16) / w)
    val x0 = (x - w * fit / 2).coerceIn(4f, maxOf(4f, pw - w * fit - 4))
    val y0 = (y - h * fit / 2).coerceIn(4f, maxOf(4f, ph - h * fit - 4))
    stamp(d, i, Box(x0, y0, x0 + w * fit, y0 + h * fit), w, h, res, body, title)
}

fun Engine.stampImage(i: Int, b: Box, f: File) = edit(t("Immagine"), i) { d ->
    val img = d.addImage(Image(f.path))
    val res = d.newDictionary()
    res.put("XObject", d.newDictionary().also { it.put("I0", img) })
    stamp(d, i, b, 100f, 100f, res, "100 0 0 100 0 0 cm /I0 Do", t("Immagine"))
}

/**
 * Fissa nella pagina annotazioni e campi compilati: chi riceve il file li vede ma non li può più spostare o cambiare.
 * I collegamenti restano; le aree da oscurare no, perché non sono ancora state oscurate.
 */
fun Engine.flatten(): Int = edit(t("Fissa annotazioni"), null) { d ->
    var done = 0
    for (i in 0 until pageCount) {
        val page = pdfPage(i)
        val list = page.annotations.orEmpty().toList() + page.widgets.orEmpty().toList()
        if (list.isEmpty()) continue
        val w = PageWriter(d, this, i)
        val gone = ArrayList<PDFAnnotation>()
        for (a in list) {
            if (a.type == PDFAnnotation.TYPE_LINK || a.type == PDFAnnotation.TYPE_REDACT) continue
            a.update()
            val o = a.`object`
            val flags = a.flags
            if (flags and PDFAnnotation.IS_HIDDEN == 0 && flags and PDFAnnotation.IS_NO_VIEW == 0 && a.type != PDFAnnotation.TYPE_POPUP) look(o)?.let { ap ->
                fit(ap, o)?.let {
                    if (ap.get("Subtype").let { s -> s == null || s.isNull }) ap.put("Subtype", d.newName("Form"))
                    w.form(ap, it)
                    done++
                }
            }
            gone += a
        }
        w.finish()
        // Gli elementi si tolgono dall'elenco della pagina: cancellare un campo di firma con MuPDF non sempre è permesso.
        val ids = gone.map { it.`object`.asIndirect() }.toSet()
        val dict = d.findPage(i)
        val old = dict.get("Annots")
        if (old != null && old.isArray) {
            val keep = d.newArray()
            for (k in 0 until old.size()) old.get(k).let { if (it.asIndirect() !in ids) keep.append(it) }
            dict.put("Annots", keep)
        }
        forget()
    }
    d.trailer.get("Root")?.get("AcroForm")?.takeIf { it.isDictionary }?.put("Fields", d.newArray())
    done
}

/** L'aspetto da mostrare: per le caselle è quello dello stato attuale. */
private fun look(o: PDFObject): PDFObject? {
    val ap = o.get("AP")?.takeIf { it.isDictionary }?.get("N") ?: return null
    if (ap.isStream) return ap
    if (!ap.isDictionary) return null
    val state = o.get("AS")?.takeIf { it.isName }?.asName() ?: return null
    return ap.get(state)?.takeIf { it.isStream }
}

private fun PDFObject.floats(): FloatArray? = takeIf { it.isArray }?.let { a -> FloatArray(a.size()) { a.get(it).asFloat() } }

/** ISO 32000, 12.5.5: il riquadro dell'aspetto, trasformato, si fa coincidere con quello dell'annotazione. */
private fun fit(ap: PDFObject, o: PDFObject): Matrix? {
    val b = ap.get("BBox")?.floats()?.takeIf { it.size == 4 } ?: return null
    val r = o.get("Rect")?.floats()?.takeIf { it.size == 4 } ?: return null
    val m = ap.get("Matrix")?.takeIf { !it.isNull }?.floats()?.takeIf { it.size == 6 }?.let { Matrix(it[0], it[1], it[2], it[3], it[4], it[5]) } ?: Matrix()
    val t = Rect(minOf(b[0], b[2]), minOf(b[1], b[3]), maxOf(b[0], b[2]), maxOf(b[1], b[3])).transform(m)
    if (t.x1 - t.x0 <= 0 || t.y1 - t.y0 <= 0) return null
    val sx = Math.abs(r[2] - r[0]) / (t.x1 - t.x0)
    val sy = Math.abs(r[3] - r[1]) / (t.y1 - t.y0)
    return Matrix(sx, 0f, 0f, sy, minOf(r[0], r[2]) - t.x0 * sx, minOf(r[1], r[3]) - t.y0 * sy)
}
