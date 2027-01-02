package io.github.pergamena_pdf.pergamena

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.graphics.Matrix
import android.media.ExifInterface
import android.os.Build
import java.io.File
import java.io.IOException
import java.security.MessageDigest

/** Lettura delle immagini che arrivano da fuori: dritte secondo lo scatto e mai più grandi di quanto serve. */
object Photos {
    fun load(f: File, limit: Int): Bitmap {
        if (Build.VERSION.SDK_INT >= 28) return ImageDecoder.decodeBitmap(ImageDecoder.createSource(f)) { d, i, _ ->
            d.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
            val side = maxOf(i.size.width, i.size.height)
            if (side > limit) d.setTargetSize(maxOf(1, i.size.width * limit / side), maxOf(1, i.size.height * limit / side))
        }
        val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeFile(f.path, o)
        o.inSampleSize = Integer.highestOneBit(maxOf(1, maxOf(o.outWidth, o.outHeight) / limit))
        o.inJustDecodeBounds = false
        val b = BitmapFactory.decodeFile(f.path, o) ?: throw IOException(t("L'immagine non si riesce a leggere"))
        val turn = when (runCatching { ExifInterface(f.path).getAttributeInt(ExifInterface.TAG_ORIENTATION, 1) }.getOrDefault(1)) {
            ExifInterface.ORIENTATION_ROTATE_90 -> 90
            ExifInterface.ORIENTATION_ROTATE_180 -> 180
            ExifInterface.ORIENTATION_ROTATE_270 -> 270
            else -> 0
        }
        return if (turn == 0) b else rotate(b, turn)
    }

    fun rotate(b: Bitmap, degrees: Int): Bitmap = Bitmap.createBitmap(b, 0, 0, b.width, b.height, Matrix().apply { postRotate(degrees.toFloat()) }, true)

    /** Vero per le immagini che l'app sa aprire: quelle che legge MuPDF e quelle che traduce Android (WebP, HEIC, AVIF). */
    fun isPicture(f: File): Boolean {
        if (Engine.isImage(f)) return true
        val b = ByteArray(16)
        if (f.inputStream().use { it.read(b) } < 12) return false
        val s = String(b, Charsets.ISO_8859_1)
        return s.startsWith("RIFF") && s.substring(8, 12) == "WEBP" ||
            s.substring(4, 8) == "ftyp" && s.substring(8, 12) in setOf("heic", "heix", "hevc", "hevx", "heim", "heis", "mif1", "msf1", "avif", "avis")
    }

    /** MuPDF legge le immagini più comuni; le altre (WebP, HEIC) le traduce Android. I PDF passano come sono. */
    fun usable(f: File): File {
        val head = ByteArray(5).also { b -> f.inputStream().use { it.read(b) } }
        if (String(head, Charsets.ISO_8859_1).startsWith("%PDF") || Engine.isImage(f)) return f
        // Alcuni PDF hanno qualche byte estraneo prima dell'intestazione: se non è un'immagine si prova così com'è.
        val b = runCatching { load(f, 4000) }.getOrNull() ?: return f
        val out = File(f.path + if (b.hasAlpha()) ".png" else ".jpg")
        out.outputStream().use {
            if (!b.compress(if (b.hasAlpha()) Bitmap.CompressFormat.PNG else Bitmap.CompressFormat.JPEG, 92, it)) throw IOException(t("Immagine non convertita"))
        }
        b.recycle()
        return out
    }
}

/** La prima pagina dei documenti recenti, per riconoscerli a colpo d'occhio. Sta nella memoria privata e sparisce con l'elenco. */
object Covers {
    private fun dir(ctx: Context) = File(ctx.filesDir, "copertine").apply { mkdirs() }

    fun file(ctx: Context, uri: String) = File(dir(ctx), MessageDigest.getInstance("SHA-256").digest(uri.toByteArray()).joinToString("") { "%02x".format(it) }.take(32) + ".jpg")

    fun write(e: Engine, f: File) {
        val (w, h) = e.size(0)
        val k = minOf(240 / w, 320 / h)
        val bw = maxOf(1, (w * k).toInt())
        val bh = maxOf(1, (h * k).toInt())
        val b = Bitmap.createBitmap(e.render(0, k, 0, 0, bw, bh), bw, bh, Bitmap.Config.ARGB_8888)
        f.outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 82, it) }
        b.recycle()
    }

    /** Toglie quelle che non appartengono più a nessun documento dell'elenco. */
    fun prune(ctx: Context, uris: List<String>) {
        val keep = uris.map { file(ctx, it).name }.toSet()
        dir(ctx).listFiles().orEmpty().filter { it.name !in keep }.forEach { it.delete() }
    }
}
