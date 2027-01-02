package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.content.Intent
import android.os.SystemClock
import android.view.View
import android.view.ViewGroup
import android.widget.TextView
import androidx.test.platform.app.InstrumentationRegistry
import com.artifex.mupdf.fitz.Buffer
import com.artifex.mupdf.fitz.Font
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.Rect
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.asn1.x509.Extension
import org.bouncycastle.asn1.x509.KeyUsage
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder
import org.bouncycastle.jce.provider.BouncyCastleProvider
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.io.ByteArrayOutputStream
import java.io.File
import java.math.BigInteger
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.time.Instant
import java.util.Date

/**
 * Le prove che hanno senso solo su un Android vero (qui un emulatore): la libreria nativa di MuPDF, i caratteri del sistema,
 * BouncyCastle accanto a quello ridotto di Android, le schermate avviate dal sistema. Il resto è provato sul computer.
 */
class DeviceTest {
    private val inst = InstrumentationRegistry.getInstrumentation()
    private val ctx = inst.targetContext
    private val started = ArrayList<Activity>()

    @After fun close() = started.forEach { a -> inst.runOnMainSync { a.finish() } }

    private fun sample(name: String): File {
        val f = File(File(ctx.cacheDir, "prova-${System.nanoTime()}").apply { mkdirs() }, name)
        javaClass.getResourceAsStream("/office/$name")!!.use { i -> f.outputStream().use { i.copyTo(it) } }
        return f
    }

    private fun pdf(out: File): File {
        val d = PDFDocument()
        val font = d.addSimpleFont(Font("Helvetica"), Font.SIMPLE_ENCODING_LATIN)
        for (p in 1..3) {
            val res = d.newDictionary().apply { put("Font", d.newDictionary().apply { put("F1", font) }) }
            val body = Buffer().apply {
                writeLine("BT /F1 24 Tf 60 760 Td (Pagina $p) Tj ET")
                writeLine("0.9 0.4 0.25 rg 60 560 200 60 re f")
            }
            d.insertPage(-1, d.addPage(Rect(0f, 0f, 595f, 842f), 0, res, body))
        }
        d.save(out.path, "compress")
        d.destroy()
        return out
    }

    private fun views(v: View): List<View> = listOf(v) + ((v as? ViewGroup)?.let { g -> (0 until g.childCount).flatMap { views(g.getChildAt(it)) } } ?: emptyList())

    private fun <T : Activity> start(type: Class<T>, fill: Intent.() -> Unit = {}): T {
        @Suppress("UNCHECKED_CAST")
        val a = inst.startActivitySync(Intent(ctx, type).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK).apply(fill)) as T
        started += a
        inst.waitForIdleSync()
        return a
    }

    private fun until(what: String, seconds: Int = 30, done: () -> Boolean) {
        val end = SystemClock.uptimeMillis() + seconds * 1000
        while (SystemClock.uptimeMillis() < end) {
            var ok = false
            inst.runOnMainSync { ok = done() }
            if (ok) return
            SystemClock.sleep(200)
        }
        throw AssertionError("Non succede: $what")
    }

    private fun coloured(e: Engine, i: Int): Int {
        val (w, h) = e.size(i)
        return e.render(i, 1f, 0, 0, w.toInt(), h.toInt()).count { c ->
            maxOf(c shr 16 and 255, c shr 8 and 255, c and 255) - minOf(c shr 16 and 255, c shr 8 and 255, c and 255) > 90
        }
    }

    @Test fun pdfConLaLibreriaNativa() {
        val f = pdf(File(ctx.cacheDir, "nativo.pdf"))
        Engine.open(f).use { e ->
            assertEquals(3, e.pageCount)
            assertTrue(e.plainText().contains("Pagina 2"))
            assertTrue("il rettangolo colorato si vede", coloured(e, 0) > 5000)
        }
    }

    @Test fun documentiDUfficio() {
        for ((name, word) in listOf("verbale.docx" to "Verbale di assemblea", "verbale.odt" to "Bilancio consuntivo", "spese.xlsx" to "Gennaio", "orto.pptx" to "Progetto orto",
            "verbale.doc" to "Presenti tutti i soci", "spese.xls" to "Seconda scheda", "orto.ppt" to "Riquadro libero", "verbale.rtf" to "Verbale di assemblea")) {
            Engine.open(sample(name)).use { e -> assertTrue("In $name manca «$word»", e.plainText().contains(word)) }
        }
        val f = sample("verbale.odt")
        val out = File(f.parentFile, "verbale.pdf")
        Engine.open(f).use { it.convert(out, "pdf") }
        Engine.open(out).use { assertTrue(it.editable && it.plainText().contains("Nomina del revisore")) }
    }

    @Test fun graficiEFormule() {
        Engine.open(sample("grafici.xlsx")).use { e ->
            assertTrue(e.plainText().contains("Raccolto per mese"))
            assertTrue("i grafici sono disegnati", (0 until e.pageCount).sumOf { coloured(e, it) } > 20000)
        }
        Engine.open(sample("formule.docx")).use { e -> assertTrue(e.plainText(), e.plainText().contains("√")) }
    }

    /** Android ha un suo BouncyCastle ridotto con lo stesso nome: qui si vede che quello dell'app firma e verifica lo stesso. */
    @Test fun firmaEVerifica() {
        val bc = BouncyCastleProvider()
        val k = KeyPairGenerator.getInstance("RSA", bc).apply { initialize(2048) }.generateKeyPair()
        val n = X500Name("CN=Ada Prova,C=IT")
        val now = Instant.now()
        val c = JcaX509v3CertificateBuilder(n, BigInteger.TEN, Date.from(now.minusSeconds(86_400)), Date.from(now.plusSeconds(86_400L * 400)), n, k.public)
            .addExtension(Extension.keyUsage, true, KeyUsage(KeyUsage.digitalSignature or KeyUsage.nonRepudiation))
            .build(JcaContentSignerBuilder("SHA256withRSA").setProvider(bc).build(k.private))
        val store = KeyStore.getInstance("PKCS12", bc).apply { load(null) }
        store.setKeyEntry("io", k.private, "segreta".toCharArray(), arrayOf(JcaX509CertificateConverter().setProvider(bc).getCertificate(c)))
        val p12 = ByteArrayOutputStream().also { store.store(it, "segreta".toCharArray()) }.toByteArray()
        val signer = Signer.load(p12, "segreta")
        assertEquals("Ada Prova", signer.name)
        val plain = pdf(File(ctx.cacheDir, "da-firmare.pdf"))
        val signed = File(ctx.cacheDir, "firmato.pdf")
        signPdf(plain, signed, signer, SignLook(0, Box(300f, 600f, 540f, 670f), "Per accettazione", "Città"))
        val list = ctx.assets.open("TSL-IT.xml").use(TrustList::read)
        val r = Verifier(list).verify(signed, null as String?).single()
        assertEquals(State.OK, r.checks.first { it.code == "integrita" }.state)
        val envelope = Verifier(list).verify(signer.cms(plain.readBytes(), true, now))
        assertTrue(envelope.content!!.contentEquals(plain.readBytes()))
    }

    @Test fun linguaDelDispositivo() {
        Lang.use(ctx)
        val device = ctx.resources.configuration.locales[0].language
        assertEquals(if (Lang.ALL.any { it.first == device }) device else "en", Lang.code)
        val a = start(HomeActivity::class.java)
        until("la schermata iniziale") { views(a.window.decorView).any { (it as? TextView)?.text?.toString() == t("Apri un documento") } }
    }

    /** Le immagini: il sistema deve proporre Pergamena per aprirle e per riceverle in condivisione, e il lettore le apre come PDF. */
    @Test fun immagini() {
        val uri = android.net.Uri.parse("content://esempio/foto.jpg")
        for (i in listOf(Intent(Intent.ACTION_VIEW).setDataAndType(uri, "image/jpeg"), Intent(Intent.ACTION_SEND).setType("image/webp"), Intent(Intent.ACTION_SEND_MULTIPLE).setType("image/png"))) {
            val found = ctx.packageManager.queryIntentActivities(i.setPackage(ctx.packageName), 0)
            assertTrue("${i.action}", found.any { it.activityInfo.name == ReaderActivity::class.java.name })
        }
        val b = android.graphics.Bitmap.createBitmap(600, 800, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xfff2a600.toInt()) }
        for ((ext, format) in listOf("jpg" to android.graphics.Bitmap.CompressFormat.JPEG, "webp" to android.graphics.Bitmap.CompressFormat.WEBP)) {
            val f = File(ctx.cacheDir, "foto.$ext").also { o -> o.outputStream().use { b.compress(format, 90, it) } }
            assertTrue(Photos.isPicture(f))
            val pdf = File(ctx.cacheDir, "foto-$ext.pdf")
            Engine.picture(f, pdf)
            Engine.open(pdf).use { e -> assertTrue(e.editable && e.pageCount == 1 && coloured(e, 0) > 5000) }
        }
    }

    @Test fun lettore() {
        val f = Files.newWorkFile(ctx, "lettore.pdf")
        pdf(f)
        val a = start(ReaderActivity::class.java) { putExtra(ReaderActivity.PATH, f.path).putExtra(ReaderActivity.NAME, "lettore.pdf") }
        until("il documento aperto") { a.state.sizes.size == 3 }
        until("la pagina disegnata") { views(a.window.decorView).any { it is PageView && it.width > 0 } }
    }
}
