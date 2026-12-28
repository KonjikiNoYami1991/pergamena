package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.app.LocaleManager
import android.content.Context
import android.os.Build
import android.os.LocaleList
import java.util.Locale

/**
 * Le lingue dell'interfaccia. Nel codice i testi sono scritti in italiano e passano da [t]; le altre lingue stanno in
 * `assets/lingue/<codice>.tsv`, una riga per testo: l'italiano, una tabulazione, la traduzione. L'app segue la lingua del
 * dispositivo, o quella scelta per l'app nelle impostazioni di Android; se non è tra queste usa l'inglese.
 */
object Lang {
    /** Il codice e il nome che ogni lingua dà a se stessa. */
    val ALL = listOf("it" to "Italiano", "en" to "English", "fr" to "Français", "de" to "Deutsch", "es" to "Español", "pt" to "Português")
    private const val PREF = "lingua"

    @Volatile
    var code = System.getProperty("pergamena.lingua") ?: "it"
        private set

    @Volatile
    private var table: Map<String, String> = emptyMap()

    val locale: Locale get() = Locale.forLanguageTag(code)

    /** La lingua scelta nell'app, o una stringa vuota se segue il dispositivo. */
    fun chosen(c: Context): String {
        if (Build.VERSION.SDK_INT >= 33) {
            val l = c.getSystemService(LocaleManager::class.java)?.applicationLocales
            return if (l == null || l.isEmpty) "" else l[0].language
        }
        return c.getSharedPreferences(PREF, Context.MODE_PRIVATE).getString(PREF, "").orEmpty()
    }

    /** Sceglie la lingua per l'app, vuota per seguire il dispositivo, e ridisegna la schermata. */
    fun choose(a: Activity, language: String) {
        if (Build.VERSION.SDK_INT >= 33) {
            // Così la scelta compare anche nelle impostazioni di Android, alla voce «Lingue delle app».
            a.getSystemService(LocaleManager::class.java)?.applicationLocales = if (language.isEmpty()) LocaleList.getEmptyLocaleList() else LocaleList.forLanguageTags(language)
        } else {
            a.getSharedPreferences(PREF, Context.MODE_PRIVATE).edit().putString(PREF, language).apply()
        }
        // Sotto Android 13 la scelta la ricorda l'app; da Android 13 il sistema ridisegna da solo le schermate.
        if (Build.VERSION.SDK_INT < 33 && use(a)) a.recreate()
    }

    /** Da chiamare alla nascita di ogni schermata. Restituisce true se la lingua è cambiata. */
    fun use(c: Context): Boolean {
        val forced = System.getProperty("pergamena.lingua")
        val supported = ALL.map { it.first }
        val now = forced ?: chosen(c).takeIf { it in supported } ?: run {
            val l = c.resources.configuration.locales
            (0 until l.size()).map { l[it].language }.firstOrNull { it in supported } ?: "en"
        }
        if (now == code && (now == "it" || table.isNotEmpty())) return false
        table = if (now == "it") emptyMap() else read(c, now)
        code = now
        return true
    }

    private fun read(c: Context, language: String): Map<String, String> = runCatching {
        c.assets.open("lingue/$language.tsv").bufferedReader().useLines { lines ->
            lines.mapNotNull { l -> l.indexOf('\t').takeIf { it > 0 }?.let { l.substring(0, it) to l.substring(it + 1).replace("\\n", "\n") } }.toMap()
        }
    }.getOrDefault(emptyMap())

    fun find(key: String): String = if (table.isEmpty()) key else table[if ('\n' in key) key.replace("\n", "\\n") else key] ?: key
}

/** Il testo nella lingua dell'interfaccia. Nel testo {0}, {1}… sono i posti dei valori. */
fun t(text: String, vararg values: Any?): String {
    var s = Lang.find(text)
    for (i in values.indices) s = s.replace("{$i}", values[i].toString())
    return s
}

/** Segna un testo da tradurre più tardi con [t], dove serve un valore fisso: nelle enum e negli elenchi che nascono una volta sola. */
fun k(text: String) = text
