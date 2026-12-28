package io.github.pergamena_pdf.pergamena

import android.graphics.Bitmap
import java.io.ByteArrayOutputStream
import java.io.File
import java.util.zip.ZipEntry
import java.util.zip.ZipOutputStream
import kotlin.math.abs

/** Un tratto di riga senza grandi vuoti in mezzo: una cella, se la riga è di una tabella. */
private class Seg(val glyphs: List<Glyph>, val piece: Int) {
    val x0 = glyphs.first().box.x0
    val x1 = glyphs.last().box.x1
    val y = glyphs.first().y
    val size = glyphs.first().look.size
}

/** Una tabella riconosciuta dalla disposizione del testo: colonne allineate su più righe consecutive. */
internal class FoundTable(val box: Box, val columns: List<Pair<Float, Float>>, val rows: List<List<List<Glyph>>>, val pieces: Set<Int>) {
    fun text(row: Int, column: Int) = rows[row][column].joinToString("") { String(Character.toChars(it.c)) }.replace(Regex("\\s+"), " ").trim()
}

/**
 * Cerca le tabelle della pagina. Non guarda le linee disegnate ma il testo: almeno due righe vicine, ognuna con più tratti separati
 * da vuoti, che cadono nelle stesse colonne. Due colonne di testo normale, piene da margine a margine, non sono una tabella.
 */
internal fun tables(list: List<TextPiece>): List<FoundTable> {
    val segs = ArrayList<Seg>()
    list.forEachIndexed { n, p ->
        for (line in p.lines) {
            if (line.any { !it.level }) continue
            var from = 0
            for (k in 1..line.size) {
                val cut = k == line.size || run {
                    val before = line.subList(from, k).lastOrNull { !Character.isWhitespace(it.c) }
                    !Character.isWhitespace(line[k].c) && before != null && line[k].box.x0 - before.box.x1 > before.look.size * 1.1f
                }
                if (!cut) continue
                val part = line.subList(from, k).dropWhile { Character.isWhitespace(it.c) }.dropLastWhile { Character.isWhitespace(it.c) }
                if (part.isNotEmpty()) segs += Seg(part, n)
                from = k
            }
        }
    }
    val rows = ArrayList<ArrayList<Seg>>()
    for (s in segs.sortedBy { it.y }) {
        val last = rows.lastOrNull()
        if (last != null && abs(last[0].y - s.y) < s.size * .45f) last += s else rows += arrayListOf(s)
    }
    rows.forEach { r -> r.sortBy { it.x0 } }
    val out = ArrayList<FoundTable>()
    var at = 0
    while (at < rows.size) {
        if (rows[at].size < 2) {
            at++
            continue
        }
        var end = at + 1
        while (end < rows.size) {
            val near = rows[end][0].y - rows[end - 1][0].y < maxOf(rows[end][0].size, rows[end - 1][0].size) * 3.2f
            // Una riga con un tratto solo, stretta tra due righe a più colonne, è il seguito di una cella andata a capo.
            val wrapped = rows[end].size == 1 && end + 1 < rows.size && rows[end + 1].size >= 2 && rows[end + 1][0].y - rows[end][0].y < rows[end][0].size * 3.2f
            if (near && (rows[end].size >= 2 || wrapped)) end++ else break
        }
        val block = rows.subList(at, end)
        val table = if (block.count { it.size >= 2 } >= 2) shape(block) else null
        if (table != null) out += table
        at = if (table != null) end else at + 1
    }
    return out
}

private fun shape(block: List<List<Seg>>): FoundTable? {
    val size = block[0][0].size
    val spans = ArrayList<FloatArray>()
    for (s in block.flatten().sortedBy { it.x0 }) {
        val last = spans.lastOrNull()
        if (last != null && s.x0 - last[1] < size * .8f) last[1] = maxOf(last[1], s.x1) else spans += floatArrayOf(s.x0, s.x1)
    }
    if (spans.size < 2) return null
    fun column(s: Seg) = spans.indexOfFirst { s.x0 >= it[0] - .5f && s.x1 <= it[1] + .5f }
    // In una tabella ogni riga occupa colonne diverse; se due tratti finiscono nella stessa, le colonne non sono vere.
    if (block.any { r -> r.map(::column).let { c -> c.any { it < 0 } || c.toSet().size != c.size } }) return null
    val full = spans.indices.map { c -> block.flatten().filter { column(it) == c }.map { (it.x1 - it.x0) / (spans[c][1] - spans[c][0]) }.sorted().let { it[it.size / 2] } }
    if (spans.size == 2 && block.size >= 4 && full.all { it > .75f }) return null
    val cells = ArrayList<List<ArrayList<Glyph>>>()
    for (r in block) {
        if (r.size == 1 && cells.isNotEmpty()) {
            val to = cells.last()[column(r[0])]
            if (to.isNotEmpty()) to += Glyph(32, r[0].x0, r[0].y, r[0].glyphs[0].look, r[0].glyphs[0].box, true)
            to += r[0].glyphs
            continue
        }
        val row = List(spans.size) { ArrayList<Glyph>() }
        for (s in r) row[column(s)] += s.glyphs
        cells += row
    }
    val all = block.flatten()
    val box = Box(spans.first()[0], all.minOf { s -> s.glyphs.minOf { it.box.y0 } }, spans.last()[1], all.maxOf { s -> s.glyphs.maxOf { it.box.y1 } })
    return FoundTable(box, spans.map { it[0] to it[1] }, cells, all.map { it.piece }.toSet())
}

private fun esc(s: String) = buildString {
    for (c in s) when {
        c == '&' -> append("&amp;")
        c == '<' -> append("&lt;")
        c == '>' -> append("&gt;")
        c < ' ' && c != '\t' -> Unit
        else -> append(c)
    }
}

private fun family(font: String): String {
    val n = font.replace(Regex("^[A-Z]{6}\\+"), "").replace(Regex("(?i)[-,]?(bold|italic|oblique|regular|medium|semibold|demi|light|black|heavy|roman|mt|ps)+$"), "").replace('_', ' ').trim()
    val low = n.lowercase()
    return when {
        low.isEmpty() -> "Arial"
        "helvetica" in low || "nimbussans" in low || "arial" in low || "liberationsans" in low -> "Arial"
        "times" in low || "nimbusroman" in low || "liberationserif" in low -> "Times New Roman"
        "courier" in low || "nimbusmono" in low || "liberationmono" in low -> "Courier New"
        else -> n.replace(Regex("([a-z])([A-Z])"), "$1 $2")
    }
}

private fun runs(glyphs: List<Pair<String, Look>>): String {
    val out = StringBuilder()
    var k = 0
    while (k < glyphs.size) {
        var e = k
        while (e < glyphs.size && glyphs[e].second == glyphs[k].second) e++
        val l = glyphs[k].second
        val low = l.font.lowercase()
        out.append("<w:r><w:rPr><w:rFonts w:ascii=\"").append(esc(family(l.font))).append("\" w:hAnsi=\"").append(esc(family(l.font))).append("\" w:cs=\"").append(esc(family(l.font))).append("\"/>")
        if (listOf("bold", "black", "heavy", "semibold", "demi").any { it in low }) out.append("<w:b/>")
        if ("italic" in low || "oblique" in low) out.append("<w:i/>")
        if (l.color and 0xffffff != 0) out.append("<w:color w:val=\"").append("%06X".format(l.color and 0xffffff)).append("\"/>")
        val half = Math.round(l.size * 2).coerceIn(8, 200)
        out.append("<w:sz w:val=\"$half\"/><w:szCs w:val=\"$half\"/></w:rPr>")
        glyphs.subList(k, e).joinToString("") { it.first }.split('\n').forEachIndexed { n, part ->
            if (n > 0) out.append("<w:br/>")
            out.append("<w:t xml:space=\"preserve\">").append(esc(part)).append("</w:t>")
        }
        out.append("</w:r>")
        k = e
    }
    return out.toString()
}

private val MARK = Regex("^([•·◦▪■○●*\\-–\\uf000-\\uf0ff]|\\(?[0-9a-zA-Z]{1,3}[.)])$")

private const val NS = "xmlns:w=\"http://schemas.openxmlformats.org/wordprocessingml/2006/main\" xmlns:r=\"http://schemas.openxmlformats.org/officeDocument/2006/relationships\" " +
    "xmlns:wp=\"http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing\" xmlns:a=\"http://schemas.openxmlformats.org/drawingml/2006/main\" " +
    "xmlns:pic=\"http://schemas.openxmlformats.org/drawingml/2006/picture\""

/**
 * Scrive un documento Word fatto per essere corretto: paragrafi interi con il loro carattere, corpo, colore e allineamento, titoli
 * che Word riconosce come tali, tabelle vere e immagini, nell'ordine di lettura. Non conserva la posizione esatta nella pagina:
 * per quella c'è l'altra esportazione, che mette ogni riga dov'era.
 */
fun Engine.word(out: File, progress: (Int, Int) -> Unit = { _, _ -> }) {
    val body = StringBuilder()
    val media = ArrayList<ByteArray>()
    val pages = (0 until pageCount).map { i -> runCatching { pieces(i) }.getOrDefault(emptyList()) }
    val sizes = pages.flatten().flatMap { p -> List(p.text.length.coerceAtMost(4000)) { p.size } }.groupingBy { it }.eachCount()
    val normal = sizes.maxByOrNull { it.value }?.key ?: 11f
    val left = pages.flatten().minOfOrNull { it.box.x0 }?.coerceIn(28f, 100f) ?: 56f
    val (pw, ph) = size(0)
    val wide = pw - left * 2

    fun picture(i: Int, b: Box): String {
        if (media.size >= 200 || b.width < 8 || b.height < 8) return ""
        val k = minOf(2f, 1600f / b.width, 1600f / b.height)
        val w = (b.width * k).toInt().coerceAtLeast(1)
        val h = (b.height * k).toInt().coerceAtLeast(1)
        val bmp = Bitmap.createBitmap(render(i, k, (b.x0 * k).toInt(), (b.y0 * k).toInt(), w, h), w, h, Bitmap.Config.ARGB_8888)
        media += ByteArrayOutputStream().also { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }.toByteArray()
        bmp.recycle()
        val n = media.size
        val fit = minOf(1f, wide / b.width)
        val cx = (b.width * fit * 12700).toLong()
        val cy = (b.height * fit * 12700).toLong()
        return "<w:p><w:pPr></w:pPr><w:r><w:drawing><wp:inline distT=\"0\" distB=\"0\" distL=\"0\" distR=\"0\"><wp:extent cx=\"$cx\" cy=\"$cy\"/><wp:docPr id=\"$n\" name=\"Immagine $n\" descr=\"\"/>" +
            "<a:graphic><a:graphicData uri=\"http://schemas.openxmlformats.org/drawingml/2006/picture\"><pic:pic><pic:nvPicPr><pic:cNvPr id=\"$n\" name=\"Immagine $n\"/><pic:cNvPicPr/></pic:nvPicPr>" +
            "<pic:blipFill><a:blip r:embed=\"rId${n + 1}\"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x=\"0\" y=\"0\"/><a:ext cx=\"$cx\" cy=\"$cy\"/></a:xfrm>" +
            "<a:prstGeom prst=\"rect\"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r></w:p>\n"
    }

    fun paragraph(p: TextPiece, mark: TextPiece? = null): String {
        val bold = p.looks.count { l -> listOf("bold", "black", "heavy").any { it in l.font.lowercase() } } > p.looks.size / 2
        val style = when {
            p.text.length > 160 -> null
            p.size >= normal * 1.45f -> "Titolo1"
            p.size >= normal * 1.15f && (bold || p.size >= normal * 1.25f) -> "Titolo2"
            else -> null
        }
        val l = p.lines.map { it.first().box.x0 }
        val r = p.lines.map { it.last().box.x1 }
        fun even(v: List<Float>) = v.max() - v.min() < p.size * .35f
        val centered = abs((p.box.x0 + p.box.x1) / 2 - pw / 2) < p.size && p.box.x0 - left > p.size * 2
        val jc = when {
            p.lines.size > 2 && even(l.drop(1)) && even(r.dropLast(1)) -> "both"
            p.lines.size > 1 && even(l.drop(1)) -> null
            p.lines.size > 1 && even(r) -> "right"
            p.lines.size > 1 && even(l.zip(r) { a, b -> a + b }) || centered -> "center"
            else -> null
        }
        val indent = if (jc == "center" || jc == "right") 0 else Math.round((p.lines.drop(if (p.lines.size > 1 && mark == null) 1 else 0).minOf { it.first().box.x0 } - left) * 20).coerceIn(0, 6000)
        // Il pallino o il numero di un elenco sta a sinistra del testo, che rientra tutto allo stesso modo.
        val first = if (mark != null) -Math.round((p.box.x0 - mark.box.x0) * 20).coerceIn(0, indent)
            else if (p.lines.size > 1 && jc != "center" && jc != "right") Math.round((p.lines[0].first().box.x0 - left) * 20) - indent else 0
        val s = StringBuilder("<w:p><w:pPr>")
        if (style != null) s.append("<w:pStyle w:val=\"$style\"/>")
        s.append("<w:spacing w:after=\"${Math.round(p.size * 8)}\"/>")
        if (indent > 20 || abs(first) > 20) s.append("<w:ind w:left=\"$indent\"").append(if (first > 20) " w:firstLine=\"$first\"" else if (first < -20) " w:hanging=\"${-first}\"" else "").append("/>")
        if (jc != null) s.append("<w:jc w:val=\"$jc\"/>")
        s.append("</w:pPr>")
        if (mark != null) s.append(runs(listOf(mark.text.trim().map { if (it in '\uf000'..'\uf0ff') '•' else it }.joinToString("") to p.looks[0]))).append("<w:r><w:tab/></w:r>")
        s.append(runs(p.text.mapIndexed { k, c -> c.toString() to p.looks[minOf(k, p.looks.size - 1)] })).append("</w:p>\n")
        return s.toString()
    }

    fun table(t: FoundTable): String {
        val s = StringBuilder("<w:tbl><w:tblPr><w:tblW w:w=\"0\" w:type=\"auto\"/><w:tblInd w:w=\"${Math.round((t.box.x0 - left) * 20).coerceAtLeast(0)}\" w:type=\"dxa\"/><w:tblBorders>")
        for (side in listOf("top", "left", "bottom", "right", "insideH", "insideV")) s.append("<w:$side w:val=\"single\" w:sz=\"4\" w:space=\"0\" w:color=\"A6A6A6\"/>")
        s.append("</w:tblBorders></w:tblPr><w:tblGrid>")
        // Ogni colonna arriva fino all'inizio della successiva, così le larghezze rispecchiano la pagina.
        val pitch = t.columns.zipWithNext { a, b -> b.first - a.first }.sorted().let { it[it.size / 2] }
        val widths = t.columns.indices.map { c ->
            Math.round(((t.columns.getOrNull(c + 1)?.first ?: maxOf(t.columns[c].second + 14f, minOf(t.columns[c].first + pitch, left + wide))) - t.columns[c].first) * 20).coerceAtLeast(300)
        }
        widths.forEach { s.append("<w:gridCol w:w=\"$it\"/>") }
        s.append("</w:tblGrid>")
        for (row in t.rows) {
            s.append("<w:tr>")
            row.forEachIndexed { c, g ->
                val right = g.isNotEmpty() && t.columns[c].second - g.last().box.x1 < 1.5f && g.first().box.x0 - t.columns[c].first > g.first().look.size
                s.append("<w:tc><w:tcPr><w:tcW w:w=\"${widths[c]}\" w:type=\"dxa\"/></w:tcPr><w:p><w:pPr><w:spacing w:after=\"0\"/>").append(if (right) "<w:jc w:val=\"right\"/>" else "").append("</w:pPr>")
                    .append(runs(g.map { String(Character.toChars(it.c)) to it.look })).append("</w:p></w:tc>")
            }
            s.append("</w:tr>\n")
        }
        return s.append("</w:tbl><w:p><w:pPr><w:spacing w:after=\"0\"/></w:pPr></w:p>\n").toString()
    }

    for (i in 0 until pageCount) {
        progress(i, pageCount)
        // Il colore si legge dalla pagina disegnata: costa, quindi nei documenti lunghissimi si rinuncia.
        val list = if (pageCount <= 80) pages[i].map { runCatching { colored(it) }.getOrDefault(it) } else pages[i]
        val found = runCatching { tables(list) }.getOrDefault(emptyList())
        val (w, h) = size(i)
        // Una foto grande quanto la pagina è una scansione: del suo contenuto resta il testo riconosciuto.
        val pics = runCatching { pictures(i) }.getOrDefault(emptyList()).map { it.box }.filter { !(it.width > w * .85f && it.height > h * .85f) }.sortedBy { it.y0 }.toMutableList()
        val done = HashSet<FoundTable>()
        var fresh = i > 0
        fun emit(s: String) {
            if (s.isEmpty()) return
            body.append(if (fresh) s.replaceFirst("<w:pPr>", "<w:pPr><w:pageBreakBefore/>") else s)
            fresh = false
        }
        var mark: TextPiece? = null
        list.forEachIndexed { n, p ->
            while (pics.isNotEmpty() && pics[0].y0 < p.box.y0 - 2) emit(picture(i, pics.removeAt(0)))
            val t = found.firstOrNull { n in it.pieces }
            val next = list.getOrNull(n + 1)
            if (t == null && next != null && MARK.matches(p.text.trim()) && found.none { n + 1 in it.pieces } && abs(next.lines[0][0].y - p.lines[0][0].y) < p.size * .6f && next.box.x0 > p.box.x0) {
                mark = p
                return@forEachIndexed
            }
            if (t == null) emit(paragraph(p, mark)).also { mark = null } else if (done.add(t)) {
                if (fresh) emit("<w:p><w:pPr><w:spacing w:after=\"0\"/></w:pPr></w:p>\n")
                body.append(table(t))
            }
        }
        pics.forEach { emit(picture(i, it)) }
        if (fresh && i > 0) emit("<w:p><w:pPr></w:pPr></w:p>\n")
        forget()
    }
    val margin = Math.round(left * 20)
    val document = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n<w:document $NS><w:body>\n$body<w:sectPr><w:pgSz w:w=\"${Math.round(pw * 20)}\" w:h=\"${Math.round(ph * 20)}\"" +
        (if (pw > ph) " w:orient=\"landscape\"" else "") + "/><w:pgMar w:top=\"${margin.coerceAtMost(1134)}\" w:right=\"$margin\" w:bottom=\"${margin.coerceAtMost(1134)}\" w:left=\"$margin\" w:header=\"567\" w:footer=\"567\" w:gutter=\"0\"/></w:sectPr></w:body></w:document>"
    val half = Math.round(normal * 2)
    val styles = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n<w:styles $NS><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii=\"Arial\" w:hAnsi=\"Arial\" w:cs=\"Arial\"/><w:sz w:val=\"$half\"/>" +
        "<w:szCs w:val=\"$half\"/></w:rPr></w:rPrDefault></w:docDefaults><w:style w:type=\"paragraph\" w:default=\"1\" w:styleId=\"Normale\"><w:name w:val=\"Normal\"/></w:style>" +
        "<w:style w:type=\"paragraph\" w:styleId=\"Titolo1\"><w:name w:val=\"heading 1\"/><w:basedOn w:val=\"Normale\"/><w:next w:val=\"Normale\"/><w:pPr><w:keepNext/><w:outlineLvl w:val=\"0\"/></w:pPr></w:style>" +
        "<w:style w:type=\"paragraph\" w:styleId=\"Titolo2\"><w:name w:val=\"heading 2\"/><w:basedOn w:val=\"Normale\"/><w:next w:val=\"Normale\"/><w:pPr><w:keepNext/><w:outlineLvl w:val=\"1\"/></w:pPr></w:style></w:styles>"
    val types = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n<Types xmlns=\"http://schemas.openxmlformats.org/package/2006/content-types\"><Default Extension=\"rels\" " +
        "ContentType=\"application/vnd.openxmlformats-package.relationships+xml\"/><Default Extension=\"xml\" ContentType=\"application/xml\"/><Default Extension=\"png\" ContentType=\"image/png\"/>" +
        "<Override PartName=\"/word/document.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml\"/>" +
        "<Override PartName=\"/word/styles.xml\" ContentType=\"application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml\"/></Types>"
    val rel = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    val top = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">" +
        "<Relationship Id=\"rId1\" Type=\"$rel/officeDocument\" Target=\"word/document.xml\"/></Relationships>"
    val links = "<?xml version=\"1.0\" encoding=\"UTF-8\" standalone=\"yes\"?>\n<Relationships xmlns=\"http://schemas.openxmlformats.org/package/2006/relationships\">" +
        "<Relationship Id=\"rId1\" Type=\"$rel/styles\" Target=\"styles.xml\"/>" + media.indices.joinToString("") { "<Relationship Id=\"rId${it + 2}\" Type=\"$rel/image\" Target=\"media/i${it + 1}.png\"/>" } + "</Relationships>"
    ZipOutputStream(out.outputStream().buffered()).use { z ->
        fun put(name: String, data: ByteArray) {
            z.putNextEntry(ZipEntry(name))
            z.write(data)
            z.closeEntry()
        }
        put("[Content_Types].xml", types.toByteArray())
        put("_rels/.rels", top.toByteArray())
        put("word/document.xml", document.toByteArray())
        put("word/styles.xml", styles.toByteArray())
        put("word/_rels/document.xml.rels", links.toByteArray())
        media.forEachIndexed { n, d -> put("word/media/i${n + 1}.png", d) }
    }
}
