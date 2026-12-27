package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.app.Dialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.Configuration
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import java.io.File

/** La prima schermata: aprire, strumenti, bozze e documenti recenti. */
class HomeActivity : Activity() {
    private lateinit var ui: Ui
    private val worker = Worker("unione")
    private var waiting: ((List<Uri>) -> Unit)? = null
    private var all = false
    private val joining = ArrayList<Pair<String, File>>()

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        ui = Ui(this)
    }

    override fun onStart() {
        super.onStart()
        val uris = ui.prefs.recents().map { it.uri }
        worker.run(Worker.IDLE, { Covers.prune(this, uris) }) { }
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
            drafts(this)
            if (!wide) recents(this)
            tools(this)
        }
        val page = ui.vbox().apply {
            setPadding(ui.dp(if (wide) 32 else 16), ui.dp(12), ui.dp(if (wide) 32 else 16), ui.dp(32))
            addView(header())
            if (wide) addView(ui.hbox().apply {
                addView(left, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1.15f))
                addView(ui.vbox().apply { recents(this) }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(32) })
            }) else addView(left)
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
        addView(ImageView(context).apply {
            setImageDrawable(getDrawable(R.mipmap.ic_launcher))
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }.lp(ui.dp(40), ui.dp(40)))
        addView(ui.heading("Pergamena", 24f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(12) })
        addView(ui.iconButton(R.drawable.ic_settings, "Impostazioni") { settings(ui) { build() } })
        addView(ui.iconButton(R.drawable.ic_circle_help, "Informazioni") { about() })
    }

    private fun hero() = ui.vbox(20).apply {
        background = ui.box(ui.p.surface, 24, ui.p.border)
        add(ui.heading("Che cosa vuoi leggere?", 21f), ui.text("PDF, documenti firmati .p7m, EPUB, XPS e fumetti CBZ. Restano sul dispositivo.", 15f, ui.p.muted)
            .apply { setPadding(0, ui.dp(6), 0, ui.dp(16)) })
        addView(ui.button("Apri un documento", true, R.drawable.ic_folder_open) { open(null) }.apply { minHeight = ui.dp(56) }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        val stacked = resources.configuration.fontScale > 1.3f
        addView((if (stacked) ui.vbox() else ui.hbox()).apply {
            fun half(icon: Int, label: String, run: () -> Unit) = ui.button(label, icon = icon, click = run).apply { setPadding(ui.dp(12), ui.dp(8), ui.dp(12), ui.dp(8)) }
            fun size(first: Boolean) = if (stacked) LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(if (first) 0 else 10) }
                else LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply { marginStart = ui.dp(if (first) 0 else 10) }
            addView(half(R.drawable.ic_camera, "Scansiona") { scan(false) }, size(true))
            addView(half(R.drawable.ic_images, "Da foto") { scan(true) }, size(false))
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(10) })
    }

    private fun scan(gallery: Boolean) = startActivity(Intent(this, ScanActivity::class.java).putExtra(ScanActivity.GALLERY, gallery))

    private fun tools(box: LinearLayout) {
        fun t(icon: Int, label: String, run: () -> Unit) = ui.card(icon, label, run).apply { background = ui.touch(ui.p.surface, 18, ui.p.border) }
        val groups = listOf(
            "Compila e modifica" to listOf(
                t(R.drawable.ic_signature, "Compila e firma") { open("sign") }, t(R.drawable.ic_text_cursor_input, "Modifica testo e immagini") { open("edit") },
                t(R.drawable.ic_scan_text, "Riconosci il testo") { open("ocr") }),
            "Pagine e lettura" to listOf(
                t(R.drawable.ic_merge, "Unisci PDF e immagini") { join() }, t(R.drawable.ic_layout_grid, "Organizza le pagine") { open("organize") },
                t(R.drawable.ic_volume_2, "Lettura facile e voce") { open("read") }),
            "Proteggi e verifica" to listOf(
                t(R.drawable.ic_shield_check, "Verifica le firme") { open("signatures") }, t(R.drawable.ic_badge_check, "Firma digitale") { open("sign-digital") },
                t(R.drawable.ic_lock, "Metti o togli la password") { open("protect") }),
        )
        val dp = resources.configuration.screenWidthDp
        val width = if (ui.wide) ((dp - 96) * .53f).toInt() else dp - 32
        for ((name, items) in groups) {
            box.addView(ui.section(name))
            box.addView(ui.grid(items, width, most = 3))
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
        val shown = if (ui.wide || all) list else list.take(4)
        val card = ui.vbox(4).apply { background = ui.box(ui.p.surface, 20, ui.p.border) }
        for (r in shown) card.addView(ui.row(0, r.name, "Pagina ${r.page + 1} di ${r.pages}",
            trailing = ui.iconButton(R.drawable.ic_x, "Togli ${r.name} dall'elenco", ui.p.muted) {
                ui.prefs.removeRecent(r.uri)
                build()
            }) { startActivity(reader().putExtra(ReaderActivity.URI, r.uri).putExtra(ReaderActivity.NAME, r.name)) }.apply {
            addView(cover(r), 0, LinearLayout.LayoutParams(ui.dp(42), ui.dp(56)))
            (getChildAt(1).layoutParams as LinearLayout.LayoutParams).marginStart = ui.dp(14)
        })
        box.addView(card, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        if (shown.size < list.size) box.addView(ui.button("Mostra tutti i ${list.size}") { all = true; build() }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT)
            .apply { topMargin = ui.dp(8) })
    }

    private fun cover(r: Recent) = ImageView(this).apply {
        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        background = ui.box(ui.p.raised, 6, ui.p.border)
        clipToOutline = true
        scaleType = ImageView.ScaleType.CENTER
        setImageResource(R.drawable.ic_file_text)
        imageTintList = android.content.res.ColorStateList.valueOf(ui.p.muted)
        val f = Covers.file(context, r.uri)
        worker.run(Worker.THUMB, { if (f.isFile) BitmapFactory.decodeFile(f.path) else null }) { b ->
            b.getOrNull()?.let {
                imageTintList = null
                scaleType = ImageView.ScaleType.FIT_CENTER
                setPadding(ui.dp(1), ui.dp(1), ui.dp(1), ui.dp(1))
                setImageBitmap(it)
            }
        }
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

    private fun open(action: String?) = pick(if (action == null || action == "read" || action == "signatures") Files.DOCUMENTS else arrayOf(Engine.PDF), false) { l ->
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
                n to Photos.usable(Files.copyIn(this, u, n))
            }
        }) { r ->
            r.onSuccess {
                joining += it
                joinList()
            }.onFailure { ui.message("File non leggibile", it.readable()) }
        }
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
            addView(ui.text("Versione $version, software libero con licenza AGPL 3.0 o successiva. Senza pubblicità, account o raccolta di dati. La rete serve solo a controllare la revoca delle firme, quando lo chiedi.", 16f))
            addView(ui.section("Con il lavoro di"))
            addView(ui.text("MuPDF (Artifex, AGPL 3.0) disegna e modifica i PDF.\nBouncy Castle (licenza MIT) controlla e crea le firme.\n" +
                "Tesseract (Apache 2.0) e Leptonica (BSD) riconoscono il testo, con i dati tessdata_fast per italiano e inglese (Apache 2.0).\n" +
                "Regole di verifica portate da P7MReader (GPL 3.0).\nIcone Lucide (ISC), caratteri Inter e Atkinson Hyperlegible (SIL OFL 1.1).\n" +
                "Trusted List italiana pubblicata da AgID.", 15f, ui.p.muted))
            addView(ui.section("Codice sorgente"))
            addView(ui.row(R.drawable.ic_file_code, "github.com/KonjikiNoYami1991/pergamena") { openLink(ui, "https://github.com/KonjikiNoYami1991/pergamena") })
        }
        ui.sheet("Informazioni", box)
    }
}
