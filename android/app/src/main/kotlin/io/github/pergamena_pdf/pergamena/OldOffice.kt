package io.github.pergamena_pdf.pergamena

import java.io.IOException
import java.nio.charset.Charset

/**
 * Il contenitore dei vecchi file di Office (.doc, .xls, .ppt): un piccolo disco con le sue tabelle di allocazione, dentro cui stanno
 * i flussi con il documento. Tutto il file sta in memoria; ogni catena di settori ha un limite, così un file rovinato non blocca nulla.
 */
internal class Compound(private val d: ByteArray) {
    private class Entry(val name: String, val type: Int, val start: Int, val size: Int)

    private val big: Int
    private val small: Int
    private val fat: IntArray
    private val miniFat: IntArray
    private val mini: ByteArray
    private val entries: List<Entry>
    private val cutoff: Int

    init {
        if (d.size < 512 || int(d, 0) != 0xE011CFD0.toInt()) throw IOException(t("Documento non valido"))
        big = 1 shl short(d, 30).coerceIn(9, 16)
        small = 1 shl short(d, 32).coerceIn(4, 9)
        cutoff = int(d, 56)
        val sectors = ArrayList<Int>()
        for (i in 0 until 109) int(d, 76 + 4 * i).let { if (it >= 0) sectors += it }
        var next = int(d, 68)
        var guard = 0
        while (next >= 0 && guard++ < 4096) {
            val at = offset(next) ?: break
            for (i in 0 until big / 4 - 1) int(d, at + 4 * i).let { if (it >= 0) sectors += it }
            next = int(d, at + big - 4)
        }
        fat = IntArray(sectors.size * (big / 4)) { -1 }
        sectors.forEachIndexed { n, s -> offset(s)?.let { at -> for (i in 0 until big / 4) fat[n * (big / 4) + i] = int(d, at + 4 * i) } }
        val dir = chain(int(d, 48), Int.MAX_VALUE)
        entries = (0 until dir.size / 128).mapNotNull { i ->
            val e = i * 128
            val length = short(dir, e + 64)
            if (dir[e + 66].toInt() == 0 || length < 2 || length > 64) null
            else Entry(String(dir, e, length - 2, Charsets.UTF_16LE), dir[e + 66].toInt(), int(dir, e + 116), int(dir, e + 120))
        }
        val root = entries.firstOrNull { it.type == 5 }
        mini = root?.let { chain(it.start, it.size) } ?: ByteArray(0)
        miniFat = chain(int(d, 60), Int.MAX_VALUE).let { b -> IntArray(b.size / 4) { int(b, it * 4) } }
    }

    private fun offset(sector: Int): Int? = ((sector + 1L) * big).takeIf { sector >= 0 && it + big <= d.size }?.toInt()

    private fun chain(start: Int, size: Int): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        var s = start
        var guard = 0
        while (s >= 0 && s < fat.size && out.size() < size && guard++ <= d.size / big) {
            val at = offset(s) ?: break
            out.write(d, at, big)
            s = fat[s]
        }
        return out.toByteArray().let { if (it.size > size) it.copyOf(size) else it }
    }

    fun has(name: String) = entries.any { it.type == 2 && it.name == name }

    fun stream(name: String): ByteArray? {
        val e = entries.firstOrNull { it.type == 2 && it.name == name } ?: return null
        if (e.size < 0) return null
        if (e.size >= cutoff) return chain(e.start, e.size)
        val out = java.io.ByteArrayOutputStream()
        var s = e.start
        var guard = 0
        while (s >= 0 && s < miniFat.size && out.size() < e.size && guard++ <= miniFat.size) {
            if ((s + 1) * small > mini.size) break
            out.write(mini, s * small, small)
            s = miniFat[s]
        }
        return out.toByteArray().let { if (it.size > e.size) it.copyOf(e.size) else it }
    }

    companion object {
        fun short(b: ByteArray, o: Int) = if (o < 0 || o + 2 > b.size) 0 else (b[o].toInt() and 255) or (b[o + 1].toInt() and 255 shl 8)
        fun int(b: ByteArray, o: Int) = if (o < 0 || o + 4 > b.size) 0 else short(b, o) or (short(b, o + 2) shl 16)
    }
}

/**
 * I vecchi .doc, .xls e .ppt (Office 97-2003). Passano il testo con i titoli e le tabelle di Word, le celle dei fogli di Excel,
 * i testi delle diapositive di PowerPoint. Non passano immagini, grafici, grassetti ed elenchi puntati di Word.
 */
internal object OldOffice {
    private fun short(b: ByteArray, o: Int) = Compound.short(b, o)
    private fun int(b: ByteArray, o: Int) = Compound.int(b, o)
    private val ANSI = Charset.forName("windows-1252").let { cs -> CharArray(256) { String(byteArrayOf(it.toByte()), cs)[0] } }
    private val LOCKED get() = UnsupportedDocument(t("Il documento è protetto da una password: qui non si può aprire."))

    // ---- Word

    private class Para(val from: Int, val to: Int, val style: Int, val inTable: Boolean, val rowEnd: Boolean)

    fun doc(c: Compound, w: Office.Html) {
        val m = c.stream("WordDocument") ?: throw IOException(t("Documento Word non valido"))
        if (short(m, 0) != 0xA5EC || short(m, 2) < 193) throw UnsupportedDocument(t("Questo documento è stato scritto con una versione di Word precedente al 1997: qui non si può leggere."))
        val flags = short(m, 10)
        if (flags and 0x0100 != 0) throw LOCKED
        val table = c.stream(if (flags and 0x0200 != 0) "1Table" else "0Table") ?: throw IOException(t("Documento Word non valido"))
        val length = int(m, 0x4C)

        // Le proprietà dei paragrafi: a quale stile appartengono e se stanno in una tabella.
        val paras = ArrayList<Para>()
        val bte = int(m, 0x102)
        val pages = ((int(m, 0x106) - 4) / 8).coerceIn(0, 20000)
        for (i in 0 until pages) {
            val page = int(table, bte + 4 * (pages + 1) + 4 * i) * 512
            if (page <= 0 || page + 512 > m.size) continue
            val runs = m[page + 511].toInt() and 255
            for (r in 0 until runs) {
                val at = page + 2 * (m[page + 4 * (runs + 1) + 13 * r].toInt() and 255)
                var style = 0
                var inTable = false
                var rowEnd = false
                if (at > page) {
                    var cb = m[at].toInt() and 255
                    var q = at + 1
                    val size = if (cb == 0) { cb = m[at + 1].toInt() and 255; q = at + 2; 2 * cb } else 2 * cb - 1
                    val end = minOf(q + size, page + 511)
                    style = short(m, q)
                    q += 2
                    while (q + 2 <= end) {
                        val op = short(m, q)
                        q += 2
                        val operand = q
                        q += when (op ushr 13) {
                            0, 1 -> 1
                            2, 4, 5 -> 2
                            3 -> 4
                            7 -> 3
                            else -> if (op == 0xD608 || op == 0xD606) short(m, q) + 1 else (m[q].toInt() and 255).let { if (it == 255 && op == 0xC615) return@let 4096 else it + 1 }
                        }
                        if (op == 0x2416) inTable = m[operand].toInt() != 0
                        if (op == 0x2417) rowEnd = m[operand].toInt() != 0
                    }
                }
                paras += Para(int(m, page + 4 * r), int(m, page + 4 * r + 4), style, inTable, rowEnd)
            }
        }
        paras.sortBy { it.from }
        fun para(fc: Int): Para? {
            var a = 0
            var b = paras.size - 1
            while (a <= b) {
                val mid = (a + b) ushr 1
                val p = paras[mid]
                if (fc < p.from) b = mid - 1 else if (fc >= p.to) a = mid + 1 else return p
            }
            return null
        }

        // Il testo sta in pezzi sparsi nel file, a un byte o a due byte per carattere.
        var p = int(m, 0x1A2)
        val end = p + int(m, 0x1A6)
        while (p < end && p < table.size && table[p].toInt() == 1) p += 3 + short(table, p + 1)
        if (p >= table.size || table[p].toInt() != 2) throw IOException(t("Documento Word non valido"))
        val pieces = ((int(table, p + 1) - 4) / 12).coerceIn(0, 1 shl 20)
        p += 5
        val text = StringBuilder()
        val row = ArrayList<String>()
        val rows = ArrayList<List<String>>()
        val fields = ArrayList<Boolean>()
        var breakBefore = false
        fun body() = Office.esc(text.toString().trim('\n')).replace("\n", "<br/>").also { text.setLength(0) }
        fun table() {
            if (row.isNotEmpty()) rows += row.toList()
            row.clear()
            if (rows.isNotEmpty()) w.table(rows.toList())
            rows.clear()
        }
        for (i in 0 until pieces) {
            val first = int(table, p + 4 * i)
            val last = minOf(int(table, p + 4 * i + 4), length)
            val raw = int(table, p + 4 * (pieces + 1) + 8 * i + 2)
            val narrow = raw and 0x40000000 != 0
            val base = if (narrow) (raw and 0x3FFFFFFF) / 2 else raw
            for (cp in first until last) {
                val at = base + (cp - first) * (if (narrow) 1 else 2)
                if (at < 0 || at + (if (narrow) 1 else 2) > m.size) break
                val ch = if (narrow) ANSI[m[at].toInt() and 255] else short(m, at).toChar()
                when (ch.code) {
                    0x13 -> fields += true
                    0x14 -> if (fields.isNotEmpty()) fields[fields.size - 1] = false
                    0x15 -> if (fields.isNotEmpty()) fields.removeAt(fields.size - 1)
                    0x0D, 0x07, 0x0C -> {
                        val pr = para(at)
                        if (ch.code == 0x07) {
                            if (pr?.rowEnd == true) {
                                if (text.isNotBlank()) row += body()
                                rows += row.toList()
                                row.clear()
                                if (rows.size > 4000) table()
                            } else row += body()
                        } else if (pr?.inTable == true && ch.code == 0x0D) text.append('\n') else {
                            table()
                            val level = pr?.style?.takeIf { it in 1..9 }
                            if (text.isNotBlank() || ch.code == 0x0D) w.para(if (level != null) "h${level.coerceAtMost(4)}" else "p", body(), breakBefore = breakBefore)
                            breakBefore = ch.code == 0x0C
                        }
                    }
                    0x0B -> text.append('\n')
                    0x09 -> text.append("\u00a0\u00a0\u00a0 ")
                    0x1E -> text.append('-')
                    else -> if (ch.code >= 32 && fields.none { it }) text.append(ch)
                }
            }
        }
        table()
        if (text.isNotBlank()) w.para("p", body())
    }

    // ---- Excel

    private class Record(val id: Int, val at: Int, val size: Int)

    /** Legge le stringhe che continuano da un blocco al successivo: a ogni ripresa la codifica può cambiare. */
    private class Reader(val b: ByteArray, val parts: List<Record>) {
        var part = 0
        var pos = parts[0].at
        private val left get() = parts[part].at + parts[part].size - pos
        val done get() = left <= 0 && part == parts.size - 1
        private fun more(): Boolean {
            if (part == parts.size - 1) return false
            part++
            pos = parts[part].at
            return true
        }
        fun byte(): Int { if (left <= 0 && !more()) return 0; return b[pos++].toInt() and 255 }
        fun short(): Int { if (left <= 0 && !more()) return 0; return Compound.short(b, pos).also { pos += 2 } }
        fun int(): Int { if (left <= 0 && !more()) return 0; return Compound.int(b, pos).also { pos += 4 } }
        fun skip(n: Int) {
            var todo = n
            while (todo > 0) {
                if (left <= 0 && !more()) return
                val k = minOf(todo, left)
                pos += k
                todo -= k
            }
        }
        fun chars(count: Int, wide: Boolean): String {
            val s = StringBuilder(count)
            var two = wide
            var todo = count
            while (todo > 0) {
                if (left <= 0) {
                    if (!more()) break
                    two = byte() and 1 == 1
                }
                val k = minOf(todo, left / (if (two) 2 else 1))
                if (k <= 0) { pos += left; continue }
                for (i in 0 until k) s.append(if (two) Compound.short(b, pos + 2 * i).toChar() else (b[pos + i].toInt() and 255).toChar())
                pos += k * (if (two) 2 else 1)
                todo -= k
            }
            return s.toString()
        }
        fun string(): String {
            val count = short()
            val flags = byte()
            val runs = if (flags and 8 != 0) short() else 0
            val extra = if (flags and 4 != 0) int() else 0
            return chars(count, flags and 1 == 1).also { skip(4 * runs); skip(extra.coerceAtLeast(0)) }
        }
    }

    fun xls(c: Compound, w: Office.Html, rowsLimit: Int, columnsLimit: Int) {
        val b = c.stream("Workbook") ?: c.stream("Book") ?: throw IOException(t("Foglio di calcolo non valido"))
        val records = ArrayList<Record>()
        var o = 0
        while (o + 4 <= b.size && records.size < 4_000_000) {
            val size = short(b, o + 2)
            if (o + 4 + size > b.size) break
            records += Record(short(b, o), o + 4, size)
            o += 4 + size
        }
        if (records.firstOrNull()?.id != 0x0809 || short(b, records[0].at) != 0x0600) {
            throw UnsupportedDocument(t("Questo foglio è stato scritto con una versione di Excel precedente al 1997: qui non si può leggere."))
        }
        val shared = ArrayList<String>()
        val sheets = ArrayList<Pair<Int, String>>()
        val formats = HashMap<Int, String>()
        val dates = ArrayList<Boolean>()
        for ((i, r) in records.withIndex()) {
            when (r.id) {
                0x002F -> throw LOCKED
                0x0085 -> if (b[r.at + 5].toInt() == 0) sheets += int(b, r.at) to Reader(b, listOf(Record(0, r.at + 6, r.size - 6))).let { it.chars(it.byte(), it.byte() and 1 == 1) }
                0x041E -> formats[short(b, r.at)] = Reader(b, listOf(Record(0, r.at + 2, r.size - 2))).string()
                0x00E0 -> short(b, r.at + 2).let { id ->
                    val code = formats[id]?.replace(Regex("\"[^\"]*\"|\\[[^\\]]*]|\\\\."), "")
                    dates += id in 14..22 || id in 45..47 || code != null && Regex("[dmyhs]", RegexOption.IGNORE_CASE).containsMatchIn(code)
                }
                0x00FC -> {
                    val rd = Reader(b, listOf(r) + records.subList(i + 1, records.size).takeWhile { it.id == 0x003C })
                    rd.int()
                    val unique = rd.int().coerceIn(0, 400_000)
                    repeat(unique) { if (!rd.done) shared += rd.string() else shared += "" }
                }
                0x000A -> break
            }
        }
        fun number(v: Double, xf: Int) = if (dates.getOrNull(xf) == true) Office.date(v.toString()) else Office.number(java.math.BigDecimal(v).toPlainString())
        fun rk(v: Int): Double {
            val x = if (v and 2 != 0) (v shr 2).toDouble() else Double.fromBits((v.toLong() and 0xFFFFFFFCL) shl 32)
            return if (v and 1 != 0) x / 100 else x
        }
        if (sheets.isEmpty()) throw IOException(t("Foglio di calcolo non valido"))
        for ((start, name) in sheets) {
            w.part(name.ifBlank { t("Foglio") })
            val cells = java.util.TreeMap<Int, java.util.TreeMap<Int, String>>()
            fun put(row: Int, col: Int, s: String) {
                if (col < columnsLimit && s.isNotEmpty() && (cells.size <= rowsLimit || cells.containsKey(row))) cells.getOrPut(row) { java.util.TreeMap() }[col] = Office.esc(s).replace("\n", "<br/>")
            }
            var i = records.indexOfFirst { it.at - 4 == start }
            if (i < 0) continue
            var depth = 0
            var pending: Pair<Int, Int>? = null
            while (i < records.size) {
                val r = records[i++]
                if (r.id == 0x0809) depth++
                if (r.id == 0x000A && --depth <= 0) break
                if (depth != 1) continue
                val row = short(b, r.at)
                val col = short(b, r.at + 2)
                val xf = short(b, r.at + 4)
                when (r.id) {
                    0x00FD -> put(row, col, shared.getOrNull(int(b, r.at + 6)).orEmpty())
                    0x0204 -> put(row, col, Reader(b, listOf(Record(0, r.at + 6, r.size - 6))).let { it.chars(it.short(), it.byte() and 1 == 1) })
                    0x0203 -> put(row, col, number(Double.fromBits(int(b, r.at + 6).toLong() and 0xFFFFFFFFL or (int(b, r.at + 10).toLong() shl 32)), xf))
                    0x027E -> put(row, col, number(rk(int(b, r.at + 6)), xf))
                    0x00BD -> for (k in 0 until (r.size - 6) / 6) put(row, col + k, number(rk(int(b, r.at + 6 + 6 * k)), short(b, r.at + 4 + 6 * k)))
                    0x0205 -> put(row, col, if (b[r.at + 7].toInt() != 0) "#" else if (b[r.at + 6].toInt() != 0) "VERO" else "FALSO")
                    0x0006 -> if (short(b, r.at + 12) != 0xFFFF) put(row, col, number(Double.fromBits(int(b, r.at + 6).toLong() and 0xFFFFFFFFL or (int(b, r.at + 10).toLong() shl 32)), xf))
                    else when (b[r.at + 6].toInt()) {
                        0 -> pending = row to col
                        1 -> put(row, col, if (b[r.at + 8].toInt() != 0) "VERO" else "FALSO")
                        2 -> put(row, col, "#")
                    }
                    0x0207 -> pending?.let { (pr, pc) ->
                        put(pr, pc, Reader(b, listOf(Record(0, r.at, r.size)) + records.subList(i, records.size).takeWhile { it.id == 0x003C }).let { it.chars(it.short(), it.byte() and 1 == 1) })
                        pending = null
                    }
                }
            }
            if (cells.isEmpty()) { w.para("p", "<span class=\"n\">Foglio vuoto</span>"); continue }
            val rows = ArrayList<List<String>>()
            var last = -1
            for ((row, line) in cells) {
                repeat(minOf(row - last - 1, 3)) { rows += emptyList<String>() }
                rows += (0..line.lastKey()).map { line[it].orEmpty() }
                last = row
            }
            w.table(rows)
        }
    }

    // ---- PowerPoint

    private class Text(val type: Int, val text: String?, val ref: Int = -1)

    fun ppt(c: Compound, w: Office.Html) {
        if (c.has("EncryptedSummary")) throw LOCKED
        val d = c.stream("PowerPoint Document") ?: throw IOException(t("Presentazione non valida"))
        /** Visita i blocchi fra [from] e [to]: [each] riceve tipo, variante, inizio e lunghezza del contenuto, e dice se entrarci. */
        fun walk(from: Int, to: Int, depth: Int, each: (Int, Int, Int, Int) -> Boolean) {
            var o = from
            while (o + 8 <= to) {
                val head = short(d, o)
                val size = int(d, o + 4)
                if (size < 0 || o + 8 + size > to) return
                if (each(short(d, o + 2), head ushr 4, o + 8, size) && head and 15 == 15 && depth < 12) walk(o + 8, o + 8 + size, depth + 1, each)
                o += 8 + size
            }
        }
        fun string(type: Int, at: Int, size: Int) = if (type == 4000) String(d, at, size and 1.inv(), Charsets.UTF_16LE) else String(CharArray(size) { ANSI[d[at + it].toInt() and 255] })
        /** I testi che si incontrano in ordine: ognuno è preceduto dal suo tipo (titolo, corpo, altro). */
        fun texts(from: Int, to: Int, slide: (() -> Unit)? = null): List<List<Text>> {
            val all = ArrayList<ArrayList<Text>>().apply { if (slide == null) add(ArrayList()) }
            var type = -1
            walk(from, to, 0) { id, _, at, size ->
                when (id) {
                    1011 -> all += ArrayList<Text>()
                    3999 -> type = int(d, at)
                    3998 -> all.lastOrNull()?.add(Text(type, null, int(d, at)))
                    4000, 4008 -> all.lastOrNull()?.add(Text(type, string(id, at, size)))
                }
                true
            }
            return all
        }
        var outline = emptyList<List<Text>>()
        val drawn = ArrayList<List<Text>>()
        walk(0, d.size, 0) { id, variant, at, size ->
            when (id) {
                1000 -> walk(at, at + size, 1) { inner, v, a, s ->
                    if (inner == 4080 && v == 0) outline = texts(a, a + s) { }
                    false
                }
                1006 -> drawn += texts(at, at + size).first()
            }
            false
        }
        val count = maxOf(outline.size, drawn.size)
        if (count == 0) throw IOException(t("Presentazione non valida"))
        // Le diapositive si contano dall'elenco del documento; i loro riquadri stanno più avanti, nello stesso ordine.
        val shapes = if (drawn.size == outline.size || outline.isEmpty()) drawn else emptyList()
        for (i in 0 until count) {
            w.part(t("Diapositiva {0}", i + 1), true)
            val own = outline.getOrNull(i).orEmpty()
            val seen = shapes.getOrNull(i).orEmpty().mapNotNull { if (it.text != null) it else own.getOrNull(it.ref) }
            val all = (if (seen.isEmpty()) own else seen).filter { !it.text.isNullOrBlank() && it.type != 2 }
            for (x in all.sortedBy { if (it.type == 0 || it.type == 6) 0 else 1 }) {
                val lines = x.text!!.split('\r').map { Office.esc(it.trim()).replace("\u000b", "<br/>") }.filter { it.isNotBlank() }
                when (x.type) {
                    0, 6 -> w.para("h2", lines.joinToString("<br/>"))
                    1, 5, 7, 8 -> lines.forEach { w.para("p", "• $it", indent = 1) }
                    else -> lines.forEach { w.para("p", it) }
                }
            }
        }
    }
}
