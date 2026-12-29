package io.github.pergamena_pdf.pergamena

import org.w3c.dom.Element
import org.w3c.dom.Node
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.IOException
import java.math.BigDecimal
import java.math.MathContext
import java.nio.charset.Charset
import java.text.DecimalFormatSymbols
import java.time.LocalDate
import java.util.Locale
import java.util.zip.ZipFile
import javax.xml.parsers.DocumentBuilderFactory

/** Un documento che l'app riconosce ma non sa leggere: il messaggio dice che cosa fare. */
class UnsupportedDocument(message: String) : IOException(message)

internal val Node.kids: List<Element>
    get() {
        val l = ArrayList<Element>()
        var c = firstChild
        while (c != null) {
            if (c is Element) l += c
            c = c.nextSibling
        }
        return l
    }
internal val Node.n: String get() = localName ?: nodeName.substringAfter(':')
internal fun Element.a(name: String): String? {
    val m = attributes
    for (i in 0 until m.length) m.item(i).let { if (it.n == name && it.namespaceURI?.endsWith("/relationships") != true) return it.nodeValue }
    return null
}
internal fun Element.rid(name: String): String? {
    val m = attributes
    for (i in 0 until m.length) m.item(i).let { if (it.n == name && it.namespaceURI?.endsWith("/relationships") == true) return it.nodeValue }
    return null
}
internal fun Element.kid(name: String) = kids.firstOrNull { it.n == name }
internal fun Element.all(name: String, out: ArrayList<Element> = ArrayList()): List<Element> {
    for (k in kids) {
        if (k.n == name) out += k
        k.all(name, out)
    }
    return out
}

/**
 * Trasforma i documenti di Microsoft Office (Word, Excel, PowerPoint), di LibreOffice (Writer, Calc, Impress), gli RTF e i CSV in una
 * pagina XHTML che MuPDF impagina come un libro. Passano testo, titoli, elenchi, tabelle e immagini; non l'impaginazione esatta,
 * le forme disegnate. I grafici si ridisegnano dai loro numeri e le formule si scrivono su una riga. Così tutti i formati passano dallo stesso lettore, scritto qui, e non da quello sperimentale di MuPDF.
 */
object Office {
    enum class Kind(val sheet: Boolean = false) { DOCX, XLSX(true), PPTX, ODT, ODS(true), ODP, RTF, CSV(true), DOC, XLS(true), PPT }

    val MIMES = arrayOf(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation", "application/vnd.oasis.opendocument.text",
        "application/vnd.oasis.opendocument.spreadsheet", "application/vnd.oasis.opendocument.presentation", "application/rtf", "text/rtf",
        "text/csv", "text/comma-separated-values", "application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint",
    )

    private const val LIMIT = 48 shl 20
    private const val ROWS = 2000
    private const val COLUMNS = 40

    /** Che cosa è il file, guardando dentro e non solo il nome. Null se non è un documento d'ufficio. */
    fun kind(f: File): Kind? {
        val head = ByteArray(8)
        val got = f.inputStream().use { it.read(head) }
        val ext = f.extension.lowercase()
        if (got >= 4 && head[0] == 'P'.code.toByte() && head[1] == 'K'.code.toByte()) return runCatching {
            ZipFile(f).use { z ->
                when {
                    z.getEntry("word/document.xml") != null -> Kind.DOCX
                    z.getEntry("xl/workbook.xml") != null -> Kind.XLSX
                    z.getEntry("ppt/presentation.xml") != null -> Kind.PPTX
                    else -> z.getEntry("mimetype")?.let { String(bytes(z, it.name), Charsets.US_ASCII).trim() }?.let {
                        when {
                            it.startsWith("application/vnd.oasis.opendocument.text") -> Kind.ODT
                            it.startsWith("application/vnd.oasis.opendocument.spreadsheet") -> Kind.ODS
                            it.startsWith("application/vnd.oasis.opendocument.presentation") -> Kind.ODP
                            else -> null
                        }
                    }
                }
            }
        }.getOrNull()
        if (got >= 4 && head[0] == 0xD0.toByte() && head[1] == 0xCF.toByte() && head[2] == 0x11.toByte()) {
            if (f.length() > LIMIT) throw UnsupportedDocument(t("Il documento è troppo grande per essere letto qui."))
            val c = runCatching { Compound(f.readBytes()) }.getOrNull()
            return when {
                c == null -> null
                c.has("WordDocument") -> Kind.DOC
                c.has("Workbook") || c.has("Book") -> Kind.XLS
                c.has("PowerPoint Document") -> Kind.PPT
                c.has("EncryptedPackage") -> throw UnsupportedDocument(t("Il documento è protetto da una password: qui non si può aprire."))
                else -> null
            }
        }
        if (got >= 5 && String(head, 0, 5, Charsets.US_ASCII) == "{\\rtf") return Kind.RTF
        return if (ext == "csv") Kind.CSV else null
    }

    /** Scrive la pagina XHTML e le sue immagini in una cartella accanto al file e restituisce la pagina. */
    fun convert(f: File, kind: Kind): File {
        val dir = File(f.parentFile, "pagina-${f.name.hashCode().toUInt()}").apply {
            deleteRecursively()
            mkdirs()
        }
        val w = Html(dir)
        when (kind) {
            Kind.RTF -> rtf(f, w)
            Kind.CSV -> csv(f, w)
            // Nei vecchi formati un file rovinato può puntare ovunque: qualunque inciampo diventa un errore leggibile.
            Kind.DOC, Kind.XLS, Kind.PPT -> try {
                val c = Compound(f.readBytes())
                if (kind == Kind.DOC) OldOffice.doc(c, w) else if (kind == Kind.XLS) OldOffice.xls(c, w, ROWS, COLUMNS) else OldOffice.ppt(c, w)
            } catch (e: RuntimeException) {
                throw IOException(t("Documento non valido"), e)
            }
            else -> ZipFile(f).use { z ->
                when (kind) {
                    Kind.DOCX -> docx(z, w)
                    Kind.XLSX -> xlsx(z, w)
                    Kind.PPTX -> pptx(z, w)
                    else -> odf(z, w)
                }
            }
        }
        if (w.sb.isBlank()) w.sb.append("<p>Il documento non contiene testo che si possa mostrare.</p>")
        val out = File(dir, "pagina.xhtml")
        out.writeText("<?xml version=\"1.0\" encoding=\"UTF-8\"?>\n<html xmlns=\"http://www.w3.org/1999/xhtml\"><head><title>${esc(f.nameWithoutExtension)}</title><style>$CSS</style></head><body>\n${w.sb}\n</body></html>\n")
        return out
    }

    private const val CSS = "body{font-family:sans-serif}p{margin:0 0 .55em 0}h1{font-size:1.6em;margin:.6em 0 .4em 0}h2{font-size:1.35em;margin:.6em 0 .4em 0}" +
        "h3{font-size:1.15em;margin:.5em 0 .3em 0}h4{font-size:1em;margin:.5em 0 .3em 0}table{border-collapse:collapse;margin:.4em 0 .8em 0}" +
        "td{border:1px solid #888;padding:.15em .35em;vertical-align:top}td p{margin:0}.n{color:#666;font-size:.8em}.k{page-break-before:always}.m{font-family:serif}"

    internal fun esc(s: String): String {
        val b = StringBuilder(s.length + 16)
        for (c in s) when {
            c == '&' -> b.append("&amp;")
            c == '<' -> b.append("&lt;")
            c == '>' -> b.append("&gt;")
            c == '"' -> b.append("&quot;")
            c == '\t' -> b.append("\u00a0\u00a0\u00a0 ")
            c < ' ' && c != '\n' -> Unit
            else -> b.append(c)
        }
        return b.toString()
    }

    private fun bytes(z: ZipFile, name: String, limit: Int = LIMIT): ByteArray {
        val e = z.getEntry(name) ?: throw IOException(t("Nel documento manca {0}", name))
        val out = ByteArrayOutputStream()
        val buf = ByteArray(65536)
        z.getInputStream(e).use { i ->
            while (true) {
                val k = i.read(buf)
                if (k < 0) break
                out.write(buf, 0, k)
                // Un file compresso può gonfiarsi a dismisura: oltre il limite ci si ferma.
                if (out.size() > limit) throw UnsupportedDocument(t("Il documento è troppo grande per essere letto qui."))
            }
        }
        return out.toByteArray()
    }

    internal fun xml(z: ZipFile, name: String): Element? {
        if (z.getEntry(name) == null) return null
        val f = DocumentBuilderFactory.newInstance()
        f.isNamespaceAware = true
        // Niente definizioni esterne: un documento non deve poter far leggere altri file.
        runCatching { f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true) }
        runCatching { f.isExpandEntityReferences = false }
        return f.newDocumentBuilder().parse(bytes(z, name).inputStream()).documentElement
    }

    internal fun rels(z: ZipFile, part: String): Map<String, String> {
        val dir = part.substringBeforeLast('/', "")
        val r = xml(z, "$dir/_rels/${part.substringAfterLast('/')}.rels") ?: return emptyMap()
        return r.kids.filter { it.a("TargetMode") != "External" }.mapNotNull { e -> e.a("Id")?.let { id -> e.a("Target")?.let { id to resolve(dir, it) } } }.toMap()
    }

    private fun resolve(dir: String, target: String): String {
        if (target.startsWith("/")) return target.trimStart('/')
        val parts = ArrayList(dir.split('/').filter { it.isNotEmpty() })
        for (p in target.split('/')) when (p) {
            "", "." -> Unit
            ".." -> if (parts.isNotEmpty()) parts.removeAt(parts.size - 1)
            else -> parts += p
        }
        return parts.joinToString("/")
    }

    private fun length(s: String?): Float? {
        val m = Regex("^(-?[0-9.]+)(cm|mm|in|pt|px|pc)?$").find(s?.trim() ?: return null) ?: return null
        val v = m.groupValues[1].toFloatOrNull() ?: return null
        return v * when (m.groupValues[2]) {
            "cm" -> 28.3465f
            "mm" -> 2.83465f
            "in" -> 72f
            "pc" -> 12f
            "px" -> .75f
            else -> 1f
        }
    }

    internal class Look(val bold: Boolean = false, val italic: Boolean = false, val underline: Boolean = false, val strike: Boolean = false, val color: String? = null, val size: Float? = null)

    internal class Html(val dir: File) {
        val sb = StringBuilder()
        private var images = 0
        private var weight = 0
        private var pages = 0

        fun image(z: ZipFile, path: String, width: Float?): String {
            val ext = path.substringAfterLast('.', "").lowercase()
            if (ext !in setOf("png", "jpg", "jpeg", "gif", "bmp") || images >= 300 || z.getEntry(path) == null) return ""
            val data = runCatching { bytes(z, path, 8 shl 20) }.getOrNull() ?: return ""
            weight += data.size
            if (weight > LIMIT) return ""
            images++
            // L'immagine viaggia dentro la pagina: così non dipende da dove MuPDF va a cercare i file vicini.
            val name = "data:image/${if (ext == "jpg") "jpeg" else ext};base64," + java.util.Base64.getEncoder().encodeToString(data)
            val w = (width ?: 200f).coerceIn(12f, 340f)
            return "<img src=\"$name\" style=\"width:${"%.0f".format(Locale.ROOT, w)}pt\" alt=\"\"/>"
        }

        /** Un'immagine disegnata qui, per esempio un grafico. */
        fun picture(png: ByteArray, width: Int): String {
            weight += png.size
            if (images >= 300 || weight > LIMIT) return ""
            images++
            return "<img src=\"data:image/png;base64,${java.util.Base64.getEncoder().encodeToString(png)}\" style=\"width:${width}pt\" alt=\"\"/>"
        }

        /** Un grafico: il disegno e il titolo, che resta testo, così si cerca e si ascolta. */
        fun chart(c: Chart?) {
            c ?: return
            // Il titolo sta sotto, come una didascalia: sopra, un cambio di pagina lo separerebbe dal disegno.
            val title = if (c.title.isBlank()) "" else "<br/><b>${esc(c.title)}</b>"
            val drawn = runCatching { c.png() }.getOrNull()?.let { picture(it, 330) }.orEmpty()
            para("p", drawn.ifEmpty { "<span class=\"n\">${esc(t("Grafico non mostrato"))}</span>" } + title, "center")
            if (c.hidden > 0) para("p", "<span class=\"n\">${esc(t("Serie non mostrate nel grafico: {0}", c.hidden))}</span>", "center")
        }

        fun run(text: String, l: Look?): String {
            if (l == null || text.isEmpty()) return text
            var s = text
            val css = listOfNotNull(l.color?.takeIf { Regex("#[0-9a-fA-F]{6}").matches(it) && !it.equals("#ffffff", true) }?.let { "color:$it" },
                l.size?.let { "font-size:${"%.2f".format(Locale.ROOT, (it / 11f).coerceIn(.7f, 2.4f))}em" })
            if (css.isNotEmpty()) s = "<span style=\"${css.joinToString(";")}\">$s</span>"
            if (l.strike) s = "<s>$s</s>"
            if (l.underline) s = "<u>$s</u>"
            if (l.italic) s = "<i>$s</i>"
            if (l.bold) s = "<b>$s</b>"
            return s
        }

        fun para(tag: String, body: String, align: String? = null, indent: Int = 0, breakBefore: Boolean = false) {
            val css = listOfNotNull(align?.let { "text-align:$it" }, if (indent > 0) "margin-left:${indent * 1.4f}em" else null)
            sb.append('<').append(tag)
            if (breakBefore) sb.append(" class=\"k\"")
            if (css.isNotEmpty()) sb.append(" style=\"").append(css.joinToString(";")).append('"')
            sb.append('>').append(body.ifBlank { "&#160;" }).append("</").append(tag).append(">\n")
        }

        /** Le tabelle arrivano come righe di celle già scritte; quelle vuote in coda si tolgono. */
        fun table(rows: List<List<String>>) {
            val kept = rows.map { r -> r.dropLastWhile { it.isBlank() }.take(COLUMNS) }.dropLastWhile { it.isEmpty() }
            if (kept.isEmpty()) return
            val wide = kept.maxOf { it.size }
            sb.append("<table>\n")
            for (r in kept.take(ROWS)) {
                sb.append("<tr>")
                for (i in 0 until wide) sb.append("<td>").append(r.getOrNull(i)?.ifBlank { null } ?: "&#160;").append("</td>")
                sb.append("</tr>\n")
            }
            sb.append("</table>\n")
            if (kept.size > ROWS) para("p", "<span class=\"n\">Qui si vedono le prime $ROWS righe di ${kept.size}.</span>")
        }

        /** Titolo di una scheda o di una diapositiva: dalla seconda in poi comincia una pagina nuova. */
        fun part(title: String, small: Boolean = false) {
            para(if (small) "p" else "h2", if (small) "<span class=\"n\">${esc(title)}</span>" else esc(title), breakBefore = pages++ > 0)
        }
    }

    // ---- Word

    private fun on(e: Element?, name: String): Boolean = e?.kid(name)?.let { it.a("val") !in setOf("0", "false", "none") } ?: false

    private fun docx(z: ZipFile, w: Html) {
        val part = "word/document.xml"
        val rel = rels(z, part)
        val heading = HashMap<String, Int>()
        val listed = HashMap<String, Element>()
        xml(z, "word/styles.xml")?.kids?.filter { it.n == "style" }?.forEach { s ->
            val id = s.a("styleId") ?: return@forEach
            val name = s.kid("name")?.a("val").orEmpty().lowercase()
            val level = Regex("^(heading|titolo) ?([1-9])$").find(name)?.groupValues?.get(2)?.toInt()
                ?: s.kid("pPr")?.kid("outlineLvl")?.a("val")?.toIntOrNull()?.plus(1) ?: if (name == "title" || name == "titolo") 1 else null
            if (level != null) heading[id] = level
            s.kid("pPr")?.kid("numPr")?.let { listed[id] = it }
        }
        val formats = HashMap<String, Map<Int, String>>()
        xml(z, "word/numbering.xml")?.let { n ->
            val abstract = n.kids.filter { it.n == "abstractNum" }.associate { a ->
                a.a("abstractNumId") to a.kids.filter { it.n == "lvl" }.associate { (it.a("ilvl")?.toIntOrNull() ?: 0) to (it.kid("numFmt")?.a("val") ?: "bullet") }
            }
            n.kids.filter { it.n == "num" }.forEach { x -> x.a("numId")?.let { id -> formats[id] = abstract[x.kid("abstractNumId")?.a("val")].orEmpty() } }
        }
        val counters = HashMap<Pair<String, Int>, Int>()

        fun look(r: Element?): Look? {
            r ?: return null
            return Look(on(r, "b"), on(r, "i"), on(r, "u"), on(r, "strike"), r.kid("color")?.a("val")?.takeIf { it.length == 6 }?.let { "#$it" },
                r.kid("sz")?.a("val")?.toFloatOrNull()?.div(2))
        }

        var pageBreak = false
        val charts = ArrayList<String>()
        fun inline(e: Element, big: Boolean, out: StringBuilder) {
            for (k in e.kids) when (k.n) {
                "r" -> {
                    val l = look(k.kid("rPr"))?.let { if (big) Look(it.bold, it.italic, it.underline, it.strike, it.color) else it }
                    val s = StringBuilder()
                    for (c in k.kids) when (c.n) {
                        "t" -> s.append(esc(c.textContent))
                        "tab" -> s.append("\u00a0\u00a0\u00a0 ")
                        "noBreakHyphen" -> s.append('-')
                        "br", "cr" -> if (c.a("type") == "page") pageBreak = true else s.append("<br/>")
                        "drawing", "pict" -> {
                            val id = c.all("blip").firstOrNull()?.rid("embed") ?: c.all("imagedata").firstOrNull()?.rid("id")
                            val wide = c.all("extent").firstOrNull()?.a("cx")?.toFloatOrNull()?.div(12700)
                            rel[id]?.let { s.append(w.image(z, it, wide)) }
                            c.all("chart").firstOrNull()?.rid("id")?.let { rel[it] }?.let { charts += it }
                        }
                    }
                    out.append(w.run(s.toString(), l))
                }
                "hyperlink", "ins", "smartTag", "sdt", "sdtContent", "fldSimple" -> inline(k, big, out)
                "oMath" -> out.append(Formula.html(Formula.omml(k)))
                "oMathPara" -> out.append(k.kids.filter { it.n == "oMath" }.joinToString("<br/>") { Formula.html(Formula.omml(it)) })
            }
        }

        fun block(e: Element, depth: Int) {
            for (k in e.kids) when (k.n) {
                "p" -> {
                    val pr = k.kid("pPr")
                    val style = pr?.kid("pStyle")?.a("val")
                    val level = heading[style]
                    val num = pr?.kid("numPr") ?: listed[style]
                    val before = pageBreak || on(pr, "pageBreakBefore")
                    pageBreak = false
                    val body = StringBuilder()
                    var indent = 0
                    val id = num?.kid("numId")?.a("val")
                    if (id != null && id != "0" && level == null) {
                        val lvl = num.kid("ilvl")?.a("val")?.toIntOrNull() ?: 0
                        indent = lvl + 1
                        if ((formats[id]?.get(lvl) ?: "bullet") == "bullet") body.append("• ") else {
                            val c = (counters[id to lvl] ?: 0) + 1
                            counters[id to lvl] = c
                            counters.keys.filter { it.first == id && it.second > lvl }.forEach { counters.remove(it) }
                            body.append(c).append(". ")
                        }
                    }
                    inline(k, level != null, body)
                    val align = when (pr?.kid("jc")?.a("val")) {
                        "center" -> "center"
                        "right", "end" -> "right"
                        "both" -> "justify"
                        else -> null
                    }
                    w.para(if (level != null) "h${level.coerceIn(1, 4)}" else "p", body.toString(), align, indent, before)
                    if (depth == 0) charts.forEach { w.chart(Chart.ooxml(xml(z, it))) }.also { charts.clear() }
                }
                "tbl" -> if (depth < 4) table(k, depth) { cell -> val keep = w.sb.length; block(cell, depth + 1); w.sb.substring(keep).also { w.sb.setLength(keep) } }.let(w::table)
                "sdt" -> k.kid("sdtContent")?.let { block(it, depth) }
            }
        }
        (xml(z, part) ?: throw IOException(t("Documento Word non valido"))).kid("body")?.let { block(it, 0) }
    }

    private fun table(t: Element, depth: Int, cell: (Element) -> String): List<List<String>> = t.kids.filter { it.n == "tr" }.map { r ->
        r.kids.filter { it.n == "tc" }.flatMap { c ->
            val pr = c.kid("tcPr")
            val span = pr?.kid("gridSpan")?.a("val")?.toIntOrNull()?.coerceIn(1, COLUMNS) ?: 1
            val joined = pr?.kid("vMerge")?.let { it.a("val") != "restart" } ?: false
            listOf(if (joined) "" else cell(c)) + List(span - 1) { "" }
        }
    }

    // ---- Excel

    internal fun number(v: String): String = runCatching {
        BigDecimal(v).round(MathContext(12)).stripTrailingZeros().let { if (it.scale() < 0) it.setScale(0) else it }.toPlainString()
            .replace('.', DecimalFormatSymbols.getInstance().decimalSeparator)
    }.getOrDefault(v)

    internal fun date(v: String): String = runCatching {
        val d = v.toDouble()
        val day = Math.floor(d).toLong()
        val minutes = Math.round((d - day) * 1440).toInt()
        val time = "%02d:%02d".format(Locale.ROOT, minutes / 60 % 24, minutes % 60)
        if (day == 0L) time else LocalDate.of(1899, 12, 30).plusDays(day).let { "%02d/%02d/%04d".format(Locale.ROOT, it.dayOfMonth, it.monthValue, it.year) } +
            if (minutes > 0) " $time" else ""
    }.getOrDefault(v)

    private fun xlsx(z: ZipFile, w: Html) {
        val shared = xml(z, "xl/sharedStrings.xml")?.kids?.filter { it.n == "si" }?.map { si ->
            (si.kid("t")?.let { listOf(it) } ?: si.kids.filter { it.n == "r" }.mapNotNull { it.kid("t") }).joinToString("") { it.textContent }
        }.orEmpty()
        val dates = ArrayList<Boolean>()
        xml(z, "xl/styles.xml")?.let { s ->
            val custom = s.kid("numFmts")?.kids.orEmpty().associate { it.a("numFmtId") to it.a("formatCode").orEmpty() }
            s.kid("cellXfs")?.kids?.forEach { xf ->
                val id = xf.a("numFmtId")
                val code = custom[id]?.replace(Regex("\"[^\"]*\"|\\[[^\\]]*]|\\\\."), "")
                dates += id?.toIntOrNull()?.let { it in 14..22 || it in 45..47 } == true || code != null && Regex("[dmyhs]", RegexOption.IGNORE_CASE).containsMatchIn(code)
            }
        }
        val book = xml(z, "xl/workbook.xml") ?: throw IOException(t("Foglio di calcolo non valido"))
        val rel = rels(z, "xl/workbook.xml")
        for (s in book.kid("sheets")?.kids.orEmpty()) {
            val sheet = rel[s.rid("id")]?.let { xml(z, it) } ?: continue
            w.part(s.a("name") ?: t("Foglio"))
            val rows = ArrayList<List<String>>()
            for (r in sheet.kid("sheetData")?.kids.orEmpty()) {
                val at = (r.a("r")?.toIntOrNull() ?: (rows.size + 1)) - 1
                if (at > rows.size + 3) repeat(3) { rows += emptyList<String>() } else while (rows.size < at) rows += emptyList<String>()
                val cells = ArrayList<String>()
                for (c in r.kids) {
                    val col = c.a("r")?.takeWhile { it.isLetter() }?.fold(0) { n, ch -> n * 26 + (ch.uppercaseChar() - 'A' + 1) }?.minus(1) ?: cells.size
                    if (col >= COLUMNS) continue
                    while (cells.size < col) cells += ""
                    val v = c.kid("v")?.textContent.orEmpty()
                    cells += esc(when (c.a("t")) {
                        "s" -> shared.getOrNull(v.toIntOrNull() ?: -1).orEmpty()
                        "inlineStr" -> c.kid("is")?.all("t")?.joinToString("") { it.textContent }.orEmpty()
                        "b" -> if (v == "1") "VERO" else "FALSO"
                        "str", "e" -> v
                        else -> if (v.isEmpty()) "" else if (dates.getOrNull(c.a("s")?.toIntOrNull() ?: -1) == true) date(v) else number(v)
                    }).replace("\n", "<br/>")
                }
                rows += cells
                if (rows.size > ROWS + 1) break
            }
            val drawings = rels(z, rel[s.rid("id")]!!).values.filter { "/drawings/" in it }
            if (rows.all { it.all(String::isBlank) }) { if (drawings.isEmpty()) w.para("p", "<span class=\"n\">Foglio vuoto</span>") } else w.table(rows)
            for (d in drawings.take(20)) {
                val own = rels(z, d)
                xml(z, d)?.all("chart")?.take(20)?.forEach { c -> own[c.rid("id")]?.let { w.chart(Chart.ooxml(xml(z, it))) } }
            }
        }
    }

    // ---- PowerPoint

    private fun pptx(z: ZipFile, w: Html) {
        val pres = xml(z, "ppt/presentation.xml") ?: throw IOException(t("Presentazione non valida"))
        val rel = rels(z, "ppt/presentation.xml")
        pres.kid("sldIdLst")?.kids.orEmpty().forEachIndexed { n, s ->
            val path = rel[s.rid("id")] ?: return@forEachIndexed
            val slide = xml(z, path) ?: return@forEachIndexed
            val own = rels(z, path)
            w.part(t("Diapositiva {0}", n + 1), true)
            fun text(body: Element, tag: String, bullets: Boolean) {
                for (p in body.kids.filter { it.n == "p" }) {
                    val s2 = StringBuilder()
                    for (k in p.kids) when (k.n) {
                        "r", "fld" -> {
                            val pr = k.kid("rPr")
                            s2.append(w.run(esc(k.kid("t")?.textContent.orEmpty()), if (tag != "p") null else Look(pr?.a("b") == "1", pr?.a("i") == "1", pr?.a("u")?.let { it != "none" } == true)))
                        }
                        "br" -> s2.append("<br/>")
                        "m", "AlternateContent" -> k.all("oMath").forEach { s2.append(Formula.html(Formula.omml(it))) }
                    }
                    if (s2.isBlank()) continue
                    val level = p.kid("pPr")?.a("lvl")?.toIntOrNull() ?: 0
                    w.para(tag, (if (bullets) "• " else "") + s2, indent = if (bullets) level + 1 else 0)
                }
            }
            fun shapes(e: Element, depth: Int) {
                for (k in e.kids) when (k.n) {
                    "sp" -> {
                        val ph = k.all("ph").firstOrNull()
                        val type = ph?.a("type")
                        val title = type == "title" || type == "ctrTitle"
                        k.kid("txBody")?.let { text(it, if (title) "h2" else "p", ph != null && !title && type != "subTitle") }
                    }
                    "pic" -> rel(own, k.all("blip").firstOrNull()?.rid("embed"))?.let {
                        w.para("p", w.image(z, it, k.all("ext").firstOrNull()?.a("cx")?.toFloatOrNull()?.div(12700)?.times(.45f)))
                    }
                    "grpSp" -> if (depth < 6) shapes(k, depth + 1)
                    "graphicFrame" -> k.all("chart").firstOrNull()?.rid("id")?.let { rel(own, it) }?.let { w.chart(Chart.ooxml(xml(z, it))) } ?: k.all("tbl").firstOrNull()?.let { t ->
                        w.table(t.kids.filter { it.n == "tr" }.map { r ->
                            r.kids.filter { it.n == "tc" }.map { c -> c.kid("txBody")?.kids?.filter { it.n == "p" }?.joinToString("<br/>") { p -> esc(p.all("t").joinToString("") { it.textContent }) }.orEmpty() }
                        })
                    }
                }
            }
            slide.kid("cSld")?.kid("spTree")?.let { shapes(it, 0) }
        }
    }

    private fun rel(m: Map<String, String>, id: String?) = m[id]

    // ---- LibreOffice e gli altri programmi che scrivono OpenDocument

    private class Style(val e: Element) {
        val parent = e.a("parent-style-name")
        val text = e.kid("text-properties")
        val para = e.kid("paragraph-properties")
    }

    private fun odf(z: ZipFile, w: Html) {
        val content = xml(z, "content.xml") ?: throw IOException(t("Documento non valido"))
        val styles = HashMap<String, Style>()
        val numbered = HashMap<String, Set<Int>>()
        for (root in listOfNotNull(xml(z, "styles.xml"), content)) for (group in root.kids.filter { it.n == "styles" || it.n == "automatic-styles" }) for (s in group.kids) {
            val name = s.a("name") ?: continue
            if (s.n == "style") styles[name] = Style(s)
            if (s.n == "list-style") numbered[name] = s.kids.filter { it.n == "list-level-style-number" && !it.a("num-format").isNullOrEmpty() }.mapNotNull { it.a("level")?.toIntOrNull() }.toSet()
        }
        val slides = content.kid("body")?.kids?.firstOrNull()?.n.let { it == "presentation" || it == "drawing" }
        fun <T> find(name: String?, get: (Style) -> T?): T? {
            var s = styles[name]
            repeat(8) {
                s?.let(get)?.let { return it }
                s = styles[s?.parent ?: return null]
            }
            return null
        }
        fun look(name: String?, heading: Boolean = false): Look? {
            name ?: return null
            return Look(!heading && find(name) { it.text?.a("font-weight") } == "bold", find(name) { it.text?.a("font-style") } == "italic",
                find(name) { it.text?.a("text-underline-style") }?.let { it != "none" } == true, find(name) { it.text?.a("text-line-through-style") }?.let { it != "none" } == true,
                find(name) { it.text?.a("color") }, if (heading || slides) null else length(find(name) { it.text?.a("font-size") }))
        }

        val charts = ArrayList<Chart>()
        /** Formule e grafici di LibreOffice sono piccoli documenti dentro il documento. */
        fun inner(frame: Element): String? {
            val root = frame.kid("object")?.a("href")?.removePrefix("./")?.let { xml(z, "$it/content.xml") } ?: frame.kid("object")?.kid("math") ?: return null
            if (root.n == "math") return Formula.html(Formula.mathml(root))
            Chart.odf(root)?.let { charts += it } ?: return null
            return ""
        }
        fun flush() {
            charts.forEach(w::chart)
            charts.clear()
        }
        fun image(frame: Element): String = inner(frame) ?: frame.kid("image")?.a("href")?.let { w.image(z, it.removePrefix("./"), length(frame.a("width"))?.let { v -> if (v > 340) 340f else v }) }.orEmpty()

        fun inline(e: Node, out: StringBuilder, heading: Boolean) {
            var c = e.firstChild
            while (c != null) {
                if (c.nodeType == Node.TEXT_NODE || c.nodeType == Node.CDATA_SECTION_NODE) out.append(esc(c.nodeValue.orEmpty()))
                else if (c is Element) when (c.n) {
                    "span" -> out.append(w.run(StringBuilder().also { inline(c, it, heading) }.toString(), look(c.a("style-name"), heading)))
                    "s" -> out.append("\u00a0".repeat((c.a("c")?.toIntOrNull() ?: 1).coerceIn(1, 80)))
                    "tab" -> out.append("\u00a0\u00a0\u00a0 ")
                    "line-break" -> out.append("<br/>")
                    "a", "ruby-base", "ruby", "bookmark-ref", "reference-ref" -> inline(c, out, heading)
                    "frame" -> out.append(image(c)).also { _ -> c.kid("text-box")?.all("p")?.forEach { p -> out.append(' '); inline(p, out, heading) } }
                    "note" -> c.kid("note-body")?.let { b -> out.append(" <span class=\"n\">[").append(esc(b.textContent.trim())).append("]</span>") }
                    "annotation", "bookmark", "bookmark-start", "bookmark-end", "soft-page-break", "rt", "change", "change-start", "change-end" -> Unit
                    else -> out.append(esc(c.textContent.orEmpty()))
                }
                c = c.nextSibling
            }
        }

        val counters = HashMap<Int, Int>()
        lateinit var table: (Element, Boolean, Int) -> Unit
        fun para(p: Element, prefix: String = "", indent: Int = 0) {
            val name = p.a("style-name")
            val heading = p.n == "h"
            val body = StringBuilder(prefix)
            inline(p, body, heading)
            if (charts.isNotEmpty() && body.isBlank()) return flush()
            val own = look(name, heading)
            val align = when (find(name) { it.para?.a("text-align") }) {
                "center" -> "center"
                "end", "right" -> "right"
                "justify" -> "justify"
                else -> null
            }
            val s = if (own != null && body.length > prefix.length) prefix + w.run(body.substring(prefix.length), own) else body.toString()
            w.para(if (heading) "h${(p.a("outline-level")?.toIntOrNull() ?: 1).coerceIn(1, 4)}" else "p", s, align, indent, find(name) { it.para?.a("break-before") } == "page")
            flush()
        }
        fun block(e: Element, depth: Int) {
            fun list(l: Element, level: Int, style: String?) {
                val name = l.a("style-name") ?: style
                if (level == 1) counters.clear()
                for (item in l.kids.filter { it.n == "list-item" || it.n == "list-header" }) {
                    var first = item.n == "list-item"
                    for (k in item.kids) when (k.n) {
                        "p", "h" -> {
                            val mark = if (!first) "" else if (level in numbered[name].orEmpty()) "${((counters[level] ?: 0) + 1).also { counters[level] = it }}. " else "• "
                            first = false
                            para(k, mark, level)
                        }
                        "list" -> if (level < 9) {
                            counters.keys.filter { it > level }.forEach { counters.remove(it) }
                            list(k, level + 1, name)
                        }
                    }
                }
            }
            for (k in e.kids) when (k.n) {
                "p", "h" -> para(k)
                "list" -> list(k, 1, null)
                "table" -> if (depth < 4) table(k, false, depth)
                "section", "index-body", "table-of-content", "alphabetical-index", "illustration-index", "text-box" -> block(k, depth)
                "frame" -> k.kid("text-box")?.let { block(it, depth) } ?: image(k).let { if (it.isNotEmpty()) w.para("p", it) }.also { flush() }
            }
        }
        table = { t, sheet, depth ->
            val rows = ArrayList<List<String>>()
            fun row(r: Element) {
                val cells = ArrayList<String>()
                for (c in r.kids) {
                    val times = (c.a("number-columns-repeated")?.toIntOrNull() ?: 1).coerceAtLeast(1)
                    val s = if (c.n != "table-cell") "" else if (sheet) c.kids.filter { it.n == "p" }.joinToString("<br/>") { p -> StringBuilder().also { inline(p, it, false) }.toString() } else {
                        val keep = w.sb.length
                        block(c, depth + 1)
                        w.sb.substring(keep).also { w.sb.setLength(keep) }
                    }
                    if (cells.size < COLUMNS) repeat(if (s.isBlank()) minOf(times, COLUMNS - cells.size) else minOf(times, COLUMNS)) { cells += s }
                }
                val times = (r.a("number-rows-repeated")?.toIntOrNull() ?: 1).coerceAtLeast(1)
                // I fogli finiscono con migliaia di righe vuote ripetute: ne restano al più tre, e in coda nessuna.
                if (rows.size <= ROWS) repeat(if (cells.all(String::isBlank)) minOf(times, 3) else minOf(times, ROWS)) { rows += cells }
            }
            fun walk(e: Element) {
                for (k in e.kids) when (k.n) {
                    "table-row" -> row(k)
                    "table-header-rows", "table-rows", "table-row-group" -> walk(k)
                }
            }
            walk(t)
            if (sheet && rows.all { it.all(String::isBlank) }) w.para("p", "<span class=\"n\">Foglio vuoto</span>") else w.table(rows)
        }
        val body = content.kid("body")?.kids?.firstOrNull() ?: throw IOException(t("Documento vuoto"))
        when (body.n) {
            "spreadsheet" -> body.kids.filter { it.n == "table" }.forEach { t ->
                w.part(t.a("name") ?: t("Foglio"))
                table(t, true, 0)
                t.all("frame").filter { it.kid("object") != null }.take(20).forEach { image(it) }
                flush()
            }
            "presentation", "drawing" -> body.kids.filter { it.n == "page" }.forEachIndexed { n, page ->
                w.part(t("Diapositiva {0}", n + 1), true)
                for (f in page.kids) when {
                    f.n != "frame" -> Unit
                    f.a("class") == "notes" -> Unit
                    f.kid("text-box") != null && f.a("class") == "title" -> w.para("h2", esc(f.kid("text-box")!!.textContent.trim()))
                    f.kid("text-box") != null -> block(f.kid("text-box")!!, 0)
                    f.kid("table") != null -> table(f.kid("table")!!, true, 0)
                    else -> image(f).let { if (it.isNotEmpty()) w.para("p", it) }.also { flush() }
                }
            }
            else -> block(body, 0)
        }
    }

    // ---- RTF: il testo con i suoi paragrafi, grassetti e corsivi

    private val SKIP = setOf("fonttbl", "colortbl", "stylesheet", "info", "pict", "object", "header", "headerl", "headerr", "headerf", "footer", "footerl", "footerr", "footerf",
        "themedata", "colorschememapping", "datastore", "latentstyles", "generator", "listtable", "listoverridetable", "rsidtbl", "xmlnstbl", "fldinst", "nonshppict", "shpinst")

    private fun rtf(f: File, w: Html) {
        if (f.length() > LIMIT) throw UnsupportedDocument(t("Il documento è troppo grande per essere letto qui."))
        val s = f.readBytes()
        val ansi = Charset.forName("windows-1252")
        class State(var bold: Boolean, var italic: Boolean, var skip: Boolean, var uc: Int)
        val stack = ArrayList<State>()
        var st = State(false, false, false, 1)
        val para = StringBuilder()
        val chunk = StringBuilder()
        var pending = 0
        fun flush() {
            if (chunk.isNotEmpty()) para.append(w.run(esc(chunk.toString()), Look(st.bold, st.italic)))
            chunk.setLength(0)
        }
        fun end() {
            flush()
            if (para.isNotBlank() || w.sb.isNotEmpty()) w.para("p", para.toString())
            para.setLength(0)
        }
        fun put(c: Char) {
            // I pallini degli elenchi arrivano spesso come segni privati dei caratteri Symbol e Wingdings.
            if (pending > 0) pending-- else if (!st.skip) chunk.append(if (c in '\uf000'..'\uf0ff') '•' else c)
        }
        var i = 0
        while (i < s.size) {
            val c = s[i].toInt().toChar()
            when (c) {
                '{' -> {
                    flush()
                    stack += st
                    st = State(st.bold, st.italic, st.skip, st.uc)
                    i++
                }
                '}' -> {
                    flush()
                    if (stack.isNotEmpty()) st = stack.removeAt(stack.size - 1)
                    i++
                }
                '\\' -> {
                    i++
                    if (i >= s.size) break
                    val k = s[i].toInt().toChar()
                    when {
                        k == '\'' -> {
                            val hex = String(s, i + 1, minOf(2, s.size - i - 1), Charsets.US_ASCII).toIntOrNull(16)
                            if (hex != null) put(String(byteArrayOf(hex.toByte()), ansi)[0])
                            i += 3
                        }
                        k == '*' -> {
                            st.skip = true
                            i++
                        }
                        k == '~' -> put('\u00a0').also { i++ }
                        k == '_' -> put('-').also { i++ }
                        k == '\\' || k == '{' || k == '}' -> put(k).also { i++ }
                        k == '\n' || k == '\r' -> end().also { i++ }
                        !k.isLetter() -> i++
                        else -> {
                            var j = i
                            while (j < s.size && s[j].toInt().toChar().let { it in 'a'..'z' || it in 'A'..'Z' }) j++
                            val word = String(s, i, j - i, Charsets.US_ASCII)
                            var e = j
                            if (e < s.size && (s[e] == '-'.code.toByte() || s[e].toInt().toChar().isDigit())) {
                                e++
                                while (e < s.size && s[e].toInt().toChar().isDigit()) e++
                            }
                            val arg = String(s, j, e - j, Charsets.US_ASCII).toIntOrNull()
                            i = if (e < s.size && s[e] == ' '.code.toByte()) e + 1 else e
                            when {
                                word in SKIP -> st.skip = true
                                word == "bin" -> i = minOf(s.size, i + (arg ?: 0).coerceAtLeast(0))
                                st.skip -> Unit
                                word == "par" || word == "row" || word == "sect" || word == "page" -> end()
                                word == "line" -> flush().also { para.append("<br/>") }
                                word == "tab" || word == "cell" -> put('\t')
                                word == "b" -> flush().also { st.bold = arg != 0 }
                                word == "i" -> flush().also { st.italic = arg != 0 }
                                word == "plain" -> flush().also { st.bold = false; st.italic = false }
                                word == "uc" -> st.uc = (arg ?: 1).coerceIn(0, 8)
                                word == "u" && arg != null -> {
                                    pending = 0
                                    put((if (arg < 0) arg + 65536 else arg).toChar())
                                    pending = st.uc
                                }
                                word == "emdash" -> put('—')
                                word == "endash" -> put('–')
                                word == "lquote" -> put('‘')
                                word == "rquote" -> put('’')
                                word == "ldblquote" -> put('“')
                                word == "rdblquote" -> put('”')
                                word == "bullet" -> put('•')
                            }
                        }
                    }
                }
                '\r', '\n' -> i++
                else -> {
                    put(if (c.code < 128) c else String(byteArrayOf(s[i]), ansi)[0])
                    i++
                }
            }
        }
        end()
    }

    // ---- CSV

    private fun csv(f: File, w: Html) {
        if (f.length() > LIMIT) throw UnsupportedDocument(t("Il documento è troppo grande per essere letto qui."))
        val raw = f.readBytes()
        val text = runCatching { Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(raw)).toString() }.getOrElse { String(raw, Charset.forName("windows-1252")) }.removePrefix("\uFEFF")
        val first = text.lineSequence().firstOrNull().orEmpty()
        val sep = listOf(';', ',', '\t').maxByOrNull { c -> first.count { it == c } } ?: ';'
        val rows = ArrayList<List<String>>()
        var row = ArrayList<String>()
        val cell = StringBuilder()
        var quoted = false
        var i = 0
        while (i < text.length && rows.size <= ROWS) {
            val c = text[i]
            when {
                quoted && c == '"' && text.getOrNull(i + 1) == '"' -> cell.append('"').also { i++ }
                c == '"' -> quoted = !quoted
                !quoted && c == sep -> row.add(esc(cell.toString())).also { cell.setLength(0) }
                !quoted && (c == '\n' || c == '\r') -> {
                    if (c == '\r' && text.getOrNull(i + 1) == '\n') i++
                    row += esc(cell.toString())
                    cell.setLength(0)
                    rows += row
                    row = ArrayList()
                }
                else -> cell.append(c)
            }
            i++
        }
        if (cell.isNotEmpty() || row.isNotEmpty()) rows += row.apply { add(esc(cell.toString())) }
        w.table(rows.map { r -> r.map { it.replace("\n", "<br/>") } })
    }
}
