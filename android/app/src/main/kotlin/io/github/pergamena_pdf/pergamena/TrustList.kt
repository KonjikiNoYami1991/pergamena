package io.github.pergamena_pdf.pergamena

import org.bouncycastle.cert.X509CertificateHolder
import org.w3c.dom.Element
import java.io.InputStream
import java.security.MessageDigest
import java.time.Instant
import java.time.OffsetDateTime
import java.util.Base64
import javax.xml.parsers.DocumentBuilderFactory

/** Stato di un servizio in un certo periodo. */
class Period(
    val from: Instant, val status: String, val scope: Set<String>, val qualifications: List<Pair<Set<String>, Element?>>,
)

class TrustService(
    val type: String, val name: String, val provider: String, val certificates: List<X509CertificateHolder>,
    val keyIds: Set<String>, val keys: Set<String>, val history: List<Period>,
) {
    fun at(t: Instant): Period? = history.firstOrNull { it.from <= t }

    val shortName get() = Regex("(?:^|,)\\s*CN=([^,]+)").find(name)?.groupValues?.get(1)?.trim() ?: name.ifEmpty { provider }
}

/**
 * Trusted List italiana (AgID, eIDAS) inclusa nell'app: stessa copia e stesse regole di lettura di P7MReader.
 */
class TrustList(val number: String, val issued: Instant?, val nextUpdate: Instant?, val services: List<TrustService>) {
    val roots = services.filter { it.type in TRUSTED }.flatMap { it.certificates }
    private val byKey = HashMap<String, MutableList<TrustService>>()
    private val byKeyId = HashMap<String, MutableList<TrustService>>()

    init {
        for (s in services) {
            s.keys.forEach { byKey.getOrPut(it) { ArrayList() } += s }
            s.keyIds.forEach { byKeyId.getOrPut(it) { ArrayList() } += s }
        }
    }

    fun withKeyId(id: ByteArray?): List<TrustService> = id?.let { byKeyId[hex(it)] }.orEmpty()

    fun of(c: X509CertificateHolder): List<TrustService> {
        val out = LinkedHashSet(byKey[keyOf(c)].orEmpty())
        keyIdsOf(c).forEach { out += byKeyId[it].orEmpty() }
        return out.toList()
    }

    companion object {
        val TSA = setOf("TSA", "TSA/QTST", "TSA/TSS-QC", "TSA/TSS-AdESQCandQES")
        private val TRUSTED = setOf("CA/QC", "CA/PKC") + TSA
        val ACTIVE = setOf("granted", "recognisedatnationallevel", "undersupervision", "accredited", "supervisionincessation")

        fun keyOf(c: X509CertificateHolder) = hex(MessageDigest.getInstance("SHA-256").digest(c.subjectPublicKeyInfo.encoded))

        fun keyIdsOf(c: X509CertificateHolder): Set<String> {
            val out = HashSet<String>()
            Certs.keyId(c)?.let { out += hex(it) }
            out += hex(MessageDigest.getInstance("SHA-1").digest(c.subjectPublicKeyInfo.publicKeyData.octets))
            return out
        }

        private fun Element.kids(): List<Element> =
            (0 until childNodes.length).mapNotNull { childNodes.item(it) as? Element }

        private fun Element?.kid(name: String): Element? = this?.kids()?.firstOrNull { it.localName == name }
        private fun Element?.txt(): String = this?.textContent?.trim().orEmpty()
        private fun Element?.all(name: String): List<Element> = this?.getElementsByTagNameNS("*", name)
            ?.let { l -> (0 until l.length).map { l.item(it) as Element } }.orEmpty()

        private fun last(uri: String) = uri.trimEnd('/').substringAfterLast('/')

        private fun name(e: Element?): String =
            e?.kids().orEmpty().let { l -> l.firstOrNull { it.getAttribute("xml:lang") == "it" } ?: l.firstOrNull() }.txt()

        private fun instant(s: String): Instant? = try {
            if (s.isEmpty()) null else OffsetDateTime.parse(s).toInstant()
        } catch (_: java.time.DateTimeException) {
            null
        }

        private fun bytes(e: Element) = Base64.getMimeDecoder().decode(e.txt())

        fun read(input: InputStream): TrustList {
            val f = DocumentBuilderFactory.newInstance()
            f.isNamespaceAware = true
            val root = f.newDocumentBuilder().parse(input).documentElement
            require(root.localName == "TrustServiceStatusList") { t("Non è una Trusted List") }
            val scheme = root.kid("SchemeInformation")
            val services = ArrayList<TrustService>()
            for (tsp in root.kid("TrustServiceProviderList")?.kids().orEmpty()) {
                val provider = name(tsp.kid("TSPInformation").kid("TSPName"))
                for (srv in tsp.kid("TSPServices")?.kids().orEmpty()) {
                    val info = srv.kid("ServiceInformation") ?: continue
                    val nodes = listOf(info) + srv.kid("ServiceHistory")?.kids().orEmpty()
                    val certs = ArrayList<X509CertificateHolder>()
                    val ids = HashSet<String>()
                    for (n in nodes) {
                        val identity = n.kid("ServiceDigitalIdentity")
                        for (c in identity.all("X509Certificate")) runCatching { certs += X509CertificateHolder(bytes(c)) }
                        for (k in identity.all("X509SKI")) runCatching { ids += hex(bytes(k)) }
                    }
                    certs.forEach { ids += keyIdsOf(it) }
                    services += TrustService(
                        info.kid("ServiceTypeIdentifier").txt().substringAfterLast("/Svctype/"), name(info.kid("ServiceName")),
                        provider, certs, ids, certs.map { keyOf(it) }.toSet(),
                        nodes.map(::period).sortedByDescending { it.from },
                    )
                }
            }
            require(services.any { it.certificates.isNotEmpty() }) { t("Trusted List senza certificati") }
            return TrustList(
                scheme.kid("TSLSequenceNumber").txt(), instant(scheme.kid("ListIssueDateTime").txt()),
                instant(scheme.kid("NextUpdate").kid("dateTime").txt()), services,
            )
        }

        private fun period(n: Element): Period {
            val ext = n.kid("ServiceInformationExtensions")
            val scope = ext.all("AdditionalServiceInformation").map { last(it.kid("URI").txt()) }.filter { it.isNotEmpty() }.toSet()
            val quals = ext.all("QualificationElement").map { q ->
                q.all("Qualifier").map { last(it.getAttribute("uri")) }.toSet() to q.kid("CriteriaList")
            }
            return Period(instant(n.kid("StatusStartingTime").txt()) ?: Instant.MIN, last(n.kid("ServiceStatus").txt()), scope, quals)
        }

        private val KEY_USAGE = mapOf(
            "digitalSignature" to 0, "nonRepudiation" to 1, "keyEncipherment" to 2, "dataEncipherment" to 3,
            "keyAgreement" to 4, "keyCertSign" to 5, "crlSign" to 6, "encipherOnly" to 7, "decipherOnly" to 8,
        )

        /** Criteri di una QualificationElement (ETSI TS 119 612, 5.5.9.2). Quello che non si sa valutare non è soddisfatto. */
        fun matches(criteria: Element?, policies: Set<String>, usage: Set<Int>): Boolean {
            if (criteria == null) return true
            val r = ArrayList<Boolean>()
            for (c in criteria.kids()) when (c.localName) {
                "Description" -> Unit
                "KeyUsage" -> r += c.kids().filter { it.localName == "KeyUsageBit" }
                    .all { (KEY_USAGE[it.getAttribute("name")] in usage) == it.txt().equals("true", ignoreCase = true) }
                "PolicySet" -> r += c.all("Identifier").map { it.txt().replace("urn:oid:", "") }.let { it.isNotEmpty() && policies.containsAll(it) }
                "CriteriaList" -> r += matches(c, policies, usage)
                else -> r += false
            }
            return when (criteria.getAttribute("assert")) {
                "atLeastOne" -> r.any { it }
                "none" -> r.none { it }
                else -> r.all { it }
            }
        }
    }
}

fun hex(b: ByteArray): String = buildString(b.size * 2) {
    for (x in b) {
        append("0123456789abcdef"[x.toInt() shr 4 and 15])
        append("0123456789abcdef"[x.toInt() and 15])
    }
}
