package io.github.pergamena_pdf.pergamena

import com.artifex.mupdf.fitz.PDFDocument
import com.artifex.mupdf.fitz.PDFObject

/**
 * Confronta il documento com'era alla firma con quello di oggi. Tutto ciò che si vede deve essere rimasto uguale;
 * si possono solo aggiungere firme, marche temporali e dati di convalida, o compilare campi che la firma non blocca.
 * È lo stesso criterio di pyHanko, usato da P7MReader e dalla versione per computer.
 */
class Revisions(private val old: PDFDocument, private val new: PDFDocument, private val signature: PDFObject, private val permission: Int?) {
    /** In ordine di peso, come i livelli di pyHanko; [FORBIDDEN]: modifiche lecite in sé, ma vietate dal firmatario (DocMDP). */
    enum class Result { SAME, VALIDATION, FORMS, FORBIDDEN, CHANGED }

    private class Changed : Exception()

    private var level = Result.SAME
    private val seen = HashSet<Long>()

    /** Pagine, annotazioni e campi si confrontano a parte: altrove basta che il rimando sia lo stesso. */
    private val opaque = HashSet<Int>()
    private val locks = ArrayList<Pair<String, Set<String>>>()

    fun compare(): Result = try {
        readLocks()
        for (i in 0 until old.countPages()) {
            val p = old.findPage(i)
            opaque += p.asIndirect()
            items(p.get("Annots")).forEach { if (it.isIndirect) opaque += it.asIndirect() }
        }
        val a = old.trailer.get("Root")
        val b = new.trailer.get("Root")
        for (k in keys(a) + keys(b)) when (k) {
            "Pages" -> pages()
            "AcroForm" -> form(a.get(k), b.get(k))
            "DSS", "Extensions", "Version", "Metadata" -> if (!equal(a.get(k), b.get(k))) raise(Result.VALIDATION)
            else -> same(a.get(k), b.get(k))
        }
        // P=1 ammette solo i dati di convalida, P=2 e P=3 anche i moduli.
        if (permission == 1 && level == Result.FORMS) Result.FORBIDDEN else level
    } catch (_: Changed) {
        Result.CHANGED
    }

    private fun readLocks() {
        val certified = old.trailer.get("Root")?.get("Perms")?.get("DocMDP")
        for (sig in listOfNotNull(certified, signature)) for (ref in items(sig.get("Reference"))) {
            if (name(ref.get("TransformMethod")) != "FieldMDP") continue
            val params = ref.get("TransformParams") ?: continue
            locks += name(params.get("Action")) to items(params.get("Fields")).map { it.asString() }.toSet()
        }
    }

    private fun raise(to: Result) {
        if (to > level) level = to
    }

    private fun name(o: PDFObject?) = if (o != null && o.isName) o.asName() else ""

    private fun missing(o: PDFObject?) = o == null || o.isNull

    private fun items(o: PDFObject?): List<PDFObject> = if (o != null && o.isArray) (0 until o.size()).map { o.get(it) } else emptyList()

    private fun keys(o: PDFObject?): Set<String> =
        if (o != null && o.isDictionary) o.iterator().asSequence().map { it.asName() }.toSortedSet() else emptySet()

    private fun fail(): Nothing = throw Changed()

    private fun same(a: PDFObject?, b: PDFObject?) {
        if (!equal(a, b)) fail()
    }

    private fun equal(a: PDFObject?, b: PDFObject?): Boolean {
        val todo = ArrayDeque<Pair<PDFObject?, PDFObject?>>()
        todo += a to b
        while (todo.isNotEmpty()) {
            val (x, y) = todo.removeLast()
            if (x == null || y == null || x.isNull || y.isNull) {
                if (missing(x) != missing(y)) return false
                continue
            }
            if (x.isIndirect && y.isIndirect) {
                val n = x.asIndirect()
                val m = y.asIndirect()
                if (n in opaque || m in opaque) {
                    if (n != m) return false
                    continue
                }
                if (!seen.add(n.toLong() shl 32 or m.toLong())) continue
            }
            when {
                x.isDictionary -> {
                    if (!y.isDictionary || x.isStream != y.isStream || keys(x) != keys(y)) return false
                    for (k in keys(x)) if (k != "Parent") todo += x.get(k) to y.get(k)
                    if (x.isStream && !x.readRawStream().contentEquals(y.readRawStream())) return false
                }
                x.isArray -> {
                    if (!y.isArray || x.size() != y.size()) return false
                    for (i in 0 until x.size()) todo += x.get(i) to y.get(i)
                }
                x.isString -> if (!y.isString || !x.asByteString().contentEquals(y.asByteString())) return false
                else -> if (x.resolve().toString(true) != y.resolve().toString(true)) return false
            }
        }
        return true
    }

    private fun pages() {
        if (old.countPages() != new.countPages()) fail()
        for (i in 0 until old.countPages()) {
            val a = old.findPage(i)
            val b = new.findPage(i)
            if (a.asIndirect() != b.asIndirect()) fail()
            for (k in keys(a) + keys(b)) if (k !in setOf("Annots", "Parent")) same(a.get(k), b.get(k))
            for (k in listOf("Resources", "MediaBox", "CropBox", "Rotate")) same(a.getInheritable(k), b.getInheritable(k))
            annotations(items(a.get("Annots")), items(b.get("Annots")))
        }
    }

    private fun annotations(a: List<PDFObject>, b: List<PDFObject>) {
        val left = b.toMutableList()
        for (x in a) {
            val at = left.indexOfFirst { if (x.isIndirect) it.isIndirect && it.asIndirect() == x.asIndirect() else !it.isIndirect && equal(x, it) }
            if (at < 0) fail()
            val y = left.removeAt(at)
            if (widget(x)) field(x, y) else body(x, y)
        }
        for (y in left) {
            if (!widget(y) || !isSignature(y)) fail()
            created(y)
        }
    }

    private fun body(x: PDFObject, y: PDFObject) {
        for (k in keys(x) + keys(y)) if (k != "Parent" && k != "P") same(x.get(k), y.get(k))
    }

    private fun widget(o: PDFObject) = name(o.get("Subtype")) == "Widget"

    private fun isSignature(o: PDFObject) = name(o.getInheritable("FT")) == "Sig"

    private fun form(a: PDFObject?, b: PDFObject?) {
        if (missing(b)) {
            if (missing(a)) return else fail()
        }
        for (k in keys(a) + keys(b)) when (k) {
            "Fields" -> fields(items(a?.get(k)), items(b!!.get(k)))
            "SigFlags", "DR", "NeedAppearances" -> Unit
            else -> if (!missing(a)) same(a!!.get(k), b!!.get(k))
        }
    }

    private fun fields(a: List<PDFObject>, b: List<PDFObject>) {
        val left = b.toMutableList()
        for (x in a) {
            val at = left.indexOfFirst { it.isIndirect && x.isIndirect && it.asIndirect() == x.asIndirect() }
            if (at < 0) fail()
            field(x, left.removeAt(at))
        }
        for (y in left) if (isSignature(y)) created(y) else fail()
    }

    private fun visible(o: PDFObject): Boolean {
        val r = items(o.getInheritable("Rect"))
        return r.size == 4 && r[0].asFloat() != r[2].asFloat() && r[1].asFloat() != r[3].asFloat()
    }

    /** Un campo firma nuovo: se si vede non è ammesso dopo una certificazione né dove i campi sono bloccati. */
    private fun created(y: PDFObject) {
        val seen = visible(y) || items(y.get("Kids")).any(::visible)
        if (seen && (permission != null || locked(fullName(y)))) fail()
        raise(if (seen) Result.FORMS else Result.VALIDATION)
        signed(y)
    }

    /** Una marca temporale invisibile è un dato di convalida, una firma è compilazione di un campo. */
    private fun signed(y: PDFObject) {
        val v = y.getInheritable("V")
        if (missing(v)) return
        if (name(v!!.get("Type")) == "DocTimeStamp" && !visible(y)) {
            raise(Result.VALIDATION)
        } else {
            if (locked(fullName(y))) fail()
            raise(Result.FORMS)
        }
    }

    private fun fullName(o: PDFObject): String {
        val parts = ArrayList<String>()
        var x: PDFObject? = o
        while (x != null && !x.isNull && parts.size < 32) {
            x.get("T")?.takeIf { it.isString }?.let { parts += it.asString() }
            x = x.get("Parent")
        }
        return parts.reversed().joinToString(".")
    }

    private fun locked(name: String) = locks.any { (action, list) ->
        when (action) {
            "All" -> true
            "Include" -> name in list
            "Exclude" -> name !in list
            else -> false
        }
    }

    private fun field(x: PDFObject, y: PDFObject) {
        for (k in keys(x) + keys(y)) when (k) {
            "Kids" -> {
                val a = items(x.get(k))
                val b = items(y.get(k))
                if (a.size != b.size) fail()
                a.indices.forEach { field(a[it], b[it]) }
            }
            "Parent", "P" -> Unit
            "V", "AP", "AS", "M", "MK" -> if (!equal(x.get(k), y.get(k))) {
                if (isSignature(x)) {
                    if (!missing(x.get("V"))) fail()
                    signed(y)
                    if (k == "AP" && visible(y)) raise(Result.FORMS)
                } else {
                    if (locked(fullName(x))) fail()
                    raise(Result.FORMS)
                }
            }
            else -> same(x.get(k), y.get(k))
        }
    }
}
