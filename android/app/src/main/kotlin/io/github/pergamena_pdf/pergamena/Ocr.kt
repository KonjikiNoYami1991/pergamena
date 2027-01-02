package io.github.pergamena_pdf.pergamena

import android.content.Context
import android.os.Build
import org.json.JSONArray
import java.io.Closeable
import java.io.File

/** Una parola riconosciuta, in pixel dell'immagine esaminata. */
class Seen(val text: String, val box: Box, val confidence: Float)

/** Una lingua in più per il riconoscimento, da scaricare una volta. */
class Language(val code: String, private val name: String, val size: Int, val sha256: String) {
    val label get() = t(name)
}

/** Chi legge le immagini. Sul dispositivo è Tesseract; nelle prove può essere altro. */
interface Recognizer : Closeable {
    fun read(gray: ByteArray, w: Int, h: Int): List<Seen>
}

/** Tesseract 5, compreso nell'app: le immagini non lasciano il dispositivo. */
class Tesseract(ctx: Context, languages: String) : Recognizer {
    private val bridge: TesseractBridge

    init {
        val data = dataDir(ctx)
        for (l in languages.split('+')) File(data, "$l.traineddata").let { f ->
            if (f.length() == 0L && l in BUNDLED) {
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
        val LANGUAGES get() = listOf("ita+eng" to t("Italiano e inglese"), "ita" to t("Solo italiano"), "eng" to t("Solo inglese"))
        private val BUNDLED = setOf("ita", "eng")
        private val OF_INTERFACE = mapOf("it" to "ita+eng", "en" to "eng", "fr" to "fra", "de" to "deu", "es" to "spa", "pt" to "por")
        private const val PREF = "ocr"

        /** Le lingue fra cui scegliere: quelle incluse e quelle scaricate. */
        fun choices(ctx: Context) = LANGUAGES + installed(ctx).map { it.code to it.label }

        /** La lingua dell'interfaccia quando per leggerla bisogna prima scaricarla, altrimenti null. */
        fun toDownload(ctx: Context) = EXTRA.firstOrNull { it.code == OF_INTERFACE[Lang.code] }?.takeIf { it !in installed(ctx) }

        /** La lingua proposta: l'ultima scelta, altrimenti quella dell'interfaccia se c'è, altrimenti italiano e inglese. */
        fun preferred(ctx: Context): String {
            val have = choices(ctx).map { it.first }
            val last = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE).getString(PREF, null)
            return listOf(last, OF_INTERFACE[Lang.code]).firstOrNull { it in have } ?: have[0]
        }

        fun remember(ctx: Context, code: String) = ctx.getSharedPreferences(PREF, Context.MODE_PRIVATE).edit().putString(PREF, code).apply()

        /**
         * Le lingue che si possono aggiungere. Vengono dalla raccolta tessdata_fast 4.1.0 di Tesseract (licenza Apache 2.0); grandezza e
         * impronta SHA-256 sono scritte qui, così un file diverso da quello atteso viene rifiutato.
         */
        val EXTRA = listOf(
            Language("fra", k("Francese"), 1130365, "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca"),
            Language("deu", k("Tedesco"), 1525436, "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d"),
            Language("spa", k("Spagnolo"), 2294433, "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464"),
            Language("por", k("Portoghese"), 1982756, "c4932b937207a9514b7514d518b931a99938c02a28a5a5a553f8599ed58b7deb"),
            Language("lat", k("Latino"), 3187463, "3859d8ba60404f4b79830622625bbc76fb4ee2808eac1ad360ffa77f0a533328"),
            Language("nld", k("Olandese"), 6050296, "ced0e5e046a84c908a6aa7accbef9a232c4a5d9a8276691b81c6ee64d02963f6"),
            Language("pol", k("Polacco"), 4765518, "c4476cdbc0e33d898d32345122b7be1cbf85ace15f920f06c7714756e1ef79b2"),
            Language("ron", k("Romeno"), 2376323, "9adfde6b51ba4b97efd10ea37c3070fd3fc2bad7815e81f5c3c198cd96216cc9"),
            Language("slv", k("Sloveno"), 3003829, "b937632c17ce5fdf20535d25feec044da10a0c4c8234f4302d5606fd671cf60d"),
            Language("hrv", k("Croato"), 4103348, "9e515d9832ce259dbab550b1cc6b998f8b929faf2edacaaca981b05adb130571"),
            Language("sqi", k("Albanese"), 1874705, "1d89621d9afe8ddf35b403ecf8951edea52c3a960d241f287b1a7b2c5ba8daac"),
            Language("ukr", k("Ucraino"), 3825102, "d59e53e2bded32f4445f124b4b00240fcac7e8044c003ab822ccb94f0b3db59b"),
        )
        private const val SOURCE = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/"

        fun dataDir(ctx: Context) = File(File(ctx.filesDir, "tesseract"), "tessdata").apply { mkdirs() }
        private fun file(ctx: Context, l: Language) = File(dataDir(ctx), "${l.code}.traineddata")
        fun installed(ctx: Context) = EXTRA.filter { file(ctx, it).length() == it.size.toLong() }
        fun remove(ctx: Context, l: Language) = file(ctx, l).delete()

        /** Vero solo se il file è proprio quello pubblicato da Tesseract. */
        fun genuine(f: File, l: Language): Boolean {
            if (f.length() != l.size.toLong()) return false
            val md = java.security.MessageDigest.getInstance("SHA-256")
            f.inputStream().use { i ->
                val buf = ByteArray(1 shl 16)
                while (true) {
                    val n = i.read(buf)
                    if (n < 0) break
                    md.update(buf, 0, n)
                }
            }
            return md.digest().joinToString("") { "%02x".format(it) } == l.sha256
        }

        /** Scarica una lingua, solo con una connessione cifrata. Le pagine da leggere non partono mai: arriva soltanto questo file. */
        fun download(ctx: Context, l: Language, stop: () -> Boolean = { false }, progress: (Int) -> Unit = {}) {
            val part = File(dataDir(ctx), "${l.code}.parte")
            val c = java.net.URL(SOURCE + l.code + ".traineddata").openConnection() as javax.net.ssl.HttpsURLConnection
            try {
                c.connectTimeout = 10_000
                c.readTimeout = 20_000
                c.instanceFollowRedirects = false
                c.setRequestProperty("User-Agent", "PDF")
                if (c.responseCode != 200) throw java.io.IOException(t("Il deposito di Tesseract ha risposto {0}. Riprova più tardi.", c.responseCode))
                c.inputStream.use { i ->
                    part.outputStream().use { o ->
                        val buf = ByteArray(1 shl 16)
                        var got = 0L
                        while (true) {
                            val n = i.read(buf)
                            if (n < 0) break
                            got += n
                            if (stop() || got > l.size) throw java.io.IOException(if (got > l.size) t("Il file scaricato non è quello atteso.") else t("Scaricamento interrotto."))
                            o.write(buf, 0, n)
                            progress((got * 100 / l.size).toInt())
                        }
                    }
                }
                if (!genuine(part, l)) throw java.io.IOException(t("Il file scaricato non è quello atteso: non lo uso."))
                if (!part.renameTo(file(ctx, l))) throw java.io.IOException(t("Non riesco a salvare la lingua."))
            } finally {
                c.disconnect()
                part.delete()
            }
        }
    }
}

/**
 * Vero se nella pagina c'è qualcosa da leggere che non è ancora testo: una pagina che è tutta un'immagine, oppure
 * un'immagine (una schermata, una foto, una figura) dentro una pagina che per il resto il testo lo ha già.
 */
fun Engine.needsOcr(i: Int): Boolean = pieces(i).let { p -> p.sumOf { it.text.length } < 20 && inked(i) != null || unread(i, p.map { it.box }).isNotEmpty() }

/** Le immagini abbastanza grandi da contenere scritte e su cui non c'è ancora nessun testo. */
private fun Engine.unread(i: Int, text: List<Box>): List<Box> {
    val (w, h) = size(i)
    return pictures(i).map { it.box }.filter { b ->
        b.width > 60 && b.height > 24 && b.width * b.height > w * h * .015f && text.none { b.contains((it.x0 + it.x1) / 2, (it.y0 + it.y1) / 2) }
    }
}

private fun Engine.gray(i: Int, k: Float): Gray {
    val (w, h) = size(i)
    val pw = (w * k).toInt().coerceAtLeast(1)
    val ph = (h * k).toInt().coerceAtLeast(1)
    val gray = ByteArray(pw * ph)
    var y = 0
    while (y < ph) {
        val rows = minOf(512, ph - y)
        val px = render(i, k, 0, y, pw, rows)
        for (n in 0 until pw * rows) px[n].let { c -> gray[y * pw + n] = (((c shr 16 and 255) * 77 + (c shr 8 and 255) * 150 + (c and 255) * 29) shr 8).toByte() }
        y += rows
    }
    return Gray(pw, ph, gray)
}

/**
 * Riconosce il testo della pagina e lo aggiunge invisibile sopra l'immagine: da quel momento si cerca, si copia e
 * TalkBack lo legge. Prima di leggere la pagina viene raddrizzata e ripulita, e il testo torna sopra le parole dell'originale
 * anche se era storto. Restituisce quante parole ha trovato.
 */
fun Engine.recognize(i: Int, r: Recognizer): Int {
    val (w, h) = size(i)
    // 300 punti per pollice è la misura per cui Tesseract è addestrato; oltre i 16 milioni di punti la memoria non basta.
    val k = minOf(300 / 72f, Math.sqrt(16e6 / (w * h)).toFloat())
    val degrees = ScanPrep.skew(gray(i, minOf(k, 75 / 72f)))
    val ready = ScanPrep.prepare(gray(i, k), degrees) { g ->
        r.read(g.px, g.w, g.h).filter { it.text.isNotBlank() }.let { l -> if (l.isEmpty()) 0f else l.map { it.confidence }.average().toFloat() }
    }
    val m = ready.toSource
    // Dove il testo c'è già non se ne aggiunge un secondo: si tengono solo le parole lette dentro le immagini.
    val old = pieces(i).map { it.box }
    val words = r.read(ready.image.px, ready.image.w, ready.image.h).filter { it.confidence > 25 && it.text.isNotBlank() && it.box.height > 3 }.filter { s ->
        val cx = (s.box.x0 + s.box.x1) / 2
        val cy = (s.box.y0 + s.box.y1) / 2
        val x = (m[0] * cx + m[2] * cy + m[4]) / k
        val y = (m[1] * cx + m[3] * cy + m[5]) / k
        old.none { it.contains(x, y, 1f) }
    }
    if (words.isEmpty()) return 0
    // Le parole della stessa riga prendono la stessa linea di base e lo stesso corpo, così si selezionano insieme.
    val lines = ArrayList<ArrayList<Seen>>()
    for (s in words) {
        val last = lines.lastOrNull()?.last()
        val same = last != null && s.box.x0 >= last.box.x0 && minOf(s.box.y1, last.box.y1) - maxOf(s.box.y0, last.box.y0) > minOf(s.box.height, last.box.height) * .4f
        if (same) lines.last() += s else lines += arrayListOf(s)
    }
    val turn = Math.hypot(m[0].toDouble(), m[1].toDouble()).toFloat()
    write(t("Riconosci il testo"), i) { p ->
        for (l in lines) {
            val plain = l.filter { s -> s.text.none { it in "gjpqy,;Q" } }.ifEmpty { l }
            val base = plain.map { it.box.y1 }.sorted()[plain.size / 2]
            val size = ((base - l.minOf { it.box.y0 }) / k / .72f).coerceIn(3f, 200f)
            for (s in l) {
                val f = p.font("Helvetica", s.text)
                val natural = s.text.codePoints().toArray().sumOf { f.width(it).toDouble() }.toFloat() * size
                // Dal punto dell'immagine raddrizzata a quello della pagina com'è davvero.
                val x = (m[0] * s.box.x0 + m[2] * base + m[4]) / k
                val y = (m[1] * s.box.x0 + m[3] * base + m[5]) / k
                if (natural > 0) p.hidden(x, y, f, size, (s.box.width / k / natural).coerceIn(.2f, 5f), s.text, m[0] / turn, m[1] / turn)
            }
        }
    }
    return words.size
}
