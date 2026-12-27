package io.github.pergamena_pdf.pergamena

import org.bouncycastle.asn1.x500.X500Name
import org.bouncycastle.asn1.x509.Extension
import org.bouncycastle.asn1.x509.KeyUsage
import org.bouncycastle.cert.jcajce.JcaX509CertificateConverter
import org.bouncycastle.cert.jcajce.JcaX509v3CertificateBuilder
import org.bouncycastle.jce.provider.BouncyCastleProvider
import org.bouncycastle.operator.jcajce.JcaContentSignerBuilder
import java.io.ByteArrayOutputStream
import java.math.BigInteger
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.time.Instant
import java.util.Date

/** Un certificato fatto in casa per le prove delle schermate. */
object Certificates {
    private val bc = BouncyCastleProvider()

    fun p12(password: String): ByteArray {
        val k = KeyPairGenerator.getInstance("RSA", bc).apply { initialize(2048) }.generateKeyPair()
        val n = X500Name("CN=Ada Prova,C=IT")
        val now = Instant.now()
        val c = JcaX509v3CertificateBuilder(n, BigInteger.TEN, Date.from(now.minusSeconds(86_400)), Date.from(now.plusSeconds(86_400L * 400)), n, k.public)
            .addExtension(Extension.keyUsage, true, KeyUsage(KeyUsage.digitalSignature or KeyUsage.nonRepudiation))
            .build(JcaContentSignerBuilder("SHA256withRSA").setProvider(bc).build(k.private))
        val s = KeyStore.getInstance("PKCS12", bc).apply { load(null) }
        s.setKeyEntry("io", k.private, password.toCharArray(), arrayOf(JcaX509CertificateConverter().setProvider(bc).getCertificate(c)))
        return ByteArrayOutputStream().also { s.store(it, password.toCharArray()) }.toByteArray()
    }

    fun envelope(data: ByteArray): ByteArray = Signer.load(p12("x"), "x").cms(data, true, Instant.now())
}
