package io.github.pergamena_pdf.pergamena

import android.graphics.Bitmap
import com.artifex.mupdf.fitz.PDFAnnotation
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File
import kotlin.math.abs

@RunWith(RobolectricTestRunner::class)
@GraphicsMode(GraphicsMode.Mode.NATIVE)
@Config(sdk = [36])
class ToolsTest {
    @get:Rule val dir = TemporaryFolder()

    @Before fun setUp() = assumeTrue(Samples.available)

    private fun sample(pages: Int = 5) = Engine.open(File(dir.root, "a.pdf").also { Samples.text(it, pages) })

    private fun picture(e: Engine, name: String, page: Int = 0) {
        val out = System.getProperty("shots")?.let(::File) ?: return
        val (w, h) = e.size(page)
        val b = Bitmap.createBitmap(e.render(page, 1.3f, 0, 0, (w * 1.3f).toInt(), (h * 1.3f).toInt()), (w * 1.3f).toInt(), (h * 1.3f).toInt(), Bitmap.Config.ARGB_8888)
        File(out, "$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private fun near(a: Box, b: Box, slack: Float = 2f) =
        assertTrue("$a / $b", abs(a.x0 - b.x0) < slack && abs(a.y0 - b.y0) < slack && abs(a.x1 - b.x1) < slack && abs(a.y1 - b.y1) < slack)

    private val scribble = Autograph.from(listOf((0..40).map { floatArrayOf(it * 8f, 60 + 50 * kotlin.math.sin(it / 3.0).toFloat(), it * 12f) }), 6f)!!

    @Test fun timbriEFirme() {
        for (turn in listOf(0, 90, 180, 270)) sample().use { e ->
            if (turn > 0) e.rotate(listOf(0), turn)
            val b = Box(100f, 300f, 100f + 60 * scribble.width, 360f)
            e.stampAutograph(0, b, scribble, 0xff1a3fa0.toInt())
            e.stampSymbol(0, Box(300f, 300f, 330f, 330f), Symbol.CHECK, 0xff2e7d32.toInt())
            e.stampText(0, 300f, 450f, "APPROVATO", "27/12/2026", 0xffc62828.toInt())
            val l = e.notes(0)
            assertEquals(3, l.size)
            near(b, l[0].box)
            val to = Box(200f, 100f, 200f + 120 * scribble.width, 220f)
            e.place(l[0], to)
            near(to, e.notes(0)[0].box)
            picture(e, "timbri-$turn")
            val before = e.render(0, 1f, 0, 0, 400, 500)
            assertTrue(e.flatten() == 3)
            assertEquals(0, e.notes(0).size)
            val after = e.render(0, 1f, 0, 0, 400, 500)
            val off = before.indices.count { abs((before[it] and 255) - (after[it] and 255)) > 60 }
            assertTrue("girata di $turn: $off pixel diversi", off < 60)
            e.undo()
            assertEquals(3, e.notes(0).size)
        }
    }

    @Test fun annotazioniCheSiRidimensionano() = sample().use { e ->
        e.ink(0, listOf(listOf(100f to 100f, 200f to 150f, 180f to 200f)), 0xff0000ff.toInt(), 2f)
        e.shape(0, Shape.ARROW, 100f, 300f, 200f, 350f, 0xff0000ff.toInt(), 2f)
        val n = e.notes(0)[0]
        e.place(n, Box(n.box.x0, n.box.y0, n.box.x0 + n.box.width * 2, n.box.y1))
        assertTrue(e.notes(0)[0].box.width > n.box.width * 1.8)
        assertEquals(PDFAnnotation.TYPE_LINE, e.notes(0)[1].type)
    }

    @Test fun fissaIModuli() {
        val e = Engine.open(Samples.form(File(dir.root, "m.pdf")))
        e.use {
            e.fill(e.fields(0)[0], "Ada Prova")
            e.flatten()
            assertEquals(0, e.fields(0).size)
            assertTrue(e.pieces(0).any { "Ada Prova" in it.text })
        }
    }

    @Test fun intervalli() {
        assertEquals(listOf(0, 1, 2, 4, 7, 8, 9), pageRange("1-3, 5; 8-", 10))
        assertEquals(listOf(2, 1, 0), pageRange("3-1", 10))
        assertNull(pageRange("0", 10))
        assertNull(pageRange("a", 10))
        assertNull(pageRange("11", 10))
    }

    @Test fun ritagliaFiligranaENumera() = sample().use { e ->
        e.rotate(listOf(1), 90)
        val (w, h) = e.size(1)
        e.crop(listOf(0, 1), 10f, 20f, 30f, 40f)
        assertEquals(w - 40, e.size(1).first, .5f)
        assertEquals(h - 60, e.size(1).second, .5f)
        e.uncrop(listOf(0, 1))
        assertEquals(w, e.size(1).first, .5f)
        e.watermark(listOf(0, 1), "BOZZA", 0xff888888.toInt(), .3f, true, true)
        e.pageLine(listOf(0, 1, 2, 3, 4), "Pagina # di ##", Spot.BOTTOM_CENTER, 10f, 0xff000000.toInt(), 1)
        assertTrue(e.pieces(1).any { it.text == "Pagina 2 di 5" })
        val trim = trims((0 until 5).map(e::size), (0 until 5).map(e::inked))
        assertEquals(5, trim.size)
        assertTrue(trim[2].width <= e.size(2).first)
        picture(e, "filigrana", 0)
        picture(e, "filigrana-ruotata", 1)
    }

    @Test fun foglietti() = sample(5).use { e ->
        val f = File(dir.root, "o.pdf")
        e.rotate(listOf(1), 90)
        e.stampSymbol(0, Box(100f, 300f, 130f, 330f), Symbol.CROSS, 0xffc62828.toInt())
        for ((how, n) in listOf(Imposition.TWO to 3, Imposition.FOUR to 2, Imposition.BOOKLET to 4)) {
            e.impose(how, f)
            Engine.open(f).use { o ->
                assertEquals(n, o.pageCount)
                picture(o, "imposta-$how")
                assertTrue(o.plainText().isNotBlank())
            }
        }
        assertEquals(5, e.pageCount)
    }

    @Test fun segnalibri() = sample(5).use { e ->
        e.addBookmark("Terzo", 2)
        e.addBookmark("Primo", 0)
        e.addBookmark("Quinto", 4)
        assertEquals(listOf("Primo" to 0, "Terzo" to 2, "Quinto" to 4), e.outline().map { it.title to it.page })
        e.renameBookmark(1, "Tre")
        e.deleteBookmark(0)
        assertEquals(listOf("Tre" to 2, "Quinto" to 4), e.outline().map { it.title to it.page })
        assertEquals(listOf(2, 2, 1), chapters(e.outline(), 5).map { it.second.size })
        val f = File(dir.root, "s.pdf")
        e.save(f)
        Engine.open(f).use { assertEquals("Tre", it.outline()[0].title) }
        e.setMeta(mapOf(META[0].second to "Città", META[1].second to "Ada"))
        assertEquals("Città", e.title())
    }

    @Test fun confronta() {
        assertEquals(listOf(0 to 0, 1 to 2, 2 to 3), common(listOf("a", "b", "c"), listOf("a", "x", "b", "c", "d")))
        val f = File(dir.root, "vecchio.pdf")
        sample().use { e ->
            e.save(f)
            val p = e.pieces(0).first { it.text.length > 20 }
            e.rewrite(p, p.text.replaceFirst(p.text.split(' ')[1], "tutt'altro"))
            Engine.open(f).use { old ->
                val d = e.compare(old)
                assertEquals(1 to 1, d.added to d.removed)
            }
            assertEquals(3, e.notes(0).size)
        }
    }

    @Test fun alleggerisce() = sample().use { e ->
        val b = Bitmap.createBitmap(2400, 1800, Bitmap.Config.ARGB_8888)
        val r = java.util.Random(1)
        val px = IntArray(2400 * 1800) { i -> 0xff000000.toInt() or ((i % 2400) * 255 / 2400 shl 16) or ((i / 2400) * 255 / 1800 shl 8) or r.nextInt(40) }
        b.setPixels(px, 0, 2400, 0, 0, 2400, 1800)
        for (type in listOf(Bitmap.CompressFormat.PNG to "p.png", Bitmap.CompressFormat.JPEG to "p.jpg")) {
            val f = File(dir.root, type.second).also { o -> o.outputStream().use { b.compress(type.first, 95, it) } }
            e.addPicture(0, f, Box(50f, 300f, 450f, 600f))
        }
        val heavy = File(dir.root, "g.pdf")
        val light = File(dir.root, "l.pdf")
        e.save(heavy)
        assertEquals(2, e.shrink(light, Weight.SMALL))
        assertTrue("${heavy.length()} -> ${light.length()}", light.length() < heavy.length() / 4)
        Engine.open(light).use { picture(it, "leggero") }
    }

    @Test fun esportaInWord() = sample().use { e ->
        val f = File(dir.root, "a.docx")
        e.convert(f, "docx")
        java.util.zip.ZipFile(f).use { z -> assertTrue(z.getInputStream(z.getEntry("word/document.xml")).readBytes().decodeToString().contains("<w:t")) }
        System.getProperty("shots")?.let { f.copyTo(File(it, "a.docx"), true) }
        Unit
    }
}
