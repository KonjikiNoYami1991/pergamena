package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.Document
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.PDFObject
import org.bouncycastle.asn1.ASN1GeneralizedTime
import org.bouncycastle.asn1.ASN1InputStream
import org.bouncycastle.asn1.ASN1ObjectIdentifier
import org.bouncycastle.asn1.ASN1Sequence
import org.bouncycastle.asn1.ASN1UTCTime
import org.bouncycastle.asn1.cms.CMSAttributes
import org.bouncycastle.asn1.cms.ContentInfo
import org.bouncycastle.asn1.ess.SigningCertificate
import org.bouncycastle.asn1.ess.SigningCertificateV2
import org.bouncycastle.asn1.pkcs.PKCSObjectIdentifiers
import org.bouncycastle.asn1.pkcs.RSAPublicKey
import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.asn1.x500.style.BCStyle
import org.bouncycastle.asn1.x500.style.IETFUtils
import org.bouncycastle.asn1.x509.AuthorityKeyIdentifier
import org.bouncycastle.asn1.x509.BasicConstraints
import org.bouncycastle.asn1.x509.CertificatePolicies
import org.bouncycastle.asn1.x509.ExtendedKeyUsage
import org.bouncycastle.asn1.x509.Extension
import org.bouncycastle.asn1.x509.KeyPurposeId
import org.bouncycastle.asn1.x509.KeyUsage
import org.bouncycastle.asn1.x509.SubjectKeyIdentifier
import org.bouncycastle.cert.X509CertificateHolder
import org.bouncycastle.cms.CMSException
import org.bouncycastle.cms.CMSProcessableByteArray
import org.bouncycastle.cms.CMSSignedData
import org.bouncycastle.cms.CMSSignerDigestMismatchException
import org.bouncycastle.cms.SignerInformation
import org.bouncycastle.cms.jcajce.JcaSimpleSignerInfoVerifierBuilder
import org.bouncycastle.jce.provider.BouncyCastleProvider
import org.bouncycastle.openssl.jcajce.JcaPEMKeyConverter
import org.bouncycastle.operator.DefaultAlgorithmNameFinder
import org.bouncycastle.operator.jcajce.JcaContentVerifierProviderBuilder
import org.bouncycastle.tsp.TimeStampToken
import org.bouncycastle.util.Selector
import java.io.File
import java.security.MessageDigest
import java.time.Instant
import java.time.LocalDateTime
import java.time.ZoneId
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Base64

enum class State { NONE, OK, WARN, ERROR }

class Check(val code: String, val name: String, val state: State, val detail: String, val value: String = "")

class SignatureReport(
    val field: String, val kind: String, val timestamp: Boolean, val signer: String, val signerId: String, val organization: String,
    val issuer: String, val date: Instant?, val dateSource: String, val reason: String, val place: String,
    val checks: List<Check>, val state: State, val outcome: String, val indication: String, val subIndication: String,
    val qualification: String,
)

/** Che cosa c'è in una busta .p7m: le firme, dalla più esterna, e il documento, se la busta lo contiene. */
class Envelope(val signatures: List<SignatureReport>, val content: ByteArray?, val levels: Int)

/** Funzioni sui certificati, comuni alla verifica e alla Trusted List. */
object Certs {
    val provider = BouncyCastleProvider()

    fun keyId(c: X509CertificateHolder): ByteArray? =
        c.getExtension(Extension.subjectKeyIdentifier)?.let { runCatching { SubjectKeyIdentifier.getInstance(it.parsedValue).keyIdentifier }.getOrNull() }

    fun authorityKeyId(c: X509CertificateHolder): ByteArray? =
        c.getExtension(Extension.authorityKeyIdentifier)
            ?.let { runCatching { AuthorityKeyIdentifier.getInstance(it.parsedValue).keyIdentifierOctets }.getOrNull() }

    fun attr(n: X500Name, id: ASN1ObjectIdentifier): String =
        n.getRDNs(id).firstOrNull()?.first?.value?.let { IETFUtils.valueToString(it).replace("\\", "") }.orEmpty()

    fun name(n: X500Name) = attr(n, BCStyle.CN).ifEmpty { attr(n, BCStyle.O) }

    fun selfIssued(c: X509CertificateHolder) = c.issuer == c.subject

    fun isCa(c: X509CertificateHolder) =
        c.getExtension(Extension.basicConstraints)?.let { BasicConstraints.getInstance(it.parsedValue).isCA } ?: (c.versionNumber < 3)

    fun signedBy(c: X509CertificateHolder, issuer: X509CertificateHolder): Boolean = try {
        c.isSignatureValid(JcaContentVerifierProviderBuilder().setProvider(provider).build(issuer))
    } catch (_: Exception) {
        false
    }

    fun usage(c: X509CertificateHolder): Set<Int> {
        val ku = c.getExtension(Extension.keyUsage)?.let { KeyUsage.getInstance(it.parsedValue) } ?: return emptySet()
        val bits = intArrayOf(KeyUsage.digitalSignature, KeyUsage.nonRepudiation, KeyUsage.keyEncipherment, KeyUsage.dataEncipherment,
            KeyUsage.keyAgreement, KeyUsage.keyCertSign, KeyUsage.cRLSign, KeyUsage.encipherOnly, KeyUsage.decipherOnly)
        return bits.indices.filter { ku.hasUsages(bits[it]) }.toSet()
    }
}

/**
 * Verifica delle firme PAdES con le regole di P7MReader (https://github.com/KonjikiNoYami1991/P7MReader, GPL-3.0),
 * portate in Kotlin. Senza [online] la revoca non si controlla e l'esito lo dice.
 */
class Verifier(
    private val list: TrustList?, systemRoots: List<X509CertificateHolder> = emptyList(), private val now: Instant = Instant.now(),
    private val password: String? = null, private val online: Revocation? = null,
) {
    private val roots = LinkedHashSet(list?.roots.orEmpty() + systemRoots)
    private val bySubject = roots.groupBy { it.subject }

    fun verify(file: File, pdf: PDFDocument): List<SignatureReport> =
        fields(pdf).map { f ->
            try {
                one(file, f)
            } catch (e: Exception) {
                unreadable(f.name, e)
            }
        }

    private fun unreadable(name: String, e: Exception): SignatureReport {
        val c = Check("certificato", t("Lettura della firma"), State.ERROR, t("firma non leggibile ({0})", e.javaClass.simpleName))
        return SignatureReport(name, t("Firma"), false, t("Sconosciuto"), "", "", "", null, "", "", "", listOf(c), State.ERROR,
            "${c.name}: ${c.detail}", "INDETERMINATE", "FORMAT_FAILURE", "Unknown")
    }

    /** Verifica un .p7m, anche con più buste una dentro l'altra e con le controfirme. */
    fun verify(p7m: ByteArray): Envelope {
        val out = ArrayList<SignatureReport>()
        var data = p7m
        var level = 0
        while (true) {
            val sd = envelope(data) ?: throw IllegalArgumentException(t("Il file non è una busta P7M valida"))
            val content = sd.signedContent?.content as? ByteArray
            val certs = everyone(sd)
            for (si in sd.signerInfos.signers) signer(si, certs, content, level, t("Firma"), 0, out)
            if (content == null || content.isEmpty() || level >= 6 || !looksLikeEnvelope(content) || envelope(content) == null) {
                return Envelope(out, content?.takeIf { it.isNotEmpty() }, level + 1)
            }
            data = content
            level++
        }
    }

    private fun signer(si: SignerInformation, certs: List<X509CertificateHolder>, content: ByteArray?, level: Int, kind: String, depth: Int, out: MutableList<SignatureReport>) {
        out += try {
            @Suppress("UNCHECKED_CAST")
            val cert = certs.firstOrNull { (si.sid as Selector<X509CertificateHolder>).match(it) }
            val checks = ArrayList<Check>()
            val declared = signingTime(si)
            if (cert != null) {
                val (intact, message) = when {
                    kind != t("Firma") -> try {
                        if (valid(si, cert)) true to t("la controfirma corrisponde alla firma") else false to t("impronta o firma crittografica non valide")
                    } catch (_: CMSSignerDigestMismatchException) {
                        false to t("l'impronta non corrisponde alla firma controfirmata")
                    }
                    content == null -> null to t("firma detached: documento originale non incluso nel file")
                    else -> try {
                        if (valid(si, cert)) {
                            true to t("impronta e firma crittografica verificate: documento integro")
                        } else {
                            false to t("firma crittografica non valida: documento alterato o firma corrotta")
                        }
                    } catch (_: CMSSignerDigestMismatchException) {
                        false to t("l'impronta del contenuto non corrisponde: documento alterato dopo la firma")
                    } catch (e: Exception) {
                        null to t("verifica non eseguibile ({0})", e.javaClass.simpleName)
                    }
                }
                checks += Check("integrita", t("Integrità del documento"),
                    when (intact) { true -> State.OK; false -> State.ERROR; null -> State.WARN }, message)
            }
            judge(if (level == 0) "" else t("Busta interna {0}", level + 1), kind, false, si, cert, certs, checks, "", declared,
                if (declared != null) t("dichiarata nella firma") else "", "", "")
        } catch (e: Exception) {
            unreadable("", e)
        }
        if (depth < 4) si.counterSignatures.signers.forEach { signer(it, certs, null, level, t("Controfirma"), depth + 1, out) }
    }

    private fun everyone(sd: CMSSignedData) = sd.certificates.getMatches(null as Selector<X509CertificateHolder>?).toList()

    private class SignedField(val name: String, val value: PDFObject, val lock: PDFObject?)

    private fun fields(pdf: PDFDocument): List<SignedField> {
        val out = ArrayList<SignedField>()
        val seen = HashSet<Int>()
        fun walk(o: PDFObject, prefix: String, type: String) {
            if (o.isIndirect && !seen.add(o.asIndirect())) return
            val part = o.get("T").text()
            val name = listOf(prefix, part).filter(String::isNotEmpty).joinToString(".")
            val ft = o.get("FT").let { if (it != null && it.isName) it.asName() else type }
            val v = o.get("V")
            if (ft == "Sig" && v != null && v.isDictionary) out += SignedField(name, v, o.get("Lock"))
            val kids = o.get("Kids")
            if (kids != null && kids.isArray) for (i in 0 until kids.size()) walk(kids.get(i), name, ft)
        }
        val top = pdf.trailer.get("Root")?.get("AcroForm")?.get("Fields")
        if (top != null && top.isArray) for (i in 0 until top.size()) walk(top.get(i), "", "")
        return out.sortedBy { t -> t.value.get("ByteRange")?.takeIf { it.isArray && it.size() == 4 }?.let { it.get(2).asInteger() + it.get(3).asInteger() } ?: 0 }
    }

    private fun PDFObject?.text(): String = if (this != null && isString) asString().orEmpty() else ""

    private fun one(file: File, f: SignedField): SignatureReport {
        val value = f.value
        val br = value.get("ByteRange")
        require(br != null && br.isArray && br.size() == 4) { "ByteRange" }
        val (a, b, c, d) = List(4) { br.get(it).asInteger().toLong() }
        val length = file.length()
        require(a == 0L && b > 0 && c > b && d >= 0 && c + d <= length && c - b < 64L shl 20) { "ByteRange" }
        val raw = file.inputStream().use { it.readBytes() }
        val signed = ByteArray((b + d).toInt())
        raw.copyInto(signed, 0, 0, b.toInt())
        raw.copyInto(signed, b.toInt(), c.toInt(), (c + d).toInt())
        // Lo spazio non firmato deve contenere la firma e nient'altro.
        val gapOk = raw[b.toInt()] == '<'.code.toByte() && raw[c.toInt() - 1] == '>'.code.toByte()
        // Dopo la firma lo spazio è riempito di zeri: si tiene solo il primo oggetto ASN.1.
        val der = ASN1InputStream(unhex(raw, b.toInt() + 1, c.toInt() - 1)).use { it.readObject().encoded }

        val docStamp = value.get("Type").let { it != null && it.isName && it.asName() == "DocTimeStamp" } ||
            value.get("SubFilter").let { it != null && it.isName && it.asName() == "ETSI.RFC3161" }
        val embedded = CMSSignedData(der)
        val si = embedded.signerInfos.signers.first()
        val certs = everyone(embedded)
        @Suppress("UNCHECKED_CAST")
        val cert = embedded.certificates.getMatches(si.sid as Selector<X509CertificateHolder>).firstOrNull()
        val checks = ArrayList<Check>()

        // integrità e modifiche successive
        val (intact, message) = integrity(der, embedded, cert, signed, docStamp)
        checks += Check("integrita", t("Integrità del documento"),
            when (intact) { true -> if (gapOk) State.OK else State.ERROR; false -> State.ERROR; null -> State.WARN },
            if (gapOk) message else t("la firma lascia scoperta una parte del file"))
        if (intact != false) changes(raw, value, f.lock, c + d, length)?.let { checks += it }

        // date
        val declared = signingTime(si)
        val m = pdfDate(value.get("M").text())
        val genTime = if (docStamp) TimeStampToken(embedded).timeStampInfo.genTime.toInstant() else null
        val (date, source) = when {
            genTime != null -> genTime to t("marca temporale")
            declared != null -> declared to t("dichiarata nella firma")
            m != null -> m to t("dichiarata nel PDF")
            else -> null to ""
        }
        val stampNote = if (!docStamp) "" else if (intact == true) t("marca del documento: {0}", message) else t("marca del documento non valida: {0}", message)
        return judge(f.name, if (docStamp) t("Marca temporale del documento") else t("Firma"), docStamp, si, cert, certs, checks, stampNote, date, source, value.get("Reason").text(), value.get("Location").text())
    }

    /** I controlli uguali per PDF e P7M: certificato, date, catena, revoca, algoritmi. */
    private fun judge(
        field: String, kind: String, docStamp: Boolean, si: SignerInformation, cert: X509CertificateHolder?, certs: List<X509CertificateHolder>,
        checks: ArrayList<Check>, stampNote: String, date: Instant?, source: String, reason: String, place: String,
    ): SignatureReport {
        fun report(): SignatureReport {
            val bad = checks.firstOrNull { it.state == State.ERROR } ?: checks.firstOrNull { it.state == State.WARN }
            val by = checks.associateBy { it.code }
            val stampOk = by["marca"]?.state == State.OK
            val (ind, sub) = indication(by, cert != null, stampOk)
            val subject = cert?.subject
            val person = subject?.let { s -> listOf(Certs.attr(s, BCStyle.GIVENNAME), Certs.attr(s, BCStyle.SURNAME)).filter(String::isNotEmpty).joinToString(" ") }.orEmpty()
            val org = subject?.let { Certs.attr(it, BCStyle.O) }.orEmpty()
            val q = by["qualificazione"]
            return SignatureReport(
                field, kind, docStamp, subject?.let { Certs.attr(it, BCStyle.CN) }.orEmpty().ifEmpty { person }.ifEmpty { org }.ifEmpty { t("Sconosciuto") },
                subject?.let { Certs.attr(it, BCStyle.SERIALNUMBER) }.orEmpty(), org, cert?.issuer?.let { Certs.name(it) }.orEmpty(),
                date, source, reason, place, checks, bad?.state ?: State.OK,
                bad?.let { "${it.name}: ${it.detail}" } ?: if (q?.state == State.OK) {
                    t("Firma valida e qualificata eIDAS: integrità, certificato, catena e qualificazione verificati")
                } else {
                    t("Firma valida: integrità, certificato e catena di fiducia verificati")
                }, ind, sub, q?.value.orEmpty(),
            )
        }
        if (cert == null) {
            checks += Check("certificato", t("Certificato"), State.ERROR, t("non presente nella firma"))
            return report()
        }

        // marca temporale
        var stamp: Instant? = null
        if (docStamp) {
            checks += Check("marca", t("Marca temporale"), if (checks[0].state == State.OK) State.OK else State.WARN, stampNote)
        } else {
            checks += binding(si, cert)
            val (check, at) = timestamp(si)
            checks += check
            if (check.state == State.OK) stamp = at
        }
        checks += certificate(cert, certs, date, stamp, docStamp)
        checks += algorithms(si, cert)
        if (!docStamp) {
            checks += keyUsage(cert)
            if (stamp == null) dates(date, cert)?.let { checks += it }
        }
        return report()
    }

    private fun unhex(raw: ByteArray, from: Int, to: Int): ByteArray {
        val digits = ByteArray(to - from)
        var n = 0
        for (i in from until to) {
            val v = Character.digit(raw[i].toInt().toChar(), 16)
            if (v >= 0) digits[n++] = v.toByte() else require(raw[i].toInt().toChar().isWhitespace()) { "Contents" }
        }
        return ByteArray(n / 2) { (digits[2 * it].toInt() shl 4 or digits[2 * it + 1].toInt()).toByte() }
    }

    private fun integrity(der: ByteArray, sd: CMSSignedData, cert: X509CertificateHolder?, data: ByteArray, stamp: Boolean): Pair<Boolean?, String> {
        val good = true to t("impronta e firma crittografica verificate")
        val altered = false to t("impronta o firma crittografica non valide: documento alterato o firma corrotta")
        if (cert == null) return null to t("certificato del firmatario assente")
        return try {
            val inside = sd.signedContent?.content as? ByteArray
            val used = when {
                stamp -> {
                    val info = TimeStampToken(sd).timeStampInfo
                    if (!digest(info.messageImprintAlgOID, data).contentEquals(info.messageImprintDigest)) return altered
                    sd
                }
                inside != null -> {                                 // adbe.pkcs7.sha1: dentro c'è l'impronta SHA-1
                    if (!MessageDigest.getInstance("SHA-1").digest(data).contentEquals(inside)) return altered
                    sd
                }
                else -> CMSSignedData(CMSProcessableByteArray(data), der)
            }
            if (valid(used.signerInfos.signers.first(), cert)) good else altered
        } catch (_: CMSSignerDigestMismatchException) {
            altered
        } catch (e: Exception) {
            null to t("verifica non eseguibile ({0})", e.javaClass.simpleName)
        }
    }

    /** Con la sola chiave pubblica: la validità del certificato si giudica a parte, alla data giusta. */
    private fun valid(si: SignerInformation, cert: X509CertificateHolder): Boolean {
        val key = JcaPEMKeyConverter().setProvider(Certs.provider).getPublicKey(cert.subjectPublicKeyInfo)
        return try {
            si.verify(JcaSimpleSignerInfoVerifierBuilder().setProvider(Certs.provider).build(key))
        } catch (e: CMSSignerDigestMismatchException) {
            throw e
        } catch (e: CMSException) {
            if (e.cause is java.security.SignatureException) false else throw e
        }
    }

    private fun digest(oid: ASN1ObjectIdentifier, data: ByteArray): ByteArray =
        MessageDigest.getInstance(oid.id, Certs.provider).digest(data)

    private fun changes(raw: ByteArray, value: PDFObject, lock: PDFObject?, end: Long, length: Long): Check? {
        val name = t("Modifiche dopo la firma")
        if (end == length) return Check("modifiche", name, State.OK, t("La firma copre l'intero file: documento non modificato dopo la firma"))
        val tail = String(raw, maxOf(0, end.toInt() - 1024), minOf(1024, end.toInt()), Charsets.ISO_8859_1)
        if ("%%EOF" !in tail) return Check("modifiche", name, State.WARN, t("La firma non copre l'intero file"))
        val rest = String(raw, end.toInt(), (length - end).toInt(), Charsets.ISO_8859_1)
        if (rest.isBlank()) return Check("modifiche", name, State.OK, t("Documento non modificato dopo la firma"))
        return when (compare(raw, end.toInt(), value, permission(value, lock))) {
            Revisions.Result.SAME -> Check("modifiche", name, State.OK, t("Documento non modificato dopo la firma"))
            Revisions.Result.VALIDATION -> Check("modifiche", name, State.WARN,
                t("Dopo la firma sono state aggiunte modifiche consentite (aggiornamenti di validazione a lungo termine)"))
            Revisions.Result.FORMS -> Check("modifiche", name, State.WARN, t("Dopo la firma sono state aggiunte modifiche consentite (compilazione di moduli)"))
            Revisions.Result.FORBIDDEN -> Check("modifiche", name, State.ERROR, t("Il documento contiene modifiche che il firmatario non ha ammesso"))
            Revisions.Result.CHANGED -> Check("modifiche", name, State.ERROR, t("Il documento risulta MODIFICATO dopo la firma"))
            null -> Check("modifiche", name, State.WARN, t("Il file è cresciuto dopo la firma e le aggiunte non si riescono a esaminare"))
        }
    }

    /** Che cosa ammette dopo di sé la firma (DocMDP), o il blocco del suo campo: 1 niente, 2 i moduli, 3 anche le note. */
    private fun permission(value: PDFObject, lock: PDFObject?): Int? {
        val refs = value.get("Reference")
        val own = if (refs != null && refs.isArray) {
            (0 until refs.size()).map { refs.get(it) }.firstOrNull { it.get("TransformMethod").let { m -> m != null && m.isName && m.asName() == "DocMDP" } }
        } else {
            null
        }
        val p = if (own != null) own.get("TransformParams")?.get("P") else lock?.get("P")
        return if (p != null && p.isNumber) p.asInteger() else null
    }

    private fun compare(raw: ByteArray, end: Int, value: PDFObject, permission: Int?): Revisions.Result? {
        val opened = ArrayList<PDFDocument>()
        fun open(data: ByteArray) = (Document.openDocument(data, "application/pdf") as PDFDocument).also {
            opened += it
            if (it.needsPassword() && password != null) it.authenticatePassword(password)
        }
        return try {
            Revisions(open(raw.copyOf(end)), open(raw), value, permission).compare()
        } catch (_: RuntimeException) {
            null
        } finally {
            opened.forEach { it.destroy() }
        }
    }

    private fun signingTime(si: SignerInformation): Instant? = try {
        when (val v = si.signedAttributes?.get(CMSAttributes.signingTime)?.attrValues?.getObjectAt(0)) {
            is ASN1UTCTime -> v.adjustedDate.toInstant()
            is ASN1GeneralizedTime -> v.date.toInstant()
            else -> null
        }
    } catch (_: java.text.ParseException) {
        null
    }

    private fun binding(si: SignerInformation, cert: X509CertificateHolder): Check {
        val name = t("Legame firma-certificato")
        val attrs = si.signedAttributes
        val v2 = attrs?.get(PKCSObjectIdentifiers.id_aa_signingCertificateV2)
        val v1 = attrs?.get(PKCSObjectIdentifiers.id_aa_signingCertificate)
        val same = when {
            v2 != null -> SigningCertificateV2.getInstance(v2.attrValues.getObjectAt(0)).certs[0]
                .let { digest(it.hashAlgorithm.algorithm, cert.encoded).contentEquals(it.certHash) }
            v1 != null -> SigningCertificate.getInstance(v1.attrValues.getObjectAt(0)).certs[0]
                .let { MessageDigest.getInstance("SHA-1").digest(cert.encoded).contentEquals(it.certHash) }
            else -> return Check("legame", name, State.NONE, t("attributo signing-certificate assente"))
        }
        return if (same) {
            Check("legame", name, State.OK, t("l'attributo signing-certificate corrisponde al certificato usato"))
        } else {
            Check("legame", name, State.ERROR, t("l'attributo signing-certificate indica un certificato diverso da quello usato"))
        }
    }

    private fun timestamp(si: SignerInformation): Pair<Check, Instant?> {
        fun c(s: State, d: String) = Check("marca", t("Marca temporale"), s, d)
        val attr = si.unsignedAttributes?.get(PKCSObjectIdentifiers.id_aa_signatureTimeStampToken)
            ?: return c(State.NONE, t("assente: la data di firma è solo dichiarata")) to null
        return try {
            val sd = CMSSignedData(attr.attrValues.getObjectAt(0).toASN1Primitive().encoded)
            val info = TimeStampToken(sd).timeStampInfo
            val at = info.genTime.toInstant()
            if (!digest(info.messageImprintAlgOID, si.signature).contentEquals(info.messageImprintDigest)) {
                return c(State.WARN, t("l'impronta della marca non corrisponde alla firma: marca non valida")) to at
            }
            val signer = sd.signerInfos.signers.first()
            @Suppress("UNCHECKED_CAST")
            val cert = sd.certificates.getMatches(signer.sid as Selector<X509CertificateHolder>).firstOrNull()
                ?: return c(State.WARN, t("certificato della TSA non incluso nella marca")) to at
            if (!valid(signer, cert)) return c(State.WARN, t("firma della marca non valida")) to at
            val all = sd.certificates.getMatches(null as Selector<X509CertificateHolder>?).toList()
            val checks = certificate(cert, all, at, null, true)
            val tsa = Certs.name(cert.subject).ifEmpty { "TSA" }
            checks.firstOrNull { it.state == State.ERROR }?.let { return c(State.WARN, t("certificato TSA non attendibile: {0}", it.detail)) to at }
            if (checks.none { it.code == "catena" && it.state == State.OK }) {
                // Senza una catena fino a una radice attendibile chiunque potrebbe scrivere la data che vuole.
                val why = checks.firstOrNull { it.state == State.WARN }?.detail ?: t("catena sconosciuta")
                return c(State.WARN, t("certificato TSA non attendibile: {0}", why)) to at
            }
            val q = checks.any { it.code == "qualificazione" && it.state == State.OK }
            c(State.OK, t("marca {0} emessa da {1} il {2}", if (q) t("temporale qualificata eIDAS") else t("valida"), tsa, dateTime(at))) to at
        } catch (e: Exception) {
            c(State.WARN, t("marca non verificabile ({0})", e.javaClass.simpleName)) to null
        }
    }

    // ---- certificato, catena, Trusted List

    private fun issuerOf(c: X509CertificateHolder, extra: List<X509CertificateHolder>): X509CertificateHolder? {
        val aki = Certs.authorityKeyId(c)
        fun fits(i: X509CertificateHolder) = i.subject == c.issuer && (aki == null || Certs.keyId(i).let { it == null || it.contentEquals(aki) })
        return (extra.asSequence() + bySubject[c.issuer].orEmpty().asSequence()).firstOrNull(::fits)
            ?: if (Certs.selfIssued(c)) null else online?.issuer(c)?.takeIf(::fits)
    }

    /** Revoca di ogni certificato fino alla radice esclusa. L'esito peggiore decide. */
    private fun revoked(cert: X509CertificateHolder, extra: List<X509CertificateHolder>, moment: Instant?): Check {
        fun r(s: State, d: String) = Check("revoca", t("Revoca"), s, d)
        val net = online ?: return r(State.NONE, t("non controllata: il controllo in rete è spento"))
        var unknown = false
        var c = cert
        for (step in 0 until 10) {
            if (c in roots) break
            val issuer = issuerOf(c, extra) ?: break
            when (val a = net.status(c, issuer, now)) {
                is Revocation.Answer.Revoked -> if (moment == null || a.at <= moment) {
                    val who = if (c === cert) t("certificato REVOCATO") else t("certificato dell'autorità «{0}» REVOCATO", Certs.name(c.subject))
                    return r(State.ERROR, t("{0} il {1}", who, dateTime(a.at)) + if (a.reason.isEmpty()) "" else " (${a.reason})")
                }
                Revocation.Answer.Good -> Unit
                Revocation.Answer.Unknown -> unknown = true
            }
            c = issuer
        }
        return if (unknown) {
            r(State.WARN, t("stato non determinabile: server OCSP/CRL non raggiungibili o senza risposta utile"))
        } else {
            r(State.OK, t("nessuna revoca risultante da OCSP/CRL"))
        }
    }

    private fun certificate(cert: X509CertificateHolder, extra: List<X509CertificateHolder>, signedAt: Instant?, stamp: Instant?, tsa: Boolean): List<Check> {
        val from = cert.notBefore.toInstant()
        val to = cert.notAfter.toInstant()
        val moment = when {
            tsa -> signedAt
            stamp != null -> stamp
            to < now && signedAt != null -> signedAt
            else -> null
        }
        val at = moment ?: now
        problem(cert, extra, at, moment, from, to, tsa)?.let { return listOf(it) }
        val revocation = revoked(cert, extra, moment)
        if (revocation.state == State.ERROR) return listOf(revocation)
        val period = t("dal {0} al {1}", day(from), day(to))
        val validity = when {
            tsa -> Check("validita", t("Validità del certificato"), State.OK, t("valido al momento della marca ({0})", period))
            stamp != null -> Check("validita", t("Validità del certificato"), State.OK, t("valido alla data della marca temporale, {0} ({1})", dateTime(stamp), period))
            moment != null -> Check("validita", t("Validità del certificato"), State.WARN,
                t("scaduto il {0}: valido solo alla data di firma dichiarata dal firmatario, senza marca temporale opponibile", day(to)))
            else -> Check("validita", t("Validità del certificato"), State.OK, t("in corso di validità ({0})", period))
        }
        return listOf(validity) + trusted(cert, extra, moment ?: signedAt ?: now, tsa) + revocation
    }

    /** Il primo motivo per cui la catena non regge, oppure null. */
    private fun problem(cert: X509CertificateHolder, extra: List<X509CertificateHolder>, at: Instant, moment: Instant?, from: Instant, to: Instant, tsa: Boolean): Check? {
        fun chain(s: State, d: String) = Check("catena", t("Catena di fiducia"), s, d)
        var failure: String? = null
        var expired = false
        var broken: X509CertificateHolder? = null
        var top: X509CertificateHolder? = null
        if (cert !in roots) {
            var c = cert
            for (step in 0 until 10) {
                if (at < c.notBefore.toInstant() || at > c.notAfter.toInstant()) {
                    if (c === cert) expired = true
                    failure = failure ?: t("il certificato «{0}» non era valido al {1}", Certs.name(c.subject), day(at))
                }
                if (Certs.selfIssued(c)) {
                    top = c
                    break
                }
                val issuer = issuerOf(c, extra)
                if (issuer == null) {
                    broken = c
                    break
                }
                if (!Certs.isCa(issuer) && issuer !in roots) failure = failure ?: t("«{0}» non è un'autorità di certificazione", Certs.name(issuer.subject))
                if (!Certs.signedBy(c, issuer)) failure = failure ?: t("la firma del certificato «{0}» non corrisponde all'emittente", Certs.name(c.subject))
                c = issuer
                if (c in roots) break
                if (step == 9) broken = c
            }
        }
        if (tsa && failure == null && broken == null && top == null) {
            val eku = cert.getExtension(Extension.extendedKeyUsage)?.let { ExtendedKeyUsage.getInstance(it.parsedValue) }
            if (eku == null || !eku.hasKeyPurposeId(KeyPurposeId.id_kp_timeStamping)) failure = t("il certificato non è abilitato alle marche temporali")
        }
        if (failure == null && broken == null && top == null) return null
        return when {
            from > now -> Check("validita", t("Validità del certificato"), State.ERROR, t("non ancora valido (dal {0})", day(from)))
            expired && broken == null && top == null || to < now && moment == null ->
                Check("validita", t("Validità del certificato"), State.ERROR, t("scaduto il {0}, nessuna data utile per valutarlo", day(to)))
            top === cert -> chain(State.ERROR, t("certificato autofirmato: nessuna autorità di certificazione attendibile ne garantisce l'identità"))
            top != null -> chain(State.WARN, t("catena completa fino a «{0}», radice non presente tra quelle attendibili", Certs.name(top.subject)))
            broken != null -> chain(State.ERROR, t("l'emittente «{0}» non è tra le autorità attendibili (Trusted List AgID, archivio di sistema)", Certs.name(cert.issuer)))
            else -> chain(State.ERROR, t("non verificata: {0}", failure))
        }
    }

    private fun services(cert: X509CertificateHolder, extra: List<X509CertificateHolder>, itself: Boolean): Pair<List<TrustService>, X509CertificateHolder?> {
        val l = list ?: return emptyList<TrustService>() to null
        if (itself) l.of(cert).let { if (it.isNotEmpty()) return it to cert }
        var c = cert
        for (step in 0 until 8) {
            val issuer = issuerOf(c, extra)
            l.withKeyId(Certs.authorityKeyId(c)).let { if (it.isNotEmpty()) return it to issuer }
            if (issuer == null) return emptyList<TrustService>() to null
            l.of(issuer).let { if (it.isNotEmpty()) return it to issuer }
            if (Certs.selfIssued(issuer)) break
            c = issuer
        }
        return emptyList<TrustService>() to null
    }

    private fun trusted(cert: X509CertificateHolder, extra: List<X509CertificateHolder>, at: Instant, tsa: Boolean): List<Check> {
        val (found, anchor) = services(cert, extra, tsa)
        val relevant = found.filter { if (tsa) it.type in TrustList.TSA else it.type.startsWith("CA/") }.ifEmpty { found }
        val label = t("Trusted List AgID")
        val out = ArrayList<Check>()
        if (relevant.isEmpty()) {
            out += Check("catena", t("Catena di fiducia"), State.OK, t("verificata sull'archivio di sistema"))
            out += Check("tl", label, State.NONE, t("certificatore non presente nella lista"))
        } else {
            val ca = anchor?.let { Certs.name(it.subject) }.orEmpty().ifEmpty { relevant[0].shortName }
            out += Check("catena", t("Catena di fiducia"), State.OK, t("verificata fino a «{0}»", ca))
            val active = relevant.firstOrNull { it.at(at)?.status in TrustList.ACTIVE }
            val s = active ?: relevant[0]
            val p = s.at(at)
            val who = s.provider.ifEmpty { s.shortName }
            var state = if (active != null) State.OK else State.WARN
            var text = when {
                p == null -> t("al {0} il servizio «{1}» non era ancora nella lista", day(at), s.shortName)
                active != null -> t("«{0}»: servizio {1} {2} al {3}", who, s.type, STATUS[p.status] ?: p.status, day(at))
                else -> t("«{0}»: al {1} il servizio {2} risultava {3} (dal {4})", who, day(at), s.type, STATUS[p.status] ?: p.status, day(p.from))
            }
            val next = list?.nextUpdate
            if (next != null && next < now) {
                state = State.WARN
                text += t(". Lista scaduta il {0}: aggiorna l'app", day(next))
            }
            out += Check("tl", label, state, text)
        }
        out += qualification(cert, relevant, at, tsa)
        return out
    }

    private class Declared(val qc: Boolean, val device: Boolean, val kinds: Set<String>, val policies: Set<String>, val usage: Set<Int>)

    private fun declared(c: X509CertificateHolder): Declared {
        var qc = false
        var device = false
        val kinds = HashSet<String>()
        val policies = HashSet<String>()
        c.getExtension(Extension.qCStatements)?.let { ext ->
            for (st in ASN1Sequence.getInstance(ext.parsedValue)) {
                val s = ASN1Sequence.getInstance(st)
                when (ASN1ObjectIdentifier.getInstance(s.getObjectAt(0)).id) {
                    "0.4.0.1862.1.1" -> qc = true
                    "0.4.0.1862.1.4" -> device = true
                    "0.4.0.1862.1.6" -> if (s.size() > 1) {
                        for (k in ASN1Sequence.getInstance(s.getObjectAt(1))) QC_KIND[ASN1ObjectIdentifier.getInstance(k).id]?.let { kinds += it }
                    }
                }
            }
        }
        c.getExtension(Extension.certificatePolicies)?.let { ext ->
            for (p in CertificatePolicies.getInstance(ext.parsedValue).policyInformation) {
                val id = p.policyIdentifier.id
                policies += id
                POLICY[id]?.let { (kind, onDevice) ->
                    qc = true
                    device = device || onDevice
                    if (kind.isNotEmpty()) kinds += kind
                }
            }
        }
        return Declared(qc, device, kinds, policies, Certs.usage(c))
    }

    private fun qualification(cert: X509CertificateHolder, services: List<TrustService>, at: Instant, tsa: Boolean): Check {
        fun r(s: State, text: String, value: String) = Check("qualificazione", t("Qualificazione eIDAS"), s, text, value)
        fun active(type: String) = services.filter { it.type == type }.mapNotNull { it.at(at) }.filter { it.status in TrustList.ACTIVE }
        if (tsa) {
            return if (active("TSA/QTST").isNotEmpty()) {
                r(State.OK, t("servizio di marca temporale qualificato (TSA/QTST) attivo al {0}", day(at)), "QTST")
            } else {
                r(State.NONE, t("marca temporale non qualificata secondo la Trusted List"), "TST")
            }
        }
        val info = declared(cert)
        if (services.none { it.type == "CA/QC" }) {
            return if (info.qc) {
                r(State.WARN, t("il certificato si dichiara qualificato, ma il certificatore non è tra i servizi qualificati della Trusted List"), "UnknownQC")
            } else {
                r(State.NONE, t("certificato non qualificato: firma elettronica avanzata"), "AdES")
            }
        }
        val period = active("CA/QC").firstOrNull()
            ?: return r(State.WARN, t("al {0} il servizio qualificato del certificatore non era attivo: la firma non è qualificata", day(at)), "AdES")
        var qc = info.qc
        var device = info.device
        var kinds = info.kinds
        var remote = false
        for ((q, criteria) in period.qualifications) {
            if (!TrustList.matches(criteria, info.policies, info.usage)) continue
            if ("NotQualified" in q) qc = false
            if ("QCStatement" in q) qc = true
            if ("QCWithSSCD" in q || "QCWithQSCD" in q) device = true
            if ("QCQSCDManagedOnBehalf" in q) {
                device = true
                remote = true
            }
            if ("QCNoSSCD" in q || "QCNoQSCD" in q) device = false
            for ((key, kind) in QUALIFIER_KIND) if (key in q) kinds = setOf(kind)
        }
        val scope = period.scope.mapNotNull { SCOPE_KIND[it] }.toSet()
        if (kinds.isEmpty()) {
            kinds = if (scope.size == 1) scope else if (scope.isEmpty()) setOf("esign") else emptySet()
        } else if (scope.isNotEmpty() && kinds.none { it in scope }) {
            qc = false
        }
        if (!qc) {
            return if (info.qc) {
                r(State.WARN, t("la Trusted List non conferma la qualificazione dichiarata dal certificato"), "UnknownQC")
            } else {
                r(State.NONE, t("certificato non qualificato secondo la Trusted List"), "AdES")
            }
        }
        val where = if (remote) t("dispositivo qualificato gestito dal prestatore (firma remota)") else t("dispositivo qualificato (QSCD)")
        return when {
            "esign" in kinds && device -> r(State.OK, t("firma elettronica qualificata (QES): certificato qualificato su {0}", where), "QESig")
            "esign" in kinds -> r(State.NONE, t("firma elettronica avanzata con certificato qualificato (AdES/QC): nessun dispositivo qualificato"), "AdESigQC")
            "eseal" in kinds && device -> r(State.OK, t("sigillo elettronico qualificato: certificato qualificato su {0}", where), "QESeal")
            "eseal" in kinds -> r(State.NONE, t("sigillo elettronico avanzato con certificato qualificato (AdES/QC): nessun dispositivo qualificato"), "AdESealQC")
            "web" in kinds -> r(State.WARN, t("certificato qualificato per siti web (QWAC): non è destinato alla firma di documenti"), "NA")
            else -> r(State.NONE, t("certificato qualificato di tipo non determinabile dalla Trusted List"), "UnknownQC")
        }
    }

    private fun algorithms(si: SignerInformation, cert: X509CertificateHolder): Check {
        val names = DefaultAlgorithmNameFinder()
        val hash = names.getAlgorithmName(si.digestAlgorithmID.algorithm)
        val weak = ArrayList<String>()
        if (hash.replace("-", "").uppercase() in setOf("MD5", "MD2", "SHA1")) weak += t("impronta {0}", hash)
        if (cert.subjectPublicKeyInfo.algorithm.algorithm == PKCSObjectIdentifiers.rsaEncryption) {
            val bits = RSAPublicKey.getInstance(cert.subjectPublicKeyInfo.parsePublicKey()).modulus.bitLength()
            if (bits < 2048) weak += t("chiave RSA a {0} bit", bits)
        }
        return if (weak.isEmpty()) {
            Check("algoritmi", t("Algoritmi"), State.OK, "$hash / ${names.getAlgorithmName(ASN1ObjectIdentifier(si.encryptionAlgOID))}")
        } else {
            Check("algoritmi", t("Algoritmi"), State.WARN, t("algoritmi oggi considerati deboli: {0}", weak.joinToString()))
        }
    }

    private fun keyUsage(cert: X509CertificateHolder): Check {
        val ku = Certs.usage(cert)
        fun r(s: State, d: String) = Check("uso_chiave", t("Uso della chiave"), s, d)
        return when {
            ku.isEmpty() -> r(State.NONE, t("estensione keyUsage assente"))
            1 in ku -> r(State.OK, t("chiave abilitata alla firma con non ripudio"))
            0 in ku -> r(State.OK, t("chiave abilitata alla firma digitale (senza non ripudio)"))
            else -> r(State.ERROR, t("il certificato non è abilitato alla firma"))
        }
    }

    private fun dates(d: Instant?, cert: X509CertificateHolder): Check? {
        if (d == null) return null
        fun r(t: String) = Check("data", t("Data di firma"), State.WARN, t("la data dichiarata ({0}) {1}", dateTime(d), t))
        return when {
            d > now.plusSeconds(300) -> r(t("è nel futuro"))
            d < cert.notBefore.toInstant() -> r(t("precede l'inizio di validità del certificato"))
            d > cert.notAfter.toInstant() -> r(t("è successiva alla scadenza del certificato"))
            else -> null
        }
    }

    /** Indicazione e sotto-indicazione di ETSI EN 319 102-1, con lo stesso ordine di P7MReader. */
    private fun indication(c: Map<String, Check>, hasCert: Boolean, stamped: Boolean): Pair<String, String> {
        fun s(code: String) = c[code]?.state
        val undecided = "INDETERMINATE"
        return when {
            !hasCert -> undecided to "NO_SIGNING_CERTIFICATE_FOUND"
            s("integrita") == State.ERROR -> c.getValue("integrita").detail.let {
                "TOTAL-FAILED" to if ("impronta" in it && t("firma crittografica") !in it) "HASH_FAILURE" else "SIG_CRYPTO_FAILURE"
            }
            s("integrita") == State.WARN -> undecided to if ("detached" in c.getValue("integrita").detail) "SIGNED_DATA_NOT_FOUND" else "FORMAT_FAILURE"
            s("legame") == State.ERROR -> undecided to "NO_SIGNING_CERTIFICATE_FOUND"
            s("modifiche") == State.ERROR -> undecided to "SIG_CONSTRAINTS_FAILURE"
            s("revoca") == State.ERROR -> if (stamped) "TOTAL-FAILED" to "REVOKED" else undecided to "REVOKED_NO_POE"
            s("validita") == State.ERROR && t("non ancora valido") in c.getValue("validita").detail ->
                (if (stamped) "TOTAL-FAILED" else undecided) to "NOT_YET_VALID"
            s("validita") == State.ERROR -> undecided to "OUT_OF_BOUNDS_NO_POE"
            s("catena") == State.ERROR && t("non verificata") in c.getValue("catena").detail -> undecided to "CERTIFICATE_CHAIN_GENERAL_FAILURE"
            s("catena") == State.ERROR || s("catena") == State.WARN -> undecided to "NO_CERTIFICATE_CHAIN_FOUND"
            s("uso_chiave") == State.ERROR -> undecided to "CHAIN_CONSTRAINTS_FAILURE"
            s("validita") == State.WARN -> undecided to "OUT_OF_BOUNDS_NO_POE"
            s("revoca") != State.OK -> undecided to "TRY_LATER"       // server muti o controllo spento
            s("algoritmi") == State.WARN -> undecided to "CRYPTO_CONSTRAINTS_FAILURE_NO_POE"
            else -> "TOTAL-PASSED" to ""
        }
    }

    companion object {
        fun looksLikeEnvelope(d: ByteArray) = d.size > 1 && (d[0] == 0x30.toByte() && d[1] < 0 || d[0] == 'M'.code.toByte() || d[0] == '-'.code.toByte())

        /** Una busta CMS in DER o BER, oppure scritta in base64 (con o senza intestazione PEM). */
        fun envelope(d: ByteArray): CMSSignedData? = try {
            val der = if (d.isNotEmpty() && d[0] == 0x30.toByte()) d else decode(d)
            // Si prende solo il primo oggetto: certi programmi lasciano byte in coda.
            ASN1InputStream(der).use { CMSSignedData(ContentInfo.getInstance(it.readObject())) }.takeIf { it.signerInfos.size() > 0 }
        } catch (_: Exception) {
            null
        }

        private fun decode(d: ByteArray): ByteArray {
            val t = String(d, Charsets.ISO_8859_1).lines().filterNot { it.startsWith("-----") }.joinToString("")
            return Base64.getMimeDecoder().decode(t)
        }

        private val QC_KIND = mapOf("0.4.0.1862.1.6.1" to "esign", "0.4.0.1862.1.6.2" to "eseal", "0.4.0.1862.1.6.3" to "web")
        private val POLICY = mapOf(
            "0.4.0.194112.1.0" to ("esign" to false), "0.4.0.194112.1.1" to ("eseal" to false),
            "0.4.0.194112.1.2" to ("esign" to true), "0.4.0.194112.1.3" to ("eseal" to true),
            "0.4.0.194112.1.4" to ("web" to false), "0.4.0.1456.1.1" to ("" to true), "0.4.0.1456.1.2" to ("" to false),
        )
        private val QUALIFIER_KIND = listOf("QCForESig" to "esign", "QCForESeal" to "eseal", "QCForWSA" to "web")
        private val SCOPE_KIND = mapOf("ForeSignatures" to "esign", "ForeSeals" to "eseal", "ForWebSiteAuthentication" to "web")
        private val STATUS get() = mapOf(
            "granted" to t("qualificato"), "withdrawn" to t("ritirato"), "accredited" to t("accreditato"),
            "undersupervision" to t("sotto vigilanza"), "supervisionincessation" to t("vigilanza in cessazione"),
            "supervisionceased" to t("vigilanza cessata"), "supervisionrevoked" to t("vigilanza revocata"),
            "accreditationceased" to t("accreditamento cessato"), "accreditationrevoked" to t("accreditamento revocato"),
            "recognisedatnationallevel" to t("riconosciuto a livello nazionale"),
            "deprecatedatnationallevel" to t("dismesso a livello nazionale"),
        )
        private val DAY = DateTimeFormatter.ofPattern("dd/MM/yyyy")
        private val DATE_TIME = DateTimeFormatter.ofPattern("dd/MM/yyyy HH:mm")

        fun day(t: Instant): String = if (t == Instant.MIN) "?" else DAY.format(t.atZone(ZoneId.systemDefault()))
        fun dateTime(t: Instant): String = DATE_TIME.format(t.atZone(ZoneId.systemDefault()))

        /** Date dei PDF: D:20261226143000+01'00' */
        fun pdfDate(s: String): Instant? {
            val m = Regex("(?:D:)?(\\d{4})(\\d{2})?(\\d{2})?(\\d{2})?(\\d{2})?(\\d{2})?(?:([+\\-Z])(?:(\\d{2})'?(\\d{2})?'?)?)?").find(s) ?: return null
            fun n(i: Int, d: Int) = m.groupValues[i].toIntOrNull() ?: d
            return try {
                val offset = (n(8, 0) * 60 + n(9, 0)) * if (m.groupValues[7] == "-") -1 else 1
                LocalDateTime.of(n(1, 0), n(2, 1), n(3, 1), n(4, 0), n(5, 0), n(6, 0)).toInstant(ZoneOffset.ofTotalSeconds(offset * 60))
            } catch (_: java.time.DateTimeException) {
                null
            }
        }
    }
}
