package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.Font
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.PDFObject
import java.io.File
import java.nio.charset.CharacterCodingException
import java.nio.charset.Charset

/** Un carattere con cui si può scrivere nella pagina: sa codificare il testo e quanto è largo. */
internal class PdfFont(val obj: PDFObject, val own: Boolean, private val codes: (Int) -> Int?, private val bytes: Int, private val widths: (Int) -> Float) {
    fun can(s: String) = s.codePoints().allMatch { codes(it) != null }

    fun width(cp: Int) = codes(cp)?.let(widths) ?: .5f

    fun hex(s: String) = buildString {
        s.codePoints().forEach { cp ->
            val code = codes(cp) ?: codes('?'.code) ?: return@forEach
            append(String.format("%0${bytes * 2}X", code))
        }
    }
}

/**
 * Sceglie il carattere per riscrivere un testo. Se quello del documento contiene tutte le lettere che servono si riusa,
 * così la correzione non si distingue; altrimenti si passa al più simile tra quelli disponibili.
 */
internal class PdfFonts(private val d: PDFDocument, private val page: PDFObject) {
    private val own: List<Pair<String, PDFObject>> by lazy { collect() }
    private val read = HashMap<Int, PdfFont?>()
    private val made = HashMap<String, PdfFont>()

    private fun PDFObject?.ok() = this != null && !isNull

    /** I caratteri della pagina, compresi quelli dei disegni che contiene. */
    private fun collect(): List<Pair<String, PDFObject>> {
        val out = ArrayList<Pair<String, PDFObject>>()
        val seen = HashSet<Int>()
        fun walk(res: PDFObject?, depth: Int) {
            if (!res.ok() || depth > 4) return
            res!!.get("Font")?.takeIf { it.isDictionary }?.let { fonts ->
                for (k in fonts) {
                    val f = fonts.get(k)
                    if (f.ok() && (!f.isIndirect || seen.add(f.asIndirect()))) out += plain(f.get("BaseFont").let { if (it.ok() && it!!.isName) it.asName() else "" }) to f
                }
            }
            res.get("XObject")?.takeIf { it.isDictionary }?.let { x ->
                for (k in x) x.get(k)?.takeIf { it.isDictionary && (!it.isIndirect || seen.add(it.asIndirect())) }?.let { walk(it.get("Resources"), depth + 1) }
            }
        }
        walk(page.getInheritable("Resources"), 0)
        return out
    }

    private fun plain(name: String) = name.replace(Regex("^[A-Z]{6}\\+"), "").filter(Char::isLetterOrDigit).lowercase()

    fun pick(name: String, text: String): PdfFont {
        val want = plain(name)
        for ((n, f) in own) if (n == want || want.isNotEmpty() && n.startsWith(want)) {
            val font = read.getOrPut(f.asIndirect()) { runCatching { understand(f) }.getOrNull() }
            if (font != null && font.can(text)) return font
        }
        return similar(name.lowercase(), text)
    }

    /** Legge codici e larghezze di un carattere del documento; null se non si può scrivere con sicurezza. */
    private fun understand(f: PDFObject): PdfFont? {
        val type = f.get("Subtype").let { if (it.ok()) it!!.asName() else "" }
        val map = f.get("ToUnicode")?.takeIf { it.isStream }?.let { unicode(String(it.readStream(), Charsets.ISO_8859_1)) }
        if (type == "Type0") {
            val enc = f.get("Encoding")
            if (map.isNullOrEmpty() || !enc.ok() || !enc!!.isName || enc.asName() != "Identity-H") return null
            val inner = f.get("DescendantFonts")?.get(0) ?: return null
            val base = inner.get("DW").let { if (it.ok()) it!!.asFloat() else 1000f }
            val w = HashMap<Int, Float>()
            inner.get("W")?.takeIf { it.isArray }?.let { a ->
                var i = 0
                while (i + 1 < a.size()) {
                    val from = a.get(i).asInteger()
                    val next = a.get(i + 1)
                    if (next.isArray) {
                        for (k in 0 until next.size()) w[from + k] = next.get(k).asFloat()
                        i += 2
                    } else {
                        for (c in from..minOf(next.asInteger(), from + 65535)) w[c] = a.get(i + 2).asFloat()
                        i += 3
                    }
                }
            }
            return PdfFont(f, true, map::get, 2) { (w[it] ?: base) / 1000 }
        }
        if (type == "Type3") return null
        val first = f.get("FirstChar").let { if (it.ok()) it!!.asInteger() else 0 }
        val list = f.get("Widths")?.takeIf { it.isArray }
        val subset = f.get("BaseFont").let { it.ok() && Regex("^[A-Z]{6}\\+.*").matches(it!!.asName()) }
        val enc = f.get("Encoding")
        val codes = map?.takeIf { it.isNotEmpty() } ?: run {
            // Senza la tabella dei caratteri si va sul sicuro solo con la codifica più comune e un carattere intero.
            if (subset || !enc.ok() || !enc!!.isName || enc.asName() != "WinAnsiEncoding") return null
            null
        }
        val std = if (list == null) runCatching { Font(f.get("BaseFont").asName()) }.getOrNull() ?: return null else null
        return PdfFont(f, true, { cp -> if (codes != null) codes[cp] else ansi(cp) }, 1) { code ->
            val k = code - first
            when {
                list != null && k in 0 until list.size() -> list.get(k).asFloat() / 1000
                std != null -> std.advanceGlyph(std.encodeCharacter(String(byteArrayOf(code.toByte()), CP1252).codePointAt(0)))
                else -> .5f
            }
        }
    }

    /** Da ToUnicode si ricava, al contrario, il codice di ogni lettera presente nel carattere. */
    private fun unicode(cmap: String): Map<Int, Int> {
        val out = HashMap<Int, Int>()
        fun put(code: Int, hex: String) {
            val s = runCatching { String(ByteArray(hex.length / 2) { hex.substring(it * 2, it * 2 + 2).toInt(16).toByte() }, Charsets.UTF_16BE) }.getOrNull() ?: return
            if (s.isNotEmpty() && s.codePointCount(0, s.length) == 1) out.putIfAbsent(s.codePointAt(0), code)
        }
        for (b in Regex("beginbfchar(.*?)endbfchar", RegexOption.DOT_MATCHES_ALL).findAll(cmap)) {
            for (m in Regex("<([0-9A-Fa-f]+)>\\s*<([0-9A-Fa-f]+)>").findAll(b.groupValues[1])) put(m.groupValues[1].toInt(16), m.groupValues[2])
        }
        for (b in Regex("beginbfrange(.*?)endbfrange", RegexOption.DOT_MATCHES_ALL).findAll(cmap)) {
            for (m in Regex("<([0-9A-Fa-f]+)>\\s*<([0-9A-Fa-f]+)>\\s*(?:<([0-9A-Fa-f]+)>|\\[(.*?)])", RegexOption.DOT_MATCHES_ALL).findAll(b.groupValues[1])) {
                val from = m.groupValues[1].toInt(16)
                val to = minOf(m.groupValues[2].toInt(16), from + 65535)
                val start = m.groupValues[3]
                if (start.isNotEmpty()) {
                    if (start.length != 4) put(from, start) else for (c in from..to) out.putIfAbsent(start.toInt(16) + c - from, c)
                } else {
                    Regex("<([0-9A-Fa-f]+)>").findAll(m.groupValues[4]).forEachIndexed { i, x -> put(from + i, x.groupValues[1]) }
                }
            }
        }
        return out
    }

    /** Uno dei caratteri di base per le lettere occidentali, altrimenti uno di sistema con molte più lettere. */
    private fun similar(name: String, text: String): PdfFont {
        val n = name
        val bold = BOLD.any { it in n }
        val italic = "italic" in n || "oblique" in n
        val kind = when {
            MONO.any { it in n } -> "Courier"
            SERIF.any { it in n } && "sans" !in n -> "Times"
            else -> "Helvetica"
        }
        if (text.codePoints().allMatch { ansi(it) != null }) {
            val base = when {
                kind == "Times" -> "Times-" + if (bold && italic) "BoldItalic" else if (bold) "Bold" else if (italic) "Italic" else "Roman"
                bold || italic -> "$kind-" + (if (bold) "Bold" else "") + if (italic) "Oblique" else ""
                else -> kind
            }
            return made.getOrPut(base) {
                val font = Font(base)
                PdfFont(d.addSimpleFont(font, 0), false, ::ansi, 1) { font.advanceGlyph(font.encodeCharacter(String(byteArrayOf(it.toByte()), CP1252).codePointAt(0))) }
            }
        }
        val file = system(kind, bold, italic) ?: return similar(name, "")
        return made.getOrPut(file.path) {
            val font = Font(file.path)
            PdfFont(d.addFont(font), false, { cp -> font.encodeCharacter(cp).takeIf { it > 0 } }, 2) { font.advanceGlyph(it) }
        }
    }

    companion object {
        private val CP1252: Charset = Charset.forName("windows-1252")
        private val BOLD = listOf("bold", "black", "heavy", "semibold", "demi")
        private val MONO = listOf("courier", "mono", "consol", "menlo", "typewriter")
        private val SERIF = listOf("times", "serif", "georgia", "garamond", "cambria", "palatino", "roman", "minion", "bookman", "century", "cmr", "tinos", "liberationserif")

        fun ansi(cp: Int): Int? {
            if (cp in 32..126) return cp
            if (cp < 160 && cp !in 128..159 || cp in 128..159) return null
            return try {
                val b = CP1252.newEncoder().encode(java.nio.CharBuffer.wrap(String(Character.toChars(cp))))
                if (b.remaining() == 1) b.get().toInt() and 255 else null
            } catch (_: CharacterCodingException) {
                null
            }
        }

        private fun system(kind: String, bold: Boolean, italic: Boolean): File? {
            val style = if (bold && italic) "BoldItalic" else if (bold) "Bold" else if (italic) "Italic" else "Regular"
            val names = when (kind) {
                "Times" -> listOf("NotoSerif-$style.ttf", "NotoSerif-Regular.ttf")
                "Courier" -> listOf("DroidSansMono.ttf")
                else -> listOf("Roboto-$style.ttf")
            } + listOf("Roboto-Regular.ttf", "DroidSans.ttf", "DejaVuSans.ttf")
            return names.flatMap { n -> listOf("/system/fonts", "/usr/share/fonts/truetype/dejavu").map { File(it, n) } }.firstOrNull { it.canRead() }
        }
    }
}
