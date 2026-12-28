package io.github.pergamena_pdf.pergamena

import android.annotation.SuppressLint
import android.app.Dialog
import android.content.Context
import android.content.Intent
import android.graphics.Canvas
import android.graphics.Paint
import android.text.InputType
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.LinearLayout
import java.io.File
import java.time.LocalDate
import java.time.format.DateTimeFormatter

/** Il foglietto su cui si firma col dito o con la penna. */
@SuppressLint("ViewConstructor")
class SignPad(ctx: Context, private val ui: Ui, private val changed: (Boolean) -> Unit) : View(ctx) {
    private val strokes = ArrayList<ArrayList<FloatArray>>()
    private val pen = ui.dpf(3.2f)
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply { strokeCap = Paint.Cap.ROUND }

    init {
        background = ui.box(0xffffffff.toInt(), 16, ui.p.control)
        contentDescription = t("Riquadro per firmare: disegna con il dito o con la penna")
        isFocusable = true
    }

    fun clear() {
        strokes.clear()
        changed(false)
        invalidate()
    }

    fun result() = Autograph.from(strokes, pen)

    override fun onMeasure(w: Int, h: Int) = setMeasuredDimension(MeasureSpec.getSize(w), minOf(ui.dp(240), MeasureSpec.getSize(w) / 2))

    override fun onDraw(c: Canvas) {
        paint.color = 0xffb8c0cc.toInt()
        paint.strokeWidth = ui.dpf(1f)
        c.drawLine(ui.dpf(24f), height * .74f, width - ui.dpf(24f), height * .74f, paint)
        paint.color = ui.prefs.signColor
        for (s in strokes) {
            val p = Autograph.weigh(s, pen)
            if (p.size == 1) c.drawPoint(p[0][0], p[0][1], paint.apply { strokeWidth = pen })
            for (i in 1 until p.size) {
                paint.strokeWidth = p[i][2]
                c.drawLine(p[i - 1][0], p[i - 1][1], p[i][0], p[i][1], paint)
            }
        }
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        fun add(x: Float, y: Float, t: Long) = strokes.last().add(floatArrayOf(x, y, (t - e.downTime).toFloat()))
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                parent.requestDisallowInterceptTouchEvent(true)
                strokes += ArrayList<FloatArray>()
                add(e.x, e.y, e.eventTime)
            }
            MotionEvent.ACTION_MOVE -> {
                for (h in 0 until e.historySize) add(e.getHistoricalX(h), e.getHistoricalY(h), e.getHistoricalEventTime(h))
                add(e.x, e.y, e.eventTime)
            }
            MotionEvent.ACTION_UP -> changed(strokes.sumOf { it.size } > 1)
        }
        invalidate()
        return true
    }
}

internal data class SignBrush(val key: String, val icon: Int, val label: String, val name: String, val run: () -> Unit)

private val DAY: DateTimeFormatter = DateTimeFormatter.ofPattern("dd/MM/yyyy")

internal fun ReaderActivity.signBrushes(): List<SignBrush> {
    fun symbol(s: Symbol, icon: Int, label: String) = SignBrush(s.name, icon, label, s.label) {
        hold(ReaderActivity.Placing(s.name, t("Tocca dove metterlo. Resta in mano per i prossimi."), true) { p, x, y ->
            val h = ui.prefs.symbolSize.toFloat()
            put(p) { it.stampSymbol(p, Box(x - h / 2, y - h / 2, x + h / 2, y + h / 2), s, ui.prefs.signColor) }
        })
    }
    return listOf(
        SignBrush("firma", R.drawable.ic_signature, t("Firma"), t("Metti la tua firma a mano")) { autographs() },
        SignBrush("scritta", R.drawable.ic_type, t("Testo"), t("Scrivi un testo")) {
            hold(ReaderActivity.Placing("scritta", t("Tocca dove scrivere."), true) { p, x, y ->
                ui.ask(t("Scrivi"), "", t("Testo"), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_MULTI_LINE or InputType.TYPE_TEXT_FLAG_CAP_SENTENCES, 2, t("Aggiungi")) { s ->
                    if (s.isBlank()) t("Scrivi qualcosa") else {
                        write(p, x, y, s)
                        null
                    }
                }
            })
        },
        symbol(Symbol.CHECK, R.drawable.ic_check, t("Spunta")), symbol(Symbol.CROSS, R.drawable.ic_x, t("Crocetta")),
        SignBrush("data", R.drawable.ic_clock, t("Data"), t("Metti la data di oggi")) {
            hold(ReaderActivity.Placing("data", t("Tocca dove mettere la data di oggi."), true) { p, x, y -> write(p, x, y, LocalDate.now().format(DAY)) })
        },
        symbol(Symbol.DOT, R.drawable.ic_circle, t("Pallino")), symbol(Symbol.LINE, R.drawable.ic_minus, t("Barra")),
        SignBrush("timbro", R.drawable.ic_stamp, t("Timbro"), t("Metti un timbro")) { stamps() },
        SignBrush("foto", R.drawable.ic_image_plus, t("Immagine"), t("Metti un'immagine, per esempio una firma già pronta")) {
            pickImage { f ->
                hold(ReaderActivity.Placing("foto", t("Tocca dove mettere l'immagine."), false) { p, x, y ->
                    put(p) { e ->
                        val (w, h) = imageSize(f)
                        e.stampImage(p, PictureDock.fit(Box(x - 90, y - 60, x + 90, y + 60), w.toFloat() / h), f)
                        f.delete()
                    }
                })
            }
        },
        SignBrush("digitale", R.drawable.ic_badge_check, t("Digitale"), t("Firma digitale con certificato")) { signDigitally() },
    )
}

private fun ReaderActivity.write(p: Int, x: Float, y: Float, s: String) {
    val size = ui.prefs.textSize.toFloat()
    put(p) { it.textBox(p, x, y - size * .8f, s, ui.prefs.signColor, size) }
}

private fun ReaderActivity.holdSignature(s: Autograph) = hold(ReaderActivity.Placing("firma", t("Tocca dove mettere la firma."), false) { p, x, y ->
    val (pw, _) = state.sizes[p]
    val w = minOf(170f, pw * .4f, 60f * s.width)
    val h = w / s.width
    put(p) { it.stampAutograph(p, Box(x - w / 2, y - h / 2, x + w / 2, y + h / 2), s, ui.prefs.signColor) }
})

/** Le firme già fatte, o il foglietto se non ce n'è ancora nessuna. */
private fun ReaderActivity.autographs() {
    val list = ui.prefs.signatures
    if (list.isEmpty()) return newSignature()
    lateinit var d: Dialog
    val box = ui.vbox()
    box.addView(ui.text(t("Restano solo su questo dispositivo."), 14.5f, ui.p.muted).apply { setPadding(ui.dp(4), 0, 0, ui.dp(8)) })
    list.forEachIndexed { i, s ->
        box.addView(ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            addView(object : View(context) {
                private val paint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
                    strokeCap = Paint.Cap.ROUND
                    color = ui.prefs.signColor
                }
                override fun onDraw(c: Canvas) {
                    val h = minOf(height * .7f, width * .85f / s.width)
                    c.translate((width - h * s.width) / 2, (height - h) / 2)
                    for (l in s.strokes) for (k in 1 until l.size) {
                        paint.strokeWidth = l[k][2] * h
                        c.drawLine(l[k - 1][0] * h, l[k - 1][1] * h, l[k][0] * h, l[k][1] * h, paint)
                    }
                }
            }.apply {
                background = ui.touch(0xffffffff.toInt(), 14, ui.p.control)
                contentDescription = t("Firma {0}", i + 1)
                isFocusable = true
                ui.role(this, "android.widget.Button")
                setOnClickListener { d.dismiss(); holdSignature(s) }
            }, LinearLayout.LayoutParams(0, ui.dp(84), 1f))
            addView(ui.iconButton(R.drawable.ic_trash_2, t("Elimina la firma {0}", i + 1)) {
                d.dismiss()
                ui.confirm(t("Eliminare questa firma?"), t("Quelle già messe nei documenti restano."), t("Elimina")) { ui.prefs.signatures = list - s }
            })
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { bottomMargin = ui.dp(10) })
    }
    d = ui.sheet(t("Le tue firme"), box, listOf(ui.button(t("Nuova firma"), true, R.drawable.ic_pen_tool) { d.dismiss(); newSignature() }))
}

private fun ReaderActivity.newSignature() {
    lateinit var d: Dialog
    val use = ui.button(t("Usa la firma"), true, R.drawable.ic_check) { }
    use.isEnabled = false
    use.alpha = .45f
    val pad = SignPad(this, ui) {
        use.isEnabled = it
        use.alpha = if (it) 1f else .45f
    }
    val keep = ui.check(t("Ricordala per la prossima volta"), true)
    use.setOnClickListener {
        val s = pad.result() ?: return@setOnClickListener
        if (keep.isChecked) ui.prefs.signatures = (listOf(s) + ui.prefs.signatures).take(4)
        d.dismiss()
        holdSignature(s)
    }
    d = ui.sheet(t("Firma qui"), ui.vbox().apply {
        addView(pad, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        addView(keep)
        addView(ui.text(t("È il disegno della tua firma: va bene per moduli e ricevute, ma non è una firma digitale con valore legale pieno. ") +
            t("Se disegnare è scomodo, «Testo» scrive il nome e «Immagine» usa la foto di una firma."), 13.5f, ui.p.muted))
    }, listOf(ui.button(t("Cancella")) { pad.clear() }, use), scrolls = true)
}

private fun ReaderActivity.stamps() {
    lateinit var d: Dialog
    var dated = false
    fun hold(title: String) {
        d.dismiss()
        val sub = if (dated) LocalDate.now().format(DAY) else ""
        hold(ReaderActivity.Placing("timbro", t("Tocca dove mettere il timbro."), false) { p, x, y -> put(p) { it.stampText(p, x, y, title, sub, ui.prefs.signColor) } })
    }
    val own = ui.prefs.stamps.split('\n').filter(String::isNotBlank)
    val all = listOf("APPROVATO", "PAGATO", "RICEVUTO", "BOZZA", "RISERVATO", "COPIA", "ANNULLATO") + own
    val field = ui.field("", t("Un testo tuo"), InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS)
    val box = ui.vbox().apply {
        addView(ui.check(t("Aggiungi la data di oggi"), false) { dated = it })
        addView(ui.chips(all, -1) { hold(all[it]) })
        addView(ui.labeled(t("Timbro personale"), field))
    }
    d = ui.sheet(t("Timbro"), box, listOf(ui.button(t("Usa il testo"), true, R.drawable.ic_stamp) {
        val s = field.text.toString().trim()
        if (s.isEmpty()) ui.toast(t("Scrivi il testo del timbro")) else {
            if (s !in all) ui.prefs.stamps = (own + s).takeLast(6).joinToString("\n")
            hold(s)
        }
    }))
}

// ---- firma digitale

private fun ReaderActivity.askSigner(done: (Signer) -> Unit) = launch(
    Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("*/*")
        .putExtra(Intent.EXTRA_MIME_TYPES, arrayOf("application/x-pkcs12", "application/pkcs12", "application/octet-stream"))) { data ->
    val u = data.data ?: return@launch
    worker.run(Worker.EDIT, { contentResolver.openInputStream(u)!!.use { it.readBytes().also { b -> require(b.size < 1 shl 20) { t("Il file scelto non è un certificato") } } } }) { r ->
        r.onSuccess { bytes -> askPin(bytes, "", done) }.onFailure(::onError)
    }
}

private fun ReaderActivity.askPin(bytes: ByteArray, note: String, done: (Signer) -> Unit): Unit = ui.ask(t("Password del certificato"), "", t("Password"),
    InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD, ok = t("Continua"),
    note = note.ifEmpty { t("Serve solo per questa firma: Pergamena non la conserva.") }) { pin ->
    worker.run(Worker.EDIT, { Signer.load(bytes, pin) }) { r ->
        r.onSuccess(done).onFailure { if (it is WrongPassword) askPin(bytes, t("La password non è giusta. Riprova."), done) else onError(it) }
    }
    null
}

private fun Ui.signerCard(s: Signer): View = vbox(14).apply {
    background = box(p.raised, 16, p.border)
    addView(heading(s.name, 16f))
    addView(text(t("Emesso da {0}\nValido fino al {1}", s.issuer, s.until.atZone(java.time.ZoneId.systemDefault()).format(DAY)), 14f, p.muted))
    for (d in s.doubts()) addView(hbox().apply {
        setPadding(0, dp(8), 0, 0)
        addView(icon(R.drawable.ic_triangle_alert, p.warn, 20))
        addView(text(d, 14f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(10) })
    })
}

/** Firma con un certificato in un file .p12 o .pfx. [field] è un campo firma vuoto già presente nel documento. */
internal fun ReaderActivity.signDigitally(field: String = "") {
    if (!state.editable) return ui.toast(t("Si possono firmare così solo i PDF"))
    ui.confirm(t("Firma digitale"), t("Serve il file del certificato, con estensione .p12 o .pfx, e la sua password. ") +
        t("Le firme con smart card, chiavetta o a distanza (come quelle qualificate di Aruba, InfoCert o Poste) hanno bisogno dei programmi del fornitore: qui non funzionano."),
        t("Scegli il certificato")) {
        askSigner { signer -> signOptions(signer, field) }
    }
}

private fun ReaderActivity.signOptions(signer: Signer, field: String) {
    lateinit var d: Dialog
    val reason = ui.field("", t("Per esempio: approvazione"))
    val place = ui.field("", t("Per esempio: Milano"))
    val visible = ui.check(t("Mostra la firma sulla pagina"), true)
    val mine = ui.prefs.signatures.firstOrNull()
    val drawn = ui.check(t("Aggiungi la mia firma a mano"), mine != null)
    val lock = ui.check(t("Blocca il documento: dopo, ogni modifica risulterà non valida"), false)
    val box = ui.vbox().apply {
        addView(ui.signerCard(signer))
        addView(ui.labeled(t("Motivo, se vuoi"), reason))
        addView(ui.labeled(t("Luogo, se vuoi"), place))
        if (field.isEmpty()) addView(visible)
        if (mine != null) addView(drawn)
        addView(lock)
    }
    fun look(page: Int, b: Box?) = SignLook(page, b, reason.text.toString(), place.text.toString(), mine?.takeIf { drawn.isChecked }, lock.isChecked, field)
    d = ui.sheet(t("Firma digitale"), box, listOf(ui.button(t("Continua"), true, R.drawable.ic_badge_check) {
        d.dismiss()
        if (field.isNotEmpty() || !visible.isChecked) sign(signer, look(view.page, null)) else {
            val p = view.page
            val (w, h) = state.sizes[p]
            val b = Box(w - 40 - minOf(210f, w * .45f), h - 120, w - 40, h - 50)
            toWork("SIGN")
            val dock = FrameDock(this, ui, t("Posto della firma"), t("Firma"), t("Trascina il riquadro, oppure tocca la pagina dove lo vuoi."), p, b) { page, where -> sign(signer, look(page, where)) }
            openDock(dock, null)
            dock.show()
        }
    }))
}

private fun ReaderActivity.sign(signer: Signer, look: SignLook) {
    view.flushInk()
    val wait = ui.progress(t("Firmo il documento"), null)
    worker.run(Worker.EDIT, {
        val dir = file!!.parentFile!!
        val base = File(dir, t("da firmare-{0}.pdf", System.nanoTime()))
        val out = File(dir, "firmato-${System.nanoTime()}.pdf")
        engine!!.save(base, password)
        signPdf(base, out, signer, look, password)
        base.delete()
        out
    }) { r ->
        wait.close()
        r.onSuccess { f ->
            reload(f) {
                ui.confirm(t("Firmato"), t("La firma è nel documento, che va ancora salvato. Conviene salvarne una copia con un nuovo nome e tenere l'originale."), t("Salva una copia"),
                    t("Più tardi")) { saveAs() }
            }
        }.onFailure(::onError)
    }
}

/** Chiude il documento, di qualunque tipo sia, in una busta .p7m (CAdES). */
internal fun ReaderActivity.signEnvelope() = askSigner { signer ->
    lateinit var d: Dialog
    d = ui.sheet(t("Firma in un file .p7m"), ui.vbox().apply {
        addView(ui.signerCard(signer))
        addView(ui.text(t("Il documento finisce intero dentro la busta firmata. Per leggerlo serve un programma che apra i .p7m, come Pergamena."), 15f, ui.p.muted)
            .apply { setPadding(ui.dp(4), ui.dp(12), ui.dp(4), 0) })
    }, listOf(ui.button(t("Crea il file"), true, R.drawable.ic_badge_check) {
        d.dismiss()
        view.flushInk()
        export("$name.p7m", "application/pkcs7-mime") { e, out ->
            val base = File(out.path + ".base")
            e.save(base, password)
            try {
                out.writeBytes(signer.cms(base.readBytes(), true, java.time.Instant.now()))
            } finally {
                base.delete()
            }
        }
    }))
}
