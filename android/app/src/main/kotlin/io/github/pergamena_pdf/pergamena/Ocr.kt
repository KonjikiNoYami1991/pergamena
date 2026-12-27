package io.github.pergamena_pdf.pergamena

import android.content.Context
import android.os.Build
import org.json.JSONArray
import java.io.Closeable
import java.io.File

/** Una parola riconosciuta, in pixel dell'immagine esaminata. */
class Seen(val text: String, val box: Box, val confidence: Float)

/** Chi legge le immagini. Sul dispositivo è Tesseract; nelle prove può essere altro. */
interface Recognizer : Closeable {
    fun read(gray: ByteArray, w: Int, h: Int): List<Seen>
}

/** Tesseract 5, compreso nell'app: le immagini non lasciano il dispositivo. */
class Tesseract(ctx: Context, languages: String) : Recognizer {
    private val bridge: TesseractBridge

    init {
        val base = File(ctx.filesDir, "tesseract")
        val data = File(base, "tessdata").apply { mkdirs() }
        for (l in languages.split('+')) File(data, "$l.traineddata").let { f ->
            if (f.length() == 0L) {
                val part = File(f.path + ".parte")
                ctx.assets.open(f.name).use { i -> part.outputStream().use { i.copyTo(it) } }
                part.renameTo(f)
            }
        }
        bridge = TesseractBridge(data.path, languages)
    }

    override fun read(gray: ByteArray, w: Int, h: Int): List<Seen> {
        val a = JSONArray(bridge.words(gray, w, h))
        return (0 until a.length()).map { a.getJSONObject(it) }.map { o ->
            fun n(k: String) = o.getDouble(k).toFloat()
            Seen(o.getString("text"), Box(n("left"), n("top"), n("right"), n("bottom")), n("confidence"))
        }
    }

    override fun close() = bridge.close()

    companion object {
        /** La libreria esiste solo per i processori ARM a 64 bit, cioè quasi tutti i dispositivi dal 2017 in poi. */
        val available get() = Build.SUPPORTED_64_BIT_ABIS.firstOrNull() == "arm64-v8a"
        val LANGUAGES = listOf("ita+eng" to "Italiano e inglese", "ita" to "Solo italiano", "eng" to "Solo inglese")
    }
}

/** Vero se la pagina è un'immagine senza testo: quelle da passare all'OCR. */
fun Engine.needsOcr(i: Int): Boolean = pieces(i).sumOf { it.text.length } < 20 && inked(i) != null

/**
 * Riconosce il testo della pagina e lo aggiunge invisibile sopra l'immagine: da quel momento si cerca, si copia e
 * TalkBack lo legge. Restituisce quante parole ha trovato.
 */
fun Engine.recognize(i: Int, r: Recognizer): Int {
    val (w, h) = size(i)
    // 300 punti per pollice è la misura per cui Tesseract è addestrato; oltre i 16 milioni di punti la memoria non basta.
    val k = minOf(300 / 72f, Math.sqrt(16e6 / (w * h)).toFloat())
    val pw = (w * k).toInt()
    val ph = (h * k).toInt()
    val gray = ByteArray(pw * ph)
    var y = 0
    while (y < ph) {
        val rows = minOf(512, ph - y)
        val px = render(i, k, 0, y, pw, rows)
        for (n in 0 until pw * rows) px[n].let { c -> gray[y * pw + n] = (((c shr 16 and 255) * 77 + (c shr 8 and 255) * 150 + (c and 255) * 29) shr 8).toByte() }
        y += rows
    }
    val words = r.read(gray, pw, ph).filter { it.confidence > 25 && it.text.isNotBlank() && it.box.height > 3 }
    if (words.isEmpty()) return 0
    // Le parole della stessa riga prendono la stessa linea di base e lo stesso corpo, così si selezionano insieme.
    val lines = ArrayList<ArrayList<Seen>>()
    for (s in words) {
        val last = lines.lastOrNull()?.last()
        val same = last != null && s.box.x0 >= last.box.x0 && minOf(s.box.y1, last.box.y1) - maxOf(s.box.y0, last.box.y0) > minOf(s.box.height, last.box.height) * .4f
        if (same) lines.last() += s else lines += arrayListOf(s)
    }
    write("Riconosci il testo", i) { p ->
        for (l in lines) {
            val plain = l.filter { s -> s.text.none { it in "gjpqy,;Q" } }.ifEmpty { l }
            val base = plain.map { it.box.y1 }.sorted()[plain.size / 2] / k
            val size = ((base - l.minOf { it.box.y0 } / k) / .72f).coerceIn(3f, 200f)
            for (s in l) {
                val f = p.font("Helvetica", s.text)
                val natural = s.text.codePoints().toArray().sumOf { f.width(it).toDouble() }.toFloat() * size
                if (natural > 0) p.hidden(s.box.x0 / k, base, f, size, (s.box.width / k / natural).coerceIn(.2f, 5f), s.text)
            }
        }
    }
    return words.size
}
