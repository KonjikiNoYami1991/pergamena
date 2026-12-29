package io.github.pergamena_pdf.pergamena

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.RectF
import android.graphics.Typeface
import org.w3c.dom.Element
import java.io.ByteArrayOutputStream
import kotlin.math.abs
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.floor
import kotlin.math.log10
import kotlin.math.pow
import kotlin.math.sin

/**
 * Le formule dei documenti d'ufficio scritte su una riga: frazioni con la barra, radici col segno, apici e pedici veri. Non è la
 * composizione tipografica dell'originale, ma si legge, si cerca e si ascolta.
 */
internal object Formula {
    private fun esc(s: String) = Office.esc(s)
    private fun plain(s: String) = s.replace(Regex("<[^>]+>"), "")

    /** Le parentesi servono solo attorno a più di un elemento. */
    private fun group(s: String): String {
        val p = plain(s)
        return if (p.length <= 1 || Regex("[\\p{L}\\p{N}.,]+").matches(p) || p.startsWith("(") && p.endsWith(")") && p.indexOf(')') == p.length - 1) s else "($s)"
    }
    private fun up(s: String) = if (s.isBlank()) "" else "<sup>$s</sup>"
    private fun down(s: String) = if (s.isBlank()) "" else "<sub>$s</sub>"
    private fun root(degree: String, body: String) = up(degree) + "√" + (if (plain(body).startsWith("(")) body else "($body)")

    /** Office Math, il linguaggio delle formule di Word e PowerPoint. */
    fun omml(e: Element, depth: Int = 0): String {
        if (depth > 40) return ""
        fun part(k: Element, name: String) = k.kid(name)?.let { omml(it, depth + 1) }.orEmpty()
        val b = StringBuilder()
        for (k in e.kids) b.append(when (k.n) {
            "r" -> esc(k.kids.filter { it.n == "t" }.joinToString("") { it.textContent })
            "f" -> group(part(k, "num")) + "/" + group(part(k, "den"))
            "sSup" -> group(part(k, "e")) + up(part(k, "sup"))
            "sSub" -> group(part(k, "e")) + down(part(k, "sub"))
            "sSubSup" -> group(part(k, "e")) + down(part(k, "sub")) + up(part(k, "sup"))
            "sPre" -> down(part(k, "sub")) + up(part(k, "sup")) + group(part(k, "e"))
            "rad" -> root(part(k, "deg"), part(k, "e"))
            "d" -> {
                val pr = k.kid("dPr")
                esc(pr?.kid("begChr")?.let { it.a("val").orEmpty() } ?: "(") + k.kids.filter { it.n == "e" }.joinToString(esc(pr?.kid("sepChr")?.a("val") ?: "|")) { omml(it, depth + 1) } +
                    esc(pr?.kid("endChr")?.let { it.a("val").orEmpty() } ?: ")")
            }
            "nary" -> esc(k.kid("naryPr")?.kid("chr")?.a("val") ?: "∫") + down(part(k, "sub")) + up(part(k, "sup")) + " " + part(k, "e")
            "func" -> part(k, "fName") + part(k, "e").let { if (plain(it).startsWith("(")) it else "($it)" }
            "limLow" -> part(k, "e") + down(part(k, "lim"))
            "limUpp" -> part(k, "e") + up(part(k, "lim"))
            "m" -> "[" + k.kids.filter { it.n == "mr" }.joinToString("; ") { r -> r.kids.filter { it.n == "e" }.joinToString(", ") { omml(it, depth + 1) } } + "]"
            "eqArr" -> k.kids.filter { it.n == "e" }.joinToString("<br/>") { omml(it, depth + 1) }
            "acc", "bar", "box", "borderBox", "groupChr", "phant" -> part(k, "e")
            "oMath" -> omml(k, depth + 1)
            else -> ""
        })
        return b.toString()
    }

    private val SPACED = setOf("=", "+", "−", "-", "±", "≠", "≤", "≥", "<", ">", "≈", "→", "⇒", "∈", "×", "·", "÷")

    /** MathML, il linguaggio delle formule di LibreOffice. */
    fun mathml(e: Element, depth: Int = 0): String {
        if (depth > 40) return ""
        val k = e.kids
        fun kid(i: Int) = k.getOrNull(i)?.let { mathml(it, depth + 1) }.orEmpty()
        fun row() = k.joinToString("") { mathml(it, depth + 1) }
        return when (e.n) {
            "mi", "mn", "mtext", "ms" -> esc(e.textContent.trim())
            "mo" -> e.textContent.trim().let { if (it in SPACED) " ${esc(it)} " else esc(it) }
            "mfrac" -> group(kid(0)) + "/" + group(kid(1))
            "msup", "mover" -> group(kid(0)) + up(kid(1))
            "msub", "munder" -> group(kid(0)) + down(kid(1))
            "msubsup", "munderover" -> group(kid(0)) + down(kid(1)) + up(kid(2))
            "msqrt" -> root("", row())
            "mroot" -> root(kid(1), kid(0))
            "mfenced" -> esc(e.a("open") ?: "(") + k.joinToString(", ") { mathml(it, depth + 1) } + esc(e.a("close") ?: ")")
            "mtable" -> "[" + k.filter { it.n == "mtr" }.joinToString("; ") { r -> r.kids.joinToString(", ") { mathml(it, depth + 1) } } + "]"
            "semantics" -> kid(0)
            "annotation", "annotation-xml", "mspace", "mphantom" -> ""
            else -> row().replace(Regex("(^|\\() ([−+±-]) "), "$1$2")
        }
    }

    fun html(body: String) = if (plain(body).isBlank()) "" else "<span class=\"m\">${body.trim()}</span>"
}

/** Un grafico letto da un documento d'ufficio: i numeri sono quelli che il programma d'origine aveva salvato accanto al grafico. */
internal class Chart(val kind: Kind, val title: String, val categories: List<String>, all: List<Series>, val stacked: Boolean = false) {
    enum class Kind { BARS, ROWS, LINES, AREAS, PIE, POINTS }
    class Series(val name: String, val values: List<Double?>, val xs: List<Double?>? = null)

    /** I colori sono sette e non si ripetono: una serie in più non sarebbe distinguibile dalla prima. */
    val series = all.take(COLORS.size)
    val hidden = all.size - series.size

    private val ink = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFF2B2B2B.toInt(); textSize = 31f; typeface = Typeface.SANS_SERIF }
    private val faint = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFF5F5F5F.toInt(); textSize = 27f; typeface = Typeface.SANS_SERIF }
    private val grid = Paint().apply { color = 0xFFE2E2E2.toInt(); strokeWidth = 2f }
    private val axis = Paint().apply { color = 0xFF8C8C8C.toInt(); strokeWidth = 2f }
    private fun fill(i: Int, alpha: Int = 255) = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = COLORS[i % COLORS.size]; this.alpha = alpha }
    private fun stroke(i: Int) = fill(i).apply { style = Paint.Style.STROKE; strokeWidth = 4f; strokeJoin = Paint.Join.ROUND; strokeCap = Paint.Cap.ROUND }

    private fun fit(s: String, p: Paint, width: Float): String {
        if (p.measureText(s) <= width) return s
        var n = s.length
        while (n > 1 && p.measureText(s, 0, n) + p.measureText("…") > width) n--
        return s.take(n).trimEnd() + "…"
    }

    private fun label(v: Double): String {
        val a = abs(v)
        return if (a >= 1e9 || a != 0.0 && a < 1e-4) "%.2e".format(Lang.locale, v) else java.text.DecimalFormat("#,##0.####", java.text.DecimalFormatSymbols(Lang.locale)).format(v)
    }

    /** Scala con numeri tondi che contiene tutti i valori e, per barre e aree, anche lo zero. */
    private class Scale(low: Double, high: Double, zero: Boolean) {
        val step: Double
        val min: Double
        val max: Double
        init {
            var a = if (zero) minOf(low, 0.0) else low
            var b = if (zero) maxOf(high, 0.0) else high
            if (a == b) { a -= 1; b += 1 }
            val raw = (b - a) / 5
            val mag = 10.0.pow(floor(log10(raw)))
            step = mag * (listOf(1.0, 2.0, 2.5, 5.0, 10.0).first { it * mag >= raw })
            min = floor(a / step) * step
            max = ceil(b / step) * step
        }
        val ticks get() = generateSequence(min) { it + step }.takeWhile { it <= max + step / 1000 }.toList()
        fun at(v: Double, from: Float, to: Float) = (from + (v - min) / (max - min) * (to - from)).toFloat()
    }

    private fun legend(c: Canvas, names: List<String>, top: Float): Float {
        if (names.size < 2) return top
        var x = PAD
        var y = top + 26f
        for ((i, name) in names.withIndex()) {
            val text = fit(name, ink, 330f)
            val w = 44f + ink.measureText(text) + 36f
            if (x + w > W - PAD && x > PAD) { x = PAD; y += 40f }
            c.drawRoundRect(RectF(x, y - 21f, x + 28f, y + 3f), 5f, 5f, fill(i))
            c.drawText(text, x + 40f, y, ink)
            x += w
        }
        return y + 30f
    }

    fun png(): ByteArray {
        val b = Bitmap.createBitmap(W.toInt(), H.toInt(), Bitmap.Config.ARGB_8888)
        try {
            val c = Canvas(b)
            c.drawColor(0xFFFFFFFF.toInt())
            when (kind) {
                Kind.PIE -> pie(c)
                Kind.ROWS -> rows(c, legend(c, series.map { it.name }, 0f))
                else -> plot(c, legend(c, series.map { it.name }, 0f))
            }
            return ByteArrayOutputStream().also { b.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        } finally {
            b.recycle()
        }
    }

    private fun values(s: Series, n: Int) = (0 until n).map { s.values.getOrNull(it) }
    private val count get() = maxOf(categories.size, series.maxOfOrNull { it.values.size } ?: 0).coerceAtMost(POINTS)

    /** Le barre impilate si misurano sulla somma: quella positiva e quella negativa di ogni categoria. */
    private fun range(n: Int): Pair<Double, Double> {
        if (!stacked) return series.flatMap { values(it, n) }.filterNotNull().let { (it.minOrNull() ?: 0.0) to (it.maxOrNull() ?: 1.0) }
        val up = (0 until n).maxOf { i -> series.sumOf { maxOf(it.values.getOrNull(i) ?: 0.0, 0.0) } }
        val down = (0 until n).minOf { i -> series.sumOf { minOf(it.values.getOrNull(i) ?: 0.0, 0.0) } }
        return down to up
    }

    private fun plot(c: Canvas, top: Float) {
        val n = count
        if (n == 0 || series.isEmpty()) return
        val points = kind == Kind.POINTS
        val (low, high) = range(n)
        val y = Scale(low, high, kind == Kind.BARS || kind == Kind.AREAS)
        val left = PAD + y.ticks.maxOf { faint.measureText(label(it)) } + 14f
        val right = W - PAD
        val bottom = H - 66f
        val t0 = top + 20f
        for (v in y.ticks) {
            val py = y.at(v, bottom, t0)
            c.drawLine(left, py, right, py, if (v == 0.0) axis else grid)
            c.drawText(label(v), left - 12f - faint.measureText(label(v)), py + 8f, faint)
        }
        val base = y.at(0.0.coerceIn(y.min, y.max), bottom, t0)
        if (points) {
            val xs = series.flatMap { it.xs.orEmpty() }.filterNotNull()
            val x = Scale(xs.minOrNull() ?: 0.0, xs.maxOrNull() ?: 1.0, false)
            for (v in x.ticks) c.drawText(label(v), x.at(v, left, right) - faint.measureText(label(v)) / 2, bottom + 34f, faint)
            for ((i, s) in series.withIndex()) for (k in 0 until minOf(s.values.size, s.xs?.size ?: 0, POINTS)) {
                val px = x.at(s.xs!![k] ?: continue, left, right)
                val py = y.at(s.values[k] ?: continue, bottom, t0)
                c.drawCircle(px, py, 9f, Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFFFFFFF.toInt() })
                c.drawCircle(px, py, 7f, fill(i))
            }
            return
        }
        val slot = (right - left) / n
        val every = ceil(n / ((right - left) / 130f)).toInt().coerceAtLeast(1)
        for (i in 0 until n step every) {
            val text = fit(categories.getOrNull(i) ?: "${i + 1}", faint, slot * every - 10f)
            c.drawText(text, left + slot * (i + .5f) - faint.measureText(text) / 2, bottom + 34f, faint)
        }
        if (kind == Kind.BARS) {
            val group = slot * .72f
            val wide = if (stacked) group else group / series.size
            for (i in 0 until n) {
                var up = 0.0
                var down = 0.0
                for ((k, s) in series.withIndex()) {
                    val v = s.values.getOrNull(i) ?: continue
                    val from = if (!stacked) 0.0 else if (v >= 0) up else down
                    if (stacked) { if (v >= 0) up += v else down += v }
                    val x0 = left + slot * i + (slot - group) / 2 + if (stacked) 0f else wide * k
                    val a = y.at(from.coerceIn(y.min, y.max), bottom, t0)
                    val z = y.at(from + v, bottom, t0)
                    c.drawRect(x0 + 1f, minOf(a, z) + if (stacked) 1f else 0f, x0 + wide - 1f, maxOf(a, z) - if (stacked) 1f else 0f, fill(k))
                }
            }
            c.drawLine(left, base, right, base, axis)
            return
        }
        for ((k, s) in series.withIndex()) {
            val line = Path()
            var open = false
            var first = 0f
            var last = 0f
            for (i in 0 until n) {
                val v = s.values.getOrNull(i)
                if (v == null) { open = false; continue }
                val px = left + slot * (i + .5f)
                val py = y.at(v, bottom, t0)
                if (open) line.lineTo(px, py) else { line.moveTo(px, py); first = px }
                open = true
                last = px
            }
            if (kind == Kind.AREAS && s.values.take(n).none { it == null }) {
                c.drawPath(Path(line).apply { lineTo(last, base); lineTo(first, base); close() }, fill(k, 60))
            }
            c.drawPath(line, stroke(k))
            if (n <= 24) for (i in 0 until n) s.values.getOrNull(i)?.let { c.drawCircle(left + slot * (i + .5f), y.at(it, bottom, t0), 6f, fill(k)) }
        }
        c.drawLine(left, bottom, right, bottom, axis)
    }

    private fun rows(c: Canvas, top: Float) {
        val n = count.coerceAtMost(40)
        if (n == 0 || series.isEmpty()) return
        val (low, high) = range(n)
        val x = Scale(low, high, true)
        val names = (0 until n).map { fit(categories.getOrNull(it) ?: "${it + 1}", faint, 300f) }
        val left = PAD + names.maxOf { faint.measureText(it) } + 14f
        val right = W - PAD - 20f
        val bottom = H - 66f
        val t0 = top + 14f
        for (v in x.ticks) {
            val px = x.at(v, left, right)
            c.drawLine(px, t0, px, bottom, if (v == 0.0) axis else grid)
            c.drawText(label(v), px - faint.measureText(label(v)) / 2, bottom + 34f, faint)
        }
        val slot = (bottom - t0) / n
        val group = slot * .72f
        val high1 = if (stacked) group else group / series.size
        for (i in 0 until n) {
            if (slot >= 22f) c.drawText(names[i], left - 12f - faint.measureText(names[i]), t0 + slot * (i + .5f) + 8f, faint)
            var up = 0.0
            var down = 0.0
            for ((k, s) in series.withIndex()) {
                val v = s.values.getOrNull(i) ?: continue
                val from = if (!stacked) 0.0 else if (v >= 0) up else down
                if (stacked) { if (v >= 0) up += v else down += v }
                val y0 = t0 + slot * i + (slot - group) / 2 + if (stacked) 0f else high1 * k
                val a = x.at(from.coerceIn(x.min, x.max), left, right)
                val z = x.at(from + v, left, right)
                c.drawRect(minOf(a, z) + if (stacked) 1f else 0f, y0 + 1f, maxOf(a, z) - if (stacked) 1f else 0f, y0 + high1 - 1f, fill(k))
            }
        }
        val base = x.at(0.0.coerceIn(x.min, x.max), left, right)
        c.drawLine(base, t0, base, bottom, axis)
    }

    /** Una torta mostra la prima serie; dalla settima fetta in poi le parti si sommano in «Altre». */
    private fun pie(c: Canvas) {
        val s = series.firstOrNull() ?: return
        val raw = s.values.mapIndexedNotNull { i, v -> v?.takeIf { it > 0 }?.let { (categories.getOrNull(i) ?: "${i + 1}") to it } }
        val parts = if (raw.size <= COLORS.size) raw else raw.take(COLORS.size - 1) + (t("Altre") to raw.drop(COLORS.size - 1).sumOf { it.second })
        val total = parts.sumOf { it.second }
        if (total <= 0) return
        val r = 250f
        val cx = PAD + r + 40f
        val cy = H / 2
        val box = RectF(cx - r, cy - r, cx + r, cy + r)
        val gap = Paint(Paint.ANTI_ALIAS_FLAG).apply { color = 0xFFFFFFFF.toInt(); strokeWidth = 4f }
        var from = -90f
        for ((i, p) in parts.withIndex()) {
            val sweep = (p.second / total * 360).toFloat()
            c.drawArc(box, from, sweep, true, fill(i))
            from += sweep
        }
        from = -90f
        if (parts.size > 1) for (p in parts) {
            val a = Math.toRadians(from.toDouble())
            c.drawLine(cx, cy, cx + (r + 2) * cos(a).toFloat(), cy + (r + 2) * sin(a).toFloat(), gap)
            from += (p.second / total * 360).toFloat()
        }
        var y = cy - parts.size * 24f + 20f
        val x = cx + r + 70f
        for ((i, p) in parts.withIndex()) {
            c.drawRoundRect(RectF(x, y - 21f, x + 28f, y + 3f), 5f, 5f, fill(i))
            val share = "%.1f%%".format(Lang.locale, p.second / total * 100)
            c.drawText(fit(p.first, ink, W - PAD - x - 44f - faint.measureText("  $share")), x + 40f, y, ink)
            c.drawText(share, W - PAD - faint.measureText(share), y, faint)
            y += 48f
        }
    }

    companion object {
        private const val W = 1200f
        private const val H = 720f
        private const val PAD = 36f
        private const val POINTS = 400
        private val COLORS = intArrayOf(0xFF257DE0.toInt(), 0xFFF47230.toInt(), 0xFF00B894.toInt(), 0xFFF2A600.toInt(), 0xFFEE7FAC.toInt(), 0xFF008A17.toInt(), 0xFF6A4CE2.toInt())

        private fun number(s: String?) = s?.trim()?.toDoubleOrNull()?.takeIf { it.isFinite() }

        /** I grafici di Word, Excel e PowerPoint: ogni serie porta con sé una copia dei numeri del foglio. */
        fun ooxml(root: Element?): Chart? {
            val chart = root?.kid("chart") ?: return null
            val groups = chart.kid("plotArea")?.kids?.filter { it.n.endsWith("Chart") }.orEmpty()
            val first = groups.firstOrNull() ?: return null
            val kind = when (first.n.removeSuffix("Chart").removeSuffix("3D")) {
                "bar" -> if (first.kid("barDir")?.a("val") == "bar") Kind.ROWS else Kind.BARS
                "line", "stock", "radar" -> Kind.LINES
                "area" -> Kind.AREAS
                "pie", "doughnut", "ofPie" -> Kind.PIE
                "scatter", "bubble" -> Kind.POINTS
                else -> Kind.BARS
            }
            fun points(e: Element?): List<String?> {
                val m = e?.all("pt")?.mapNotNull { p -> p.a("idx")?.toIntOrNull()?.takeIf { it in 0 until POINTS }?.let { it to p.kid("v")?.textContent } }?.toMap().orEmpty()
                return (0..(m.keys.maxOrNull() ?: -1)).map { m[it] }
            }
            var categories = emptyList<String>()
            val series = groups.flatMap { g -> g.kids.filter { it.n == "ser" } }.take(60).mapIndexed { i, s ->
                val name = s.kid("tx")?.let { points(it).firstOrNull() ?: it.kid("v")?.textContent } ?: t("Serie {0}", i + 1)
                val cats = points(s.kid("cat") ?: s.kid("xVal"))
                if (categories.isEmpty()) categories = cats.map { it.orEmpty() }
                Series(name, points(s.kid("val") ?: s.kid("yVal")).map(::number), if (kind == Kind.POINTS) cats.map(::number) else null)
            }
            if (series.none { s -> s.values.any { it != null } }) return null
            return Chart(kind, chart.kid("title")?.all("t")?.joinToString("") { it.textContent }.orEmpty().trim(), categories, series,
                kind in setOf(Kind.BARS, Kind.ROWS) && first.kid("grouping")?.a("val") == "stacked")
        }

        /** I grafici di LibreOffice: un piccolo documento a parte con una tabella, una colonna per serie. */
        fun odf(root: Element?): Chart? {
            val chart = root?.all("chart")?.firstOrNull { it.a("class") != null } ?: return null
            val kind = when (chart.a("class")?.substringAfter(':')) {
                "line", "stock", "radar", "filled-radar" -> Kind.LINES
                "area" -> Kind.AREAS
                "circle", "ring" -> Kind.PIE
                "scatter", "bubble" -> Kind.POINTS
                else -> Kind.BARS
            }
            val table = chart.kid("table") ?: return null
            fun cells(r: Element) = r.kids.filter { it.n == "table-cell" }
            fun text(c: Element?) = c?.kids?.filter { it.n == "p" }?.joinToString(" ") { it.textContent.trim() }.orEmpty()
            val head = table.kid("table-header-rows")?.all("table-row")?.firstOrNull()?.let(::cells)?.drop(1)?.map(::text).orEmpty()
            val rows = table.kid("table-rows")?.kids?.filter { it.n == "table-row" }?.take(POINTS).orEmpty().map(::cells)
            if (rows.isEmpty()) return null
            val columns = rows.maxOf { it.size } - 1
            fun value(r: List<Element>, i: Int) = number(r.getOrNull(i)?.a("value"))
            val scatter = kind == Kind.POINTS && columns >= 2
            val xs = if (scatter) rows.map { value(it, 1) } else null
            val series = ((if (scatter) 2 else 1)..columns).map { i -> Series(head.getOrNull(i - 1)?.ifBlank { null } ?: t("Serie {0}", i), rows.map { value(it, i) }, xs) }
            if (series.none { s -> s.values.any { it != null } }) return null
            val flat = chart.all("plot-area").firstOrNull()?.a("style-name")?.let { name -> root.all("style").firstOrNull { it.a("name") == name }?.kid("chart-properties") }
            return Chart(if (kind == Kind.BARS && flat?.a("vertical") == "true") Kind.ROWS else kind, text(chart.kid("title")), rows.map { text(it.firstOrNull()) }, series, kind == Kind.BARS && flat?.a("stacked") == "true")
        }
    }
}
