package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.app.Dialog
import android.content.ActivityNotFoundException
import android.content.Intent
import android.content.res.Configuration
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import android.text.Editable
import android.text.TextWatcher
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.inputmethod.EditorInfo
import android.widget.Button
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
    private var query = ""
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

    private class Item(val icon: Int, val name: String, val note: String, val words: String = "", val run: () -> Unit)
    private class Family(val name: String, val items: List<Item>)

    private fun build() {
        ui.reload()
        val side = if (ui.wide) 32 else 16
        val width = resources.configuration.screenWidthDp - side * 2
        val body = ui.vbox()
        val found = ui.text("", 14f, ui.p.muted).apply {
            setPadding(ui.dp(4), ui.dp(10), 0, 0)
            visibility = View.GONE
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        val families = families()
        fun fill() {
            body.removeAllViews()
            val words = query.lowercase().split(' ').filter(String::isNotEmpty)
            found.visibility = if (words.isEmpty()) View.GONE else View.VISIBLE
            if (words.isEmpty()) {
                body.addView(hero(), LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { setMargins(ui.dp(4), ui.dp(14), ui.dp(4), ui.dp(4)) })
                body.addView(ui.grid(cards(), width, if (ui.wide) 160 else 140))
                drafts(body)
                recents(body, width)
                families.forEach { family(body, it.name, it.items, width) }
                return
            }
            var n = 0
            for (f in families) {
                val l = f.items.filter { i -> words.all { it in "${i.name} ${i.note} ${i.words} ${f.name}".lowercase() } }
                n += l.size
                if (l.isNotEmpty()) family(body, f.name, l, width)
            }
            found.text = when (n) {
                0 -> "Nessuno strumento con queste parole"
                1 -> "Un solo strumento trovato"
                else -> "$n strumenti trovati"
            }
        }
        val search = ui.field(query, "Cerca uno strumento").apply {
            setCompoundDrawablesRelative(getDrawable(R.drawable.ic_search)!!.mutate().apply {
                setTint(ui.p.muted)
                setBounds(0, 0, ui.dp(20), ui.dp(20))
            }, null, null, null)
            compoundDrawablePadding = ui.dp(10)
            imeOptions = EditorInfo.IME_ACTION_SEARCH
            addTextChangedListener(object : TextWatcher {
                override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
                override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
                override fun afterTextChanged(s: Editable) {
                    query = s.toString()
                    fill()
                }
            })
        }
        fill()
        val page = ui.vbox().apply {
            // Tiene il fuoco all'avvio, altrimenti la ricerca aprirebbe subito la tastiera.
            isFocusableInTouchMode = true
            setPadding(ui.dp(side), ui.dp(12), ui.dp(side), ui.dp(32))
            addView(header())
            addView(search, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { setMargins(ui.dp(4), 0, ui.dp(4), 0) })
            addView(found)
            addView(body)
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
        addView(ui.heading("Cosa facciamo oggi?", 22f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(12) })
        addView(ui.iconButton(R.drawable.ic_settings, "Impostazioni") { settings(ui) { build() } })
        addView(ui.iconButton(R.drawable.ic_circle_help, "Informazioni") { about() })
    }

    /** La scheda piena: la cosa che si fa più spesso si vede per prima. */
    private fun hero() = ui.hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        background = ui.touch(ui.p.fill, 16)
        minimumHeight = ui.dp(88)
        setPadding(ui.dp(20), ui.dp(16), ui.dp(20), ui.dp(16))
        addView(ui.icon(R.drawable.ic_folder_open, ui.p.onFill, 32))
        addView(ui.vbox().apply {
            addView(ui.text("Apri un documento", 18f, ui.p.onFill, 700))
            addView(ui.text("PDF, Word, Excel, PowerPoint, LibreOffice, .p7m, EPUB", 14f, ui.p.onFill))
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(16) })
        isFocusable = true
        ui.role(this, Button::class.java.name)
        setOnClickListener { open(null) }
    }

    private fun cards(): List<View> {
        fun t(icon: Int, label: String, hue: Hue, run: () -> Unit) = ui.card(icon, label, hue, run).apply { background = ui.touch(ui.p.surface, 16, ui.p.border) }
        return listOf(
            t(R.drawable.ic_camera, "Scansiona un foglio", Hue.READ) { scan(false) },
            t(R.drawable.ic_file_type, "Converti in Word", Hue.CONVERT) { open("Documento Word") },
            t(R.drawable.ic_scan_text, "Leggi una scansione", Hue.READ) { open("ocr") },
            t(R.drawable.ic_merge, "Unisci file", Hue.PAGES) { join() },
            t(R.drawable.ic_signature, "Firma un documento", Hue.SIGN) { open("sign") },
            t(R.drawable.ic_images, "Da foto a PDF", Hue.CONVERT) { scan(true) },
        )
    }

    private fun scan(gallery: Boolean) = startActivity(Intent(this, ScanActivity::class.java).putExtra(ScanActivity.GALLERY, gallery))

    private fun families(): List<Family> {
        fun i(icon: Int, name: String, note: String, words: String = "", action: String = name) = Item(icon, name, note, words) { open(action) }
        return listOf(
            Family("Leggi", listOf(
                i(R.drawable.ic_volume_2, "Lettura facile e voce", "Testo grande, colori riposanti e ascolto", "dislessia ascolta", "read"),
                i(R.drawable.ic_scan_text, "Riconosci il testo", "OCR in italiano e inglese, senza internet", "tesseract scansione", "ocr"),
                Item(R.drawable.ic_camera, "Scansiona con la fotocamera", "Trova da sola i bordi del foglio", "scanner foto") { scan(false) })),
            Family("Annota", listOf(
                i(R.drawable.ic_highlighter, "Evidenzia, disegna e commenta", "Con il dito o con la penna", "annota note sottolinea", "Annota"))),
            Family("Compila e firma", listOf(
                i(R.drawable.ic_signature, "Compila e firma", "Moduli, firma col dito, data e timbri", "spunta", "sign"),
                i(R.drawable.ic_badge_check, "Firma digitale", "Con il tuo certificato .p12", "pades", "sign-digital"),
                i(R.drawable.ic_archive, "Firma in un .p7m", "Mette il documento in una busta firmata", "cades"))),
            Family("Modifica", listOf(
                i(R.drawable.ic_text_cursor_input, "Modifica testo e immagini", "Riscrivi, sposta e sostituisci nella pagina", "editor correggi", "edit"))),
            Family("Pagine", listOf(
                Item(R.drawable.ic_merge, "Unisci PDF e immagini", "Più file in uno solo", "aggiungi insieme") { join() },
                i(R.drawable.ic_layout_grid, "Organizza le pagine", "Sposta, ruota, elimina ed estrai", "ordina", "organize"),
                i(R.drawable.ic_scissors, "Dividi il documento", "Un file ogni tot pagine", "separa"),
                i(R.drawable.ic_hash, "Numeri di pagina", "Con intestazione e piè di pagina", "numera"),
                i(R.drawable.ic_droplets, "Filigrana", "Una scritta su ogni pagina", "bozza riservato"),
                i(R.drawable.ic_grid_2x2, "Più pagine per foglio", "Per risparmiare carta, anche a opuscolo", "libretto"))),
            Family("Converti ed esporta", listOf(
                i(R.drawable.ic_file_type, "PDF in Word", "Un documento .docx da modificare", "converti docx", "Documento Word"),
                i(R.drawable.ic_file_image, "PDF in immagini", "Una immagine PNG per pagina", "foto", "Pagine come immagini"),
                Item(R.drawable.ic_images, "Da immagini a PDF", "Foto e scansioni in un documento", "galleria jpg png") { scan(true) },
                i(R.drawable.ic_file_output, "Da Word, Excel o LibreOffice a PDF", "Anche PowerPoint, RTF e CSV", "docx xlsx pptx odt ods odp converti", "Salva come PDF"),
                i(R.drawable.ic_gauge, "Riduci il peso", "Per inviarlo per email o PEC", "comprimi leggero", "Copia più leggera"))),
            Family("Proteggi e verifica", listOf(
                i(R.drawable.ic_shield_check, "Verifica le firme", "Chi ha firmato, e se il file è cambiato dopo", "controlla p7m", "signatures"),
                i(R.drawable.ic_lock, "Metti o togli la password", "Cifra il file con AES a 256 bit", "proteggi", "protect"),
                i(R.drawable.ic_git_compare, "Confronta versioni", "Mostra che cosa è cambiato", "differenze", "Confronta con un altro"))),
        )
    }

    private fun family(box: LinearLayout, name: String, items: List<Item>, width: Int) {
        box.addView(ui.section(name))
        box.addView(ui.grid(items.map { i ->
            ui.row(i.icon, i.name, i.note, hue = hueOf(name), click = i.run).apply { background = ui.touch(ui.p.surface, 14, ui.p.border) }
        }, width, 300, 3, 1))
    }

    private fun drafts(box: LinearLayout) {
        val list = ui.prefs.drafts()
        if (list.isEmpty()) return
        box.addView(ui.section("Modifiche non salvate"))
        for (d in list) box.addView(ui.row(R.drawable.ic_history, d.name, "Da salvare: tocca per continuare", ui.p.warn,
            ui.iconButton(R.drawable.ic_trash_2, "Butta le modifiche di ${d.name}") {
                ui.confirm("Buttare le modifiche?", "Le modifiche non salvate di «${d.name}» andranno perse. Il documento originale resta com'è.", "Butta") {
                    ui.prefs.removeDraft(d.file)
                    build()
                }
            }) {
            startActivity(reader().putExtra(ReaderActivity.DRAFT, d.file).putExtra(ReaderActivity.NAME, d.name).putExtra(ReaderActivity.PAGE, d.page)
                .apply { if (d.uri.isNotEmpty()) putExtra(ReaderActivity.URI, d.uri) })
        }.apply { background = ui.touch(ui.p.surface, 18, ui.p.warn) }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { setMargins(ui.dp(4), 0, ui.dp(4), ui.dp(8)) })
    }

    private fun recents(box: LinearLayout, width: Int) {
        val list = ui.prefs.recents()
        box.addView(ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(ui.section("Riprendi da dove eri"), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            if (list.isNotEmpty()) addView(ui.iconButton(R.drawable.ic_eraser, "Svuota l'elenco dei recenti") {
                ui.confirm("Svuotare l'elenco?", "I documenti non vengono toccati.", "Svuota") {
                    ui.prefs.clearRecents()
                    build()
                }
            })
        })
        if (list.isEmpty()) return box.addView(ui.text("Qui compariranno i documenti che apri.", 15f, ui.p.muted).apply { setPadding(ui.dp(4), ui.dp(4), 0, 0) })
        val shown = if (all) list else list.take(if (ui.wide) 6 else 4)
        box.addView(ui.grid(shown.map { r ->
            ui.row(0, r.name, "Pagina ${r.page + 1} di ${r.pages}", trailing = ui.iconButton(R.drawable.ic_x, "Togli ${r.name} dall'elenco", ui.p.muted) {
                ui.prefs.removeRecent(r.uri)
                build()
            }) { startActivity(reader().putExtra(ReaderActivity.URI, r.uri).putExtra(ReaderActivity.NAME, r.name)) }.apply {
                background = ui.touch(ui.p.surface, 14, ui.p.border)
                addView(cover(r), 0, LinearLayout.LayoutParams(ui.dp(42), ui.dp(56)))
                (getChildAt(1).layoutParams as LinearLayout.LayoutParams).marginStart = ui.dp(14)
            }
        }, width, 300, 3, 1))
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

    private fun open(action: String?) = pick(if (action in ANY) Files.DOCUMENTS else arrayOf(Engine.PDF), false) { l ->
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

    private companion object {
        /** Gli strumenti che servono anche con i documenti che non sono PDF. */
        val ANY = setOf(null, "read", "signatures", "Documento Word", "Pagine come immagini", "Salva come PDF")
    }
}
