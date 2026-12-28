package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.Document
import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.PDFObject
import com.artifex.mupdf.fitz.PDFPage
import com.artifex.mupdf.fitz.Rect
import org.bouncycastle.asn1.ASN1EncodableVector
import org.bouncycastle.asn1.DERSet
import org.bouncycastle.asn1.cms.Attribute
import org.bouncycastle.asn1.cms.AttributeTable
import org.bouncycastle.asn1.cms.CMSAttributes
import org.bouncycastle.asn1.ess.ESSCertIDv2
import org.bouncycastle.asn1.ess.SigningCertificateV2
import org.bouncycastle.asn1.pkcs.PKCSObjectIdentifiers
import org.bouncycastle.asn1.x500.style.BCStyle
import org.bouncycastle.asn1.x509.KeyUsage
import org.bouncycastle.cert.jcajce.JcaCertStore
import org.bouncycastle.cert.jcajce.JcaX509CertificateHolder
import org.bouncycastle.cms.CMSProcessableByteArray
import org.bouncycastle.cms.CMSSignedDataGenerator
import org.bouncycastle.cms.DefaultSignedAttributeTableGenerator
import org.bouncycastle.cms.jcajce.JcaSignerInfoGeneratorBuilder
import org.bouncycastle.jce.provider.BouncyCastleProvider
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder
import org.bouncycastle.operator.jcajce.JcaDigestCalculatorProviderBuilder
import java.io.ByteArrayInputStream
import java.io.File
import java.io.IOException
import java.io.RandomAccessFile
import java.security.KeyStore
import java.security.MessageDigest
import java.security.PrivateKey
import java.security.cert.X509Certificate
import java.time.Instant
import java.time.ZoneOffset
import java.time.format.DateTimeFormatter
import java.util.Locale

class WrongPassword : Exception(t("La password del certificato non è giusta"))

/** Un certificato con la sua chiave, letto da un file .p12 o .pfx. Resta in memoria solo per il tempo della firma. */
class Signer private constructor(private val key: PrivateKey, private val chain: List<X509Certificate>) {
    private val own = JcaX509CertificateHolder(chain[0])
    val name: String = Certs.name(own.subject).ifEmpty { t("Certificato senza nome") }
    val issuer: String = Certs.name(own.issuer)
    val until: Instant = chain[0].notAfter.toInstant()

    /** Ciò che rende la firma inutile o discutibile, da dire prima di firmare. */
    fun doubts(now: Instant = Instant.now()): List<String> = listOfNotNull(
        t("Il certificato è scaduto: chi verifica vedrà la firma come non valida.").takeIf { now > until },
        t("Il certificato non è ancora valido.").takeIf { now < chain[0].notBefore.toInstant() },
        t("Il certificato non è fatto per firmare documenti.").takeIf {
            KeyUsage.fromExtensions(own.extensions)?.let { !it.hasUsages(KeyUsage.digitalSignature) && !it.hasUsages(KeyUsage.nonRepudiation) } == true
        },
        t("È un certificato fatto in casa: garantisce che il documento non è cambiato, ma non chi sei.").takeIf { Certs.selfIssued(own) },
    )

    private fun algorithm() = when (key.algorithm.uppercase(Locale.ROOT)) {
        "RSA" -> "SHA256withRSA"
        "EC", "ECDSA" -> if ((key as? java.security.interfaces.ECKey)?.params?.curve?.field?.fieldSize ?: 256 > 256) "SHA384withECDSA" else "SHA256withECDSA"
        else -> throw IllegalArgumentException(t("Il tipo di chiave {0} non è supportato", key.algorithm))
    }

    /** CMS secondo il profilo CAdES-B: con l'impronta del certificato fra gli attributi firmati. */
    fun cms(data: ByteArray, attached: Boolean, at: Instant): ByteArray {
        val id = SigningCertificateV2(arrayOf(ESSCertIDv2(MessageDigest.getInstance("SHA-256").digest(chain[0].encoded))))
        val extra = ASN1EncodableVector()
        extra.add(Attribute(PKCSObjectIdentifiers.id_aa_signingCertificateV2, DERSet(id)))
        if (attached) extra.add(Attribute(CMSAttributes.signingTime, DERSet(org.bouncycastle.asn1.cms.Time(java.util.Date.from(at)))))
        val table = object : DefaultSignedAttributeTableGenerator(AttributeTable(extra)) {
            // Nei PDF l'ora sta nel dizionario della firma, e il profilo PAdES vieta di ripeterla qui.
            override fun getAttributes(p: MutableMap<Any?, Any?>?): AttributeTable =
                super.getAttributes(p).let { if (attached) it else it.remove(CMSAttributes.signingTime) }
        }
        val g = CMSSignedDataGenerator()
        g.addSignerInfoGenerator(JcaSignerInfoGeneratorBuilder(JcaDigestCalculatorProviderBuilder().setProvider(PROVIDER).build())
            .setSignedAttributeGenerator(table).build(JcaContentSignerBuilder(algorithm()).setProvider(PROVIDER).build(key), chain[0]))
        g.addCertificates(JcaCertStore(chain))
        return g.generate(CMSProcessableByteArray(data), attached).encoded
    }

    internal val room get() = 9000 + chain.sumOf { it.encoded.size } * 2

    companion object {
        /** Quello incluso nell'app, non quello ridotto di Android. Non si registra nel sistema. */
        private val PROVIDER = BouncyCastleProvider()

        fun load(p12: ByteArray, password: String): Signer {
            val k = KeyStore.getInstance("PKCS12", PROVIDER)
            try {
                k.load(ByteArrayInputStream(p12), password.toCharArray())
            } catch (e: IOException) {
                if (e.message.orEmpty().let { "mac" in it.lowercase() || "password" in it.lowercase() }) throw WrongPassword()
                throw IllegalArgumentException(t("Il file non è un certificato .p12 o .pfx leggibile"))
            }
            val name = k.aliases().toList().firstOrNull(k::isKeyEntry) ?: throw IllegalArgumentException(t("Nel file c'è un certificato ma non la chiave per firmare"))
            val key = k.getKey(name, password.toCharArray()) as? PrivateKey ?: throw IllegalArgumentException(t("La chiave non si riesce a leggere"))
            val chain = k.getCertificateChain(name).orEmpty().map { it as X509Certificate }
            require(chain.isNotEmpty()) { t("Nel file manca il certificato") }
            return Signer(key, chain)
        }
    }
}

/** Dove e come appare la firma. Senza [box] la firma c'è ma non si vede sulla pagina. */
class SignLook(val page: Int, val box: Box?, val reason: String = "", val place: String = "", val drawing: Autograph? = null, val lock: Boolean = false, val field: String = "")

private const val HOLE = 2000000000

/**
 * Firma il PDF [file] scrivendo in [out] l'originale più una revisione in coda (PAdES-B). [at] serve alle prove.
 */
fun signPdf(file: File, out: File, signer: Signer, look: SignLook, password: String? = null, at: Instant = Instant.now()) {
    val d = Document.openDocument(file.path) as? PDFDocument ?: throw IllegalArgumentException(t("Si possono firmare così solo i PDF"))
    try {
        if (d.needsPassword() && (password == null || !d.authenticatePassword(password))) throw PasswordNeeded(true)
        require(d.canBeSavedIncrementally()) { t("Questo documento è danneggiato: salvane prima una copia, poi firma quella") }
        val holder = fields(d).firstOrNull { it.first == look.field }?.second
        prepare(d, signer, look, holder, at)
        d.save(out.path, "incremental")
    } finally {
        d.destroy()
    }
    fill(out, file.length(), signer, at)
}

/** I campi di firma ancora vuoti, con il loro nome. */
private fun fields(d: PDFDocument): List<Pair<String, PDFObject>> {
    val out = ArrayList<Pair<String, PDFObject>>()
    fun walk(o: PDFObject, prefix: String, type: String, depth: Int) {
        val name = listOf(prefix, o.get("T")?.takeIf { it.isString }?.asString().orEmpty()).filter(String::isNotEmpty).joinToString(".")
        val t = o.get("FT")?.takeIf { it.isName }?.asName() ?: type
        val kids = o.get("Kids")
        if (kids != null && kids.isArray && depth < 20 && kids.size() > 0 && kids.get(0).get("T").let { it != null && !it.isNull }) for (i in 0 until kids.size()) walk(kids.get(i), name, t, depth + 1)
        else out += (if (t == "Sig") name else "") to o
    }
    d.trailer.get("Root")?.get("AcroForm")?.get("Fields")?.takeIf { it.isArray }?.let { f -> for (i in 0 until f.size()) walk(f.get(i), "", "", 0) }
    return out
}

private fun prepare(d: PDFDocument, signer: Signer, look: SignLook, holder: PDFObject?, at: Instant) {
    val root = d.trailer.get("Root")
    val first = d.countSignatures() == 0
    require(!look.lock || first) { t("Si può bloccare solo un documento che non ha ancora firme") }
    val perms = root.get("Perms")?.takeIf { it.isDictionary }?.get("DocMDP")
    val level = perms?.get("Reference")?.get(0)?.get("TransformParams")?.get("P")?.takeIf { it.isNumber }?.asInteger()
    require(perms == null || perms.isNull || level != 1) { t("Chi ha firmato prima ha bloccato il documento: un'altra firma lo renderebbe non valido") }
    val v = d.newDictionary()
    v.put("Type", d.newName("Sig"))
    v.put("Filter", d.newName("Adobe.PPKLite"))
    v.put("SubFilter", d.newName("ETSI.CAdES.detached"))
    v.put("ByteRange", d.newArray().also { a -> for (i in 0..3) a.push(HOLE + i) })
    v.put("Contents", d.newByteString(ByteArray(signer.room)))
    v.put("M", d.newString(DateTimeFormatter.ofPattern("'D:'yyyyMMddHHmmss'Z'").withZone(ZoneOffset.UTC).format(at)))
    v.put("Name", d.newString(signer.name))
    if (look.reason.isNotBlank()) v.put("Reason", d.newString(look.reason.trim()))
    if (look.place.isNotBlank()) v.put("Location", d.newString(look.place.trim()))
    val ref = d.createObject()
    if (look.lock) {
        val params = d.newDictionary()
        params.put("Type", d.newName("TransformParams"))
        params.put("P", 1)
        params.put("V", d.newName("1.2"))
        val r = d.newDictionary()
        r.put("Type", d.newName("SigRef"))
        r.put("TransformMethod", d.newName("DocMDP"))
        r.put("TransformParams", params)
        v.put("Reference", d.newArray().also { it.append(r) })
        root.put("Perms", d.newDictionary().also { it.put("DocMDP", ref) })
    }
    ref.writeObject(v)

    val page = d.findPage(look.page)
    val loaded = d.loadPage(look.page) as PDFPage
    try {
        if (holder != null) {
            holder.put("V", ref)
            val r = holder.get("Rect")
            val w = if (r != null && r.isArray) Math.abs(r.get(2).asFloat() - r.get(0).asFloat()) else 0f
            val h = if (r != null && r.isArray) Math.abs(r.get(3).asFloat() - r.get(1).asFloat()) else 0f
            if (w > 1 && h > 1) appearance(d, page, holder, w, h, signer, look, at)
        } else {
            val used = fields(d).map { it.first }.toSet() + fields(d).mapNotNull { it.second.get("T")?.takeIf { t -> t.isString }?.asString() }
            val f = d.newDictionary()
            f.put("Type", d.newName("Annot"))
            f.put("Subtype", d.newName("Widget"))
            f.put("FT", d.newName("Sig"))
            f.put("T", d.newString(generateSequence(1) { it + 1 }.map { t("Firma {0}", it) }.first { it !in used }))
            f.put("F", 132)                                         // si stampa e non si sposta
            f.put("P", page)
            f.put("V", ref)
            val b = look.box
            if (b == null) f.put("Rect", Rect(0f, 0f, 0f, 0f)) else {
                val o = loaded.bounds
                val r = Rect(b.x0 + o.x0, b.y0 + o.y0, b.x1 + o.x0, b.y1 + o.y0).transform(loaded.transform.invert())
                f.put("Rect", Rect(minOf(r.x0, r.x1), minOf(r.y0, r.y1), maxOf(r.x0, r.x1), maxOf(r.y0, r.y1)))
                appearance(d, page, f, b.width, b.height, signer, look, at)
            }
            val made = d.register(f)
            list(d, page, "Annots").append(made)
            val form = root.get("AcroForm")?.takeIf { it.isDictionary } ?: d.newDictionary().let { d.register(it) }.also { root.put("AcroForm", it) }
            list(d, form, "Fields").append(made)
        }
        root.get("AcroForm").put("SigFlags", 3)
    } finally {
        loaded.destroy()
    }
}

private fun list(d: PDFDocument, o: PDFObject, key: String): PDFObject =
    o.get(key)?.takeIf { it.isArray } ?: d.newArray().let { o.put(key, it); o.get(key) }

private fun appearance(d: PDFDocument, page: PDFObject, f: PDFObject, w: Float, h: Float, signer: Signer, look: SignLook, at: Instant) {
    val fonts = PdfFonts(d, page)
    val lines = listOfNotNull(t("Firmato digitalmente da"), signer.name, t("il ") + Verifier.dateTime(at), look.reason.trim().ifEmpty { null }, look.place.trim().ifEmpty { null })
    val res = d.newDictionary()
    val group = d.newDictionary()
    res.put("Font", group)
    val body = StringBuilder()
    val left = look.drawing?.let { s ->
        val room = w * .42f
        val k = minOf(h * .9f, room / s.width)
        body.append("q 1 0 0 1 ${"%.2f".format(Locale.ROOT, (room - k * s.width) / 2)} ${"%.2f".format(Locale.ROOT, (h - k) / 2)} cm ${autograph(s, k, 0xff1a3fa0.toInt())} Q\n")
        room
    } ?: 0f
    val list = lines.mapIndexed { i, s -> fonts.pick(if (i == 1) "Helvetica-Bold" else "Helvetica", s) to s }
    fun len(p: Pair<PdfFont, String>) = p.second.codePoints().toArray().sumOf { p.first.width(it).toDouble() }.toFloat()
    val size = minOf(10f, (h - 4) / (list.size * 1.2f), (w - left - 6) / list.maxOf(::len))
    if (size > 1.5f) list.forEachIndexed { i, p ->
        group.put("F$i", p.first.obj)
        val y = h / 2 + (list.size / 2f - i) * size * 1.2f - size * .95f
        body.append("BT 0.1 0.13 0.19 rg /F$i ${"%.2f".format(Locale.ROOT, size)} Tf ${"%.2f".format(Locale.ROOT, left + 3)} ${"%.2f".format(Locale.ROOT, y)} Td <${p.first.hex(p.second)}> Tj ET\n")
    }
    f.put("AP", d.newDictionary().also { it.put("N", upright(d, page, w, h, res, body.toString())) })
}

/** Scrive al posto dei segnaposto l'intervallo firmato e poi la firma. */
private fun fill(out: File, from: Long, signer: Signer, at: Instant) {
    val all = out.readBytes()
    val tail = String(all, from.toInt(), all.size - from.toInt(), Charsets.ISO_8859_1)
    val range = Regex("/ByteRange\\s*\\[\\s*$HOLE\\s+${HOLE + 1}\\s+${HOLE + 2}\\s+${HOLE + 3}\\s*]").find(tail)
    val hole = Regex("/Contents\\s*<(0{${signer.room * 2}})>").find(tail)
    if (range == null || hole == null) throw IllegalStateException(t("Non riesco a preparare la firma. Se il documento ha una password, toglila e riprova"))
    val a = from.toInt() + hole.groups[1]!!.range.first - 1
    val b = from.toInt() + hole.groups[1]!!.range.last + 2
    val text = "/ByteRange[0 $a $b ${all.size - b}]"
    check(text.length <= range.value.length)
    text.padEnd(range.value.length).toByteArray().copyInto(all, from.toInt() + range.range.first)
    val cms = signer.cms(all.copyOfRange(0, a) + all.copyOfRange(b, all.size), false, at)
    check(cms.size <= signer.room) { t("La firma occupa più spazio del previsto") }
    cms.joinToString("") { "%02x".format(it) }.toByteArray().copyInto(all, a + 1)
    RandomAccessFile(out, "rw").use { it.write(all) }
}
