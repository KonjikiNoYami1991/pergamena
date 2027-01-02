package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.content.ContentProvider
import android.content.ContentValues
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Canvas
import android.net.Uri
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.widget.EditText
import android.widget.TextView
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowDialog
import java.io.File
import java.time.Duration

private const val PHONE = "w411dp-h891dp-port-xhdpi"
private const val TABLET = "w1280dp-h800dp-land-mdpi"

/** Fa finta di essere l'app dei file: un documento che si legge e si riscrive. */
class Shelf : ContentProvider() {
    override fun onCreate() = true
    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor =
        ParcelFileDescriptor.open(File(uri.path!!), ParcelFileDescriptor.parseMode(mode))
    override fun getType(uri: Uri) = "application/pdf"
    override fun query(u: Uri, p: Array<String>?, s: String?, a: Array<String>?, o: String?) = null
    override fun insert(u: Uri, v: ContentValues?): Uri? = null
    override fun update(u: Uri, v: ContentValues?, s: String?, a: Array<String>?) = 0
    override fun delete(u: Uri, s: String?, a: Array<String>?) = 0
}

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [36], qualifiers = PHONE)
class ScreensTest {
    private val app get() = RuntimeEnvironment.getApplication()
    private lateinit var file: File

    @Before
    fun setUp() {
        assumeTrue(Samples.available)
        Robolectric.setupContentProvider(Shelf::class.java, "scaffale")
        file = File(app.cacheDir, "giardino.pdf")
        val demo = System.getProperty("demo")
        if (demo != null) File(demo).copyTo(file, true) else Samples.text(file, 6)
    }

    // ---- attrezzi

    private fun until(what: String, seconds: Int = 15, ok: () -> Boolean) {
        val end = System.currentTimeMillis() + seconds * 1000
        while (true) {
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(120))
            if (ok()) return
            if (System.currentTimeMillis() >= end) {
                val said = ShadowDialog.getLatestDialog()?.window?.decorView?.let { d -> views(d).mapNotNull { (it as? TextView)?.text }.joinToString(" | ") }
                throw AssertionError("Tempo scaduto: $what. Ultima finestra: $said")
            }
            Thread.sleep(15)
        }
    }

    private fun settle() = repeat(25) {
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(120))
        Thread.sleep(12)
    }

    private fun views(v: View): Sequence<View> = sequence {
        if (v.visibility != View.VISIBLE) return@sequence
        yield(v)
        if (v is ViewGroup) for (i in 0 until v.childCount) yieldAll(views(v.getChildAt(i)))
    }

    private fun root(a: Activity): View = ShadowDialog.getLatestDialog()?.takeIf { it.isShowing }?.window?.decorView ?: a.window.decorView

    /** I nomi si scrivono in italiano: qui diventano quelli della lingua in prova. */
    private fun tap(a: Activity, italian: String) {
        val name = t(italian)
        val v = views(root(a)).firstOrNull { v ->
            v.hasOnClickListeners() && (v.contentDescription?.toString() == name || (v as? TextView)?.text?.toString() == name ||
                (v is ViewGroup && v.contentDescription == null && views(v).any { (it as? TextView)?.text?.toString() == name }))
        }
        assertNotNull("Manca «$name»", v)
        v!!.performClick()
        settle()
    }

    private fun shot(a: Activity, name: String) {
        settle()
        val dir = System.getProperty("shots") ?: return
        val w = a.window.decorView
        val b = Bitmap.createBitmap(w.width, w.height, Bitmap.Config.ARGB_8888)
        val c = Canvas(b)
        // Le pagine si chiedono al primo disegno: il secondo le trova pronte.
        w.draw(c)
        settle()
        w.draw(c)
        ShadowDialog.getLatestDialog()?.takeIf { it.isShowing }?.window?.decorView?.let { d ->
            c.drawColor(0x73000000)
            val wide = d.width < w.width
            c.translate(if (wide) (w.width - d.width) / 2f else 0f, if (wide) (w.height - d.height) / 2f else (w.height - d.height).toFloat())
            d.draw(c)
        }
        File(dir).mkdirs()
        File(dir, "$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    /** Ogni comando deve essere abbastanza grande e avere un nome per chi usa TalkBack. */
    private fun accessible(a: Activity) {
        val d = a.resources.displayMetrics.density
        val bad = views(root(a)).filter { it.isClickable && it.width > 0 && it !is PageView && (it.hasOnClickListeners() || it is EditText) }.mapNotNull { v ->
            val said = v.contentDescription ?: (v as? TextView)?.let { it.text.ifEmpty { it.hint } }
                ?: (v as? ViewGroup)?.let { g -> views(g).mapNotNull { (it as? TextView)?.text }.firstOrNull { it.isNotEmpty() } }
            val labeled = v.id != View.NO_ID && views(root(a)).any { it.labelFor == v.id }
            when {
                said.isNullOrEmpty() && !labeled -> "senza nome: $v"
                v is TextView && v.layout != null && v.layout.height > v.height - v.compoundPaddingTop - v.compoundPaddingBottom + 1 && v !is EditText -> "testo tagliato: $said"
                v.height < 48 * d - 1 || v.width < 48 * d - 1 -> "troppo piccolo: $said ${v.width / d}x${v.height / d}"
                else -> null
            }
        }.toList() + leftovers(a)
        assertTrue(bad.joinToString("\n"), bad.isEmpty())
    }

    /** In un'altra lingua nessun testo deve restare in italiano. */
    private fun leftovers(a: Activity): List<String> {
        if (Lang.code == "it") return emptyList()
        val italian = app.assets.open("lingue/${Lang.code}.tsv").bufferedReader().readLines().map { it.split('\t') }.filter { it.size == 2 && it[0] != it[1] }.map { it[0] }.toSet()
        val known = app.assets.open("lingue/${Lang.code}.tsv").bufferedReader().readLines().map { it.substringAfter('\t') }.toSet()
        return views(root(a)).flatMap { v -> sequenceOf(v.contentDescription?.toString(), (v as? TextView)?.text?.toString(), (v as? TextView)?.hint?.toString()) }
            .filterNotNull().filter { it in italian && it !in known }.map { "rimasto in italiano: $it" }.distinct().toList()
    }

    private fun speak(language: String) {
        System.setProperty("pergamena.lingua", language)
        Lang.use(app)
    }

    @org.junit.After
    fun italian() = speak("it")

    /** Tutte le schermate e le finestre in ogni lingua, su un telefono stretto con i caratteri grandi: è lì che i testi lunghi si rompono. */
    private fun everywhere(language: String) {
        speak(language)
        assertEquals(language, Lang.code)
        home("inizio-$language")
        tour(language)
        dialogs(language)
    }

    @Test @Config(qualifiers = "w360dp-h640dp-port-xhdpi", fontScale = 1.3f) fun inglese() = everywhere("en")
    @Test @Config(qualifiers = "w360dp-h640dp-port-xhdpi", fontScale = 1.3f) fun francese() = everywhere("fr")
    @Test @Config(qualifiers = "w360dp-h640dp-port-xhdpi", fontScale = 1.3f) fun tedesco() = everywhere("de")
    @Test @Config(qualifiers = "w360dp-h640dp-port-xhdpi", fontScale = 1.3f) fun spagnolo() = everywhere("es")
    @Test @Config(qualifiers = "w360dp-h640dp-port-xhdpi", fontScale = 1.3f) fun portoghese() = everywhere("pt")

    @Test @Config(qualifiers = "fr-rCA-w411dp-h891dp-port-xhdpi") fun segueIlTelefono() {
        System.clearProperty("pergamena.lingua")
        Lang.use(app)
        assertEquals("fr", Lang.code)
        val a = Robolectric.buildActivity(HomeActivity::class.java).setup().get()
        assertTrue(views(a.window.decorView).any { (it as? TextView)?.text?.toString() == "Ouvrir un document" })
    }

    @Test @Config(qualifiers = "ja-w411dp-h891dp-port-xhdpi") fun linguaSconosciutaInInglese() {
        System.clearProperty("pergamena.lingua")
        Lang.use(app)
        assertEquals("en", Lang.code)
    }

    /** Il riconoscimento del testo propone la lingua dell'interfaccia quando c'è, e ricorda l'ultima scelta. */
    @Test fun linguaDelRiconoscimento() {
        fun fake(code: String) = Tesseract.EXTRA.first { it.code == code }.let { l ->
            java.io.RandomAccessFile(java.io.File(Tesseract.dataDir(app), "$code.traineddata"), "rw").use { it.setLength(l.size.toLong()) }
        }
        assertEquals("ita+eng", Tesseract.preferred(app))
        assertNull(Tesseract.toDownload(app))
        speak("en")
        assertEquals("eng", Tesseract.preferred(app))
        speak("de")
        assertEquals("ita+eng", Tesseract.preferred(app))
        assertEquals("deu", Tesseract.toDownload(app)?.code)
        fake("deu")
        assertEquals("deu", Tesseract.preferred(app))
        assertNull(Tesseract.toDownload(app))
        Tesseract.remember(app, "eng")
        assertEquals("eng", Tesseract.preferred(app))
        Tesseract.remember(app, "fra")
        assertEquals("deu", Tesseract.preferred(app))
    }

    /** Un'immagine aperta da fuori (anche WebP, che MuPDF non legge) diventa un PDF di una pagina su cui si può lavorare. */
    @Test fun apreLeImmagini() {
        val b = Bitmap.createBitmap(600, 800, Bitmap.Config.ARGB_8888).apply { eraseColor(0xfff2a600.toInt()) }
        for ((ext, format) in listOf("png" to Bitmap.CompressFormat.PNG, "jpg" to Bitmap.CompressFormat.JPEG, "webp" to Bitmap.CompressFormat.WEBP_LOSSY)) {
            val f = File(app.cacheDir, "foto.$ext").also { o -> o.outputStream().use { b.compress(format, 90, it) } }
            assertTrue(ext, Photos.isPicture(f))
            val c = reader(f)
            val a = c.get()
            assertEquals(ext, 1, a.state.sizes.size)
            assertTrue(ext, a.state.editable)
            assertTrue(ext, views(a.window.decorView).any { (it as? TextView)?.text?.toString() == "foto.pdf" })
            c.pause().stop().destroy()
        }
        assertFalse(Photos.isPicture(file))
    }

    @Test fun intervalloDiPagine() {
        val c = reader()
        val a = c.get()
        tap(a, "Tutti gli strumenti")
        tap(a, "Filigrana")
        tap(a, "Da… a…")
        val fields = views(root(a)).filterIsInstance<EditText>().filter { it.contentDescription?.startsWith("Dalla pagina") == true || it.contentDescription?.startsWith("Alla pagina") == true }.toList()
        assertEquals(listOf("1", "6"), fields.map { it.text.toString() })
        accessible(a)
        tap(a, "Alla pagina, meno")
        assertEquals("5", fields[1].text.toString())
        // Un numero fuori misura o un campo svuotato non sono errori: tornano dentro i limiti.
        fields[0].setText("99")
        fields[0].setText("")
        fields[0].setText("2")
        shot(a, "finestra-intervallo")
        tap(a, "Aggiungi")
        until("filigrana") { a.state.dirty }
        tap(a, "Tutti gli strumenti")
        tap(a, "Filigrana")
        tap(a, "Elenco")
        // L'elenco lasciato vuoto vale per tutte.
        tap(a, "Aggiungi")
        assertTrue(views(root(a)).none { (it as? TextView)?.text?.toString()?.startsWith("Scrivi numeri") == true })
        c.pause().stop().destroy()
    }

    @Test fun ogniTestoHaLaSuaTraduzione() {
        val dir = File(System.getProperty("sorgenti") ?: "src/main/kotlin")
        val keys = dir.walkTopDown().filter { it.extension == "kt" }.flatMap { f -> Regex("(?<![A-Za-z_])[tk]\\(\"((?:[^\"\\\\]|\\\\.)*)\"").findAll(f.readText()).map { it.groupValues[1] } }.toSet()
        assertTrue("${keys.size} testi", keys.size > 900)
        val bad = ArrayList<String>()
        for ((code, _) in Lang.ALL.drop(1)) {
            val table = app.assets.open("lingue/$code.tsv").bufferedReader().readLines().filter { it.isNotEmpty() }.associate { it.substringBefore('\t') to it.substringAfter('\t') }
            for (k in keys) {
                val v = table[k]
                if (v.isNullOrBlank()) bad += "$code manca: $k"
                else if (Regex("\\{\\d}").findAll(k).map { it.value }.sorted().toList() != Regex("\\{\\d}").findAll(v).map { it.value }.sorted().toList()) bad += "$code valori diversi: $k"
            }
            (table.keys - keys).forEach { bad += "$code di troppo: $it" }
        }
        assertTrue(bad.take(40).joinToString("\n"), bad.isEmpty())
    }

    private fun reader(f: File = file, action: String? = null): ActivityController<ReaderActivity> {
        val i = Intent(Intent.ACTION_VIEW, Uri.parse("content://scaffale${f.path}")).putExtra(ReaderActivity.ACTION, action)
        val c = Robolectric.buildActivity(ReaderActivity::class.java, i).setup()
        until("apertura") { c.get().state.sizes.isNotEmpty() || ShadowDialog.getLatestDialog()?.isShowing == true }
        settle()
        return c
    }

    private fun page(a: Activity) = views(a.window.decorView).filterIsInstance<PageView>().first()

    private fun drag(v: PageView, points: List<Pair<Float, Float>>) {
        val t = android.os.SystemClock.uptimeMillis()
        points.forEachIndexed { i, (x, y) ->
            val action = if (i == 0) MotionEvent.ACTION_DOWN else if (i == points.size - 1) MotionEvent.ACTION_UP else MotionEvent.ACTION_MOVE
            val e = MotionEvent.obtain(t, t + i * 16, action, x, y, 0)
            v.dispatchTouchEvent(e)
            e.recycle()
        }
        settle()
    }

    // ---- prove

    private fun home(name: String) {
        val p = Prefs(app)
        p.addRecent(Recent("content://x/1", "Contratto di affitto.pdf", 3, 12))
        p.addRecent(Recent("content://x/2", "Il giardino in città.pdf", 0, 6))
        val d = File(Files.draftDir(app), "b.pdf").apply { writeText("x") }
        p.addDraft(Draft(d.path, "Relazione.pdf", "", 2))
        val a = Robolectric.buildActivity(HomeActivity::class.java).setup().get()
        shot(a, name)
        accessible(a)
        tap(a, "Impostazioni")
        accessible(a)
        ShadowDialog.getLatestDialog().dismiss()
    }

    @Test fun inizioTelefono() = home("inizio-telefono")

    @Test @Config(qualifiers = TABLET) fun inizioTablet() = home("inizio-tablet")

    @Test @Config(qualifiers = "w411dp-h891dp-port-night-xhdpi") fun inizioScuro() = home("inizio-telefono-scuro")

    private fun tour(suffix: String) {
        val c = reader()
        val a = c.get()
        shot(a, "lettore-$suffix")
        accessible(a)
        tap(a, "Tutti gli strumenti")
        shot(a, "strumenti-$suffix")
        accessible(a)
        tap(a, "Organizza le pagine")
        settle()
        tap(a, "Seleziona tutte o nessuna")
        shot(a, "organizza-$suffix")
        accessible(a)
        tap(a, "Ruota")
        until("rotazione") { a.state.dirty }
        assertTrue(a.state.sizes[0].first > a.state.sizes[0].second)
        tap(a, "Annulla l'ultima modifica")
        until("annullamento") { a.state.sizes[0].first < a.state.sizes[0].second }
        tap(a, "Torna al documento")
        tap(a, "Lettura facile")
        shot(a, "lettura-$suffix")
        accessible(a)
        tap(a, "Torna al documento")
        for ((name, shown) in listOf("Annota" to "annota", "Modifica testo e immagini" to "modifica", "Compila e firma" to "firma")) {
            tap(a, name)
            shot(a, "$shown-$suffix")
            accessible(a)
        }
        c.pause().stop().destroy()
    }

    @Test fun giroTelefono() = tour("telefono")

    @Test @Config(qualifiers = TABLET) fun giroTablet() = tour("tablet")

    @Test @Config(qualifiers = "w800dp-h1280dp-port-night-mdpi") fun giroTabletScuro() = tour("tablet-scuro")

    @Test @Config(qualifiers = "w411dp-h891dp-port-night-xhdpi", fontScale = 1.6f) fun giroCaratteriGrandi() {
        home("inizio-grande")
        tour("grande")
    }

    @Test @Config(qualifiers = "w360dp-h640dp-port-xhdpi") fun giroTelefonoPiccolo() = tour("piccolo")

    /** WCAG 2.2: 4,5 a 1 per i testi, 3 a 1 per i bordi dei controlli e per ciò che indica dove si è. */
    @Test fun contrasto() {
        fun light(c: Int): Double {
            fun f(v: Int) = (v / 255.0).let { if (it <= .04045) it / 12.92 else Math.pow((it + .055) / 1.055, 2.4) }
            return .2126 * f(c shr 16 and 255) + .7152 * f(c shr 8 and 255) + .0722 * f(c and 255)
        }
        fun ratio(a: Int, b: Int) = listOf(light(a), light(b)).sorted().let { (x, y) -> (y + .05) / (x + .05) }
        val bad = ArrayList<String>()
        for (p in Palette.ALL) {
            fun check(what: String, a: Int, b: Int, least: Double) { if (ratio(a, b) < least) bad += "${p.key} $what %.2f".format(ratio(a, b)) }
            for ((n, back) in listOf("superficie" to p.surface, "rilievo" to p.raised, "sfondo" to p.bg)) {
                for ((w, c) in listOf("testo" to p.text, "secondario" to p.muted, "accento" to p.accent, "ok" to p.ok, "attenzione" to p.warn, "errore" to p.bad)) check("$w su $n", c, back, 4.5)
                check("bordo su $n", p.control, back, 3.0)
                check("fuoco su $n", p.focus, back, 3.0)
            }
            check("pulsante", p.onFill, p.fill, 4.5)
            check("scelta", p.accent, p.tint, 4.5)
            for (h in Hue.entries) check("icona $h", p.ink(h), p.back(h), 4.5)
        }
        assertTrue(bad.joinToString("\n"), bad.isEmpty())
    }

    // ---- l'editor

    private fun paint(v: PageView) {
        v.draw(Canvas(Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)))
        until("pagina") { v.info(0) != null }
    }

    private fun words(a: ReaderActivity, page: Int = 0): String {
        var out: String? = null
        a.worker.run(Worker.EDIT, { a.engine!!.paragraphs(page).joinToString(" ") { it.text } }) { out = it.getOrThrow() }
        until("testo") { out != null }
        return out!!
    }

    @Test fun riscriveUnTesto() {
        assumeTrue(System.getProperty("demo") != null)
        val c = reader()
        val a = c.get()
        paint(page(a))
        tap(a, "Modifica testo e immagini")
        val p = page(a).info(0)!!.paragraphs[2]
        a.onEdit(0, p.box.x0 + 20, p.box.y0 + 5)
        until("barra") { a.dock is TextDock }
        val before = a.state.version
        val f = (a.dock as TextDock).field
        shot(a, "editor-testo")
        accessible(a)
        f.setText("Un testo tutto nuovo, scritto col dito sul telefono.")
        until("anteprima") { a.state.version > before }
        settle()
        assertTrue(words(a).contains("scritto col dito"))
        assertFalse("il paragrafo si riscrive per intero", words(a).contains("menta, che temono"))
        tap(a, "Grassetto")
        tap(a, "Rosso")
        tap(a, "Carattere più grande")
        tap(a, "Sposta in giù")
        shot(a, "editor-anteprima")
        tap(a, "Fatto")
        assertTrue(a.dock == null)
        assertTrue(words(a).contains("scritto col dito"))
        // Tutto ciò che si è cambiato in una volta si annulla in una volta.
        tap(a, "Annulla l'ultima modifica")
        until("annullamento") { !a.state.canUndo }
        assertFalse(words(a).contains("scritto col dito"))
        // E rinunciare lascia tutto com'era.
        a.onEdit(0, p.box.x0 + 20, p.box.y0 + 5)
        until("barra") { a.dock is TextDock }
        (a.dock as TextDock).field.setText("Da buttare")
        until("anteprima") { a.state.canUndo }
        tap(a, "Annulla e chiudi")
        until("rinuncia") { !a.state.canUndo }
        assertFalse(words(a).contains("Da buttare"))
        c.pause().stop().destroy()
    }

    @Test fun scriveESpostaImmagini() {
        val c = reader()
        val a = c.get()
        paint(page(a))
        tap(a, "Modifica testo e immagini")
        tap(a, "Aggiungi testo")
        a.onPlace(0, 120f, 700f)
        until("barra") { a.dock is TextDock }
        (a.dock as TextDock).field.setText("Aggiunto a mano")
        until("anteprima") { page(a).target != null }
        tap(a, "Fatto")
        assertTrue(words(a).contains("Aggiunto a mano"))
        val b = Bitmap.createBitmap(300, 200, Bitmap.Config.ARGB_8888).apply { eraseColor(0xff2e7d32.toInt()) }
        val img = File(app.cacheDir, "foto.png").apply { outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }
        tap(a, "Aggiungi un'immagine")
        val asked = shadowOf(a).nextStartedActivityForResult
        shadowOf(a).receiveResult(asked.intent, Activity.RESULT_OK, Intent().setData(Uri.parse("content://scaffale${img.path}")))
        until("immagine") { a.dock is PictureDock }
        settle()
        val was = page(a).target!!.box
        tap(a, "Ingrandisci")
        tap(a, "Sposta a destra")
        until("ingrandita") { page(a).target?.box?.let { it.width > was.width + 1 } == true }
        shot(a, "editor-immagine")
        accessible(a)
        tap(a, "Fatto")
        tap(a, "Salva")
        until("salvataggio") { !a.state.dirty }
        Engine.open(file).use { assertTrue(it.pictures(0).any { p -> p.box.width > was.width + 1 }) }
        c.pause().stop().destroy()
    }

    @Test fun gommaECancella() {
        val c = reader()
        val a = c.get()
        a.change({ it.ink(0, listOf(listOf(100f to 100f, 200f to 100f), listOf(100f to 160f, 200f to 160f)), 0xffc62828.toInt(), 2f) }) { }
        until("tratti") { a.state.dirty }
        paint(page(a))
        tap(a, "Annota")
        tap(a, "Gomma")
        a.onErase(0, 150f, 130f)
        settle()
        assertEquals(1, a.state.version)
        a.onErase(0, 150f, 101f)
        until("gomma") { a.state.version == 2 }
        a.onErase(0, 150f, 160f)
        until("gomma") { a.state.version == 3 }
        c.pause().stop().destroy()
    }

    // ---- compilare e firmare

    @Test fun firmaColDito() {
        val c = reader()
        val a = c.get()
        paint(page(a))
        tap(a, "Compila e firma")
        tap(a, "Metti la tua firma a mano")
        val pad = views(root(a)).filterIsInstance<SignPad>().first()
        val t = android.os.SystemClock.uptimeMillis()
        for (k in 0..60) {
            val x = 60f + k * 9
            val y = pad.height * .5f + (Math.sin(k / 4.0) * pad.height * .25f).toFloat()
            val e = MotionEvent.obtain(t, t + k * 12, if (k == 0) MotionEvent.ACTION_DOWN else if (k == 60) MotionEvent.ACTION_UP else MotionEvent.ACTION_MOVE, x, y, 0)
            pad.dispatchTouchEvent(e)
            e.recycle()
        }
        shot(a, "firma-foglietto")
        accessible(a)
        tap(a, "Usa la firma")
        a.onPlace(0, 300f, 600f)
        until("firma messa") { page(a).note != null }
        tap(a, "Segno di spunta")
        a.onPlace(0, 100f, 600f)
        until("spunta") { a.state.version >= 2 }
        tap(a, "Metti la data di oggi")
        a.onPlace(0, 100f, 640f)
        until("data") { a.state.version >= 3 }
        tap(a, "Metti un timbro")
        shot(a, "timbri")
        accessible(a)
        tap(a, "APPROVATO")
        a.onPlace(0, 300f, 700f)
        until("timbro") { a.state.version >= 4 }
        shot(a, "firma-messa")
        tap(a, "Metti la tua firma a mano")
        shot(a, "firme-pronte")
        accessible(a)
        assertEquals(1, Prefs(app).signatures.size)
        c.pause().stop().destroy()
    }

    @Test fun firmaDigitale() {
        val c = reader()
        val a = c.get()
        paint(page(a))
        val p12 = File(app.cacheDir, "prova.p12").apply { writeBytes(Certificates.p12("segreta")) }
        a.signDigitally()
        settle()
        shot(a, "digitale-avviso")
        tap(a, "Scegli il certificato")
        val asked = shadowOf(a).nextStartedActivityForResult
        shadowOf(a).receiveResult(asked.intent, Activity.RESULT_OK, Intent().setData(Uri.parse("content://scaffale${p12.path}")))
        until("password") { ShadowDialog.getLatestDialog()?.isShowing == true }
        views(root(a)).filterIsInstance<EditText>().first().setText("sbagliata")
        tap(a, "Continua")
        until("seconda richiesta") { views(root(a)).any { (it as? TextView)?.text?.startsWith("La password non") == true } }
        views(root(a)).filterIsInstance<EditText>().first().setText("segreta")
        tap(a, "Continua")
        until("opzioni") { views(root(a)).any { (it as? TextView)?.text?.toString() == "Motivo, se vuoi" } }
        shot(a, "digitale-opzioni")
        accessible(a)
        tap(a, "Continua")
        until("riquadro") { a.dock is FrameDock }
        shot(a, "digitale-posto")
        accessible(a)
        tap(a, "Firma")
        until("firmato", 30) { a.state.signatures == 1 }
        assertTrue(a.state.dirty)
        tap(a, "Più tardi")
        tap(a, "Salva")
        until("salvataggio") { !a.state.dirty }
        val r = Verifier(null).verify(file, null as String?)
        assertEquals(1, r.size)
        assertEquals(State.OK, r[0].checks.first { it.code == "integrita" }.state)
        shot(a, "digitale-fatta")
        c.pause().stop().destroy()
    }

    @Test fun apreUnP7m() {
        val dir = File(javaClass.getResource("/firme/attesi.json")!!.toURI()).parentFile!!
        val f = File(app.cacheDir, "contratto.pdf.p7m")
        f.writeBytes(Certificates.envelope(file.readBytes()))
        assertTrue(dir.isDirectory)
        val c = reader(f, "signatures")
        val a = c.get()
        assertEquals("contratto.pdf", a.name)
        assertFalse(a.state.dirty)
        until("firme", 60) { views(root(a)).any { (it as? TextView)?.text?.toString() == "Tutti i controlli" } }
        shot(a, "p7m")
        accessible(a)
        c.pause().stop().destroy()
    }

    // ---- scansione

    @Test fun scansione() {
        val c = Robolectric.buildActivity(ScanActivity::class.java).setup()
        val a = c.get()
        val asked = shadowOf(a).nextStartedActivityForResult
        assertEquals(android.provider.MediaStore.ACTION_IMAGE_CAPTURE, asked.intent.action)
        val out = asked.intent.clipData!!.getItemAt(0).uri
        File(File(app.cacheDir, "foto"), out.lastPathSegment!!).outputStream().use { sheetPhoto().compress(Bitmap.CompressFormat.JPEG, 90, it) }
        shadowOf(a).receiveResult(asked.intent, Activity.RESULT_OK, null)
        until("bordi", 30) { views(a.window.decorView).any { it is Corners } }
        shot(a, "scansione-bordi")
        accessible(a)
        tap(a, "Va bene così")
        until("foglio", 30) { views(a.window.decorView).any { it.contentDescription == "Foglio 1, Documento" } }
        shot(a, "scansione-foglio")
        accessible(a)
        tap(a, "Crea il PDF")
        accessible(a)
        tap(a, "Crea")
        var next: Intent? = null
        until("pdf", 30) { shadowOf(a).nextStartedActivity?.also { next = it } != null }
        Engine.open(File(next!!.getStringExtra(ReaderActivity.PATH)!!)).use { assertEquals(1, it.pageCount) }
        c.pause().stop().destroy()
    }

    /** Più fogli: si passa dall'uno all'altro strisciando, con le frecce ai lati, con i tasti e con le azioni di TalkBack. */
    @Test fun scansioneDiPiuFogli() {
        val c = Robolectric.buildActivity(ScanActivity::class.java).setup()
        val a = c.get()
        fun title(s: String) = views(a.window.decorView).any { (it as? TextView)?.text?.toString() == s }
        fun sheet() = views(a.window.decorView).filterIsInstance<SheetView>().firstOrNull()
        repeat(3) { n ->
            if (n > 0) tap(a, "Fotografa un altro foglio")
            val asked = shadowOf(a).nextStartedActivityForResult
            File(File(app.cacheDir, "foto"), asked.intent.clipData!!.getItemAt(0).uri.lastPathSegment!!).outputStream().use { sheetPhoto().compress(Bitmap.CompressFormat.JPEG, 90, it) }
            shadowOf(a).receiveResult(asked.intent, Activity.RESULT_OK, null)
            until("bordi $n", 30) { views(a.window.decorView).any { it is Corners } }
            tap(a, "Va bene così")
            until("foglio $n", 30) { sheet() != null }
        }
        assertTrue(title("Foglio 3 di 3"))
        assertEquals("Foglio 3 di 3, Documento", sheet()!!.contentDescription)
        shot(a, "scansione-fogli")
        accessible(a)
        fun swipe(from: Float, to: Float) {
            val v = sheet()!!
            val t0 = android.os.SystemClock.uptimeMillis()
            fun send(action: Int, k: Float, dt: Long) = v.dispatchTouchEvent(android.view.MotionEvent.obtain(t0, t0 + dt, action, v.width * k, v.height / 2f, 0))
            send(android.view.MotionEvent.ACTION_DOWN, from, 0)
            for (i in 1..8) send(android.view.MotionEvent.ACTION_MOVE, from + (to - from) * i / 8, i * 40L)
            send(android.view.MotionEvent.ACTION_UP, to, 400)
        }
        // Dal terzo verso destra si torna al secondo; oltre l'ultimo non succede nulla.
        swipe(.2f, .8f)
        until("secondo", 20) { title("Foglio 2 di 3") && sheet() != null }
        swipe(.8f, .2f)
        until("terzo", 20) { title("Foglio 3 di 3") && sheet() != null }
        swipe(.8f, .2f)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600))
        assertTrue(title("Foglio 3 di 3"))
        // Un movimento breve non cambia foglio.
        swipe(.5f, .6f)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600))
        assertTrue(title("Foglio 3 di 3"))
        tap(a, "Foglio precedente")
        until("freccia", 20) { title("Foglio 2 di 3") && sheet() != null }
        assertTrue(sheet()!!.performAccessibilityAction(R.id.precedente, null))
        until("talkback", 20) { title("Foglio 1 di 3") && sheet() != null }
        assertFalse(views(a.window.decorView).first { it.contentDescription == "Foglio precedente" }.isEnabled)
        assertTrue(sheet()!!.onKeyDown(android.view.KeyEvent.KEYCODE_DPAD_RIGHT, android.view.KeyEvent(android.view.KeyEvent.ACTION_DOWN, android.view.KeyEvent.KEYCODE_DPAD_RIGHT)))
        until("tasto", 20) { title("Foglio 2 di 3") && sheet() != null }
        // Ingrandito, il dito sposta il foglio invece di cambiarlo.
        tap(a, "Ingrandisci il foglio")
        assertEquals(1.5f, sheet()!!.zoom, .01f)
        swipe(.8f, .2f)
        shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(600))
        assertTrue(title("Foglio 2 di 3"))
        tap(a, "Riduci il foglio")
        assertEquals(1f, sheet()!!.zoom, .01f)
        c.pause().stop().destroy()
    }

    private fun sheetPhoto(): Bitmap {
        val b = Bitmap.createBitmap(1200, 1600, Bitmap.Config.ARGB_8888).apply { eraseColor(0xff5d4037.toInt()) }
        val k = Canvas(b)
        val p = android.graphics.Paint(3).apply { color = 0xfff4f1ea.toInt() }
        k.rotate(4f, 600f, 800f)
        k.drawRect(180f, 200f, 1020f, 1400f, p)
        p.color = 0xff222222.toInt()
        p.textSize = 44f
        for (i in 0 until 14) k.drawText("Riga numero ${i + 1} del foglio di prova", 240f, 320f + i * 72, p)
        return b
    }

    // ---- finestre degli strumenti

    private fun dialogs(suffix: String) {
        val c = reader()
        val a = c.get()
        for ((name, shown) in listOf("Ritaglia i margini" to "ritaglia", "Filigrana" to "filigrana", "Numeri di pagina" to "numeri", "Dividi il documento" to "dividi",
            "Pagine come immagini" to "immagini", "Copia più leggera" to "leggera", "Proprietà" to "proprieta", "Impostazioni" to "impostazioni", "Metti una password" to "password-nuova")) {
            tap(a, "Tutti gli strumenti")
            tap(a, name)
            shot(a, "finestra-$shown-$suffix")
            accessible(a)
            ShadowDialog.getLatestDialog().dismiss()
            settle()
        }
        tap(a, "Tutti gli strumenti")
        tap(a, "Numeri di pagina")
        tap(a, "Aggiungi")
        until("numeri") { a.state.dirty }
        a.panel(SidePanel.Tab.INDEX)
        settle()
        shot(a, "indice-$suffix")
        accessible(a)
        c.pause().stop().destroy()
    }

    @Test fun finestreTelefono() = dialogs("telefono")

    @Test @Config(qualifiers = TABLET) fun finestreTablet() = dialogs("tablet")

    @Test @Config(qualifiers = PHONE, fontScale = 1.6f) fun finestreGrandi() = dialogs("grande")

    @Test fun disegnaSalvaERiapre() {
        val c = reader()
        val a = c.get()
        tap(a, "Annota")
        tap(a, "Disegna a mano libera")
        val v = page(a)
        drag(v, (0..20).map { 200f + it * 12 to 700f + (it % 5) * 20 })
        until("tratto") { a.state.dirty }
        tap(a, "Rettangolo")
        drag(v, listOf(150f to 300f, 250f to 380f, 420f to 460f))
        until("rettangolo") { a.state.version >= 2 }
        shot(a, "disegno")
        tap(a, "Salva")
        until("salvataggio") { !a.state.dirty }
        Engine.open(file).use { assertEquals(2, it.notes(0).size) }
        c.pause().stop().destroy()
    }

    @Test fun bozzaSeLAppSiChiude() {
        val c = reader()
        val a = c.get()
        a.change({ it.rotate(listOf(0), 90) }) { }
        until("modifica") { a.state.dirty }
        c.pause().stop()
        until("bozza") { Prefs(app).drafts().isNotEmpty() }
        val d = Prefs(app).drafts().single()
        Engine.open(File(d.file)).use { assertTrue(it.size(0).first > it.size(0).second) }
        Engine.open(file).use { assertTrue(it.size(0).first < it.size(0).second) }
        c.destroy()
    }

    @Test fun cerca() {
        val c = reader()
        val a = c.get()
        tap(a, "Cerca nel testo")
        views(a.window.decorView).filterIsInstance<EditText>().first().setText(if (System.getProperty("demo") != null) "terriccio" else "segreto")
        val v = page(a)
        until("ricerca") { v.hits.size >= 6 }
        assertEquals(0, v.currentHit)
        shot(a, "cerca")
        c.pause().stop().destroy()
    }

    @Test fun ogniParagrafoSiLeggeConTalkBack() {
        val c = reader()
        val v = page(c.get())
        v.draw(Canvas(Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)))
        until("testo") { v.info(0) != null }
        val p = v.accessibilityNodeProvider
        val host = p.createAccessibilityNodeInfo(-1)!!
        assertTrue(host.childCount > 3)
        assertEquals("Pagina 1 di 6", p.createAccessibilityNodeInfo(0)!!.text.toString())
        assertTrue(p.createAccessibilityNodeInfo(1)!!.text.isNotEmpty())
        assertTrue(p.performAction(1, android.view.accessibility.AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS, null))
        assertTrue(p.createAccessibilityNodeInfo(1)!!.isAccessibilityFocused)
        c.pause().stop().destroy()
    }

    @Test fun password() {
        val f = File(app.cacheDir, "chiuso.pdf")
        Engine.open(file).use { it.saveProtected(f, "apriti", "altro", true, true, true) }
        val c = reader(f)
        val a = c.get()
        shot(a, "password")
        views(root(a)).filterIsInstance<EditText>().first().setText("sbagliata")
        tap(a, "Apri")
        until("seconda richiesta") { ShadowDialog.getLatestDialog().isShowing }
        views(root(a)).filterIsInstance<EditText>().first().setText("apriti")
        tap(a, "Apri")
        until("apertura") { a.state.sizes.size == 6 }
        c.pause().stop().destroy()
    }

    @Test fun compilaUnModulo() {
        val f = Samples.form(File(app.cacheDir, "modulo.pdf"))
        val c = reader(f)
        val a = c.get()
        val v = page(a)
        v.draw(Canvas(Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)))
        until("campi") { v.info(0)?.fields?.size == 2 }
        a.onField(v.info(0)!!.fields[0])
        settle()
        views(root(a)).filterIsInstance<EditText>().first().setText("Ada Prova")
        tap(a, "Scrivi")
        until("scrittura") { a.state.dirty }
        tap(a, "Salva")
        until("salvataggio") { !a.state.dirty }
        Engine.open(f).use { assertEquals("Ada Prova", it.fields(0)[0].value) }
        c.pause().stop().destroy()
    }

    @Test fun immaginiInPdf() {
        val b = Bitmap.createBitmap(80, 40, Bitmap.Config.ARGB_8888).apply { eraseColor(0xff3366cc.toInt()) }
        val img = File(app.cacheDir, "foto.png").apply { outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }
        val c = Robolectric.buildActivity(HomeActivity::class.java).setup()
        val a = c.get()
        tap(a, "Unisci PDF e immagini")
        val asked = shadowOf(a).nextStartedActivityForResult
        val both = android.content.ClipData.newRawUri("", Uri.parse("content://scaffale${file.path}"))
        both.addItem(android.content.ClipData.Item(Uri.parse("content://scaffale${img.path}")))
        shadowOf(a).receiveResult(asked.intent, Activity.RESULT_OK, Intent().apply { clipData = both })
        until("elenco") { ShadowDialog.getLatestDialog()?.isShowing == true }
        shot(a, "unisci")
        accessible(a)
        tap(a, "Unisci")
        var next: Intent? = null
        until("unione") { shadowOf(a).nextStartedActivity?.also { next = it } != null }
        Engine.open(File(next!!.getStringExtra(ReaderActivity.PATH)!!)).use {
            assertEquals(7, it.pageCount)
            assertTrue(it.size(6).first > it.size(6).second)
        }
    }

    /** Ogni strumento della schermata iniziale deve portare a un comando che esiste davvero. */
    @Test fun dallaSchermataIniziale() {
        val a = Robolectric.buildActivity(HomeActivity::class.java).setup().get()
        val search = views(root(a)).filterIsInstance<EditText>().first()
        search.setText("filigrana")
        settle()
        assertTrue(views(root(a)).any { (it as? TextView)?.text?.toString() == "Un solo strumento trovato" })
        shot(a, "inizio-ricerca")
        accessible(a)
        search.setText("zzz")
        settle()
        assertTrue(views(root(a)).any { (it as? TextView)?.text?.toString() == "Nessuno strumento con queste parole" })
        search.setText("")
        settle()
        val c = reader()
        val names = c.get().commands().map { it.name }
        for (n in listOf("Annota", "Firma in un .p7m", "Dividi il documento", "Numeri di pagina", "Filigrana", "Più pagine per foglio", "Documento Word",
            "Pagine come immagini", "Copia più leggera", "Confronta con un altro")) assertTrue("Manca il comando $n", n in names)
        c.pause().stop().destroy()
        val d = reader(action = "Filigrana")
        assertTrue(ShadowDialog.getLatestDialog().isShowing)
        assertTrue(views(root(d.get())).any { (it as? TextView)?.text?.toString() == "Filigrana" })
        ShadowDialog.getLatestDialog().dismiss()
        d.pause().stop().destroy()
    }

    @Test fun documentiDUfficio() {
        val f = File(app.cacheDir, "verbale.docx")
        javaClass.getResourceAsStream("/office/verbale.docx")!!.use { i -> f.outputStream().use { i.copyTo(it) } }
        val c = reader(f)
        val a = c.get()
        assertTrue(a.state.sizes.isNotEmpty() && !a.state.editable)
        shot(a, "ufficio-telefono")
        accessible(a)
        tap(a, "Tutti gli strumenti")
        tap(a, "Salva come PDF")
        assertNotNull(shadowOf(a).nextStartedActivityForResult)
        c.pause().stop().destroy()
    }

    @Test fun altreLingue() {
        val c = reader()
        val a = c.get()
        a.ocrLanguages { }
        settle()
        shot(a, "lingue")
        accessible(a)
        assertTrue(views(root(a)).any { (it as? TextView)?.text?.toString() == "Francese" })
        ShadowDialog.getLatestDialog().dismiss()
        tap(a, "Tutti gli strumenti")
        tap(a, "Documento Word")
        shot(a, "word")
        accessible(a)
        tap(a, "Uguale alla pagina")
        ShadowDialog.getLatestDialog().dismiss()
        c.pause().stop().destroy()
    }

    private fun signatures(name: String) {
        val f = File(app.cacheDir, "firmato.pdf")
        javaClass.getResourceAsStream("/firme/")
        val list = File(javaClass.getResource("/firme/attesi.json")!!.toURI()).parentFile!!.listFiles { x -> x.extension == "pdf" }!!.sorted()
        list.first().copyTo(f, true)
        val c = reader(f, "signatures")
        val a = c.get()
        until("verifica", 90) { views(root(a)).any { (it as? TextView)?.text?.toString() == "Tutti i controlli" } }
        tap(a, "Tutti i controlli")
        shot(a, name)
        accessible(a)
        c.pause().stop().destroy()
    }

    @Test fun firmeTelefono() = signatures("firme-telefono")

    @Test @Config(qualifiers = TABLET) fun firmeTablet() = signatures("firme-tablet")

    @Test fun nonSiEntraNeiFileDellApp() {
        val secret = File(app.filesDir, "segreto.pdf")
        file.copyTo(secret)
        val i = Intent(Intent.ACTION_VIEW, Uri.fromFile(secret)).putExtra(ReaderActivity.PATH, secret.path)
        val c = Robolectric.buildActivity(ReaderActivity::class.java, i).setup()
        settle()
        assertTrue(c.get().state.sizes.isEmpty())
        assertFalse(views(c.get().window.decorView).none { (it as? TextView)?.text?.startsWith("Non riesco") == true })
        c.pause().stop().destroy()
    }
}
