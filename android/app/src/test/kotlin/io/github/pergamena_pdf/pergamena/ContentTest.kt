package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.Buffer
import com.artifex.mupdf.fitz.ColorSpace
import com.artifex.mupdf.fitz.Font
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.Pixmap
import com.artifex.mupdf.fitz.Rect
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import kotlin.math.abs

/** Modifica di testo e immagini nella pagina, su documenti fatti in modi diversi. */
class ContentTest {
    @get:Rule
    val tmp = TemporaryFolder()

    @Before
    fun native() = assumeTrue("MuPDF nativo non disponibile", Samples.available)

    private fun png(name: String, w: Int, h: Int, v: Int): File = File(tmp.root, name).also { f ->
        val p = Pixmap(ColorSpace.DeviceRGB, w, h, false)
        p.clear(v)
        p.saveAsPNG(f.path)
    }

    /** Un paragrafo di tre righe, un titolo rosso, una riga sotto e due immagini; [rotate] gira la pagina. */
    private fun sample(rotate: Int = 0, embedded: Boolean = false): File {
        val f = File(tmp.root, "pagina-$rotate-$embedded.pdf")
        val d = PDFDocument()
        val fonts = d.newDictionary()
        val font = if (embedded) Font("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf") else Font("Times-Roman")
        fonts.put("F1", if (embedded) d.addFont(font) else d.addSimpleFont(font, 0))
        fonts.put("F2", d.addSimpleFont(Font("Helvetica-Bold"), 0))
        val xo = d.newDictionary()
        xo.put("A", d.addImage(com.artifex.mupdf.fitz.Image(png("a.png", 40, 20, 90).path)))
        xo.put("B", d.addImage(com.artifex.mupdf.fitz.Image(png("b.png", 20, 20, 180).path)))
        val res = d.newDictionary()
        res.put("Font", fonts)
        res.put("XObject", xo)
        fun t(s: String) = if (embedded) "<" + s.map { String.format("%04X", font.encodeCharacter(it.code)) }.joinToString("") + ">" else "($s)"
        val body = "BT /F2 20 Tf 0.8 0.1 0.1 rg 50 780 Td (Titolo rosso) Tj ET BT /F1 12 Tf 0 g 14 TL 50 740 Td " +
            "${t("Questo contratto si rinnova ogni anno in modo")} Tj T* ${t("automatico, salvo disdetta da inviare almeno")} Tj T* ${t("tre mesi prima della scadenza.")} Tj ET " +
            "BT /F1 12 Tf 50 660 Td ${t("Firma del locatore")} Tj ET " +
            "q 200 0 0 100 50 500 cm /A Do Q q 80 0 0 80 300 500 cm /B Do Q q 1 0 0 RG 40 640 500 10 re S Q"
        d.place(0, d.addPage(Rect(0f, 0f, 595f, 842f), rotate, res, Buffer().apply { writeLine(body) }))
        d.save(f.path, "")
        d.destroy()
        return f
    }

    private fun shot(e: Engine, name: String) = System.getProperty("shots")?.let { e.savePng(0, 1.5f, File(it, "$name.png")) }

    @Test
    fun corregge_una_parola_e_il_paragrafo_si_risistema() {
        for (embedded in listOf(false, true)) Engine.open(sample(embedded = embedded)).use { e ->
            shot(e, "testo-prima-$embedded")
            val p = e.pieceAt(0, 100f, 116f)!!
            assertEquals("Questo contratto si rinnova ogni anno in modo automatico, salvo disdetta da inviare almeno tre mesi prima della scadenza.", p.text)
            assertEquals(3, p.lines.size)
            val r = e.rewrite(p, p.text.replace("tre mesi", "sei mesi").replace("ogni anno", "ogni due anni"))
            shot(e, "testo-dopo-$embedded")
            // MuPDF 1.27 dà a un carattere preso da un file il nome del percorso: quel caso non esiste nei documenti veri.
            val name = e.pdf!!.findPage(0).get("Resources").get("Font").let { f -> f.map { f.get(it).get("BaseFont").asName() } }
            if (name.none { it.startsWith("/") }) assertTrue("carattere originale", r.sameFont)
            assertTrue(r.piece!!.text, r.piece.text.contains("ogni due anni") && r.piece.text.contains("sei mesi prima"))
            assertTrue(e.pieces(0).any { it.text == "Firma del locatore" })
            assertTrue(e.pieces(0).any { it.text == "Titolo rosso" })
            assertEquals(2, e.pictures(0).size)
            assertTrue(abs(r.piece.box.x0 - p.box.x0) < 1 && abs(r.piece.lines[0][0].y - p.lines[0][0].y) < .5f)
            val out = File(tmp.root, "x.pdf")
            e.undo()
            assertTrue(e.plainText().contains("tre mesi") && !e.plainText().contains("sei mesi"))
            e.redo()
            assertTrue(e.plainText().contains("sei mesi"))
            e.save(out)
            assertTrue(e.plainText().contains("sei mesi"))
            Engine.open(out).use { assertTrue(it.plainText().contains("sei mesi")) }
        }
    }

    @Test
    fun conserva_il_colore_e_sposta(): Unit = Engine.open(sample()).use { e ->
        val p = e.pieceAt(0, 80f, 56f)!!
        assertEquals("Titolo rosso", p.text)
        assertTrue(Integer.toHexString(p.color), (p.color shr 16 and 255) > 180 && (p.color and 255) < 60)
        val r = e.rewrite(p, "Titolo nuovo é €", dx = 100f, dy = 20f)
        assertEquals("Titolo nuovo é €", r.piece!!.text)
        assertEquals(p.box.x0 + 100, r.piece.box.x0, 1f)
        assertTrue((r.piece.color shr 16 and 255) > 180)
        val s = e.rewrite(r.piece, r.piece.text, color = 0xff0000ff.toInt(), size = 30f)
        assertEquals(30f, s.piece!!.size, .2f)
        assertTrue((s.piece.color and 255) > 180)
        e.rewrite(s.piece, "")
        assertFalse(e.plainText().contains("nuovo"))
    }

    @Test
    fun lettere_che_il_carattere_non_ha(): Unit = Engine.open(sample()).use { e ->
        val p = e.pieceAt(0, 80f, 178f)!!
        val r = e.rewrite(p, "Firma di Łukasz Ω")
        assertEquals("Firma di Łukasz Ω", r.piece!!.text)
        assertFalse(r.sameFont)
        shot(e, "testo-lettere")
    }

    @Test
    fun anche_nelle_pagine_ruotate(): Unit = Engine.open(sample(90)).use { e ->
        val p = e.pieces(0).first { it.text.startsWith("Titolo") }
        assertTrue(runCatching { e.rewrite(p, "x") }.isFailure)                       // qui il testo si legge in verticale
        e.addText(0, 60f, 60f, "Scritto dritto", "Helvetica", 14f, 0xff000000.toInt())
        val q = e.pieceAt(0, 70f, 68f)!!
        assertEquals("Scritto dritto", q.text)
        assertEquals("Scritto meglio", e.rewrite(q, "Scritto meglio").piece!!.text)
        shot(e, "testo-ruotata")
    }

    @Test
    fun immagini(): Unit = Engine.open(sample()).use { e ->
        val a = e.pictureAt(0, 100f, 300f)!!
        assertEquals(200f, a.box.width, 1f)
        e.placePicture(a, Box(100f, 600f, 300f, 700f))
        assertEquals(2, e.pictures(0).size)
        val b = e.pictureAt(0, 200f, 650f)!!
        assertEquals(100f, b.box.height, 1f)
        shot(e, "immagine-spostata")
        e.placePicture(b, b.box, png("c.png", 10, 10, 10))
        assertEquals(2, e.pictures(0).size)
        e.deletePicture(e.pictureAt(0, 200f, 650f)!!)
        assertEquals(1, e.pictures(0).size)
        e.addPicture(0, png("d.png", 10, 10, 50), Box(400f, 700f, 450f, 750f))
        assertNotNull(e.pictureAt(0, 425f, 725f))
        e.undo()
        e.undo()
        assertEquals(2, e.pictures(0).size)
    }
}
