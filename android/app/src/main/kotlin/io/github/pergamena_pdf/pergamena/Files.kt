package io.github.pergamena_pdf.pergamena

import android.content.ContentProvider
import android.content.ContentResolver
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.ParcelFileDescriptor
import android.provider.OpenableColumns
import java.io.File
import java.io.FileNotFoundException
import java.io.IOException
import java.util.UUID

object Files {
    val DOCUMENTS = arrayOf(
        "application/pdf", "application/epub+zip", "application/oxps", "application/vnd.ms-xpsdocument", "application/x-cbz",
        "application/vnd.comicbook+zip", "application/pkcs7-mime", "application/x-pkcs7-mime", "image/*",
    ) + Office.MIMES

    fun workDir(ctx: Context) = File(ctx.filesDir, "aperti")
    fun scanDir(ctx: Context) = File(ctx.filesDir, "scansioni")
    fun shareDir(ctx: Context) = File(ctx.cacheDir, "condivisi")
    fun draftDir(ctx: Context) = File(ctx.filesDir, "bozze").apply { mkdirs() }

    fun name(cr: ContentResolver, uri: Uri): String {
        val shown = if (uri.scheme != "content") null else try {
            cr.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { if (it.moveToFirst()) it.getString(0) else null }
        } catch (_: RuntimeException) {
            null
        }
        return safe(shown ?: uri.lastPathSegment?.substringAfterLast('/') ?: "documento.pdf")
    }

    /** Il nome arriva da altre app: niente percorsi, caratteri di controllo o lunghezze che il disco rifiuta. */
    fun safe(name: String): String =
        name.map { if (it.isISOControl() || it in "/\\:*?\"<>|") '_' else it }.joinToString("").trim().trimStart('.')
            .let { if (it.length > 120) it.take(100) + "." + it.substringAfterLast('.', "pdf").take(10) else it }.ifEmpty { "documento.pdf" }

    fun newWorkFile(ctx: Context, name: String): File = File(File(workDir(ctx), UUID.randomUUID().toString()).apply { mkdirs() }, safe(name))

    fun copyIn(ctx: Context, uri: Uri, name: String): File {
        // Un indirizzo file:// potrebbe puntare ai dati privati dell'app: si accettano solo contenuti condivisi.
        if (uri.scheme == "file") {
            val f = File(uri.path.orEmpty()).canonicalFile
            if (f.path.startsWith(ctx.applicationInfo.dataDir) || f.path.startsWith(ctx.filesDir.canonicalFile.parent.orEmpty())) {
                throw FileNotFoundException(t("Percorso non consentito"))
            }
        } else if (uri.scheme != "content") {
            throw FileNotFoundException(t("Indirizzo non riconosciuto"))
        }
        val out = newWorkFile(ctx, name)
        (ctx.contentResolver.openInputStream(uri) ?: throw FileNotFoundException(name)).use { i -> out.outputStream().use { i.copyTo(it) } }
        if (out.length() == 0L) throw IOException(t("Il file è vuoto"))
        return out
    }

    fun copyOut(ctx: Context, src: File, uri: Uri) {
        (ctx.contentResolver.openOutputStream(uri, "wt") ?: throw IOException(t("Destinazione non disponibile"))).use { o ->
            src.inputStream().use { it.copyTo(o) }
        }
    }

    fun share(ctx: Context, src: File, name: String, mime: String) {
        val dir = File(shareDir(ctx), UUID.randomUUID().toString()).apply { mkdirs() }
        val f = File(dir, safe(name))
        src.copyTo(f, overwrite = true)
        val uri = Uri.Builder().scheme("content").authority(ctx.packageName + ".share").appendPath(dir.name).appendPath(f.name).build()
        val send = Intent(Intent.ACTION_SEND).setType(mime).putExtra(Intent.EXTRA_STREAM, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        send.clipData = android.content.ClipData.newRawUri(null, uri)
        ctx.startActivity(Intent.createChooser(send, t("Condividi")))
    }

    fun mime(name: String) = when (name.substringAfterLast('.', "").lowercase()) {
        "png" -> "image/png"
        "txt" -> "text/plain"
        "epub" -> "application/epub+zip"
        "pdf" -> "application/pdf"
        "jpg", "jpeg" -> "image/jpeg"
        "xml" -> "text/xml"
        "p7m" -> "application/pkcs7-mime"
        "docx" -> "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        "xlsx" -> "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        "pptx" -> "application/vnd.openxmlformats-officedocument.presentationml.presentation"
        "odt" -> "application/vnd.oasis.opendocument.text"
        "ods" -> "application/vnd.oasis.opendocument.spreadsheet"
        "odp" -> "application/vnd.oasis.opendocument.presentation"
        "rtf" -> "application/rtf"
        "csv" -> "text/csv"
        else -> "application/octet-stream"
    }
}

/**
 * Presta in sola lettura i file della cartella «condivisi», uno per volta e solo a chi riceve il permesso. In più accetta la foto
 * che l'app fotocamera consegna, nella sola cartella «foto» e solo nel file che le è stato indicato.
 */
class ShareProvider : ContentProvider() {
    private fun file(uri: Uri): File {
        val ctx = context ?: throw FileNotFoundException()
        val s = uri.pathSegments
        if (s.size != 2 || s.any { it == ".." || '/' in it }) throw FileNotFoundException()
        val f = if (s[0] == PHOTOS) File(File(ctx.cacheDir, PHOTOS), s[1]) else File(File(Files.shareDir(ctx), s[0]), s[1])
        if (s[0] == PHOTOS) return f
        if (!f.isFile) throw FileNotFoundException()
        return f
    }

    override fun onCreate() = true

    override fun openFile(uri: Uri, mode: String): ParcelFileDescriptor {
        if (uri.pathSegments.firstOrNull() == PHOTOS) return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.parseMode(mode))
        if (mode != "r") throw FileNotFoundException(t("Sola lettura"))
        return ParcelFileDescriptor.open(file(uri), ParcelFileDescriptor.MODE_READ_ONLY)
    }

    override fun getType(uri: Uri) = Files.mime(uri.lastPathSegment.orEmpty())

    override fun query(uri: Uri, projection: Array<String>?, sel: String?, args: Array<String>?, sort: String?): Cursor {
        val f = file(uri)
        val columns = projection ?: arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE)
        return MatrixCursor(columns, 1).apply {
            addRow(columns.map {
                when (it) {
                    OpenableColumns.DISPLAY_NAME -> f.name
                    OpenableColumns.SIZE -> f.length()
                    else -> null
                }
            })
        }
    }

    override fun insert(uri: Uri, values: ContentValues?): Uri? = null
    override fun update(uri: Uri, values: ContentValues?, sel: String?, args: Array<String>?) = 0
    override fun delete(uri: Uri, sel: String?, args: Array<String>?) = 0

    companion object {
        const val PHOTOS = "foto"
    }
}
