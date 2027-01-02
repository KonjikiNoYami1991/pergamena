package io.github.pergamena_pdf.pergamena

import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.PointF
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min

/** Trattamento della foto di un foglio: ritaglio, raddrizzamento, pulizia. */
object Scan {
    enum class Look(private val text: String) {
        DOCUMENT(k("Documento")), GRAY(k("Grigi")), COLOR(k("Colori vivi")), ORIGINAL(k("Originale"));

        val label get() = t(text)
    }

    /**
     * Cerca il foglio: la zona più grande che si stacca dal tavolo. I quattro angoli sono in proporzione, da quello in alto
     * a sinistra in senso orario; se non è convinta restituisce quasi tutta la foto.
     */
    fun corners(b: Bitmap): List<PointF> {
        val k = 200f / max(b.width, b.height)
        val w = max(1, (b.width * k).toInt())
        val h = max(1, (b.height * k).toInt())
        val small = Bitmap.createScaledBitmap(b, w, h, true)
        val px = IntArray(w * h)
        small.getPixels(px, 0, w, 0, 0, w, h)
        val all = listOf(PointF(.03f, .03f), PointF(.97f, .03f), PointF(.97f, .97f), PointF(.03f, .97f))
        // Il tavolo è ciò che si vede lungo i bordi; il foglio tutto ciò che ne ha un colore diverso, anche se ha zone scure.
        val edge = (0 until w).flatMap { listOf(px[it], px[(h - 1) * w + it]) } + (0 until h).flatMap { listOf(px[it * w], px[it * w + w - 1]) }
        fun middle(shift: Int) = edge.map { it shr shift and 255 }.sorted()[edge.size / 2]
        val (r, v, u) = Triple(middle(16), middle(8), middle(0))
        val g = IntArray(w * h) { px[it].let { c -> min(255, (Math.abs((c shr 16 and 255) - r) + Math.abs((c shr 8 and 255) - v) + Math.abs((c and 255) - u)) / 2) } }
        // Una soglia bassa prende anche le fasce scure del foglio, una alta regge i tavoli venati: vince il foglio più grande.
        val blob = listOf(14, 26, 45, otsu(g)).mapNotNull { sheet(g, w, h, it) }.maxByOrNull { it.second }?.first
        // I bordi sono più precisi e reggono tavoli difficili; la macchia di colore resta quando i bordi non convincono.
        val edges = runCatching { SheetEdges.find(b) }.getOrNull()
        return edges?.takeIf { it.second >= SURE || blob == null && it.second >= SURE * .7f }?.first ?: blob ?: all
    }

    /** I quattro angoli della macchia più grande oltre la soglia e la sua area, se ha davvero la forma di un foglio. */
    private fun sheet(g: IntArray, w: Int, h: Int, limit: Int): Pair<List<PointF>, Double>? {
        val seen = IntArray(w * h)
        var best = emptyList<Int>()
        for (s in g.indices) if (seen[s] == 0 && g[s] > limit) {
            val blob = ArrayList<Int>()
            blob += s
            seen[s] = 1
            var at = 0
            while (at < blob.size) {
                val i = blob[at++]
                val x = i % w
                for (j in intArrayOf(if (x > 0) i - 1 else -1, if (x < w - 1) i + 1 else -1, i - w, i + w)) {
                    if (j in g.indices && seen[j] == 0 && g[j] > limit) {
                        seen[j] = 1
                        blob += j
                    }
                }
            }
            if (blob.size > best.size) best = blob
        }
        if (best.size < w * h * .15f) return null
        fun far(f: (Int, Int) -> Int) = best.maxByOrNull { f(it % w, it / w) }!!.let { PointF((it % w + .5f) / w, (it / w + .5f) / h) }
        val q = listOf(far { x, y -> -x - y }, far { x, y -> x - y }, far { x, y -> x + y }, far { x, y -> y - x })
        // I quattro estremi devono racchiudere la zona trovata, altrimenti non era un rettangolo.
        val area = q.indices.sumOf { i -> q[i].let { a -> q[(i + 1) % 4].let { c -> (a.x * c.y - c.x * a.y).toDouble() } } } / 2 * w * h
        return if (area > 0 && best.size / area in .8..1.1) q to area else null
    }

    private const val SURE = .45f

    private fun otsu(g: IntArray): Int {
        val hist = IntArray(256)
        g.forEach { hist[it]++ }
        val sum = hist.indices.sumOf { it.toDouble() * hist[it] }
        var left = 0.0
        var count = 0
        var best = 0.0
        var at = 127
        for (t in 0..254) {
            count += hist[t]
            left += t.toDouble() * hist[t]
            if (count == 0 || count == g.size) continue
            val a = left / count
            val b = (sum - left) / (g.size - count)
            val v = count.toDouble() * (g.size - count) * (a - b) * (a - b)
            if (v > best) {
                best = v
                at = t
            }
        }
        return at
    }

    /** Raddrizza il quadrilatero. Il lato lungo del risultato non supera [limit] pixel. */
    fun straighten(b: Bitmap, q: List<PointF>, limit: Int = 2600): Bitmap {
        val p = q.map { PointF(it.x * b.width, it.y * b.height) }
        fun d(i: Int, j: Int) = hypot(p[i].x - p[j].x, p[i].y - p[j].y)
        val w0 = max(d(0, 1), d(3, 2)).coerceAtLeast(16f)
        val h0 = max(d(0, 3), d(1, 2)).coerceAtLeast(16f)
        val k = min(1f, limit / max(w0, h0))
        val w = (w0 * k).toInt()
        val h = (h0 * k).toInt()
        val m = Matrix()
        m.setPolyToPoly(p.flatMap { listOf(it.x, it.y) }.toFloatArray(), 0, floatArrayOf(0f, 0f, w.toFloat(), 0f, w.toFloat(), h.toFloat(), 0f, h.toFloat()), 0, 4)
        val out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        Canvas(out).apply {
            drawColor(0xffffffff.toInt())
            drawBitmap(b, m, Paint(Paint.FILTER_BITMAP_FLAG or Paint.ANTI_ALIAS_FLAG))
        }
        return out
    }

    /** «Documento» toglie ombre e carta grigia dividendo ogni punto per lo sfondo che ha intorno. */
    fun clean(b: Bitmap, look: Look): Bitmap {
        if (look == Look.ORIGINAL) return b
        val w = b.width
        val h = b.height
        val out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val cw = max(2, w / 24)
        val ch = max(2, h / 24)
        val paper = paper(b, cw, ch)
        val row = IntArray(w)
        for (y in 0 until h) {
            b.getPixels(row, 0, w, 0, y, w, 1)
            val fy = (y + .5f) / h * ch - .5f
            val y0 = fy.toInt().coerceIn(0, ch - 1)
            val y1 = min(ch - 1, y0 + 1)
            val ty = (fy - y0).coerceIn(0f, 1f)
            for (x in 0 until w) {
                val fx = (x + .5f) / w * cw - .5f
                val x0 = fx.toInt().coerceIn(0, cw - 1)
                val x1 = min(cw - 1, x0 + 1)
                val tx = (fx - x0).coerceIn(0f, 1f)
                val bg = (paper[y0 * cw + x0] * (1 - tx) + paper[y0 * cw + x1] * tx) * (1 - ty) + (paper[y1 * cw + x0] * (1 - tx) + paper[y1 * cw + x1] * tx) * ty
                val c = row[x]
                val r = (c shr 16 and 255) / bg
                val g = (c shr 8 and 255) / bg
                val u = (c and 255) / bg
                row[x] = if (look == Look.COLOR) 0xff shl 24 or (tone(r, .12f, 1f) shl 16) or (tone(g, .12f, 1f) shl 8) or tone(u, .12f, 1f) else {
                    val l = r * .3f + g * .59f + u * .11f
                    (if (look == Look.DOCUMENT) tone(l, .3f, .86f) else tone(l, .05f, .98f)) * 0x10101 or (0xff shl 24)
                }
            }
            out.setPixels(row, 0, w, 0, y, w, 1)
        }
        return out
    }

    private fun tone(v: Float, black: Float, white: Float) = (((v - black) / (white - black)).coerceIn(0f, 1f) * 255).toInt()

    /** Luminosità della carta in una griglia grossolana: il valore alto di ogni casella, poi sfumato. */
    private fun paper(b: Bitmap, cw: Int, ch: Int): FloatArray {
        val s = Bitmap.createScaledBitmap(b, cw * 6, ch * 6, true)
        val px = IntArray(s.width * s.height)
        s.getPixels(px, 0, s.width, 0, 0, s.width, s.height)
        var out = FloatArray(cw * ch) { i ->
            val v = IntArray(36) { k -> px[(i / cw * 6 + k / 6) * s.width + i % cw * 6 + k % 6].let { c -> ((c shr 16 and 255) * 77 + (c shr 8 and 255) * 150 + (c and 255) * 29) shr 8 } }
            v.sort()
            v[31].toFloat()
        }
        // Fasce e foto scure non sono carta: lì si tiene la luce che arriva dai bordi, altrimenti si schiarirebbero anche loro.
        val bright = out.sorted()[(out.size * .8f).toInt()]
        val known = BooleanArray(out.size) { out[it] > bright * .62f }
        while (known.any { !it } && known.any { it }) {
            val now = out.copyOf()
            val sure = known.copyOf()
            for (i in out.indices) if (!sure[i]) around(i, cw, ch).filter { sure[it] }.let { l ->
                if (l.isNotEmpty()) {
                    out[i] = l.map { now[it] }.average().toFloat()
                    known[i] = true
                }
            }
        }
        repeat(2) {
            val now = out
            out = FloatArray(cw * ch) { i -> around(i, cw, ch).map { now[it] }.average().toFloat() }
        }
        return FloatArray(out.size) { max(40f, out[it]) }
    }

    private fun around(i: Int, cw: Int, ch: Int): List<Int> {
        val x = i % cw
        val y = i / cw
        return (max(0, y - 1)..min(ch - 1, y + 1)).flatMap { yy -> (max(0, x - 1)..min(cw - 1, x + 1)).map { yy * cw + it } }
    }
}
