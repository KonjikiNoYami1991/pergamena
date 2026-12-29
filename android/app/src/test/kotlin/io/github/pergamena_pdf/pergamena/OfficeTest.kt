package io.github.pergamena_pdf.pergamena

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import java.io.File

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [36])
class OfficeTest {
    @Before fun setUp() = assumeTrue(Samples.available)

    private fun sample(name: String): File {
        val f = File(File(RuntimeEnvironment.getApplication().cacheDir, "ufficio-${System.nanoTime()}").apply { mkdirs() }, name)
        javaClass.getResourceAsStream("/office/$name")!!.use { i -> f.outputStream().use { i.copyTo(it) } }
        return f
    }

    private fun read(name: String, vararg words: String) = Engine.open(sample(name)).use { e ->
        val s = e.plainText()
        System.getProperty("shots")?.let { e.savePng(0, 1.5f, File(it, "ufficio-$name.png")) }
        println("$name: ${e.pageCount} pagine: ${s.take(300).replace('\n', '|')}")
        for (w in words) assertTrue("In $name manca «$w»: $s", w in s)
    }

    @Test fun word() = read("verbale.docx", "Verbale di assemblea", "Presenti tutti i soci", "Bilancio consuntivo", "850,50", "perché")
    @Test fun excel() = read("spese.xlsx", "Gennaio", "131${java.text.DecimalFormatSymbols.getInstance().decimalSeparator}4", "Seconda scheda")
    @Test fun powerpoint() = read("orto.pptx", "Progetto orto", "Secondo punto", "Terriccio e vasi")
    @Test fun writer() = read("verbale.odt", "Verbale di assemblea", "Presenti tutti i soci", "Bilancio consuntivo", "850,50", "perché")
    @Test fun calc() = read("spese.ods", "Gennaio", "131", "Seconda scheda")
    @Test fun impress() = read("orto.odp", "Progetto orto", "Secondo punto", "Terriccio e vasi")
    /** Quanti punti della prima pagina hanno un colore vivo: un grafico disegnato ne ha molti, il testo nessuno. */
    private fun coloured(name: String, vararg words: String): Int = Engine.open(sample(name)).use { e ->
        val s = e.plainText()
        System.getProperty("shots")?.let { for (i in 0 until e.pageCount) e.savePng(i, 1.5f, File(it, "ufficio-$name-$i.png")) }
        for (w in words) assertTrue("In $name manca «$w»: $s", w in s)
        (0 until e.pageCount).sumOf { i ->
            val (w, h) = e.size(i)
            e.render(i, 1f, 0, 0, w.toInt(), h.toInt()).count { c -> maxOf(c shr 16 and 255, c shr 8 and 255, c and 255) - minOf(c shr 16 and 255, c shr 8 and 255, c and 255) > 90 }
        }
    }

    @Test fun graficiDiExcel() = assertTrue(coloured("grafici.xlsx", "Raccolto per mese", "Andamento", "Quote dei pomodori", "Settembre") > 20000)
    @Test fun graficiDiCalc() = assertTrue(coloured("grafici.ods", "Raccolto per mese", "Andamento", "Quote dei pomodori") > 20000)
    @Test fun graficoDiPowerPoint() = assertTrue(coloured("grafici.pptx", "Raccolto dell'orto", "Chili per mese") > 5000)
    @Test fun graficoDiImpress() = assertTrue(coloured("grafici.odp", "Chili per mese") > 5000)
    @Test fun formulaEGraficoDiWord() = assertTrue(coloured("formule.docx", "La formula risolutiva", "x=(−b±√(b2−4ac))/2a", "Raccolto per mese", "Fine del documento") > 5000)
    @Test fun graficoDiWriter() = assertTrue(coloured("formule.odt", "Raccolto per mese", "Fine del documento") > 5000)

    @Test fun formuleSuUnaRiga() {
        fun xml(s: String) = javax.xml.parsers.DocumentBuilderFactory.newInstance().apply { isNamespaceAware = true }.newDocumentBuilder().parse(s.byteInputStream()).documentElement
        val m = "xmlns:m=\"http://schemas.openxmlformats.org/officeDocument/2006/math\""
        fun r(t: String) = "<m:r><m:t>$t</m:t></m:r>"
        assertEquals("∑<sub>i=1</sub><sup>n</sup> i<sup>2</sup>", Formula.omml(xml("<m:oMath $m><m:nary><m:naryPr><m:chr m:val=\"∑\"/></m:naryPr><m:sub>${r("i=1")}</m:sub><m:sup>${r("n")}</m:sup>" +
            "<m:e><m:sSup><m:e>${r("i")}</m:e><m:sup>${r("2")}</m:sup></m:sSup></m:e></m:nary></m:oMath>")))
        assertEquals("(a+b)/2", Formula.omml(xml("<m:oMath $m><m:f><m:num>${r("a+b")}</m:num><m:den>${r("2")}</m:den></m:f></m:oMath>")))
        assertEquals("sin(x)", Formula.omml(xml("<m:oMath $m><m:func><m:fName>${r("sin")}</m:fName><m:e>${r("x")}</m:e></m:func></m:oMath>")))
        // Come la scrive LibreOffice Math.
        assertEquals("x = (−b ± √(b<sup>2</sup> − 4ac))/2a", Formula.mathml(xml("<math xmlns=\"http://www.w3.org/1998/Math/MathML\"><semantics><mrow><mi>x</mi><mo>=</mo><mfrac><mrow><mo>−</mo><mi>b</mi><mo>±</mo>" +
            "<msqrt><mrow><msup><mi>b</mi><mn>2</mn></msup><mo>−</mo><mn>4ac</mn></mrow></msqrt></mrow><mn>2a</mn></mfrac></mrow><annotation encoding=\"StarMath 5.0\">x = {-b +- sqrt{b^2-4ac}} over {2a}</annotation></semantics></math>")).trim())
    }

    @Test fun vecchioWord() = read("verbale.doc", "Verbale di assemblea", "Presenti tutti i soci", "Bilancio consuntivo", "850,50", "perché")
    @Test fun vecchioExcel() = read("spese.xls", "Gennaio", "131${java.text.DecimalFormatSymbols.getInstance().decimalSeparator}4", "Seconda scheda")
    @Test fun vecchioPowerPoint() = read("orto.ppt", "Progetto orto", "Secondo punto", "Terriccio e vasi", "Riquadro libero")

    @Test fun diventaPdf() {
        val f = sample("verbale.odt")
        val out = File(f.parentFile, "verbale.pdf")
        Engine.open(f).use { assertTrue(!it.editable); it.convert(out, "pdf") }
        Engine.open(out).use { assertTrue(it.editable && it.plainText().contains("Nomina del revisore")) }
    }

    @Test fun tabelleInWord() {
        val e = Engine.open(sample("tabella.pdf"))
        val found = tables(e.pieces(0))
        assertTrue("${found.size}", found.size == 1)
        val t = found[0]
        assertTrue("${t.rows.size}x${t.columns.size}", t.rows.size == 3 && t.columns.size == 3)
        assertTrue(t.text(0, 1) == "Entrate" && t.text(2, 0) == "Affitto" && t.text(2, 2) == "850,50")
        val out = File(e.file.parentFile, "tabella.docx")
        e.word(out)
        e.close()
        System.getProperty("shots")?.let { out.copyTo(File(it, "tabella.docx"), true) }
        java.util.zip.ZipFile(out).use { z ->
            val doc = z.getInputStream(z.getEntry("word/document.xml")).readBytes().toString(Charsets.UTF_8)
            assertTrue(Regex("<w:pStyle w:val=\"Titolo[12]\"/>.*?Verbale di assemblea").containsMatchIn(doc))
            assertTrue(doc.split("<w:tbl>").size == 2 && doc.split("<w:tr>").size == 4)
            assertTrue(doc.substringAfter("<w:tbl>").substringBefore("</w:tbl>").contains("1.200,00"))
            assertTrue("il grassetto resta", Regex("<w:b/>[^!]*?Presenti tutti i soci").containsMatchIn(doc))
            assertTrue(z.getEntry("word/media/i1.png") != null)
            assertTrue("i pallini stanno con la loro riga", Regex("•</w:t></w:r><w:r><w:tab/></w:r><w:r>.*?Bilancio consuntivo").containsMatchIn(doc))
        }
        // E si rilegge con il lettore di Office dell'app.
        Engine.open(out).use { assertTrue(it.plainText().contains("Nomina del revisore")) }
    }

    /** Due colonne di testo pieno non devono diventare una tabella. */
    @Test fun leColonneNonSonoTabelle() {
        val f = sample("verbale.rtf").resolveSibling("colonne.pdf")
        Samples.text(f, 2)
        Engine.open(f).use { assertTrue(tables(it.pieces(0)).isEmpty()) }
    }

    @Test fun lingueSoloGenuine() {
        val l = Language("xxx", "Prova", 5, "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824")
        val f = sample("verbale.rtf").resolveSibling("xxx.traineddata")
        f.writeText("hello")
        assertTrue(Tesseract.genuine(f, l))
        f.writeText("hellO")
        assertTrue(!Tesseract.genuine(f, l))
        assertTrue(Tesseract.EXTRA.all { it.sha256.length == 64 && it.size > 500_000 } && Tesseract.EXTRA.map { it.code }.toSet().size == Tesseract.EXTRA.size)
        assertTrue(Tesseract.installed(RuntimeEnvironment.getApplication()).isEmpty())
    }

    /** Scarica davvero una lingua: gira solo quando lo si chiede, perché usa la rete. */
    @Test fun scaricaUnaLingua() {
        assumeTrue(System.getenv("PERGAMENA_RETE") != null)
        val app = RuntimeEnvironment.getApplication()
        val l = Tesseract.EXTRA.first { it.code == "fra" }
        Tesseract.download(app, l)
        assertTrue(Tesseract.installed(app) == listOf(l))
        assertTrue(runCatching { Tesseract.download(app, Language("deu", "Finta", l.size, l.sha256)) }.exceptionOrNull()?.message.orEmpty().contains("non è quello atteso"))
    }

    @Test fun rtf() = read("verbale.rtf", "Verbale di assemblea", "Presenti tutti i soci", "Bilancio consuntivo", "perché")

    @Test fun csv() {
        val f = sample("verbale.rtf").resolveSibling("conti.csv")
        f.writeText("Voce;Importo\n\"Affitto; marzo\";850,50\nLuce;82\n")
        Engine.open(f).use { assertTrue(it.plainText().contains("Affitto; marzo")) }
    }

    /** I vecchi formati sono pieni di puntatori: un file rovinato deve dare un errore, mai bloccare o far cadere l'app. */
    @Test(timeout = 120_000) fun vecchiFormatiRovinati() {
        val random = java.util.Random(7)
        for (name in listOf("verbale.doc", "spese.xls", "orto.ppt")) {
            val f = sample(name)
            val good = f.readBytes()
            repeat(150) { n ->
                val bad = if (n % 5 == 0) good.copyOf(random.nextInt(good.size)) else good.copyOf().also { b -> repeat(1 + random.nextInt(8)) { b[random.nextInt(b.size)] = random.nextInt(256).toByte() } }
                f.writeBytes(bad)
                val r = runCatching { Office.kind(f)?.let { Office.convert(f, it) } }
                assertTrue("$name $n: ${r.exceptionOrNull()}", r.isSuccess || r.exceptionOrNull() is java.io.IOException)
            }
        }
    }

    /** Un archivio qualunque con l'estensione sbagliata non deve arrivare al lettore di Office di MuPDF. */
    @Test fun nonSiFidaDelNome() {
        val f = sample("verbale.rtf").resolveSibling("finto.docx")
        java.util.zip.ZipOutputStream(f.outputStream()).use { z -> z.putNextEntry(java.util.zip.ZipEntry("a.txt")); z.write(1); z.closeEntry() }
        assertTrue(runCatching { Engine.open(f) }.isFailure)
    }
}
