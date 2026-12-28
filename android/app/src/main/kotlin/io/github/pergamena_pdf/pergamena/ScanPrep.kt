package io.github.pergamena_pdf.pergamena

import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/** Un'immagine a toni di grigio, una riga dopo l'altra. */
class Gray(val w: Int, val h: Int, val px: ByteArray) {
    fun at(x: Int, y: Int) = px[y * w + x].toInt() and 255
}

/**
 * Prepara una pagina scansionata o fotografata prima del riconoscimento del testo: la raddrizza, toglie ombre e carta colorata,
 * cancella i puntini dei fax e la gira se è capovolta. È lo stesso metodo della versione per computer (`pergamena/scanprep.py`),
 * dove su 43 pagine dal testo noto ha portato gli errori dal 15 all'1 per cento dei caratteri.
 */
object ScanPrep {
    private const val REACH = 20
    private const val PROBE = 1100

    /** [toSource] porta un punto dell'immagine preparata su quella di partenza: x = a·u + c·v + e, y = b·u + d·v + f. */
    class Prepared(val image: Gray, val toSource: FloatArray, val notes: List<String>)

    /** Massimo o minimo su una finestra quadrata di lato [k], un asse alla volta. */
    private fun window(g: Gray, k: Int, max: Boolean): Gray {
        val half = k / 2
        val mid = ByteArray(g.px.size)
        val out = ByteArray(g.px.size)
        for (y in 0 until g.h) for (x in 0 until g.w) {
            var v = if (max) 0 else 255
            for (d in -half..k - 1 - half) {
                val s = g.px[y * g.w + (x + d).coerceIn(0, g.w - 1)].toInt() and 255
                if (max) { if (s > v) v = s } else if (s < v) v = s
            }
            mid[y * g.w + x] = v.toByte()
        }
        for (y in 0 until g.h) for (x in 0 until g.w) {
            var v = if (max) 0 else 255
            for (d in -half..k - 1 - half) {
                val s = mid[(y + d).coerceIn(0, g.h - 1) * g.w + x].toInt() and 255
                if (max) { if (s > v) v = s } else if (s < v) v = s
            }
            out[y * g.w + x] = v.toByte()
        }
        return Gray(g.w, g.h, out)
    }

    /** La carta: ciò che resta cancellando i tratti scuri più sottili della finestra, cioè il testo. */
    private fun closing(g: Gray, k: Int) = window(window(g, k, true), k, false)

    /** Soglia di Otsu: separa l'inchiostro dalla carta anche quando il testo è sbiadito. */
    private fun otsu(hist: IntArray): Int {
        val total = hist.sumOf { it.toLong() }.toDouble()
        val all = hist.indices.sumOf { it * hist[it].toDouble() }
        var weight = 0.0
        var mean = 0.0
        var best = 0
        var top = -1.0
        for (t in 0 until 256) {
            weight += hist[t]
            mean += t * hist[t].toDouble()
            if (weight == 0.0 || weight == total) continue
            val between = (all * weight - mean * total).let { it * it } / (weight * (total - weight))
            if (between > top) {
                top = between
                best = t
            }
        }
        return best
    }

    /**
     * I punti dei tratti sottili, cioè del testo. Bordi dello scanner, tavoli e fotografie non contano: sono macchie larghe, e i
     * loro margini dritti farebbero credere storta una pagina che non lo è.
     */
    private fun ink(g: Gray): Pair<FloatArray, FloatArray> {
        val paper = closing(g, 7)
        val strokes = IntArray(g.px.size) { ((paper.px[it].toInt() and 255) - (g.px[it].toInt() and 255)).coerceAtLeast(0) }
        if (strokes.max() < 12) return FloatArray(0) to FloatArray(0)
        val hist = IntArray(256)
        strokes.forEach { hist[it]++ }
        val level = maxOf(10, otsu(hist))
        val count = strokes.count { it > level }
        val keep = minOf(count, 60_000)
        val ys = FloatArray(keep)
        val xs = FloatArray(keep)
        var seen = 0L
        var n = 0
        for (i in strokes.indices) if (strokes[i] > level) {
            if (n < keep && seen * keep / count >= n) {
                ys[n] = (i / g.w).toFloat()
                xs[n] = (i % g.w).toFloat()
                n++
            }
            seen++
        }
        return ys.copyOf(n) to xs.copyOf(n)
    }

    /** Quanto sono nette le righe se la pagina fosse girata di tanti gradi: alto quando il testo è dritto. */
    private fun sharpness(ys: FloatArray, xs: FloatArray, sign: Float, degrees: Double): Double {
        val a = Math.toRadians(degrees)
        val c = cos(a).toFloat()
        val s = sin(a).toFloat() * sign
        val rows = FloatArray(ys.size) { ys[it] * c - xs[it] * s }
        val low = rows.min()
        val counts = IntArray((rows.max() - low).toInt() + 2)
        for (r in rows) counts[(r - low).toInt()]++
        var sum = 0.0
        for (i in 1 until counts.size) sum += (counts[i] - counts[i - 1]).toDouble().let { it * it }
        return sum
    }

    /**
     * Gradi di cui girare la pagina, in senso orario sullo schermo, per avere le righe orizzontali. Vale anche per le pagine
     * coricate su un fianco: allora l'angolo è vicino a 90. Basta un'immagine piccola, a 75 punti per pollice.
     */
    fun skew(g: Gray): Float {
        val (ys, xs) = ink(g)
        if (ys.size < 400) return 0f
        val best = Array(2) { family ->
            // Per le pagine coricate si fa lo stesso conto scambiando gli assi.
            val a = if (family == 0) ys else xs
            val b = if (family == 0) xs else ys
            val sign = if (family == 0) 1f else -1f
            var top = (-REACH..REACH).map { sharpness(a, b, sign, it.toDouble()) to it.toDouble() }.maxByOrNull { it.first }!!
            for ((step, span) in listOf(.2 to 1.0, .05 to .2)) {
                val centre = top.second
                val n = (span / step).roundToInt()
                top = (-n..n).map { k -> sharpness(a, b, sign, centre + k * step) to centre + k * step }.maxByOrNull { it.first }!!
            }
            top
        }
        val family = if (best[1].first > 1.6 * best[0].first) 1 else 0
        val (value, degrees) = best[family]
        // Se raddrizzare non rende le righe sensibilmente più nette, la pagina resta com'è.
        if (family == 0 && (abs(degrees) < .15 || value < 1.15 * sharpness(ys, xs, 1f, 0.0))) return 0f
        // La pendenza misurata è quella delle righe: la pagina va girata del contrario.
        return (family * 90 - degrees).toFloat()
    }

    /** Gira l'immagine di [degrees] in senso orario, su un foglio bianco grande quanto serve. */
    fun rotate(g: Gray, degrees: Float): Pair<Gray, FloatArray> {
        val a = Math.toRadians(degrees.toDouble())
        val c = cos(a).toFloat()
        val s = sin(a).toFloat()
        val w = (abs(g.w * c) + abs(g.h * s)).roundToInt().coerceAtLeast(1)
        val h = (abs(g.w * s) + abs(g.h * c)).roundToInt().coerceAtLeast(1)
        val cu = (w - 1) / 2f
        val cv = (h - 1) / 2f
        val m = floatArrayOf(c, -s, s, c, (g.w - 1) / 2f - c * cu - s * cv, (g.h - 1) / 2f + s * cu - c * cv)
        val out = ByteArray(w * h)
        for (v in 0 until h) {
            var sx = m[2] * v + m[4]
            var sy = m[3] * v + m[5]
            for (u in 0 until w) {
                val x = Math.floor(sx.toDouble()).toInt()
                val y = Math.floor(sy.toDouble()).toInt()
                out[v * w + u] = if (x < 0 || y < 0 || x >= g.w - 1 || y >= g.h - 1) {
                    if (x in -1 until g.w && y in -1 until g.h) g.px[y.coerceIn(0, g.h - 1) * g.w + x.coerceIn(0, g.w - 1)] else -1
                } else {
                    val fx = sx - x
                    val fy = sy - y
                    val i = y * g.w + x
                    val top = (g.px[i].toInt() and 255) * (1 - fx) + (g.px[i + 1].toInt() and 255) * fx
                    val low = (g.px[i + g.w].toInt() and 255) * (1 - fx) + (g.px[i + g.w + 1].toInt() and 255) * fx
                    (top * (1 - fy) + low * fy + .5f).toInt().toByte()
                }
                sx += m[0]
                sy += m[1]
            }
        }
        return Gray(w, h, out) to m
    }

    /** Toglie ombre, pieghe scure e carta colorata: ogni punto viene diviso per lo sfondo che ha intorno. */
    fun flatten(g: Gray): Gray {
        if (g.w < 64 || g.h < 64) return g
        val sw = maxOf(16, g.w / 4)
        val sh = maxOf(16, g.h / 4)
        val small = ByteArray(sw * sh)
        for (y in 0 until sh) for (x in 0 until sw) {
            val x0 = x * g.w / sw
            val x1 = maxOf(x0 + 1, (x + 1) * g.w / sw)
            val y0 = y * g.h / sh
            val y1 = maxOf(y0 + 1, (y + 1) * g.h / sh)
            var sum = 0
            for (yy in y0 until y1) for (xx in x0 until x1) sum += g.px[yy * g.w + xx].toInt() and 255
            small[y * sw + x] = (sum / ((x1 - x0) * (y1 - y0))).toByte()
        }
        val paper = closing(Gray(sw, sh, small), maxOf(9, minOf(sw, sh) / 30 or 1))
        // La luce cambia piano, un riquadro colorato ha bordi netti: si guarda la carta a grandi tasselli e ogni tassello prende
        // il più chiaro dei vicini. Un'ombra resta, una fascia scura con il titolo dentro no.
        val tile = maxOf(8, minOf(sw, sh) / 20)
        val rows = (sh + tile - 1) / tile
        val cols = (sw + tile - 1) / tile
        val grid = Gray(cols, rows, ByteArray(rows * cols))
        val hist = IntArray(256)
        for (r in 0 until rows) for (c in 0 until cols) {
            hist.fill(0)
            var n = 0
            for (y in r * tile until minOf(sh, (r + 1) * tile)) for (x in c * tile until minOf(sw, (c + 1) * tile)) {
                hist[paper.px[y * sw + x].toInt() and 255]++
                n++
            }
            var left = n - (n * 9 / 10)
            var v = 255
            while (v > 0 && left - hist[v] > 0) left -= hist[v--]
            grid.px[r * cols + c] = v.toByte()
        }
        val light = window(grid, 3, true)
        val out = ByteArray(g.px.size)
        val fx = g.w.toFloat() / sw * tile
        val fy = g.h.toFloat() / sh * tile
        for (y in 0 until g.h) {
            val gy = ((y + .5f) / fy - .5f).coerceIn(0f, rows - 1f)
            val r0 = gy.toInt().coerceAtMost(rows - 1)
            val r1 = minOf(rows - 1, r0 + 1)
            val ty = gy - r0
            for (x in 0 until g.w) {
                val gx = ((x + .5f) / fx - .5f).coerceIn(0f, cols - 1f)
                val c0 = gx.toInt().coerceAtMost(cols - 1)
                val c1 = minOf(cols - 1, c0 + 1)
                val tx = gx - c0
                val back = maxOf(1f, (light.at(c0, r0) * (1 - tx) + light.at(c1, r0) * tx) * (1 - ty) + (light.at(c0, r1) * (1 - tx) + light.at(c1, r1) * tx) * ty)
                val value = (g.px[y * g.w + x].toInt() and 255).toFloat()
                // Su fondo scuro il testo è più chiaro di ciò che ha intorno: lì diventa nero su bianco.
                val v = if (back < 128 && value > back) 255f - (value - back) * (255f / (255f - back)) else value * (255f / back)
                out[y * g.w + x] = v.coerceIn(0f, 255f).toInt().toByte()
            }
        }
        return Gray(g.w, g.h, out)
    }

    /** Toglie i puntini isolati dei fax e delle fotocopie, che diventerebbero virgole e apostrofi. Una pagina normale non si tocca. */
    fun despeckle(g: Gray): Gray {
        var dark = 0
        val alone = ArrayList<Int>()
        for (y in 0 until g.h) for (x in 0 until g.w) {
            if (g.at(x, y) >= 128) continue
            dark++
            var near = 0
            for (dy in -1..1) for (dx in -1..1) {
                if ((dx != 0 || dy != 0) && x + dx in 0 until g.w && y + dy in 0 until g.h && g.at(x + dx, y + dy) < 128) near++
            }
            if (near <= 1) alone += y * g.w + x
        }
        if (alone.size < maxOf(200, dark / 400)) return g
        val out = g.px.copyOf()
        for (i in alone) out[i] = -1
        return Gray(g.w, g.h, out)
    }

    /** Il ritaglio più ricco di testo, per decidere in fretta se la pagina è capovolta. */
    private fun probe(g: Gray): Gray {
        if (g.w <= PROBE && g.h <= PROBE) return g
        val step = 16
        val cw = g.w / step
        val ch = g.h / step
        val total = Array(ch + 1) { IntArray(cw + 1) }
        for (y in 0 until ch) for (x in 0 until cw) {
            total[y + 1][x + 1] = total[y][x + 1] + total[y + 1][x] - total[y][x] + if (g.at(x * step, y * step) < 128) 1 else 0
        }
        val bw = minOf(cw, PROBE / step)
        val bh = minOf(ch, PROBE / step)
        var best = -1
        var bx = 0
        var by = 0
        for (y in 0..ch - bh) for (x in 0..cw - bw) {
            val s = total[y + bh][x + bw] - total[y][x + bw] - total[y + bh][x] + total[y][x]
            if (s > best) {
                best = s
                bx = x
                by = y
            }
        }
        val w = minOf(PROBE, g.w - bx * step)
        val h = minOf(PROBE, g.h - by * step)
        val out = ByteArray(w * h)
        for (y in 0 until h) System.arraycopy(g.px, (by * step + y) * g.w + bx * step, out, y * w, w)
        return Gray(w, h, out)
    }

    private fun turned(g: Gray) = Gray(g.w, g.h, g.px.reversedArray())

    /**
     * [degrees] viene da [skew]. [confidence] dice da 0 a 100 quanto il motore si fida di ciò che legge in un'immagine: serve a
     * capire se la pagina è capovolta.
     */
    fun prepare(g: Gray, degrees: Float, confidence: ((Gray) -> Float)? = null): Prepared {
        val notes = ArrayList<String>()
        var m = floatArrayOf(1f, 0f, 0f, 1f, 0f, 0f)
        var now = g
        if (degrees != 0f) {
            val (turnedImage, matrix) = rotate(g, degrees)
            now = turnedImage
            m = matrix
            notes += t("raddrizzata")
        }
        val flat = flatten(now)
        var change = 0L
        for (i in flat.px.indices step 7) change += abs((flat.px[i].toInt() and 255) - (now.px[i].toInt() and 255))
        if (change / (flat.px.size / 7 + 1) >= 6) notes += t("ombre tolte")
        var clean = despeckle(flat)
        if (clean !== flat) notes += t("puntini tolti")
        if (confidence != null) {
            val crop = probe(clean)
            val upright = confidence(crop)
            if (upright < 80 && confidence(turned(crop)) > upright + 10) {
                // Un punto (u, v) dell'immagine capovolta era in (w-1-u, h-1-v).
                m = floatArrayOf(-m[0], -m[1], -m[2], -m[3], m[0] * (clean.w - 1) + m[2] * (clean.h - 1) + m[4], m[1] * (clean.w - 1) + m[3] * (clean.h - 1) + m[5])
                clean = turned(clean)
                notes += t("capovolta")
            }
        }
        return Prepared(clean, m, notes)
    }
}
