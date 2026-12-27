package io.github.pergamena_pdf.pergamena

import org.bouncycastle.cert.X509CertificateHolder
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assume.assumeTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.File
import java.time.Instant

/** Gli esiti devono coincidere con quelli di P7MReader (vedi android/tools/firme_di_prova.py). */
class SignaturesTest {
    @get:Rule
    val tmp = TemporaryFolder()

    @Before
    fun native() = assumeTrue("MuPDF nativo non disponibile", Samples.available)

    private fun res(name: String) = javaClass.getResourceAsStream("/firme/$name")!!.use { it.readBytes() }

    @Test
    fun stessi_esiti_di_p7mreader() {
        val expected = Json.parse(String(res("attesi.json"))) as Map<*, *>
        val verifier = Verifier(TrustList.read(res("lista.xml").inputStream()), listOf(X509CertificateHolder(res("radice.der"))),
            Instant.ofEpochSecond((expected["now"] as Number).toLong()))
        val wrong = ArrayList<String>()
        for ((name, want) in expected["files"] as Map<*, *>) {
            val f = File(tmp.root, name.toString()).apply { writeBytes(res(name.toString())) }
            val got = if (f.extension == "pdf") Engine.open(f).use { verifier.verify(f, it.pdf!!) } else verifier.verify(f.readBytes()).signatures
            fun line(m: Any?) = m.toString()
            val a = (want as List<*>).map { w ->
                val m = w as Map<*, *>
                // La revoca non si controlla mai e P7MReader, configurato allo stesso modo, la dà come informativa.
                line(listOf(m["field"], m["kind"], m["signer"], m["state"], m["indication"], m["sub"], m["value"], (m["checks"] as Map<*, *>).toSortedMap(compareBy { it.toString() })))
            }
            val b = got.map { r ->
                line(listOf(if (f.extension == "pdf") r.field else "", r.kind, r.signer, r.state.name.lowercase(), r.indication, r.subIndication, r.qualification,
                    r.checks.associate { it.code to it.state.name.lowercase() }.toSortedMap()))
            }
            if (a != b) wrong += "$name\n  atteso   $a\n  ottenuto $b\n  ${got.map { it.outcome }}"
        }
        assertTrue(wrong.joinToString("\n"), wrong.isEmpty())
    }

    @Test
    fun legge_la_trusted_list_inclusa() {
        val list = File("src/main/assets/TSL-IT.xml").takeIf { it.exists() } ?: File(System.getProperty("tsl").orEmpty())
        assumeTrue(list.exists())
        val tl = list.inputStream().use { TrustList.read(it) }
        assertEquals("226", tl.number)
        assertEquals(576, tl.services.size)
        assertEquals(1219, tl.services.sumOf { it.history.size })
    }

    @Test
    fun date_dei_pdf() {
        assertEquals(Instant.parse("2026-12-26T13:30:00Z"), Verifier.pdfDate("D:20261226143000+01'00'"))
        assertEquals(Instant.parse("2026-12-26T00:00:00Z"), Verifier.pdfDate("D:20261226"))
        assertEquals(null, Verifier.pdfDate("ieri"))
    }
}

/** Lettore JSON minimo: i test girano senza Android e senza altre librerie. */
private class Json(private val s: String) {
    private var i = 0

    private fun ws() {
        while (i < s.length && s[i].isWhitespace()) i++
    }

    private fun value(): Any? {
        ws()
        return when (s[i]) {
            '{' -> LinkedHashMap<String, Any?>().also { m -> items('}') { m[string().also { ws(); i++ }] = value() } }
            '[' -> ArrayList<Any?>().also { l -> items(']') { l += value() } }
            '"' -> string()
            else -> Regex("[-\\w.+]+").matchAt(s, i)!!.value.also { i += it.length }.let { it.toLongOrNull() ?: it }
        }
    }

    private fun items(end: Char, item: () -> Unit) {
        i++
        ws()
        while (s[i] != end) {
            item()
            ws()
            if (s[i] == ',') i++
            ws()
        }
        i++
    }

    private fun string(): String {
        ws()
        val b = StringBuilder()
        i++
        while (s[i] != '"') {
            if (s[i] == '\\') {
                i++
                if (s[i] == 'u') b.append(s.substring(i + 1, i + 5).toInt(16).toChar()).also { i += 4 } else b.append(if (s[i] == 'n') '\n' else s[i])
            } else {
                b.append(s[i])
            }
            i++
        }
        i++
        return b.toString()
    }

    companion object {
        fun parse(s: String) = Json(s).value()
    }
}
