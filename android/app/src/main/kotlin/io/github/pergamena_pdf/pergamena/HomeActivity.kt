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
                0 -> t("Nessuno strumento con queste parole")
                1 -> t("Un solo strumento trovato")
                else -> t("{0} strumenti trovati", n)
            }
        }
        val search = ui.field(query, t("Cerca uno strumento")).apply {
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
        addView(ui.heading(t("Cosa facciamo oggi?"), 22f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(12) })
        addView(ui.iconButton(R.drawable.ic_settings, t("Impostazioni")) { settings(ui) { build() } })
        addView(ui.iconButton(R.drawable.ic_circle_help, t("Informazioni")) { about() })
    }

    /** La scheda piena: la cosa che si fa più spesso si vede per prima. */
    private fun hero() = ui.hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        background = ui.touch(ui.p.fill, 16)
        minimumHeight = ui.dp(88)
        setPadding(ui.dp(20), ui.dp(16), ui.dp(20), ui.dp(16))
        addView(ui.icon(R.drawable.ic_folder_open, ui.p.onFill, 32))
        addView(ui.vbox().apply {
            addView(ui.text(t("Apri un documento"), 18f, ui.p.onFill, 700))
            addView(ui.text(t("PDF, Word, Excel, PowerPoint, LibreOffice, .p7m, EPUB"), 14f, ui.p.onFill))
        }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(16) })
        isFocusable = true
        ui.role(this, Button::class.java.name)
        setOnClickListener { open(null) }
    }

    private fun cards(): List<View> {
        fun t(icon: Int, label: String, hue: Hue, run: () -> Unit) = ui.card(icon, label, hue, run).apply { background = ui.touch(ui.p.surface, 16, ui.p.border) }
        return listOf(
            t(R.drawable.ic_camera, t("Scansiona un foglio"), Hue.READ) { scan(false) },
            t(R.drawable.ic_file_type, t("Converti in Word"), Hue.CONVERT) { open(t("Documento Word")) },
            t(R.drawable.ic_scan_text, t("Leggi una scansione"), Hue.READ) { open("ocr") },
            t(R.drawable.ic_merge, t("Unisci file"), Hue.PAGES) { join() },
            t(R.drawable.ic_signature, t("Firma un documento"), Hue.SIGN) { open("sign") },
            t(R.drawable.ic_images, t("Da foto a PDF"), Hue.CONVERT) { scan(true) },
        )
    }

    private fun scan(gallery: Boolean) = startActivity(Intent(this, ScanActivity::class.java).putExtra(ScanActivity.GALLERY, gallery))

    private fun families(): List<Family> {
        fun i(icon: Int, name: String, note: String, words: String = "", action: String = name) = Item(icon, name, note, words) { open(action) }
        return listOf(
            Family(t("Leggi"), listOf(
                i(R.drawable.ic_volume_2, t("Lettura facile e voce"), t("Testo grande, colori riposanti e ascolto"), t("dislessia ascolta"), "read"),
                i(R.drawable.ic_scan_text, t("Riconosci il testo"), t("OCR in italiano e inglese, senza internet"), t("tesseract scansione"), "ocr"),
                Item(R.drawable.ic_camera, t("Scansiona con la fotocamera"), t("Trova da sola i bordi del foglio"), t("scanner foto")) { scan(false) })),
            Family(t("Annota"), listOf(
                i(R.drawable.ic_highlighter, t("Evidenzia, disegna e commenta"), t("Con il dito o con la penna"), t("annota note sottolinea"), t("Annota")))),
            Family(t("Compila e firma"), listOf(
                i(R.drawable.ic_signature, t("Compila e firma"), t("Moduli, firma col dito, data e timbri"), t("spunta"), "sign"),
                i(R.drawable.ic_badge_check, t("Firma digitale"), t("Con il tuo certificato .p12"), "pades", "sign-digital"),
                i(R.drawable.ic_archive, t("Firma in un .p7m"), t("Mette il documento in una busta firmata"), t("cades")))),
            Family(t("Modifica"), listOf(
                i(R.drawable.ic_text_cursor_input, t("Modifica testo e immagini"), t("Riscrivi, sposta e sostituisci nella pagina"), t("editor correggi"), "edit"))),
            Family(t("Pagine"), listOf(
                Item(R.drawable.ic_merge, t("Unisci PDF e immagini"), t("Più file in uno solo"), t("aggiungi insieme")) { join() },
                i(R.drawable.ic_layout_grid, t("Organizza le pagine"), t("Sposta, ruota, elimina ed estrai"), t("ordina"), "organize"),
                i(R.drawable.ic_scissors, t("Dividi il documento"), t("Un file ogni tot pagine"), t("separa")),
                i(R.drawable.ic_hash, t("Numeri di pagina"), t("Con intestazione e piè di pagina"), t("numera")),
                i(R.drawable.ic_droplets, t("Filigrana"), t("Una scritta su ogni pagina"), t("bozza riservato")),
                i(R.drawable.ic_grid_2x2, t("Più pagine per foglio"), t("Per risparmiare carta, anche a opuscolo"), t("libretto")))),
            Family(t("Converti ed esporta"), listOf(
                i(R.drawable.ic_file_type, t("PDF in Word"), t("Un documento .docx da modificare"), t("converti docx"), t("Documento Word")),
                i(R.drawable.ic_file_image, t("PDF in immagini"), t("Una immagine PNG per pagina"), t("foto"), t("Pagine come immagini")),
                Item(R.drawable.ic_images, t("Da immagini a PDF"), t("Foto e scansioni in un documento"), t("galleria jpg png")) { scan(true) },
                i(R.drawable.ic_file_output, t("Da Word, Excel o LibreOffice a PDF"), t("Anche PowerPoint, RTF e CSV"), t("docx xlsx pptx odt ods odp converti"), t("Salva come PDF")),
                i(R.drawable.ic_gauge, t("Riduci il peso"), t("Per inviarlo per email o PEC"), t("comprimi leggero"), t("Copia più leggera")))),
            Family(t("Proteggi e verifica"), listOf(
                i(R.drawable.ic_shield_check, t("Verifica le firme"), t("Chi ha firmato, e se il file è cambiato dopo"), t("controlla p7m"), "signatures"),
                i(R.drawable.ic_lock, t("Metti o togli la password"), t("Cifra il file con AES a 256 bit"), t("proteggi"), "protect"),
                i(R.drawable.ic_git_compare, t("Confronta versioni"), t("Mostra che cosa è cambiato"), t("differenze"), t("Confronta con un altro")))),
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
        box.addView(ui.section(t("Modifiche non salvate")))
        for (d in list) box.addView(ui.row(R.drawable.ic_history, d.name, t("Da salvare: tocca per continuare"), ui.p.warn,
            ui.iconButton(R.drawable.ic_trash_2, t("Butta le modifiche di {0}", d.name)) {
                ui.confirm(t("Buttare le modifiche?"), t("Le modifiche non salvate di «{0}» andranno perse. Il documento originale resta com'è.", d.name), t("Butta")) {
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
            addView(ui.section(t("Riprendi da dove eri")), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            if (list.isNotEmpty()) addView(ui.iconButton(R.drawable.ic_eraser, t("Svuota l'elenco dei recenti")) {
                ui.confirm(t("Svuotare l'elenco?"), t("I documenti non vengono toccati."), t("Svuota")) {
                    ui.prefs.clearRecents()
                    build()
                }
            })
        })
        if (list.isEmpty()) return box.addView(ui.text(t("Qui compariranno i documenti che apri."), 15f, ui.p.muted).apply { setPadding(ui.dp(4), ui.dp(4), 0, 0) })
        val shown = if (all) list else list.take(if (ui.wide) 6 else 4)
        box.addView(ui.grid(shown.map { r ->
            ui.row(0, r.name, t("Pagina {0} di {1}", r.page + 1, r.pages), trailing = ui.iconButton(R.drawable.ic_x, t("Togli {0} dall'elenco", r.name), ui.p.muted) {
                ui.prefs.removeRecent(r.uri)
                build()
            }) { startActivity(reader().putExtra(ReaderActivity.URI, r.uri).putExtra(ReaderActivity.NAME, r.name)) }.apply {
                background = ui.touch(ui.p.surface, 14, ui.p.border)
                addView(cover(r), 0, LinearLayout.LayoutParams(ui.dp(42), ui.dp(56)))
                (getChildAt(1).layoutParams as LinearLayout.LayoutParams).marginStart = ui.dp(14)
            }
        }, width, 300, 3, 1))
        if (shown.size < list.size) box.addView(ui.button(t("Mostra tutti i {0}", list.size)) { all = true; build() }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT)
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
            ui.message(t("Scelta dei file non disponibile"), t("Su questo dispositivo manca l'app che permette di scegliere i file."))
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
            }.onFailure { ui.message(t("File non leggibile"), it.readable()) }
        }
    }

    private fun joinList() {
        lateinit var d: Dialog
        val box = ui.vbox()
        fun fill() {
            box.removeAllViews()
            box.addView(ui.text(t("Usciranno in quest'ordine. Ogni immagine diventa una pagina."), 15f, ui.p.muted).apply { setPadding(ui.dp(4), 0, 0, ui.dp(8)) })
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
                    addView(ui.iconButton(R.drawable.ic_chevron_up, t("Sposta su {0}", item.first)) { move(-1) }.apply { isEnabled = i > 0 })
                    addView(ui.iconButton(R.drawable.ic_chevron_down, t("Sposta giù {0}", item.first)) { move(1) }.apply { isEnabled = i < joining.size - 1 })
                    addView(ui.iconButton(R.drawable.ic_x, t("Togli {0}", item.first)) { joining.removeAt(i); fill() })
                })
            }
        }
        fill()
        d = ui.sheet(t("Unisci"), box, listOf(
            ui.button(t("Aggiungi")) { d.setOnDismissListener(null); d.dismiss(); join() },
            ui.button(t("Unisci"), true, R.drawable.ic_merge) {
                if (joining.isEmpty()) ui.toast(t("Aggiungi almeno un file")) else {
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
        val name = joining.first().first.substringBeforeLast('.') + if (list.size > 1) t(" unito.pdf") else ".pdf"
        ui.toast(t("Unisco i file…"))
        worker.run(Worker.EDIT, { Files.newWorkFile(this, name).also { Engine.merge(list, it) } }) { r ->
            r.onSuccess {
                discard()
                startActivity(reader().putExtra(ReaderActivity.PATH, it.path).putExtra(ReaderActivity.NAME, name))
            }.onFailure {
                ui.message(t("Unione non riuscita"), if (it is PasswordNeeded) t("Uno dei documenti è protetto da una password: toglila prima di unirlo.") else it.readable())
                discard()
            }
        }
    }

    private fun about() {
        val version = packageManager.getPackageInfo(packageName, 0).versionName
        val box = ui.vbox().apply {
            addView(ui.text(t("Versione {0}, software libero con licenza AGPL 3.0 o successiva. Senza pubblicità, account o raccolta di dati. La rete serve solo a controllare la revoca delle firme, quando lo chiedi.", version), 16f))
            addView(ui.section(t("Con il lavoro di")))
            addView(ui.text(t("MuPDF (Artifex, AGPL 3.0) disegna e modifica i PDF.\nBouncy Castle (licenza MIT) controlla e crea le firme.\n") +
                t("Tesseract (Apache 2.0) e Leptonica (BSD) riconoscono il testo, con i dati tessdata_fast per italiano e inglese (Apache 2.0).\n") +
                t("Regole di verifica portate da P7MReader (GPL 3.0).\nIcone Lucide (ISC), caratteri Inter e Atkinson Hyperlegible (SIL OFL 1.1).\n") +
                t("Trusted List italiana pubblicata da AgID."), 15f, ui.p.muted))
            addView(ui.section(t("Codice sorgente")))
            addView(ui.row(R.drawable.ic_file_code, "github.com/KonjikiNoYami1991/pergamena") { openLink(ui, "https://github.com/KonjikiNoYami1991/pergamena") })
        }
        ui.sheet(t("Informazioni"), box)
    }

    private companion object {
        /** Gli strumenti che servono anche con i documenti che non sono PDF. */
        val ANY get() = setOf(null, "read", "ocr", "signatures", t("Documento Word"), t("Pagine come immagini"), t("Salva come PDF"))
    }
}
