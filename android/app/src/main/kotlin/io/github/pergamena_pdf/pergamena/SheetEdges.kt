package io.github.pergamena_pdf.pergamena

import android.graphics.Bitmap
import android.graphics.PointF
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.ln
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin

/**
 * Cerca il foglio dai suoi bordi: le rette lungo cui la foto cambia colore da una parte all'altra, e fra queste le quattro
 * che chiudono meglio un quadrilatero. Regge dove il colore da solo non basta: tavoli venati, piastrelle, ombre, carta
 * quasi del colore del tavolo. Le righe sottili (fughe, venature) non contano, perché ai due lati hanno lo stesso colore.
 */
internal object SheetEdges {
    private class Line(val a: Float, val b: Float, val c: Float, val angle: Float)

    /** [ch] è nitida, per trovare dove cade il bordo; [soft] è molto sfumata, per dire se ai due lati c'è roba diversa. */
    private class Small(val w: Int, val h: Int, val ch: Array<FloatArray>, val soft: Array<FloatArray>, val mid: Array<FloatArray>) {
        /** Quanto cambia di solito la foto a qualche punto di distanza: la trama del tavolo. Un bordo vero deve superarla. */
        val grain: Float = run {
            val d = ArrayList<Float>()
            var y = REACH.toInt()
            while (y < h - REACH.toInt()) {
                var x = REACH.toInt()
                while (x < w - REACH.toInt()) {
                    var a = 0f
                    var b = 0f
                    for (k in 0 until 3) {
                        a += abs(soft[k][y * w + x + REACH.toInt()] - soft[k][y * w + x - REACH.toInt()])
                        b += abs(soft[k][(y + REACH.toInt()) * w + x] - soft[k][(y - REACH.toInt()) * w + x])
                    }
                    d += max(a, b) / 3
                    x += 3
                }
                y += 3
            }
            d.sort()
            if (d.isEmpty()) 0f else d[d.size * 12 / 100] * 4f
        }

        /** Valore del canale nel punto, fra i quattro vicini. */
        fun at(v: FloatArray, x: Float, y: Float): Float {
            val x0 = x.toInt().coerceIn(0, w - 2)
            val y0 = y.toInt().coerceIn(0, h - 2)
            val tx = (x - x0).coerceIn(0f, 1f)
            val ty = (y - y0).coerceIn(0f, 1f)
            val i = y0 * w + x0
            return (v[i] * (1 - tx) + v[i + 1] * tx) * (1 - ty) + (v[i + w] * (1 - tx) + v[i + w + 1] * tx) * ty
        }
    }

    /** I quattro angoli in proporzione, da quello in alto a sinistra in senso orario, e quanto sono credibili (da 0 a 1). */
    fun find(b: Bitmap): Pair<List<PointF>, Float>? {
        val s = small(b)
        val lines = lines(s)
        if (lines.size < 4) return null
        val w = s.w.toFloat()
        val h = s.h.toFloat()
        val good = ArrayList<Triple<Float, Double, List<PointF>>>()
        for (i in lines.indices) for (j in i + 1 until lines.size) {
            if (apart(lines[i].angle, lines[j].angle) > 32f) continue
            for (k in lines.indices) {
                if (k == i || k == j || apart(lines[k].angle, lines[i].angle) < 50f) continue
                for (l in k + 1 until lines.size) {
                    if (l == i || l == j || apart(lines[l].angle, lines[k].angle) > 32f || apart(lines[l].angle, lines[j].angle) < 50f) continue
                    val q = listOf(cross(lines[i], lines[k]), cross(lines[i], lines[l]), cross(lines[j], lines[l]), cross(lines[j], lines[k]))
                    if (q.any { it == null || it.x < -w * .04f || it.x > w * 1.04f || it.y < -h * .04f || it.y > h * 1.04f }) continue
                    val p = q.map { PointF(it!!.x.coerceIn(0f, w - 1), it.y.coerceIn(0f, h - 1)) }
                    val area = abs(p.indices.sumOf { n -> p[n].let { a -> p[(n + 1) % 4].let { c -> (a.x * c.y - c.x * a.y).toDouble() } } }) / 2
                    if (area < w * h * .12) continue
                    if (p.indices.any { n -> hypot(p[n].x - p[(n + 1) % 4].x, p[n].y - p[(n + 1) % 4].y) < min(w, h) * .18f }) continue
                    val v = score(s, p)
                    if (v > .3f) good += Triple(v, area, p)
                }
            }
        }
        // Fra i quadrilateri quasi altrettanto convincenti vince il più grande: il blocco del testo sta dentro il foglio, non il contrario.
        if (good.isEmpty()) return null
        // I migliori si aggiustano prima di confrontarli: una retta spostata di un punto non deve far perdere il foglio vero.
        val fine = good.sortedByDescending { it.first * Math.pow(it.second, .35) }.take(16).map { c ->
            val r = refine(s, c.third)
            Triple(score(s, r), abs(r.indices.sumOf { n -> r[n].let { a -> r[(n + 1) % 4].let { e -> (a.x * e.y - e.x * a.y).toDouble() } } }) / 2, r)
        }
        val top = fine.maxOf { it.first }
        val p = fine.filter { it.first >= top * .97f }.maxByOrNull { it.second * it.first }!!.third
        // Un lato che corre lungo il margine della foto senza un bordo vero è il foglio che esce dall'inquadratura: lo si porta sul margine.
        val sides = FloatArray(4)
        score(s, p, sides)
        for (n in 0 until 4) if (sides[n] < .92f) {
            val a = p[n]
            val c = p[(n + 1) % 4]
            when {
                max(a.x, c.x) < w * .05f -> { a.x = 0f; c.x = 0f }
                min(a.x, c.x) > w * .95f -> { a.x = w - 1; c.x = w - 1 }
                max(a.y, c.y) < h * .05f -> { a.y = 0f; c.y = 0f }
                min(a.y, c.y) > h * .95f -> { a.y = h - 1; c.y = h - 1 }
            }
        }
        val sure = score(s, p)
        // In ordine: il primo è l'angolo più vicino a quello in alto a sinistra, poi si gira in senso orario.
        val cx = p.map { it.x }.average().toFloat()
        val cy = p.map { it.y }.average().toFloat()
        val round = p.sortedBy { Math.atan2((it.y - cy).toDouble(), (it.x - cx).toDouble()) }
        val first = round.indices.minByOrNull { round[it].x + round[it].y }!!
        return (0 until 4).map { round[(first + it) % 4] }.map { PointF((it.x + .5f) / w, (it.y + .5f) / h) } to sure
    }

    /** La foto rimpicciolita facendo la media dei punti (così la grana sparisce), in logaritmo: un'ombra sposta, non deforma. */
    private fun small(b: Bitmap): Small {
        val k = SIDE * 4f / max(b.width, b.height)
        val big = Bitmap.createScaledBitmap(b, max(8, (b.width * k).roundToInt() / 4 * 4), max(8, (b.height * k).roundToInt() / 4 * 4), true)
        val bw = big.width
        val px = IntArray(bw * big.height)
        big.getPixels(px, 0, bw, 0, 0, bw, big.height)
        if (big !== b) big.recycle()
        val w = bw / 4
        val h = big.height / 4
        val raw = Array(3) { FloatArray(w * h) }
        for (y in 0 until h) for (x in 0 until w) {
            var r = 0
            var g = 0
            var u = 0
            for (dy in 0 until 4) for (dx in 0 until 4) px[(y * 4 + dy) * bw + x * 4 + dx].let { c -> r += c shr 16 and 255; g += c shr 8 and 255; u += c and 255 }
            raw[0][y * w + x] = r / 16f
            raw[1][y * w + x] = g / 16f
            raw[2][y * w + x] = u / 16f
        }
        // Una sfumata leggera toglie la grana; una larga toglie anche righe di testo, venature e fughe. Poi il logaritmo.
        fun blur(v: FloatArray, r: Int): FloatArray {
            val mid = FloatArray(w * h)
            for (y in 0 until h) for (x in 0 until w) {
                var sum = 0f
                val from = max(0, x - r)
                val to = min(w - 1, x + r)
                for (xx in from..to) sum += v[y * w + xx]
                mid[y * w + x] = sum / (to - from + 1)
            }
            return FloatArray(w * h) { i ->
                val x = i % w
                val y = i / w
                var sum = 0f
                val from = max(0, y - r)
                val to = min(h - 1, y + r)
                for (yy in from..to) sum += mid[yy * w + x]
                ln(12f + sum / (to - from + 1))
            }
        }
        return Small(w, h, Array(3) { blur(raw[it], 1) }, Array(3) { blur(raw[it], WIDE) }, Array(3) { blur(raw[it], 3) })
    }

    /** Le rette più votate dai punti in cui il colore cambia, senza doppioni. */
    private fun lines(s: Small): List<Line> {
        val w = s.w
        val h = s.h
        val diag = hypot(w.toFloat(), h.toFloat()).toInt() + 2
        val votes = FloatArray(180 * (2 * diag + 1))
        val cosv = FloatArray(180) { cos(Math.toRadians(it.toDouble())).toFloat() }
        val sinv = FloatArray(180) { sin(Math.toRadians(it.toDouble())).toFloat() }
        for (y in 3 until h - 3) for (x in 3 until w - 3) {
            var gx = 0f
            var gy = 0f
            var mag = 0f
            for (k in 0 until 3) {
                val v = s.soft[k]
                val dx = v[y * w + x + 3] - v[y * w + x - 3]
                val dy = v[(y + 3) * w + x] - v[(y - 3) * w + x]
                val m = dx * dx + dy * dy
                if (m > mag) { mag = m; gx = dx; gy = dy }
            }
            mag = Math.sqrt(mag.toDouble()).toFloat()
            if (mag < .012f + s.grain) continue
            val dir = ((Math.toDegrees(Math.atan2(gy.toDouble(), gx.toDouble())) + 360) % 180).roundToInt() % 180
            val weight = min(mag, .3f)
            for (d in -3..3) {
                val t = (dir + d + 180) % 180
                val rho = (x * cosv[t] + y * sinv[t]).roundToInt() + diag
                votes[t * (2 * diag + 1) + rho] += weight
            }
        }
        val row = 2 * diag + 1
        // Ogni retta raccoglie anche i voti delle due accanto: un bordo non cade mai su una casella sola.
        val sum = FloatArray(votes.size) { i ->
            val r = i % row
            votes[i] + (if (r > 0) votes[i - 1] else 0f) + (if (r < row - 1) votes[i + 1] else 0f)
        }
        val order = sum.indices.filter { sum[it] > min(w, h) * .012f }.sortedByDescending { sum[it] }
        val out = ArrayList<Line>()
        val kept = ArrayList<IntArray>()
        // Ogni direzione ha i suoi posti: le righe di testo, tutte parallele, non devono toglierli ai bordi del foglio.
        val seats = IntArray(6)
        for (i in order) {
            val t = i / row
            val r = i % row - diag
            if (seats[t / 30] >= PEAKS / 6) continue
            if (kept.any { (min(abs(it[0] - t), 180 - abs(it[0] - t)) <= 6) && abs(abs(it[1]) - abs(r)) <= 6 && (abs(it[0] - t) <= 6 || it[1] * r <= 0) }) continue
            kept += intArrayOf(t, r)
            out += Line(cosv[t], sinv[t], r.toFloat(), t.toFloat())
            seats[t / 30]++
        }
        // I lati della foto valgono come bordi: il foglio può uscire dall'inquadratura.
        out += Line(1f, 0f, 0f, 0f)
        out += Line(1f, 0f, w - 1f, 0f)
        out += Line(0f, 1f, 0f, 90f)
        out += Line(0f, 1f, h - 1f, 90f)
        return out
    }

    private fun apart(a: Float, b: Float) = abs(a - b).let { min(it, 180 - it) }

    private fun cross(p: Line, q: Line): PointF? {
        val d = p.a * q.b - q.a * p.b
        if (abs(d) < 1e-4f) return null
        return PointF((p.c * q.b - q.c * p.b) / d, (p.a * q.c - q.a * p.c) / d)
    }

    /**
     * Quanto il quadrilatero somiglia a un foglio: su ogni lato il colore dentro deve essere diverso da quello fuori, e
     * dalla stessa parte (più chiaro o più scuro) su tutti i lati. Un lato sul margine della foto vale a metà.
     */
    private fun score(s: Small, p: List<PointF>, sides: FloatArray? = null): Float {
        val cx = p.map { it.x }.average().toFloat()
        val cy = p.map { it.y }.average().toFloat()
        var total = 0f
        var least = 1f
        var sign = 0f
        var signs = 0
        val value = FloatArray(4)
        for (n in 0 until 4) {
            val a = p[n]
            val c = p[(n + 1) % 4]
            val len = hypot(c.x - a.x, c.y - a.y)
            var nx = -(c.y - a.y) / len
            var ny = (c.x - a.x) / len
            if ((cx - a.x) * nx + (cy - a.y) * ny < 0) { nx = -nx; ny = -ny }
            var side = 0f
            for (i in 0 until SAMPLES) {
                val t = .06f + .88f * i / (SAMPLES - 1)
                val x = a.x + (c.x - a.x) * t
                val y = a.y + (c.y - a.y) * t
                var reach = REACH
                var img = s.soft
                if (!inside(s, x - nx * reach, y - ny * reach)) {
                    // Vicino al margine della foto si guarda più da vicino; proprio sul margine non c'è nulla da confrontare.
                    reach = 3f
                    img = s.ch
                    if (!inside(s, x - nx * reach, y - ny * reach)) { side += EDGE; continue }
                }
                var far = 0f
                var near = 0f
                var light = 0f
                for (k in 0 until 3) {
                    val d = s.at(img[k], x + nx * reach, y + ny * reach) - s.at(img[k], x - nx * reach, y - ny * reach)
                    far += abs(d)
                    light += d
                    near += abs(s.at(s.ch[k], x + nx * 1.2f, y + ny * 1.2f) - s.at(s.ch[k], x - nx * 1.2f, y - ny * 1.2f))
                }
                far /= 3
                // Anche da vicino: una retta che passa a qualche punto dal bordo vero non deve valere quanto il bordo.
                if (img === s.soft) {
                    var close = 0f
                    for (k in 0 until 3) close += abs(s.at(s.mid[k], x + nx * 3f, y + ny * 3f) - s.at(s.mid[k], x - nx * 3f, y - ny * 3f))
                    far = min(far, close / 3)
                }
                // Anche più in profondità i due lati devono restare diversi: la venatura di un tavolo lo è solo per caso.
                if (s.grain > .06f && img === s.soft && inside(s, x - nx * reach * 2.5f, y - ny * reach * 2.5f) && inside(s, x + nx * reach * 2.5f, y + ny * reach * 2.5f)) {
                    var deep = 0f
                    for (k in 0 until 3) deep += abs(s.at(img[k], x + nx * reach * 2.5f, y + ny * reach * 2.5f) - s.at(img[k], x - nx * reach * 2.5f, y - ny * reach * 2.5f))
                    far = min(far, deep / 3)
                }
                near /= 3
                // Diverso ai due lati, e il salto cade proprio qui: una retta spostata di poco perde la seconda parte.
                side += ((far - .01f - s.grain) / .03f).coerceIn(0f, 1f) * (.35f + .65f * (near / (far * .8f + .004f)).coerceIn(0f, 1f))
                if (abs(light) > .03f) { sign += if (light > 0) 1 else -1; signs++ }
            }
            value[n] = side / SAMPLES
        }
        for (n in 0 until 4) {
            sides?.set(n, value[n])
            total += value[n]
            least = min(least, value[n])
        }
        val same = if (signs == 0) 0f else abs(sign) / signs
        return total / 4 * (least + .2f) / 1.2f * (.5f + .5f * same)
    }

    private fun inside(s: Small, x: Float, y: Float) = x >= 0 && y >= 0 && x <= s.w - 1 && y <= s.h - 1

    /** Sposta ogni angolo di poco finché i lati cadono proprio dove il colore cambia. */
    private fun refine(s: Small, start: List<PointF>): List<PointF> {
        val p = start.map { PointF(it.x, it.y) }
        var now = score(s, p)
        for (step in floatArrayOf(3f, 1.5f, .75f, .4f)) repeat(2) {
            for (n in 0 until 4) for ((dx, dy) in listOf(step to 0f, -step to 0f, 0f to step, 0f to -step)) {
                val old = PointF(p[n].x, p[n].y)
                p[n].set((old.x + dx).coerceIn(0f, s.w - 1f), (old.y + dy).coerceIn(0f, s.h - 1f))
                val v = score(s, p)
                if (v > now) now = v else p[n].set(old.x, old.y)
            }
        }
        return p
    }

    private const val SIDE = 256
    private const val PEAKS = 48
    private const val SAMPLES = 24
    private const val REACH = 6f
    private const val WIDE = 4
    private const val EDGE = .55f
}
