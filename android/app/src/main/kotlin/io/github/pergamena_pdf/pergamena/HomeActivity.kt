package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.app.Dialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.LinearLayout
import android.widget.ScrollView
import java.io.File
import java.io.IOException

/** La prima schermata: aprire, strumenti, bozze e documenti recenti. */
class HomeActivity : Activity() {
    private lateinit var ui: Ui
    private val worker = Worker("unione")
    private var waiting: ((List<Uri>) -> Unit)? = null
    private val joining = ArrayList<Pair<String, File>>()

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        ui = Ui(this)
    }

    override fun onStart() {
        super.onStart()
        build()
    }

    override fun onDestroy() {
        super.onDestroy()
        worker.close { }
    }

    override fun onConfigurationChanged(new: Configuration) {
        super.onConfigurationChanged(new)
        build()
    }

    private fun build() {
        ui.reload()
        val wide = ui.wide
        val left = ui.vbox().apply {
            addView(hero())
            if (!wide) drafts(this)
            addView(ui.section("Strumenti"))
            tools(this)
        }
        val right = ui.vbox().apply {
            if (wide) drafts(this)
            recents(this)
        }
        val page = ui.vbox().apply {
            setPadding(ui.dp(if (wide) 32 else 16), ui.dp(12), ui.dp(if (wide) 32 else 16), ui.dp(24))
            addView(header())
            if (wide) addView(ui.hbox().apply {
                addView(left, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1.1f))
                addView(right, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(32) })
            }) else add(left, right)
        }
        val scroll = ScrollView(this).apply {
            setBackgroundColor(ui.p.bg)
            isFillViewport = true
            addView(page)
        }
        setContentView(scroll)
        ui.window({ l, t, r, b -> scroll.setPadding(l, t, r, b) }, scroll)
    }

    private fun header() = ui.hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        setPadding(ui.dp(4), 0, 0, ui.dp(12))
        addView(android.widget.ImageView(context).apply {
            setImageDrawable(getDrawable(R.mipmap.ic_launcher))
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }.lp(ui.dp(40), ui.dp(40)))
        addView(ui.heading("Pergamena", 24f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(12) })
        addView(ui.iconButton(R.drawable.ic_settings, "Impostazioni") { settings(ui) { build() } })
        addView(ui.iconButton(R.drawable.ic_circle_help, "Informazioni") { about() })
    }

    private fun hero() = ui.vbox(20).apply {
        background = ui.box(ui.p.surface, 24, ui.p.border)
        add(ui.heading("Leggi, annota, organizza", 21f), ui.text("PDF, EPUB, XPS e fumetti CBZ. I documenti restano sul dispositivo: l'app non può usare la rete.", 15f, ui.p.muted)
            .apply { setPadding(0, ui.dp(6), 0, ui.dp(16)) })
        addView(ui.button("Apri un documento", true, R.drawable.ic_folder_open) { open(null) }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
    }

    private fun tools(box: LinearLayout) {
        val list = listOf(
            Triple(R.drawable.ic_merge, "Unisci PDF e immagini", "Un solo file, nell'ordine che vuoi") to { join() },
            Triple(R.drawable.ic_layout_grid, "Organizza le pagine", "Sposta, ruota, togli, estrai") to { open("organize") },
            Triple(R.drawable.ic_shield_check, "Verifica le firme", "Chi ha firmato e se è tutto in regola") to { open("signatures") },
            Triple(R.drawable.ic_volume_2, "Lettura facile", "Testo grande e voce") to { open("read") },
            Triple(R.drawable.ic_lock, "Password", "Proteggi un documento o toglila") to { open("protect") },
        )
        val columns = if (resources.configuration.screenWidthDp in 520..719 || resources.configuration.screenWidthDp >= 1100) 2 else 1
        list.chunked(columns).forEach { pair ->
            box.addView(ui.hbox().apply {
                pair.forEachIndexed { i, (t, run) ->
                    addView(ui.row(t.first, t.second, t.third) { run() }.apply { background = ui.touch(ui.p.surface, 18, ui.p.border) },
                        LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { setMargins(if (i > 0) ui.dp(10) else 0, 0, 0, ui.dp(10)) })
                }
                if (pair.size < columns) addView(View(context), LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { marginStart = ui.dp(10) })
            }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        }
    }

    private fun drafts(box: LinearLayout) {
        val list = ui.prefs.drafts()
        if (list.isEmpty()) return
        box.addView(ui.section("Modifiche non salvate"))
        for (d in list) box.addView(ui.row(R.drawable.ic_history, d.name, "Riprendi da dove eri", ui.p.warn,
            ui.iconButton(R.drawable.ic_trash_2, "Butta le modifiche di ${d.name}") {
                ui.confirm("Buttare le modifiche?", "Le modifiche non salvate di «${d.name}» andranno perse. Il documento originale resta com'è.", "Butta") {
                    ui.prefs.removeDraft(d.file)
                    build()
                }
            }) {
            startActivity(reader().putExtra(ReaderActivity.DRAFT, d.file).putExtra(ReaderActivity.NAME, d.name).putExtra(ReaderActivity.PAGE, d.page)
                .apply { if (d.uri.isNotEmpty()) putExtra(ReaderActivity.URI, d.uri) })
        }.apply { background = ui.touch(ui.p.surface, 18, ui.p.warn) }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = ui.dp(8) })
    }

    private fun recents(box: LinearLayout) {
        val list = ui.prefs.recents()
        box.addView(ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(ui.section("Recenti"), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            if (list.isNotEmpty()) addView(ui.iconButton(R.drawable.ic_eraser, "Svuota l'elenco dei recenti") {
                ui.confirm("Svuotare l'elenco?", "I documenti non vengono toccati.", "Svuota") {
                    ui.prefs.clearRecents()
                    build()
                }
            })
        })
        if (list.isEmpty()) return box.addView(ui.text("Qui compariranno i documenti che apri.", 15f, ui.p.muted).apply { setPadding(ui.dp(4), ui.dp(4), 0, 0) })
        val card = ui.vbox(4).apply { background = ui.box(ui.p.surface, 20, ui.p.border) }
        for (r in list) card.addView(ui.row(R.drawable.ic_file_text, r.name, "Pagina ${r.page + 1} di ${r.pages}",
            trailing = ui.iconButton(R.drawable.ic_x, "Togli ${r.name} dall'elenco", ui.p.muted) {
                ui.prefs.removeRecent(r.uri)
                build()
            }) { startActivity(reader().putExtra(ReaderActivity.URI, r.uri).putExtra(ReaderActivity.NAME, r.name)) })
        box.addView(card, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    }

    private fun reader() = Intent(this, ReaderActivity::class.java)

    // ---- scelta dei file

    @Suppress("DEPRECATION")
    private fun pick(types: Array<String>, many: Boolean, done: (List<Uri>) -> Unit) {
        waiting = done
        try {
            startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
                .putExtra(Intent.EXTRA_MIME_TYPES, types).putExtra(Intent.EXTRA_ALLOW_MULTIPLE, many), 1)
        } catch (_: ActivityNotFoundException) {
            waiting = null
            ui.message("Scelta dei file non disponibile", "Su questo dispositivo manca l'app che permette di scegliere i file.")
        }
    }

    @Deprecated("Senza AndroidX è l'unica strada")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        val f = waiting
        waiting = null
        if (result != RESULT_OK || data == null) return
        val clip = data.clipData
        val list = if (clip != null) (0 until clip.itemCount).mapNotNull { clip.getItemAt(it).uri } else listOfNotNull(data.data)
        if (list.isNotEmpty()) f?.invoke(list)
    }

    private fun open(action: String?) = pick(if (action == null || action == "read") Files.DOCUMENTS else arrayOf(Engine.PDF), false) { l ->
        val u = l.first()
        val both = Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_GRANT_WRITE_URI_PERMISSION
        // Alcune app di archiviazione danno solo la lettura: basta per ritrovare il file tra i recenti.
        contentResolver.runCatching { takePersistableUriPermission(u, both) }
            .onFailure { contentResolver.runCatching { takePersistableUriPermission(u, Intent.FLAG_GRANT_READ_URI_PERMISSION) } }
        startActivity(reader().putExtra(ReaderActivity.URI, u.toString()).putExtra(ReaderActivity.ACTION, action))
    }

    // ---- unione

    private fun join() = pick(arrayOf(Engine.PDF, "image/*"), true) { list ->
        worker.run(Worker.EDIT, {
            list.map { u ->
                val n = Files.name(contentResolver, u)
                n to mergeable(Files.copyIn(this, u, n))
            }
        }) { r ->
            r.onSuccess {
                joining += it
                joinList()
            }.onFailure { ui.message("File non leggibile", it.readable()) }
        }
    }

    /** MuPDF legge le immagini più comuni; le altre (WebP, HEIC) le traduce Android. */
    private fun mergeable(f: File): File {
        val head = ByteArray(5).also { b -> f.inputStream().use { it.read(b) } }
        if (String(head, Charsets.ISO_8859_1).startsWith("%PDF") || Engine.isImage(f)) return f
        val b: Bitmap? = if (Build.VERSION.SDK_INT >= 28) runCatching {
            ImageDecoder.decodeBitmap(ImageDecoder.createSource(f)) { d, i, _ ->
                d.allocator = ImageDecoder.ALLOCATOR_SOFTWARE
                val side = maxOf(i.size.width, i.size.height)
                if (side > 4000) d.setTargetSampleSize((side + 3999) / 4000)
            }
        }.getOrNull() else BitmapFactory.decodeFile(f.path)
        if (b == null) {
            // Alcuni PDF hanno qualche byte estraneo prima dell'intestazione.
            return f
        }
        val out = File(f.path + ".jpg")
        out.outputStream().use { if (!b.compress(Bitmap.CompressFormat.JPEG, 92, it)) throw IOException("Immagine non convertita") }
        b.recycle()
        return out
    }

    private fun joinList() {
        lateinit var d: Dialog
        val box = ui.vbox()
        fun fill() {
            box.removeAllViews()
            box.addView(ui.text("Usciranno in quest'ordine. Ogni immagine diventa una pagina.", 15f, ui.p.muted).apply { setPadding(ui.dp(4), 0, 0, ui.dp(8)) })
            joining.forEachIndexed { i, item ->
                fun move(by: Int) {
                    joining.removeAt(i)
                    joining.add(i + by, item)
                    fill()
                }
                box.addView(ui.hbox().apply {
                    gravity = Gravity.CENTER_VERTICAL
                    addView(ui.text("${i + 1}. ${item.first}", 15.5f).apply {
                        maxLines = 2
                        ellipsize = android.text.TextUtils.TruncateAt.MIDDLE
                    }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(4) })
                    addView(ui.iconButton(R.drawable.ic_chevron_up, "Sposta su ${item.first}") { move(-1) }.apply { isEnabled = i > 0 })
                    addView(ui.iconButton(R.drawable.ic_chevron_down, "Sposta giù ${item.first}") { move(1) }.apply { isEnabled = i < joining.size - 1 })
                    addView(ui.iconButton(R.drawable.ic_x, "Togli ${item.first}") { joining.removeAt(i); fill() })
                })
            }
        }
        fill()
        d = ui.sheet("Unisci", box, listOf(
            ui.button("Aggiungi") { d.setOnDismissListener(null); d.dismiss(); join() },
            ui.button("Unisci", true, R.drawable.ic_merge) {
                if (joining.isEmpty()) ui.toast("Aggiungi almeno un file") else {
                    d.setOnDismissListener(null)
                    d.dismiss()
                    merge()
                }
            },
        ))
        d.setOnDismissListener { discard() }
    }

    private fun discard() {
        joining.forEach { it.second.parentFile?.deleteRecursively() }
        joining.clear()
    }

    private fun merge() {
        val list = joining.map { it.second }
        val name = joining.first().first.substringBeforeLast('.') + if (list.size > 1) " unito.pdf" else ".pdf"
        ui.toast("Unisco i file…")
        worker.run(Worker.EDIT, { Files.newWorkFile(this, name).also { Engine.merge(list, it) } }) { r ->
            r.onSuccess {
                discard()
                startActivity(reader().putExtra(ReaderActivity.PATH, it.path).putExtra(ReaderActivity.NAME, name))
            }.onFailure {
                ui.message("Unione non riuscita", if (it is PasswordNeeded) "Uno dei documenti è protetto da una password: toglila prima di unirlo." else it.readable())
                discard()
            }
        }
    }

    private fun about() {
        val version = packageManager.getPackageInfo(packageName, 0).versionName
        val box = ui.vbox().apply {
            addView(ui.text("Versione $version, software libero con licenza AGPL 3.0 o successiva. Senza pubblicità, account o raccolta di dati.", 16f))
            addView(ui.section("Con il lavoro di"))
            addView(ui.text("MuPDF (Artifex, AGPL 3.0) disegna e modifica i PDF.\nBouncy Castle (licenza MIT) controlla le firme.\n" +
                "Regole di verifica portate da P7MReader (GPL 3.0).\nIcone Lucide (ISC), caratteri Inter e Atkinson Hyperlegible (SIL OFL 1.1).\n" +
                "Trusted List italiana pubblicata da AgID.", 15f, ui.p.muted))
            addView(ui.section("Codice sorgente"))
            addView(ui.row(R.drawable.ic_file_code, "github.com/KonjikiNoYami1991/pergamena") { openLink(ui, "https://github.com/KonjikiNoYami1991/pergamena") })
        }
        ui.sheet("Informazioni", box)
    }
}
