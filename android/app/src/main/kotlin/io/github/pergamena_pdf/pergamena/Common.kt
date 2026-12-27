package io.github.pergamena_pdf.pergamena

import android.app.Dialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.view.WindowManager

val THEMES = listOf("system" to "Come il dispositivo") + Palette.ALL.map { it.key to it.label }
val LAYOUTS = listOf("auto" to "Automatico", "one" to "Una pagina per riga", "two" to "Due pagine affiancate")

fun settings(ui: Ui, changed: () -> Unit) {
    lateinit var d: Dialog
    val p = ui.prefs
    fun pick(title: String, options: List<Pair<String, String>>, now: String, set: (String) -> Unit) {
        d.dismiss()
        ui.choose(title, options.map { it.second }, options.indexOfFirst { it.first == now }) {
            set(options[it].first)
            changed()
        }
    }
    fun name(options: List<Pair<String, String>>, key: String) = options.firstOrNull { it.first == key }?.second.orEmpty()
    val box = ui.vbox().apply {
        addView(ui.row(R.drawable.ic_palette, "Aspetto", name(THEMES, p.theme)) { pick("Aspetto", THEMES, p.theme) { p.theme = it } })
        addView(ui.row(R.drawable.ic_contrast, "Colori delle pagine", name(PageView.COLOR_NAMES, p.pageColors)) {
            pick("Colori delle pagine", PageView.COLOR_NAMES, p.pageColors) { p.pageColors = it }
        })
        addView(ui.row(R.drawable.ic_columns_2, "Disposizione", name(LAYOUTS, p.layout)) { pick("Disposizione", LAYOUTS, p.layout) { p.layout = it } })
        addView(ui.check("Tieni acceso lo schermo mentre leggo", p.keepAwake) {
            p.keepAwake = it
            changed()
        }.apply { setPadding(ui.dp(12), 0, 0, 0) })
        addView(ui.check("Controlla sempre la revoca delle firme su internet", p.revocation) {
            p.revocation = it
        }.apply { setPadding(ui.dp(12), 0, 0, 0) })
        addView(ui.text("È l'unica cosa per cui l'app usa la rete, e solo se lo chiedi. Chi ha emesso il certificato vede il numero del certificato, mai il documento.", 13.5f, ui.p.muted)
            .apply { setPadding(ui.dp(12), 0, ui.dp(12), ui.dp(8)) })
    }
    d = ui.sheet("Impostazioni", box)
}

fun awake(ui: Ui) {
    if (ui.prefs.keepAwake) ui.ctx.window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
    else ui.ctx.window.clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
}

/** Gli indirizzi scritti nei documenti si mostrano per intero prima di aprirli, e solo se di tipo innocuo. */
fun openLink(ui: Ui, address: String) {
    val uri = address.toUri()
    if (uri.scheme?.lowercase() !in setOf("http", "https", "mailto", "tel")) return ui.message("Collegamento non aperto", "Porta a: $address")
    ui.confirm("Aprire il collegamento?", address, "Apri") {
        try {
            ui.ctx.startActivity(Intent(Intent.ACTION_VIEW, uri))
        } catch (_: ActivityNotFoundException) {
            ui.toast("Nessuna app può aprire questo collegamento")
        }
    }
}

fun Throwable.readable(): String = when (this) {
    is OutOfMemoryError -> "La memoria del dispositivo non basta per questa operazione."
    is SecurityException -> "L'app da cui arriva il file non dà il permesso di usarlo."
    is java.io.FileNotFoundException -> "Il file non c'è più o non è raggiungibile."
    else -> localizedMessage?.takeIf(String::isNotBlank) ?: javaClass.simpleName
}
