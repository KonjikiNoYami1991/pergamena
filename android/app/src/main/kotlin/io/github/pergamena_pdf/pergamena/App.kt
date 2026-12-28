package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.app.Application
import android.os.Bundle
import android.content.Context
import android.net.Uri
import android.os.Handler
import android.os.Looper
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.PriorityBlockingQueue
import java.util.concurrent.atomic.AtomicLong

class App : Application() {
    override fun onCreate() {
        super.onCreate()
        Lang.use(this)
        // Ogni schermata nasce nella lingua giusta, e se la lingua cambia mentre è in secondo piano si ridisegna al ritorno.
        registerActivityLifecycleCallbacks(object : ActivityLifecycleCallbacks {
            private val built = java.util.WeakHashMap<Activity, String>()
            override fun onActivityCreated(a: Activity, saved: Bundle?) {
                Lang.use(a)
                built[a] = Lang.code
            }

            override fun onActivityResumed(a: Activity) {
                Lang.use(a)
                if (built[a] != Lang.code) a.recreate()
            }

            override fun onActivityStarted(a: Activity) = Unit
            override fun onActivityPaused(a: Activity) = Unit
            override fun onActivityStopped(a: Activity) = Unit
            override fun onActivitySaveInstanceState(a: Activity, out: Bundle) = Unit
            override fun onActivityDestroyed(a: Activity) = Unit
        })
        // A processo appena nato nessun documento è aperto: le copie di lavoro rimaste non servono più.
        Files.workDir(this).deleteRecursively()
        Files.shareDir(this).deleteRecursively()
        val yesterday = System.currentTimeMillis() - 86_400_000
        listOf(Files.scanDir(this), File(cacheDir, ShareProvider.PHOTOS)).flatMap { it.listFiles().orEmpty().toList() }
            .filter { it.lastModified() < yesterday }.forEach { it.deleteRecursively() }
    }

    override fun onConfigurationChanged(c: android.content.res.Configuration) {
        super.onConfigurationChanged(c)
        Lang.use(this)
    }
}

/** Un solo thread per documento, perché MuPDF non ne ammette altri. I numeri più bassi passano avanti. */
class Worker(name: String) {
    private class Job(val priority: Int, val order: Long, val run: () -> Unit) : Comparable<Job> {
        override fun compareTo(other: Job) = compareValuesBy(this, other, Job::priority, Job::order)
    }

    private val queue = PriorityBlockingQueue<Job>()
    private val count = AtomicLong()
    private val main = Handler(Looper.getMainLooper())

    @Volatile
    private var closed = false

    init {
        Thread({
            while (!closed) queue.take().run()
        }, name).start()
    }

    fun <T> run(priority: Int, work: () -> T, done: (Result<T>) -> Unit) {
        queue += Job(priority, count.incrementAndGet()) {
            val r = runCatching(work)
            main.post { if (!closed) done(r) }
        }
    }

    /** Esegue [last] dopo i lavori urgenti e chiude il thread. */
    fun close(last: () -> Unit) {
        queue += Job(EDIT, count.incrementAndGet()) {
            closed = true
            last()
        }
    }

    companion object {
        const val EDIT = 0
        const val VIEW = 1
        const val INFO = 2
        const val THUMB = 3
        const val IDLE = 4
    }
}

class Recent(val uri: String, val name: String, val page: Int, val pages: Int)

class Draft(val file: String, val name: String, val uri: String, val page: Int)

/** Preferenze, file recenti e modifiche in sospeso. Restano solo su questo dispositivo. */
class Prefs(ctx: Context) {
    private val p = ctx.getSharedPreferences("pergamena", Context.MODE_PRIVATE)

    var theme by Text("theme", "system")
    var pageColors by Text("page_colors", "original")
    var layout by Text("layout", "auto")
    var readerSize by Number("reader_size", 19)
    var readerSpacing by Number("reader_spacing", 150)
    var speechRate by Number("speech_rate", 100)
    var inkColor by Number("ink_color", 0xffc62828.toInt())
    var markColor by Number("mark_color", 0xffffd43b.toInt())
    var inkWidth by Number("ink_width", 2)
    var textColor by Number("text_color", 0xff000000.toInt())
    var textSize by Number("text_size", 12)
    var signColor by Number("sign_color", 0xff14307a.toInt())
    var symbolSize by Number("symbol_size", 14)
    var stamps by Text("stamps", "")
    private var autographs by Text("autographs", "[]")

    /** Le firme fatte col dito. Restano nella memoria privata dell'app, che gli altri programmi non leggono. */
    var signatures: List<Autograph>
        get() = runCatching { JSONArray(autographs).let { a -> (0 until a.length()).map { Autograph.of(a.getJSONObject(it)) } } }.getOrDefault(emptyList())
        set(v) { autographs = JSONArray(v.map(Autograph::json)).toString() }
    var trim by Flag("trim", false)
    /** Interrogare via internet chi ha emesso i certificati: spento finché non lo si chiede. */
    var revocation by Flag("revocation", false)
    var keepAwake by Flag("keep_awake", false)
    var sidePanel by Flag("side_panel", true)

    private class Text(val key: String, val default: String) {
        operator fun getValue(o: Prefs, x: Any?): String = o.p.getString(key, default) ?: default
        operator fun setValue(o: Prefs, x: Any?, v: String) = o.p.edit().putString(key, v).apply()
    }

    private class Number(val key: String, val default: Int) {
        operator fun getValue(o: Prefs, x: Any?): Int = o.p.getInt(key, default)
        operator fun setValue(o: Prefs, x: Any?, v: Int) = o.p.edit().putInt(key, v).apply()
    }

    private class Flag(val key: String, val default: Boolean) {
        operator fun getValue(o: Prefs, x: Any?): Boolean = o.p.getBoolean(key, default)
        operator fun setValue(o: Prefs, x: Any?, v: Boolean) = o.p.edit().putBoolean(key, v).apply()
    }

    private fun items(key: String): List<JSONObject> = try {
        val a = JSONArray(p.getString(key, "[]"))
        (0 until a.length()).map { a.getJSONObject(it) }
    } catch (_: org.json.JSONException) {
        emptyList()
    }

    private fun store(key: String, list: List<JSONObject>) = p.edit().putString(key, JSONArray(list).toString()).apply()

    fun recents(): List<Recent> = items("recents").map {
        Recent(it.optString("uri"), it.optString("name"), it.optInt("page"), it.optInt("pages"))
    }

    fun addRecent(r: Recent) {
        val o = JSONObject().put("uri", r.uri).put("name", r.name).put("page", r.page).put("pages", r.pages)
        store("recents", (listOf(o) + items("recents").filter { it.optString("uri") != r.uri }).take(20))
    }

    fun removeRecent(uri: String) = store("recents", items("recents").filter { it.optString("uri") != uri })

    fun clearRecents() = store("recents", emptyList())

    fun drafts(): List<Draft> = items("drafts").filter { File(it.optString("file")).exists() }
        .map { Draft(it.optString("file"), it.optString("name"), it.optString("uri"), it.optInt("page")) }

    fun addDraft(d: Draft) {
        val o = JSONObject().put("file", d.file).put("name", d.name).put("uri", d.uri).put("page", d.page)
        store("drafts", items("drafts").filter { it.optString("file") != d.file } + o)
    }

    fun removeDraft(file: String) {
        File(file).delete()
        store("drafts", items("drafts").filter { it.optString("file") != file })
    }
}

fun String.toUri(): Uri = Uri.parse(this)
