package io.github.pergamena_pdf.pergamena

import org.bouncycastle.asn1.ASN1OctetString
import org.bouncycastle.asn1.DERIA5String
import org.bouncycastle.asn1.DEROctetString
import org.bouncycastle.asn1.ocsp.OCSPObjectIdentifiers
import org.bouncycastle.asn1.x509.AccessDescription
import org.bouncycastle.asn1.x509.AuthorityInformationAccess
import org.bouncycastle.asn1.x509.CRLDistPoint
import org.bouncycastle.asn1.x509.CRLReason
import org.bouncycastle.asn1.x509.DistributionPointName
import org.bouncycastle.asn1.x509.ExtendedKeyUsage
import org.bouncycastle.asn1.x509.Extension
import org.bouncycastle.asn1.x509.Extensions
import org.bouncycastle.asn1.x509.GeneralName
import org.bouncycastle.asn1.x509.GeneralNames
import org.bouncycastle.asn1.x509.IssuingDistributionPoint
import org.bouncycastle.asn1.x509.KeyPurposeId
import org.bouncycastle.cert.X509CRLHolder
import org.bouncycastle.cert.X509CertificateHolder
import org.bouncycastle.cert.ocsp.BasicOCSPResp
import org.bouncycastle.cert.ocsp.CertificateID
import org.bouncycastle.cert.ocsp.CertificateStatus
import org.bouncycastle.cert.ocsp.OCSPReqBuilder
import org.bouncycastle.cert.ocsp.OCSPResp
import org.bouncycastle.cert.ocsp.RevokedStatus
import org.bouncycastle.cms.CMSSignedData
import org.bouncycastle.operator.jcajce.JcaContentVerifierProviderBuilder
import org.bouncycastle.operator.jcajce.JcaDigestCalculatorProviderBuilder
import org.bouncycastle.util.Selector
import java.net.HttpURLConnection
import java.net.URL
import java.security.SecureRandom
import java.time.Duration
import java.time.Instant

/**
 * Chiede all'autorità che ha emesso un certificato se è stato revocato: prima OCSP, poi la lista CRL.
 * È l'unica parte dell'app che usa la rete, e solo quando la persona lo chiede. Al server arriva il numero
 * di serie del certificato, mai il documento.
 */
class Revocation(private val fetch: (url: String, body: ByteArray?) -> ByteArray? = ::http) {
    sealed class Answer {
        object Good : Answer()

        object Unknown : Answer()

        class Revoked(val at: Instant, val reason: String) : Answer()
    }

    private val answers = HashMap<X509CertificateHolder, Answer>()
    private val pages = HashMap<String, ByteArray?>()

    private fun get(url: String) = pages.getOrPut(url) { if (url.startsWith("http://") || url.startsWith("https://")) fetch(url, null) else null }

    private fun access(c: X509CertificateHolder, what: org.bouncycastle.asn1.ASN1ObjectIdentifier): List<String> =
        c.getExtension(Extension.authorityInfoAccess)?.let { e ->
            AuthorityInformationAccess.getInstance(e.parsedValue).accessDescriptions.filter { it.accessMethod == what }.mapNotNull { uri(it.accessLocation) }
        }.orEmpty()

    private fun uri(n: GeneralName) =
        if (n.tagNo == GeneralName.uniformResourceIdentifier) DERIA5String.getInstance(n.name).string.trim() else null

    /** Il certificato dell'emittente, dall'indirizzo scritto nel certificato stesso. Chi chiama ne controlla la firma. */
    fun issuer(c: X509CertificateHolder): X509CertificateHolder? = access(c, AccessDescription.id_ad_caIssuers).firstNotNullOfOrNull { url ->
        val data = get(url) ?: return@firstNotNullOfOrNull null
        try {
            X509CertificateHolder(data)
        } catch (_: Exception) {
            try {
                CMSSignedData(data).certificates.getMatches(null as Selector<X509CertificateHolder>?).firstOrNull { it.subject == c.issuer }
            } catch (_: Exception) {
                null
            }
        }
    }

    fun status(c: X509CertificateHolder, issuer: X509CertificateHolder, now: Instant): Answer = answers.getOrPut(c) {
        for (url in access(c, OCSPObjectIdentifiers.id_pkix_ocsp)) ask(url, c, issuer, now)?.let { return@getOrPut it }
        for (url in lists(c)) read(url, c, issuer, now)?.let { return@getOrPut it }
        Answer.Unknown
    }

    private fun ask(url: String, c: X509CertificateHolder, issuer: X509CertificateHolder, now: Instant): Answer? = try {
        val digests = JcaDigestCalculatorProviderBuilder().setProvider(Certs.provider).build()
        val id = CertificateID(digests.get(CertificateID.HASH_SHA1), issuer, c.serialNumber)
        val nonce = DEROctetString(DEROctetString(ByteArray(16).also(SecureRandom()::nextBytes)).encoded)
        val request = OCSPReqBuilder().addRequest(id)
            .setRequestExtensions(Extensions(Extension(OCSPObjectIdentifiers.id_pkix_ocsp_nonce, false, nonce))).build()
        val basic = fetch(url, request.encoded)?.let(::OCSPResp)?.takeIf { it.status == OCSPResp.SUCCESSFUL }?.responseObject as? BasicOCSPResp
        val echoed = basic?.getExtension(OCSPObjectIdentifiers.id_pkix_ocsp_nonce)
        when {
            basic == null || !signedFor(basic, issuer) -> null
            // Molti server rispondono senza nonce; se c'è, però, deve essere quello mandato.
            echoed != null && !echoed.extnValue.sameAs(nonce) -> null
            else -> basic.responses.firstOrNull { it.certID.serialNumber == c.serialNumber && it.certID.matchesIssuer(issuer, digests) }
                ?.takeIf { fresh(it.thisUpdate.toInstant(), it.nextUpdate?.toInstant(), now, Duration.ofDays(1)) }
                ?.let { r ->
                    when (val s = r.certStatus) {
                        CertificateStatus.GOOD -> Answer.Good
                        is RevokedStatus -> Answer.Revoked(s.revocationTime.toInstant(), if (s.hasRevocationReason()) reason(s.revocationReason) else "")
                        else -> null
                    }
                }
        }
    } catch (_: Exception) {
        null
    }

    private fun ASN1OctetString.sameAs(o: ASN1OctetString) = octets.contentEquals(o.octets)

    /** Firma l'emittente stesso, oppure un delegato con un certificato suo valido per rispondere OCSP. */
    private fun signedFor(r: BasicOCSPResp, issuer: X509CertificateHolder): Boolean {
        fun by(c: X509CertificateHolder) = r.isSignatureValid(JcaContentVerifierProviderBuilder().setProvider(Certs.provider).build(c))
        if (runCatching { by(issuer) }.getOrDefault(false)) return true
        val at = r.producedAt.toInstant()
        return r.certs.any { d ->
            val eku = d.getExtension(Extension.extendedKeyUsage)?.let { ExtendedKeyUsage.getInstance(it.parsedValue) }
            d.issuer == issuer.subject && eku?.hasKeyPurposeId(KeyPurposeId.id_kp_OCSPSigning) == true && Certs.signedBy(d, issuer) &&
                at >= d.notBefore.toInstant() && at <= d.notAfter.toInstant() && runCatching { by(d) }.getOrDefault(false)
        }
    }

    private fun lists(c: X509CertificateHolder): List<String> = c.getExtension(Extension.cRLDistributionPoints)?.let { e ->
        CRLDistPoint.getInstance(e.parsedValue).distributionPoints
            .filter { it.reasons == null && it.crlIssuer == null && it.distributionPoint?.type == DistributionPointName.FULL_NAME }
            .flatMap { GeneralNames.getInstance(it.distributionPoint.name).names.mapNotNull(::uri) }
    }.orEmpty()

    private fun read(url: String, c: X509CertificateHolder, issuer: X509CertificateHolder, now: Instant): Answer? = try {
        val crl = get(url)?.let { X509CRLHolder(pem(it)) }
        val scope = crl?.getExtension(Extension.issuingDistributionPoint)?.let { IssuingDistributionPoint.getInstance(it.parsedValue) }
        val ca = Certs.isCa(c)
        when {
            crl == null || crl.issuer != issuer.subject || !fresh(crl.thisUpdate.toInstant(), crl.nextUpdate?.toInstant(), now, Duration.ZERO) -> null
            crl.getExtension(Extension.deltaCRLIndicator) != null -> null
            scope != null && (scope.isIndirectCRL || scope.onlySomeReasons != null || scope.onlyContainsAttributeCerts() ||
                scope.onlyContainsUserCerts() && ca || scope.onlyContainsCACerts() && !ca) -> null
            !crl.isSignatureValid(JcaContentVerifierProviderBuilder().setProvider(Certs.provider).build(issuer)) -> null
            else -> crl.getRevokedCertificate(c.serialNumber)?.let { e ->
                val why = e.getExtension(Extension.reasonCode)?.let { CRLReason.getInstance(it.parsedValue).value.toInt() }
                Answer.Revoked(e.revocationDate.toInstant(), if (why == null) "" else reason(why))
            } ?: Answer.Good
        }
    } catch (_: Exception) {
        null
    }

    private fun pem(d: ByteArray): ByteArray = if (d.isNotEmpty() && d[0] == '-'.code.toByte()) {
        java.util.Base64.getMimeDecoder().decode(String(d, Charsets.ISO_8859_1).lines().filterNot { it.startsWith("-----") }.joinToString(""))
    } else {
        d
    }

    /** Una risposta vale se è di adesso: si tollera un'ora di orologio sbagliato. */
    private fun fresh(from: Instant, to: Instant?, now: Instant, without: Duration): Boolean {
        val hour = Duration.ofHours(1)
        if (from.minus(hour) > now) return false
        return if (to != null) to.plus(hour) > now else without > Duration.ZERO && from.plus(without) > now
    }

    companion object {
        private const val LIMIT = 40 shl 20

        private fun reason(n: Int) = when (n) {
            1 -> t("chiave compromessa")
            2 -> t("autorità compromessa")
            3 -> t("dati cambiati")
            4 -> t("sostituito")
            5 -> t("attività cessata")
            6 -> t("sospeso")
            9 -> t("privilegi ritirati")
            else -> ""
        }

        fun http(url: String, body: ByteArray?): ByteArray? {
            val c = URL(url).openConnection() as HttpURLConnection
            return try {
                c.connectTimeout = 6000
                c.readTimeout = 10_000
                c.setRequestProperty("User-Agent", "PDF")
                if (body != null) {
                    c.requestMethod = "POST"
                    c.doOutput = true
                    c.setRequestProperty("Content-Type", "application/ocsp-request")
                    c.setRequestProperty("Accept", "application/ocsp-response")
                    c.outputStream.use { it.write(body) }
                }
                if (c.responseCode != 200) return null
                c.inputStream.use { input ->
                    val out = java.io.ByteArrayOutputStream()
                    val buf = ByteArray(1 shl 16)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        if (out.size() > LIMIT) return null
                    }
                    out.toByteArray()
                }
            } catch (_: java.io.IOException) {
                null
            } finally {
                c.disconnect()
            }
        }
    }
}
