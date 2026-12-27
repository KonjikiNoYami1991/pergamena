package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.Buffer
import com.artifex.mupdf.fitz.Font
import com.artifex.mupdf.fitz.PDFAnnotation
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.Rect
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File

/** Prove del motore su file veri. Servono le librerie native di MuPDF per il computer: senza, si saltano. */
class EngineTest {
    @get:Rule
    val tmp = TemporaryFolder()

    @Before
    fun native() = assumeTrue("MuPDF nativo non disponibile", Samples.available)

    private fun sample(pages: Int = 3) = Samples.text(tmp.newFile("prova.pdf"), pages)

    private fun reopen(e: Engine, block: (Engine) -> Unit) {
        val out = File(tmp.root, "salvato.pdf")
        e.save(out)
        Engine.open(out).use(block)
    }

    @Test
    fun legge_testo_e_cerca(): Unit = Engine.open(sample()).use { e ->
        assertEquals(3, e.pageCount)
        assertTrue(e.paragraphs(1).first().text.contains("Pagina 2"))
        val hits = e.find(1, "pagina")
        assertEquals(1, hits.size)
        assertTrue(hits[0].boxes[0].width > 10)
        val px = e.render(0, 1f, 0, 0, 200, 200)
        assertEquals(200 * 200, px.size)
        assertEquals(-1, px[0])
        assertTrue(px.any { it and 0xff < 80 })
    }

    @Test
    fun le_annotazioni_si_salvano_piu_volte(): Unit = Engine.open(sample()).use { e ->
        val box = e.find(0, "Pagina")[0].boxes[0]
        val sel = e.select(0, box.x0 + 1, box.y0 + 5, box.x1 - 1, box.y0 + 5)
        assertNotNull(sel)
        assertTrue(sel!!.text.startsWith("Pagina"))
        e.mark(sel, Mark.HIGHLIGHT, 0xffffd43b.toInt())
        reopen(e) { assertEquals(listOf(PDFAnnotation.TYPE_HIGHLIGHT), it.notes(0).map { n -> n.type }) }
        e.stickyNote(0, 50f, 300f, "Perché così?", 0xffff0000.toInt())
        e.textBox(0, 50f, 400f, "Riga uno\nRiga due", 0xff0000ff.toInt(), 14f)
        e.shape(0, Shape.ARROW, 10f, 10f, 100f, 100f, 0xff00ff00.toInt(), 2f)
        e.ink(0, listOf(listOf(20f to 20f, 40f to 60f, 80f to 30f)), 0xff000000.toInt(), 3f)
        reopen(e) { s ->
            assertEquals(5, s.notes(0).size)
            assertEquals("Perché così?", s.notes(0).first { it.type == PDFAnnotation.TYPE_TEXT }.text)
        }
        assertEquals(5, e.notes(0).size)
    }

    @Test
    fun annulla_e_ripeti(): Unit = Engine.open(sample()).use { e ->
        assertFalse(e.canUndo)
        e.stickyNote(1, 50f, 300f, "ciao", 0xffff0000.toInt())
        assertTrue(e.canUndo && e.dirty)
        e.undo()
        assertEquals(0, e.notes(1).size)
        e.redo()
        assertEquals(1, e.notes(1).size)
        e.deletePages(listOf(0))
        assertEquals(2, e.pageCount)
        e.undo()
        assertEquals(3, e.pageCount)
        assertTrue(e.paragraphs(0)[0].text.contains("Pagina 1"))
    }

    @Test
    fun sposta_modifica_ed_elimina_annotazioni(): Unit = Engine.open(sample()).use { e ->
        e.shape(0, Shape.RECT, 100f, 100f, 200f, 150f, 0xff00ff00.toInt(), 2f)
        val before = e.notes(0)[0].box
        e.place(e.notes(0)[0], e.notes(0)[0].box.moved(30f, 40f))
        assertEquals(before.x0 + 30, e.notes(0)[0].box.x0, 1f)
        e.textBox(0, 60f, 60f, "corto", 0xff000000.toInt(), 12f)
        e.setText(e.notes(0)[1], "un testo molto più lungo di prima, che deve starci")
        e.setColor(e.notes(0)[1], 0xffff0000.toInt())
        assertEquals(0xffff0000.toInt(), e.notes(0)[1].color)
        e.delete(e.notes(0)[0])
        assertEquals(1, e.notes(0).size)
    }

    @Test fun leRigheDistanziateRestanoUnParagrafo() {
        val f = tmp.newFile("righe.pdf")
        val d = PDFDocument()
        val fonts = d.newDictionary().apply { put("F1", d.addSimpleFont(Font("Helvetica"), Font.SIMPLE_ENCODING_LATIN)) }
        val res = d.newDictionary().apply { put("Font", fonts) }
        val body = Buffer().apply {
            writeLine("BT /F1 20 Tf 60 700 Td (Titolo) Tj /F1 12 Tf 0 -40 Td (La prima riga si interrompe a) Tj 0 -20 Td (met\\340 e poi conti-) Tj")
            writeLine("0 -20 Td (nua fino in fondo.) Tj 0 -20 Td (Qui ne comincia un altro.) Tj ET")
        }
        d.insertPage(-1, d.addPage(Rect(0f, 0f, 595f, 842f), 0, res, body))
        d.save(f.path, "")
        d.destroy()
        Engine.open(f).use { e ->
            assertEquals(listOf("Titolo", "La prima riga si interrompe a metà e poi continua fino in fondo.", "Qui ne comincia un altro."), e.paragraphs(0).map { it.text })
        }
    }

    private fun Engine.order() = (0 until pageCount).map { paragraphs(it).firstOrNull()?.text?.filter(Char::isDigit)?.take(1).orEmpty() }

    @Test
    fun organizza_le_pagine(): Unit = Engine.open(sample(4)).use { e ->
        assertEquals(0, e.movePages(listOf(2, 3), 0))
        assertEquals(listOf("3", "4", "1", "2"), e.order())
        e.duplicate(listOf(0))
        assertEquals(listOf("3", "3", "4", "1", "2"), e.order())
        e.insertBlank(1)
        assertEquals(listOf("3", "", "3", "4", "1", "2"), e.order())
        val (w, h) = e.size(0)
        e.rotate(listOf(0), 90)
        assertEquals(h to w, e.size(0))
        assertEquals(2, e.insertFile(6, Samples.text(tmp.newFile("altro.pdf"), 2)))
        reopen(e) { assertEquals(listOf("3", "", "3", "4", "1", "2", "1", "2"), it.order()) }
        val out = tmp.newFile("estratto.pdf")
        e.extract(listOf(3, 4), out)
        Engine.open(out).use { assertEquals(listOf("4", "1"), it.order()) }
        assertThrows(IllegalArgumentException::class.java) { e.deletePages((0 until e.pageCount).toList()) }
        Unit
    }

    @Test
    fun oscurare_toglie_il_testo_dal_file(): Unit = Engine.open(sample()).use { e ->
        val b = e.find(0, "segreto")[0].boxes[0]
        e.redactArea(0, b)
        assertEquals(1, e.pendingRedactions())
        assertEquals(1, e.applyRedactions())
        reopen(e) { s ->
            assertTrue(s.find(0, "segreto").isEmpty())
            assertEquals(0, s.pendingRedactions())
            assertTrue(s.find(1, "segreto").isNotEmpty())
            assertEquals(1, s.pdf!!.countVersions())
        }
    }

    @Test
    fun password(): Unit = Engine.open(sample()).use { e ->
        val out = tmp.newFile("chiuso.pdf")
        e.saveProtected(out, "però€1", "padrone", allowPrint = true, allowCopy = false, allowEdit = false)
        assertFalse(assertThrows(PasswordNeeded::class.java) { Engine.open(out) }.wrong)
        assertTrue(assertThrows(PasswordNeeded::class.java) { Engine.open(out, "no") }.wrong)
        Engine.open(out, "però€1").use { c ->
            assertTrue(c.encrypted)
            c.stickyNote(0, 10f, 10f, "x", 0xffff0000.toInt())
            val again = tmp.newFile("ancora.pdf")
            c.save(again, "però€1")
            assertThrows(PasswordNeeded::class.java) { Engine.open(again) }
            val free = tmp.newFile("aperto.pdf")
            c.saveProtected(free, "", "", true, true, true)
            Engine.open(free).use { assertFalse(it.encrypted) }
        }
        assertThrows(IllegalArgumentException::class.java) { e.saveProtected(out, "a,b", "c", true, true, true) }
        assertNull(Engine.checkPassword("normale"))
    }

    @Test
    fun unisce_pdf_e_immagini() {
        val png = tmp.newFile("foto.png")
        Engine.open(sample()).use { it.savePng(0, 1f, png) }
        val out = tmp.newFile("unito.pdf")
        Engine.merge(listOf(sample2(), png), out)
        Engine.open(out).use { e ->
            assertEquals(3, e.pageCount)
            assertTrue(e.render(2, 1f, 0, 0, 300, 300).any { it and 0xff < 80 })
        }
    }

    private fun sample2() = Samples.text(tmp.newFile("due.pdf"), 2)

    @Test
    fun moduli() {
        val f = Samples.form(tmp.newFile("modulo.pdf"))
        Engine.open(f).use { e ->
            val (name, check) = e.fields(0)
            e.fill(name, "Ada Lovelace")
            assertFalse(check.on)
            e.toggle(check)
            reopen(e) { s ->
                assertEquals("Ada Lovelace", s.fields(0)[0].value)
                assertTrue(s.fields(0)[1].on)
            }
        }
    }
}

object Samples {
    val available: Boolean by lazy {
        try {
            com.artifex.mupdf.fitz.Context.init()
            true
        } catch (_: Throwable) {
            false
        }
    }

    fun text(out: File, pages: Int): File {
        val d = PDFDocument()
        val font = d.addSimpleFont(Font("Helvetica"), Font.SIMPLE_ENCODING_LATIN)
        for (p in 1..pages) {
            val fonts = d.newDictionary().apply { put("F1", font) }
            val res = d.newDictionary().apply { put("Font", fonts) }
            val body = Buffer().apply {
                writeLine("BT /F1 24 Tf 60 760 Td (Pagina $p) Tj ET")
                writeLine("BT /F1 13 Tf 60 700 Td (Questo documento contiene un codice segreto da togliere.) Tj 0 -17 Td (La seconda riga prosegue il paragrafo fino in fondo.) Tj ET")
                writeLine("0.9 0.4 0.25 rg 60 560 200 60 re f")
            }
            d.insertPage(-1, d.addPage(Rect(0f, 0f, 595f, 842f), 0, res, body))
        }
        d.save(out.path, "compress")
        d.destroy()
        return out
    }

    fun form(out: File): File {
        out.writeText("""%PDF-1.7
1 0 obj<</Type/Catalog/Pages 2 0 R/AcroForm<</Fields[4 0 R 5 0 R]/DA(/Helv 12 Tf 0 g)/DR<</Font<</Helv 6 0 R>>>>>>>>endobj
2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj
3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 300 300]/Annots[4 0 R 5 0 R]>>endobj
4 0 obj<</Type/Annot/Subtype/Widget/FT/Tx/T(nome)/TU(Nome e cognome)/Rect[20 200 200 220]/F 4/P 3 0 R/DA(/Helv 12 Tf 0 g)>>endobj
5 0 obj<</Type/Annot/Subtype/Widget/FT/Btn/T(si)/Rect[20 150 40 170]/F 4/P 3 0 R/AS/Off/V/Off/AP<</N<</Yes 7 0 R/Off 8 0 R>>>>>>endobj
6 0 obj<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>endobj
7 0 obj<</Type/XObject/Subtype/Form/BBox[0 0 20 20]/Length 14>>stream
0 0 20 20 re f
endstream endobj
8 0 obj<</Type/XObject/Subtype/Form/BBox[0 0 20 20]/Length 0>>stream

endstream endobj
trailer<</Root 1 0 R/Size 9>>
%%EOF
""")
        return out
    }
}
