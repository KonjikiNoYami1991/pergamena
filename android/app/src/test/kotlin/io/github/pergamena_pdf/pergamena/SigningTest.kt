package io.github.pergamena_pdf.pergamena

import android.graphics.Bitmap
import org.bouncycastle.asn1.ocsp.OCSPObjectIdentifiers
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.asn1.x509.AccessDescription
import org.bouncycastle.asn1.x509.AuthorityInformationAccess
import org.bouncycastle.asn1.x509.BasicConstraints
import org.bouncycastle.asn1.x509.CRLDistPoint
import org.bouncycastle.asn1.x509.CRLReason
import org.bouncycastle.asn1.x509.DistributionPoint
import org.bouncycastle.asn1.x509.DistributionPointName
import org.bouncycastle.asn1.x509.Extension
import org.bouncycastle.asn1.x509.GeneralName
import org.bouncycastle.asn1.x509.GeneralNames
import org.bouncycastle.asn1.x509.KeyUsage
import org.bouncycastle.cert.X509CertificateHolder
import org.bouncycastle.cert.X509v2CRLBuilder
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder
import org.bouncycastle.cert.ocsp.CertificateStatus
import org.bouncycastle.cert.ocsp.OCSPReq
import org.bouncycastle.cert.ocsp.OCSPResp
import org.bouncycastle.cert.ocsp.OCSPRespBuilder
import org.bouncycastle.cert.ocsp.RevokedStatus
import org.bouncycastle.cert.ocsp.jcajce.JcaBasicOCSPRespBuilder
import org.bouncycastle.jce.provider.BouncyCastleProvider
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder
import org.bouncycastle.operator.jcajce.JcaDigestCalculatorProviderBuilder
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.ByteArrayOutputStream
import java.io.File
import java.math.BigInteger
import java.security.KeyPair
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.time.Instant
import java.time.temporal.ChronoUnit
import java.util.Date

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class SigningTest {
    @get:Rule val dir = TemporaryFolder()

    @Before fun setUp() = assumeTrue(Samples.available)

    private val bc = BouncyCastleProvider()
    private val now = Instant.now().truncatedTo(ChronoUnit.SECONDS)
    private fun pair(type: String = "RSA", size: Int = 2048): KeyPair = KeyPairGenerator.getInstance(type, bc).apply { initialize(size) }.generateKeyPair()
    private val caKey = pair()
    private val caName = X500Name("CN=Autorità di prova,O=Prova,C=IT")

    private fun alg(k: KeyPair) = if (k.private.algorithm == "RSA") "SHA256withRSA" else "SHA256withECDSA"

    private fun cert(name: String, k: KeyPair, serial: Long, ca: Boolean = false): X509CertificateHolder {
        val b = JcaX509v3CertificateBuilder(caName, BigInteger.valueOf(serial), Date.from(now.minus(400, ChronoUnit.DAYS)), Date.from(now.plus(400, ChronoUnit.DAYS)),
            if (ca) caName else X500Name("CN=$name,C=IT"), k.public)
        if (ca) {
            b.addExtension(Extension.basicConstraints, true, BasicConstraints(true))
            b.addExtension(Extension.keyUsage, true, KeyUsage(KeyUsage.keyCertSign or KeyUsage.cRLSign or KeyUsage.digitalSignature))
        } else {
            b.addExtension(Extension.keyUsage, true, KeyUsage(KeyUsage.nonRepudiation or KeyUsage.digitalSignature))
            fun uri(s: String) = GeneralName(GeneralName.uniformResourceIdentifier, s)
            b.addExtension(Extension.authorityInfoAccess, false, AuthorityInformationAccess(AccessDescription(OCSPObjectIdentifiers.id_pkix_ocsp, uri("http://prova.example/ocsp"))))
            b.addExtension(Extension.cRLDistributionPoints, false, CRLDistPoint(arrayOf(DistributionPoint(DistributionPointName(GeneralNames(uri("http://prova.example/lista.crl"))), null, null))))
        }
        return b.build(JcaContentSignerBuilder("SHA256withRSA").setProvider(bc).build(caKey.private))
    }

    private val ca = cert("", caKey, 1, true)

    private fun p12(k: KeyPair, c: X509CertificateHolder): ByteArray {
        val s = KeyStore.getInstance("PKCS12", bc).apply { load(null) }
        val conv = JcaX509CertificateConverter().setProvider(bc)
        s.setKeyEntry("io", k.private, "segreta".toCharArray(), arrayOf(conv.getCertificate(c), conv.getCertificate(ca)))
        return ByteArrayOutputStream().also { s.store(it, "segreta".toCharArray()) }.toByteArray()
    }

    private val list = TrustList.read(File(System.getProperty("tsl")).inputStream())

    private fun check(f: File, online: Revocation? = null) = Verifier(list, listOf(ca), online = online).verify(f, null as String?)

    private fun state(r: SignatureReport, code: String) = r.checks.first { it.code == code }.state

    private fun sample() = File(dir.root, "a.pdf").also { Samples.text(it, 3) }

    @Test fun firmaDueVolteEVerifica() {
        for (kind in listOf("RSA" to 2048, "EC" to 256)) {
            val k = pair(kind.first, kind.second)
            val s = Signer.load(p12(k, cert("Ada Firmatària", k, 7)), "segreta")
            assertEquals("Ada Firmatària", s.name)
            assertTrue(s.doubts().isEmpty())
            val one = File(dir.root, "uno.pdf")
            val two = File(dir.root, "due.pdf")
            val drawing = Autograph.from(listOf((0..30).map { floatArrayOf(it * 8f, 60 + 50 * kotlin.math.sin(it / 3.0).toFloat(), it * 12f) }), 6f)
            signPdf(sample(), one, s, SignLook(0, Box(300f, 600f, 540f, 670f), "Per accettazione", "Città", drawing))
            assertTrue(one.readBytes().copyOf(sample().length().toInt()).contentEquals(sample().readBytes()))
            var r = check(one).single()
            assertEquals(State.OK, state(r, "integrita"))
            assertEquals("Per accettazione", r.reason)
            assertFalse(r.checks.joinToString { "${it.name}: ${it.detail}" }, r.state == State.ERROR)
            signPdf(one, two, s, SignLook(1, null))
            val l = check(two)
            assertEquals(2, l.size)
            l.forEach { assertEquals(State.OK, state(it, "integrita")) }
            r = l[0]
            assertFalse(r.checks.joinToString { "${it.name}: ${it.detail}" }, r.state == State.ERROR)
            Engine.open(two).use { e ->
                System.getProperty("shots")?.let { e.savePng(0, 1.5f, File(it, "firmato-${kind.first}.png")) }
                assertEquals(2, e.signatures)
            }
            System.getProperty("shots")?.let { two.copyTo(File(it, "firmato-${kind.first}.pdf"), true) }
        }
    }

    @Test fun bloccaIlDocumento() {
        val k = pair()
        val s = Signer.load(p12(k, cert("Ada", k, 7)), "segreta")
        val one = File(dir.root, "uno.pdf")
        signPdf(sample(), one, s, SignLook(0, null, lock = true))
        assertEquals(State.OK, state(check(one).single(), "integrita"))
        assertThrows(IllegalArgumentException::class.java) { signPdf(one, File(dir.root, "due.pdf"), s, SignLook(0, null)) }
        Engine.open(one).use { e ->
            e.stickyNote(0, 10f, 10f, "x", 0)
            e.save(File(dir.root, "tre.pdf"))
        }
        assertEquals(State.ERROR, check(File(dir.root, "tre.pdf")).single().state)
    }

    @Test fun p7m() {
        val k = pair()
        val s = Signer.load(p12(k, cert("Ada", k, 7)), "segreta")
        val e = Verifier(list, listOf(ca)).verify(s.cms(sample().readBytes(), true, now))
        assertTrue(e.content!!.contentEquals(sample().readBytes()))
        assertEquals(State.OK, state(e.signatures.single(), "integrita"))
        System.getProperty("shots")?.let { File(it, "a.pdf.p7m").writeBytes(s.cms(sample().readBytes(), true, now)) }
    }

    @Test fun certificatiSbagliati() {
        val k = pair()
        val p = p12(k, cert("Ada", k, 7))
        assertThrows(WrongPassword::class.java) { Signer.load(p, "altra") }
        assertThrows(IllegalArgumentException::class.java) { Signer.load("non un certificato".toByteArray(), "x") }
    }

    private fun ocsp(req: ByteArray, revoked: Boolean, by: KeyPair = caKey): ByteArray {
        val q = OCSPReq(req)
        val dc = JcaDigestCalculatorProviderBuilder().setProvider(bc).build()
        val b = JcaBasicOCSPRespBuilder(ca.toKey(), dc.get(org.bouncycastle.cert.ocsp.CertificateID.HASH_SHA1))
        val status: CertificateStatus? = if (revoked) RevokedStatus(Date.from(now.minus(30, ChronoUnit.DAYS)), CRLReason.keyCompromise) else CertificateStatus.GOOD
        b.addResponse(q.requestList[0].certID, status, Date.from(now), Date.from(now.plus(1, ChronoUnit.DAYS)))
        q.getExtension(org.bouncycastle.asn1.ocsp.OCSPObjectIdentifiers.id_pkix_ocsp_nonce)?.let { b.setResponseExtensions(org.bouncycastle.asn1.x509.Extensions(it)) }
        val basic = b.build(JcaContentSignerBuilder("SHA256withRSA").setProvider(bc).build(by.private), arrayOf(ca), Date.from(now))
        return OCSPRespBuilder().build(OCSPResp.SUCCESSFUL, basic).encoded
    }

    private fun X509CertificateHolder.toKey() = JcaX509CertificateConverter().setProvider(bc).getCertificate(this).publicKey

    private fun crl(vararg serials: Long): ByteArray {
        val b = X509v2CRLBuilder(caName, Date.from(now.minus(1, ChronoUnit.HOURS))).setNextUpdate(Date.from(now.plus(1, ChronoUnit.DAYS)))
        serials.forEach { b.addCRLEntry(BigInteger.valueOf(it), Date.from(now.minus(30, ChronoUnit.DAYS)), CRLReason.keyCompromise) }
        return b.build(JcaContentSignerBuilder("SHA256withRSA").setProvider(bc).build(caKey.private)).encoded
    }

    @Test fun revoca() {
        val k = pair()
        val f = File(dir.root, "uno.pdf")
        signPdf(sample(), f, Signer.load(p12(k, cert("Ada", k, 7)), "segreta"), SignLook(0, null))
        fun ask(answer: (String, ByteArray?) -> ByteArray?) = check(f, Revocation(answer)).single().let { r -> r to r.checks.first { it.code == "revoca" } }
        ask { u, b -> if (u.endsWith("ocsp")) ocsp(b!!, false) else null }.let { assertEquals(it.second.detail, State.OK, it.second.state) }
        ask { u, b -> if (u.endsWith("ocsp")) ocsp(b!!, true) else null }.let { (r, c) ->
            assertEquals(c.detail, State.ERROR, c.state)
            assertEquals(State.ERROR, r.state)
        }
        // OCSP che non risponde: si passa alla lista.
        ask { u, _ -> if (u.endsWith("crl")) crl(9) else null }.let { assertEquals(it.second.detail, State.OK, it.second.state) }
        ask { u, _ -> if (u.endsWith("crl")) crl(7, 9) else null }.let { assertEquals(it.second.detail, State.ERROR, it.second.state) }
        // Una risposta firmata da altri non conta, e nemmeno il silenzio.
        ask { u, b -> if (u.endsWith("ocsp")) ocsp(b!!, false, pair()) else null }.let { assertTrue(it.second.detail, it.second.state != State.OK) }
        ask { _, _ -> null }.let { assertTrue(it.second.detail, it.second.state != State.OK) }
        ask { _, _ -> throw java.io.IOException("rete assente") }.let { assertTrue(it.second.detail, it.second.state != State.OK) }
    }
}

/** Tesseract da riga di comando, lo stesso motore della versione per Android. */
class ShellTesseract(private val dir: File) : Recognizer {
    override fun read(gray: ByteArray, w: Int, h: Int): List<Seen> {
        val img = File(dir, "p.pgm").apply { writeBytes("P5\n$w $h\n255\n".toByteArray() + gray) }
        val p = ProcessBuilder("tesseract", img.path, "-", "-l", "ita+eng", "--psm", "3", "tsv").redirectError(File("/dev/null")).start()
        return p.inputStream.bufferedReader().readLines().drop(1).map { it.split('\t') }.filter { it.size == 12 && it[0] == "5" }.map { c ->
            val (x, y) = c[6].toFloat() to c[7].toFloat()
            Seen(c[11], Box(x, y, x + c[8].toFloat(), y + c[9].toFloat()), c[10].toFloat())
        }
    }

    override fun close() = Unit
}

@RunWith(RobolectricTestRunner::class)
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
@Config(sdk = [36])
class ScanTest {
    @get:Rule val dir = TemporaryFolder()

    @Before fun setUp() = assumeTrue(Samples.available)

    /** Una pagina girata di [degrees], con un'ombra di traverso: dopo la preparazione si deve leggere, e il testo deve stare sulle parole. */
    private fun turned(degrees: Float, name: String) {
        val demo = System.getProperty("demo")
        assumeTrue(demo != null && File("/usr/bin/tesseract").exists())
        val page = Engine.open(File(demo!!)).use { e -> e.size(0).let { (w, h) -> Bitmap.createBitmap(e.render(0, 2.5f, 0, 0, (w * 2.5f).toInt(), (h * 2.5f).toInt()), (w * 2.5f).toInt(), (h * 2.5f).toInt(), Bitmap.Config.ARGB_8888) } }
        val side = if (degrees % 180 == 90f) page.height to page.width else (page.width * 1.2f).toInt() to (page.height * 1.15f).toInt()
        val photo = Bitmap.createBitmap(side.first, side.second, Bitmap.Config.ARGB_8888)
        val c = android.graphics.Canvas(photo)
        c.drawColor(0xfff4f1ea.toInt())
        val m = android.graphics.Matrix()
        m.setTranslate((photo.width - page.width) / 2f, (photo.height - page.height) / 2f)
        m.postRotate(degrees, photo.width / 2f, photo.height / 2f)
        c.drawBitmap(page, m, android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG))
        c.drawRect(0f, 0f, photo.width.toFloat(), photo.height.toFloat(), android.graphics.Paint().apply {
            shader = android.graphics.LinearGradient(0f, 0f, photo.width.toFloat(), photo.height.toFloat(), 0x00000000, 0x88000000.toInt(), android.graphics.Shader.TileMode.CLAMP)
        })
        val img = File(dir.root, "$name.jpg").also { f -> f.outputStream().use { photo.compress(Bitmap.CompressFormat.JPEG, 85, it) } }
        val pdf = File(dir.root, "$name.pdf")
        Engine.merge(listOf(img), pdf)
        Engine.open(pdf).use { e ->
            val n = ShellTesseract(dir.root).use { e.recognize(0, it) }
            val text = e.plainText()
            println("OCR $name: $n parole: " + text.take(160).replace('\n', '|'))
            assertTrue("$n parole", n > 150)
            for (w in listOf("giardino", "balcone", "terriccio", "settimana", "novembre")) assertTrue("manca $w", text.contains(w))
            // La parola trovata deve stare proprio dove la pagina, girata, la mostra: il titolo è in alto a sinistra del foglio.
            val hit = e.find(0, "giardino").first().boxes.first()
            val (pw, ph) = e.size(0)
            val at = floatArrayOf(page.width * .21f, page.height * .06f)
            m.mapPoints(at)
            System.getProperty("shots")?.let { s ->
                e.mark(Selection(0, e.find(0, "balcone").flatMap { it.boxes } + e.find(0, "giardino").flatMap { it.boxes }, "x"), Mark.HIGHLIGHT, 0xffffd43b.toInt())
                e.savePng(0, .6f, File(s, "ocr-$name.png"))
            }
            assertEquals(at[0] / photo.width * pw, (hit.x0 + hit.x1) / 2, pw * .04f)
            assertEquals(at[1] / photo.height * ph, (hit.y0 + hit.y1) / 2, ph * .04f)
        }
    }

    private val sentences = listOf("Il treno per Bologna parte alle sette", "Ricordati di comprare il pane fresco", "La riunione comincia domani mattina",
        "Questo messaggio arriva dal telefono", "Spegnere la luce prima di uscire", "Ogni pagina deve restare leggibile")

    /** Un'immagine con sei frasi, disegnate come dice [draw], salvata come dice [save]: quante parole tornano dal riconoscimento? */
    private fun picture(name: String, w: Int = 1080, h: Int = 1500, size: Float = 44f, save: (Bitmap, File) -> Unit = { b, f -> f.outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } },
        draw: (android.graphics.Canvas, Int, String, Float, Float, android.graphics.Paint) -> Unit): Float {
        assumeTrue(File("/usr/bin/tesseract").exists())
        val b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val c = android.graphics.Canvas(b)
        val p = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG).apply { textSize = size }
        sentences.forEachIndexed { i, s -> draw(c, i, s, w * .08f, h * (.12f + .14f * i), p) }
        val img = File(dir.root, "$name.img")
        save(b, img)
        System.getProperty("shots")?.let { img.copyTo(File(it, "immagine-$name.png"), true) }
        val pdf = File(dir.root, "$name.pdf")
        Engine.picture(img, pdf)
        return Engine.open(pdf).use { e ->
            ShellTesseract(dir.root).use { e.recognize(0, it) }
            val text = e.plainText().lowercase()
            val words = sentences.flatMap { it.lowercase().split(' ') }
            (words.count { it in text }.toFloat() / words.size).also { println("IMMAGINE $name: ${"%.2f".format(it)} " + text.take(200).replace('\n', '|')) }
        }
    }

    @Test fun immaginiDiOgniTipo() {
        val got = LinkedHashMap<String, Float>()
        got["chiaro"] = picture("chiaro") { c, i, s, x, y, p -> if (i == 0) c.drawColor(-1); p.color = 0xff202020.toInt(); c.drawText(s, x, y, p) }
        got["scuro"] = picture("scuro") { c, i, s, x, y, p -> if (i == 0) c.drawColor(0xff121212.toInt()); p.color = 0xffe8e8e8.toInt(); c.drawText(s, x, y, p) }
        got["colorato"] = picture("colorato") { c, i, s, x, y, p -> if (i == 0) c.drawColor(0xffffd43b.toInt()); p.color = 0xff1c3f94.toInt(); c.drawText(s, x, y, p) }
        got["misto"] = picture("misto") { c, i, s, x, y, p ->
            if (i == 0) c.drawColor(-1)
            val dark = i % 2 == 0
            if (dark) c.drawRect(0f, y - 90f, c.width.toFloat(), y + 50f, android.graphics.Paint().apply { color = listOf(0xffb4391f, 0xff1d5a9e, 0xff222222)[i / 2].toInt() })
            p.color = if (dark) -1 else 0xff202020.toInt()
            c.drawText(s, x, y, p)
        }
        got["sbiadito"] = picture("sbiadito") { c, i, s, x, y, p -> if (i == 0) c.drawColor(0xffd8d8d8.toInt()); p.color = 0xff9a9a9a.toInt(); c.drawText(s, x, y, p) }
        got["piccolo"] = picture("piccolo", 540, 750, 17f) { c, i, s, x, y, p -> if (i == 0) c.drawColor(-1); p.color = 0xff202020.toInt(); c.drawText(s, x, y, p) }
        got["ombra"] = picture("ombra") { c, i, s, x, y, p ->
            if (i == 0) { c.drawColor(0xfff0ece4.toInt()); c.drawRect(0f, 0f, c.width.toFloat(), c.height.toFloat(), android.graphics.Paint().apply {
                shader = android.graphics.RadialGradient(c.width * .2f, c.height * .2f, c.width * 1.2f, 0x00000000, 0xb0000000.toInt(), android.graphics.Shader.TileMode.CLAMP) }) }
            p.color = 0xff202020.toInt(); c.drawText(s, x, y, p)
        }
        got["jpeg"] = picture("jpeg", save = { b, f -> f.outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 60, it) } }) { c, i, s, x, y, p -> if (i == 0) c.drawColor(-1); p.color = 0xff202020.toInt(); c.drawText(s, x, y, p) }
        got["webp"] = picture("webp", save = { b, f -> f.outputStream().use { b.compress(Bitmap.CompressFormat.WEBP_LOSSY, 80, it) } }) { c, i, s, x, y, p -> if (i == 0) c.drawColor(-1); p.color = 0xff202020.toInt(); c.drawText(s, x, y, p) }
        println("IMMAGINI $got")
        for ((k, v) in got) assertTrue("$k: $v", v >= .9f)
    }

    /** Una pagina che ha già il suo testo e in più una schermata: si leggono solo le parole dentro l'immagine, senza doppioni. */
    @Test fun leggeLeImmaginiDentroLePagineConTesto() {
        val demo = System.getProperty("demo")
        assumeTrue(demo != null && File("/usr/bin/tesseract").exists())
        val shot = Bitmap.createBitmap(900, 300, Bitmap.Config.ARGB_8888)
        android.graphics.Canvas(shot).apply {
            drawColor(0xff1e2430.toInt())
            val p = android.graphics.Paint(1).apply { color = 0xffe8e8e8.toInt(); textSize = 44f }
            drawText("Aggiornamento completato", 40f, 110f, p)
            drawText("Riavvia il dispositivo domani", 40f, 200f, p)
        }
        val png = File(dir.root, "schermata.png").also { f -> f.outputStream().use { shot.compress(Bitmap.CompressFormat.PNG, 100, it) } }
        val pdf = File(dir.root, "misto.pdf").also { File(demo!!).copyTo(it) }
        Engine.open(pdf).use { e ->
            assertFalse(e.needsOcr(0))
            val (w, h) = e.size(0)
            e.addPicture(0, png, Box(w * .2f, h * .62f, w * .8f, h * .62f + w * .2f))
            assertTrue("l'immagine senza testo va letta", e.needsOcr(0))
            val before = e.plainText()
            val n = ShellTesseract(dir.root).use { e.recognize(0, it) }
            val after = e.plainText()
            println("MISTO $n parole nuove")
            assertTrue("$n", n in 5..9)
            assertTrue(after, after.contains("Aggiornamento") && after.contains("dispositivo"))
            // Il testo che c'era resta una volta sola.
            val word = "costanza"
            assertEquals(before.split(word).size, after.split(word).size)
            assertFalse(e.needsOcr(0))
        }
    }

    /** Fogli difficili da trovare: poco contrasto, tavolo venato, ombre, oggetti accanto, foglio che esce dalla foto. */
    @Test fun ritaglioDifficile() {
        val w = 1200
        val h = 1600
        val rnd = java.util.Random(7)
        fun photo(table: (android.graphics.Canvas) -> Unit, q: FloatArray, paper: Int = 0xfff4f1ea.toInt(), after: (android.graphics.Canvas) -> Unit = {}): Bitmap {
            val b = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
            val c = android.graphics.Canvas(b)
            table(c)
            val sheet = Bitmap.createBitmap(600, 850, Bitmap.Config.ARGB_8888)
            android.graphics.Canvas(sheet).apply {
                drawColor(paper)
                val p = android.graphics.Paint(1).apply { color = 0xff222222.toInt(); textSize = 26f }
                for (i in 0 until 22) drawText("Riga numero $i del foglio di prova, ritaglio", 50f, 90f + i * 34, p)
            }
            val m = android.graphics.Matrix()
            m.setPolyToPoly(floatArrayOf(0f, 0f, 600f, 0f, 600f, 850f, 0f, 850f), 0, q, 0, 4)
            c.drawBitmap(sheet, m, android.graphics.Paint(3))
            after(c)
            // Un po' di grana, come in ogni foto vera.
            val px = IntArray(w * h)
            b.getPixels(px, 0, w, 0, 0, w, h)
            for (i in px.indices) {
                val n = (rnd.nextGaussian() * 5).toInt()
                val v = px[i]
                px[i] = 0xff shl 24 or ((v shr 16 and 255) + n).coerceIn(0, 255).shl(16) or ((v shr 8 and 255) + n).coerceIn(0, 255).shl(8) or ((v and 255) + n).coerceIn(0, 255)
            }
            b.setPixels(px, 0, w, 0, 0, w, h)
            return b
        }
        fun flat(color: Int): (android.graphics.Canvas) -> Unit = { it.drawColor(color) }
        val wood: (android.graphics.Canvas) -> Unit = { c ->
            c.drawColor(0xff8a6a48.toInt())
            val p = android.graphics.Paint()
            var y = 0f
            while (y < h) {
                val t = 6f + rnd.nextInt(30)
                p.color = if (rnd.nextBoolean()) 0xff6f5338.toInt() else 0xffa07c55.toInt()
                c.drawRect(0f, y, w.toFloat(), y + t / 2, p)
                y += t
            }
        }
        val tiles: (android.graphics.Canvas) -> Unit = { c ->
            c.drawColor(0xffcfc8bb.toInt())
            val p = android.graphics.Paint().apply { color = 0xff8d877c.toInt(); strokeWidth = 8f }
            for (i in 0..5) { c.drawLine(i * 330f + 40, 0f, i * 330f + 40, h.toFloat(), p); c.drawLine(0f, i * 330f + 70, w.toFloat(), i * 330f + 70, p) }
        }
        val q = floatArrayOf(190f, 210f, 1010f, 260f, 1060f, 1390f, 130f, 1330f)
        val cases = linkedMapOf(
            "scuro" to (photo(flat(0xff3a2f28.toInt()), q) to q),
            "chiaro" to (photo(flat(0xffd9d2c6.toInt()), q) to q),
            "quasi uguale" to (photo(flat(0xffe9e5dc.toInt()), q) to q),
            "legno" to (photo(wood, q) to q),
            "piastrelle" to (photo(tiles, q) to q),
            "ombra" to (photo(flat(0xff70665c.toInt()), q) { c ->
                c.drawRect(0f, 0f, w.toFloat(), h.toFloat(), android.graphics.Paint().apply { shader = android.graphics.LinearGradient(0f, 0f, w.toFloat(), h.toFloat(), 0x00000000, 0x99000000.toInt(), android.graphics.Shader.TileMode.CLAMP) })
                c.drawCircle(1100f, 300f, 320f, android.graphics.Paint(1).apply { color = 0x55000000 })
            } to q),
            "oggetti" to (photo(flat(0xff55606b.toInt()), q) { c ->
                c.drawRoundRect(20f, 1420f, 420f, 1590f, 20f, 20f, android.graphics.Paint(1).apply { color = 0xff101010.toInt() })
                c.drawRect(1080f, 30f, 1190f, 700f, android.graphics.Paint(1).apply { color = 0xffe8e2d2.toInt() })
            } to q),
            "carta colorata" to (photo(flat(0xff2f3b35.toInt()), q, 0xfff2d98a.toInt()) to q),
            "fuori dalla foto" to floatArrayOf(150f, 180f, 1050f, 200f, 1120f, 1750f, 90f, 1720f).let { o -> photo(flat(0xff3a2f28.toInt()), o) to floatArrayOf(150f, 180f, 1050f, 200f, 1110f, 1600f, 95f, 1600f) },
            "quasi tutta" to floatArrayOf(25f, 30f, 1170f, 22f, 1178f, 1570f, 18f, 1580f).let { o -> photo(flat(0xff3a2f28.toInt()), o) to o },
        )
        val got = linkedMapOf<String, Int>()
        var slow = 0L
        for ((name, c) in cases) {
            val (b, want) = c
            val found = Scan.corners(b)
            val t0 = System.nanoTime()
            SheetEdges.find(b)
            slow = maxOf(slow, (System.nanoTime() - t0) / 1000000)
            got[name] = (0 until 4).maxOf { Math.hypot((found[it].x * w - want[it * 2]).toDouble(), (found[it].y * h - want[it * 2 + 1]).toDouble()).toInt() }
            System.getProperty("shots")?.let { s ->
                val k = android.graphics.Canvas(b)
                val path = android.graphics.Path().apply { found.forEachIndexed { i, p -> if (i == 0) moveTo(p.x * w, p.y * h) else lineTo(p.x * w, p.y * h) }; close() }
                k.drawPath(path, android.graphics.Paint(1).apply { style = android.graphics.Paint.Style.STROKE; strokeWidth = 8f; color = 0xffff2a2a.toInt() })
                File(s, "ritaglio-${name.replace(' ', '-')}.jpg").outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 70, it) }
            }
        }
        println("RITAGLIO $got, al più $slow ms")
        for ((k, v) in got) assertTrue("$k: sbaglia di $v punti", v <= 30)
    }

    @Test fun leggeUnaPaginaStorta() = turned(8f, "storta")
    @Test fun leggeUnaPaginaCoricata() = turned(90f, "coricata")
    @Test fun leggeUnaPaginaCapovolta() = turned(184f, "capovolta")

    @Test fun nonToccaUnaPaginaDritta() {
        val g = Gray(600, 800, ByteArray(480000) { i -> if ((i / 600) % 20 in 8..10 && (i % 600) in 60..540 && (i % 600) % 7 < 4) 20 else -16 })
        assertEquals(0f, ScanPrep.skew(g), 0f)
        val (r, m) = ScanPrep.rotate(g, 90f)
        assertTrue(r.w == 800 && r.h == 600)
        // Il punto in alto a sinistra dell'immagine girata in senso orario era in basso a sinistra.
        assertEquals(0f, m[4], 1f)
        assertEquals(799f, m[5], 1f)
        assertTrue(ScanPrep.despeckle(g) === g)
    }

    @Test fun riconosceUnaFotoStorta() {
        val demo = System.getProperty("demo")
        assumeTrue(demo != null && File("/usr/bin/tesseract").exists())
        // Una pagina stampata, fotografata di sbieco su un tavolo scuro con un'ombra.
        val page = Engine.open(File(demo!!)).use { e -> e.size(0).let { (w, h) -> Bitmap.createBitmap(e.render(0, 3f, 0, 0, (w * 3).toInt(), (h * 3).toInt()), (w * 3).toInt(), (h * 3).toInt(), Bitmap.Config.ARGB_8888) } }
        val photo = Bitmap.createBitmap(2400, 3200, Bitmap.Config.ARGB_8888)
        val c = android.graphics.Canvas(photo)
        c.drawColor(0xff3a2f28.toInt())
        val m = android.graphics.Matrix()
        val to = floatArrayOf(260f, 240f, 2130f, 330f, 2230f, 2890f, 180f, 2790f)
        m.setPolyToPoly(floatArrayOf(0f, 0f, page.width.toFloat(), 0f, page.width.toFloat(), page.height.toFloat(), 0f, page.height.toFloat()), 0, to, 0, 4)
        c.drawBitmap(page, m, android.graphics.Paint(android.graphics.Paint.FILTER_BITMAP_FLAG))
        c.drawRect(0f, 0f, 2400f, 3200f, android.graphics.Paint().apply { shader = android.graphics.LinearGradient(0f, 0f, 2400f, 3200f, 0x00000000, 0x77000000, android.graphics.Shader.TileMode.CLAMP) })
        val q = Scan.corners(photo)
        q.forEachIndexed { i, p ->
            assertEquals(to[i * 2], p.x * 2400, 60f)
            assertEquals(to[i * 2 + 1], p.y * 3200, 60f)
        }
        val flat = Scan.straighten(photo, q)
        for (l in Scan.Look.entries) {
            val b = Scan.clean(flat, l)
            System.getProperty("shots")?.let { s -> File(s, "scansione-$l.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) } }
        }
        val img = File(dir.root, "s.jpg").also { f -> f.outputStream().use { Scan.clean(flat, Scan.Look.DOCUMENT).compress(Bitmap.CompressFormat.JPEG, 85, it) } }
        val pdf = File(dir.root, "s.pdf")
        Engine.merge(listOf(img), pdf)
        Engine.open(pdf).use { e ->
            assertTrue(e.needsOcr(0))
            val before = e.render(0, 1f, 0, 0, 300, 300)
            val n = ShellTesseract(dir.root).use { e.recognize(0, it) }
            assertTrue("$n parole", n > 40)
            assertTrue("il testo riconosciuto non si deve vedere", before.contentEquals(e.render(0, 1f, 0, 0, 300, 300)))
            assertFalse(e.needsOcr(0))
            println("OCR: " + e.plainText().take(500))
            val hit = e.find(0, "giardino").first().boxes.first()
            System.getProperty("shots")?.let { s ->
                e.mark(Selection(0, e.find(0, "giardino").flatMap { it.boxes }, "x"), Mark.HIGHLIGHT, 0xffffd43b.toInt())
                e.savePng(0, 1f, File(s, "ocr.png"))
            }
            assertTrue(hit.height > 4)
        }
    }
}
