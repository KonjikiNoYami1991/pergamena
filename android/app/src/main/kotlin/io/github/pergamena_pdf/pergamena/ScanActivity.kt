package io.github.pergamena_pdf.pergamena

import android.animation.Animator
import android.animation.AnimatorListenerAdapter
import android.animation.ValueAnimator
import android.annotation.SuppressLint
import android.app.Activity
import android.content.ActivityNotFoundException
import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.content.res.Configuration
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PointF
import android.graphics.RectF
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.view.GestureDetector
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import android.view.ViewConfiguration
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView
import java.io.File
import java.time.LocalDate
import java.util.UUID

/** Fogli fotografati che diventano un PDF: bordi trovati da soli, da correggere col dito o con le frecce, e carta ripulita. */
class ScanActivity : Activity() {
    private class Sheet(val photo: File, var corners: List<PointF>, var look: Scan.Look, var turn: Int = 0)

    private lateinit var ui: Ui
    private val worker = Worker("scansione")
    private val sheets = ArrayList<Sheet>()
    private var now = 0
    private var adjusting = false
    private var shot: File? = null
    private var turn = 0
    private var sheet: SheetView? = null

    private lateinit var title: TextView
    private lateinit var stage: FrameLayout
    private lateinit var under: LinearLayout
    /** Fuori dalle cartelle che si svuotano all'avvio: Android può chiudere l'app mentre si scatta. */
    private lateinit var dir: File

    override fun onCreate(saved: Bundle?) {
        super.onCreate(saved)
        ui = Ui(this)
        dir = saved?.getString("dir")?.let(::File) ?: File(Files.scanDir(this), UUID.randomUUID().toString())
        dir.mkdirs()
        // L'app fotocamera può far chiudere questa: i fogli già pronti si ritrovano.
        saved?.getStringArrayList("photos")?.forEachIndexed { i, p ->
            val c = saved.getFloatArray("corners$i") ?: return@forEachIndexed
            if (File(p).isFile) sheets += Sheet(File(p), (0 until 4).map { PointF(c[it * 2], c[it * 2 + 1]) }, Scan.Look.entries[saved.getInt("look$i")], saved.getInt("turn$i"))
        }
        shot = saved?.getString("shot")?.let(::File)
        now = (saved?.getInt("now") ?: 0).coerceIn(0, maxOf(0, sheets.size - 1))
        build()
        if (saved == null) if (intent.getBooleanExtra(GALLERY, false)) gallery() else camera()
        if (Build.VERSION.SDK_INT >= 33) onBackInvokedDispatcher.registerOnBackInvokedCallback(0) { back() }
    }

    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        out.putStringArrayList("photos", ArrayList(sheets.map { it.photo.path }))
        sheets.forEachIndexed { i, s ->
            out.putFloatArray("corners$i", s.corners.flatMap { listOf(it.x, it.y) }.toFloatArray())
            out.putInt("look$i", s.look.ordinal)
            out.putInt("turn$i", s.turn)
        }
        out.putString("dir", dir.path)
        out.putString("shot", shot?.path)
        out.putInt("now", now)
    }

    override fun onConfigurationChanged(new: Configuration) {
        super.onConfigurationChanged(new)
        ui.reload()
        build()
    }

    override fun onDestroy() {
        super.onDestroy()
        val gone = isFinishing
        worker.close { if (gone) dir.deleteRecursively() }
    }

    private fun build() {
        title = ui.heading(t("Scansione"), 18f)
        stage = FrameLayout(this).apply { setBackgroundColor(ui.p.canvas) }
        under = ui.vbox(4).apply { setBackgroundColor(ui.p.surface) }
        val page = ui.vbox().apply {
            setBackgroundColor(ui.p.surface)
            addView(ui.hbox().apply {
                gravity = Gravity.CENTER_VERTICAL
                setPadding(ui.dp(4), ui.dp(4), ui.dp(12), ui.dp(4))
                addView(ui.iconButton(R.drawable.ic_arrow_left, t("Chiudi la scansione")) { back() })
                addView(title, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(8) })
                addView(ui.button(t("Crea il PDF"), true, R.drawable.ic_check) { finishScan() }.apply { tag = "done" })
            })
            add(ui.line())
            addView(stage, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
            add(ui.line())
            addView(under)
        }
        setContentView(page)
        ui.window({ l, t, r, b -> page.setPadding(l, t, r, b) }, page)
        show()
    }

    // ---- da dove arrivano le foto

    @Suppress("DEPRECATION")
    private fun camera() {
        val f = File(File(cacheDir, ShareProvider.PHOTOS).apply { mkdirs() }, UUID.randomUUID().toString() + ".jpg")
        shot = f
        val u = Uri.Builder().scheme("content").authority("$packageName.share").appendPath(ShareProvider.PHOTOS).appendPath(f.name).build()
        val i = Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT, u)
            .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION or Intent.FLAG_GRANT_READ_URI_PERMISSION)
        i.clipData = ClipData.newRawUri(null, u)
        try {
            startActivityForResult(i, 1)
        } catch (_: ActivityNotFoundException) {
            ui.message(t("Fotocamera non disponibile"), t("Su questo dispositivo manca un'app per fare le foto. Puoi scegliere immagini già pronte dalla galleria."))
        }
    }

    @Suppress("DEPRECATION")
    private fun gallery() = try {
        startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE).setType("image/*").putExtra(Intent.EXTRA_ALLOW_MULTIPLE, true), 2)
    } catch (_: ActivityNotFoundException) {
        ui.message(t("Scelta dei file non disponibile"), t("Su questo dispositivo manca l'app che permette di scegliere le immagini."))
    }

    @Deprecated("Senza AndroidX è l'unica strada")
    override fun onActivityResult(code: Int, result: Int, data: Intent?) {
        val photo = shot
        if (code == 1) shot = null
        if (result != RESULT_OK) {
            photo?.delete()
            if (sheets.isEmpty()) finish()
            return
        }
        if (code == 1) {
            if (photo != null && photo.length() > 0) add { listOf(photo) } else ui.toast(t("La fotocamera non ha consegnato la foto"))
            return
        }
        val clip = data?.clipData
        val list = if (clip != null) (0 until clip.itemCount).mapNotNull { clip.getItemAt(it).uri } else listOfNotNull(data?.data)
        add { list.map { Files.copyIn(this, it, "foto") } }
    }

    private fun add(files: () -> List<File>) {
        val wait = ui.progress(t("Cerco i bordi del foglio"), null)
        worker.run(Worker.EDIT, {
            files().map { f ->
                val b = Photos.load(f, 3400)
                val own = File(dir, UUID.randomUUID().toString() + ".jpg")
                own.outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 94, it) }
                f.delete()
                Sheet(own, Scan.corners(b), Scan.Look.DOCUMENT).also { b.recycle() }
            }
        }) { r ->
            wait.close()
            r.onSuccess {
                if (it.isEmpty()) return@onSuccess
                now = sheets.size
                sheets += it
                adjusting = it.size == 1
                show()
            }.onFailure { ui.message(t("Foto non leggibile"), it.readable()) }
        }
    }

    // ---- ciò che si vede

    private fun show() {
        sheet = null
        stage.removeAllViews()
        under.removeAllViews()
        val s = sheets.getOrNull(now)
        window.decorView.findViewWithTag<View>("done")?.visibility = if (s == null) View.GONE else View.VISIBLE
        title.text = if (sheets.size < 2) t("Scansione") else t("Foglio {0} di {1}", now + 1, sheets.size)
        val t = ++turn
        if (s == null) {
            under.addView(ui.hbox().apply {
                addView(ui.tile(R.drawable.ic_camera, t("Fotocamera")) { camera() }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
                addView(ui.tile(R.drawable.ic_images, t("Galleria")) { gallery() }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            })
            return
        }
        val cut = adjusting
        worker.run(Worker.VIEW, {
            if (cut) Photos.load(s.photo, 1400) else page(s, 1400)
        }) { r ->
            if (t != turn) return@run
            r.onSuccess { b ->
                stage.removeAllViews()
                if (cut) stage.addView(Corners(this, ui, b, s.corners) { s.corners = it }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
                else review(s, b)
            }.onFailure { ui.message(t("Foto non leggibile"), it.readable()) }
        }
        if (cut) controlsCut(s) else controls(s)
    }

    /** Il foglio pronto: si passa ai vicini strisciando, con le frecce ai lati, con la tastiera o con le azioni di TalkBack. */
    private fun review(s: Sheet, b: Bitmap) {
        val many = sheets.size > 1
        val view = SheetView(this, ui, b, now > 0, now < sheets.size - 1, ::go).apply {
            contentDescription = if (many) t("Foglio {0} di {1}, {2}", now + 1, sheets.size, s.look.label) else t("Foglio {0}, {1}", now + 1, s.look.label)
        }
        sheet = view
        stage.addView(view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        if (!many) return
        fun arrow(icon: Int, name: String, side: Int, on: Boolean, step: Int) = stage.addView(ui.iconButton(icon, name) { go(step) }.apply {
            background = ui.touch(ui.p.surface, 24)
            elevation = ui.dpf(3f)
            isEnabled = on
            alpha = if (on) 1f else .45f
        }, FrameLayout.LayoutParams(ui.dp(48), ui.dp(48), Gravity.CENTER_VERTICAL or side).apply { marginStart = ui.dp(8); marginEnd = ui.dp(8) })
        arrow(R.drawable.ic_chevron_left, t("Foglio precedente"), Gravity.START, now > 0, -1)
        arrow(R.drawable.ic_chevron_right, t("Foglio successivo"), Gravity.END, now < sheets.size - 1, 1)
        // Il contatore si legge anche senza guardare il titolo; chi usa TalkBack lo sente già nel nome del foglio.
        stage.addView(ui.text("${now + 1} / ${sheets.size}", 14f, ui.p.text).apply {
            background = ui.box(ui.p.surface, 14, ui.p.border)
            setPadding(ui.dp(12), ui.dp(4), ui.dp(12), ui.dp(4))
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT, Gravity.BOTTOM or Gravity.CENTER_HORIZONTAL).apply { bottomMargin = ui.dp(8) })
    }

    private fun go(step: Int) {
        val to = now + step
        if (to !in sheets.indices) return
        now = to
        show()
        @Suppress("DEPRECATION")
        stage.announceForAccessibility(t("Foglio {0} di {1}", now + 1, sheets.size))
    }

    private fun page(s: Sheet, limit: Int): Bitmap {
        val flat = Scan.straighten(Photos.load(s.photo, 3400), s.corners, limit)
        val b = Scan.clean(flat, s.look)
        return if (s.turn % 360 == 0) b else Photos.rotate(b, s.turn % 360)
    }

    private fun controlsCut(s: Sheet) {
        under.addView(ui.text(t("Metti i quattro angoli sui bordi del foglio."), 14.5f, ui.p.muted).apply { setPadding(ui.dp(12), ui.dp(8), ui.dp(12), ui.dp(4)) })
        under.addView(Flow(this, ui.dp(8), end = true).apply {
            setPadding(ui.dp(8), ui.dp(4), ui.dp(8), ui.dp(8))
            addView(ui.button(t("Tutta la foto")) { s.corners = listOf(PointF(0f, 0f), PointF(1f, 0f), PointF(1f, 1f), PointF(0f, 1f)); show() })
            addView(ui.button(t("Va bene così"), true, R.drawable.ic_check) { adjusting = false; show() })
        })
    }

    private fun controls(s: Sheet) {
        under.addView(ui.chips(Scan.Look.entries.map { it.label }, s.look.ordinal, t("Aspetto")) { s.look = Scan.Look.entries[it]; show() },
            LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { setMargins(ui.dp(8), ui.dp(8), ui.dp(8), ui.dp(4)) })
        val row = ui.hbox()
        fun t(icon: Int, label: String, name: String = label, on: Boolean = true, run: () -> Unit) = row.addView(ui.tile(icon, label, name, click = run).apply {
            isEnabled = on
            alpha = if (on) 1f else .4f
        })
        t(R.drawable.ic_camera, t("Altro foglio"), t("Fotografa un altro foglio")) { camera() }
        t(R.drawable.ic_images, t("Galleria"), t("Aggiungi foto dalla galleria")) { gallery() }
        t(R.drawable.ic_crop, t("Bordi"), t("Correggi i bordi")) { adjusting = true; show() }
        t(R.drawable.ic_rotate_cw, t("Ruota")) { s.turn += 90; show() }
        t(R.drawable.ic_zoom_in, t("Ingrandisci"), t("Ingrandisci il foglio")) { sheet?.zoomBy(1) }
        t(R.drawable.ic_zoom_out, t("Riduci"), t("Riduci il foglio")) { sheet?.zoomBy(-1) }
        t(R.drawable.ic_trash_2, t("Elimina"), t("Elimina questo foglio")) {
            sheets.removeAt(now).photo.delete()
            now = now.coerceIn(0, maxOf(0, sheets.size - 1))
            show()
        }
        under.addView(ui.strip(row))
    }

    private fun finishScan() {
        lateinit var d: android.app.Dialog
        val title = ui.field(t("Scansione {0}", LocalDate.now()), t("Nome"))
        val words = ui.check(t("Rendi il testo cercabile (riconoscimento sul dispositivo)"), Tesseract.available).apply { if (!Tesseract.available) visibility = View.GONE }
        d = ui.sheet(t("Crea il PDF"), ui.vbox().apply {
            addView(ui.labeled(t("Nome del documento"), title))
            addView(words)
        }, listOf(ui.button(t("Crea"), true, R.drawable.ic_check) {
            d.dismiss()
            make(Files.safe(title.text.toString().trim().ifEmpty { t("Scansione") } + ".pdf"), words.isChecked && Tesseract.available)
        }))
    }

    private fun make(name: String, read: Boolean) {
        val wait = ui.progress(t("Preparo il PDF"), null)
        val done = ArrayList<File>()
        fun next(k: Int) {
            if (k < sheets.size) {
                wait.at(k, sheets.size, t("Foglio {0} di {1}", k + 1, sheets.size))
                worker.run(Worker.EDIT, {
                    val b = page(sheets[k], 2600)
                    File(dir, "pagina-$k.jpg").also { f -> f.outputStream().use { b.compress(Bitmap.CompressFormat.JPEG, 86, it) } }
                }) { r -> r.onSuccess { done += it; next(k + 1) }.onFailure { wait.close(); ui.message(t("Non riuscito"), it.readable()) } }
                return
            }
            worker.run(Worker.EDIT, { Files.newWorkFile(this, name).also { Engine.merge(done, it) } }) { r ->
                wait.close()
                r.onSuccess {
                    startActivity(Intent(this, ReaderActivity::class.java).putExtra(ReaderActivity.PATH, it.path).putExtra(ReaderActivity.NAME, name)
                        .putExtra(ReaderActivity.ACTION, if (read) "ocr" else null))
                    finish()
                }.onFailure { ui.message(t("Non riuscito"), it.readable()) }
            }
        }
        next(0)
    }

    @Deprecated("Serve prima di Android 13")
    @Suppress("DEPRECATION")
    override fun onBackPressed() = back()

    private fun back() {
        if (adjusting && sheets.isNotEmpty()) {
            adjusting = false
            return show()
        }
        if (sheets.isEmpty()) return finish()
        ui.confirm(t("Buttare la scansione?"), if (sheets.size == 1) t("Il foglio fotografato andrà perso.") else t("I {0} fogli fotografati andranno persi.", sheets.size), t("Butta"), t("Continua")) { finish() }
    }

    companion object {
        const val GALLERY = "io.github.pergamena_pdf.gallery"
    }
}

/**
 * Un foglio già ritagliato. Strisciando di lato si passa al vicino; con due dita o col doppio tocco si ingrandisce e poi si
 * sposta. Ogni gesto ha il suo pari: le frecce ai lati e i pulsanti sotto, i tasti, le azioni di TalkBack.
 */
@SuppressLint("ViewConstructor")
class SheetView(ctx: Context, private val ui: Ui, private val page: Bitmap, private val before: Boolean, private val after: Boolean, private val go: (Int) -> Unit) : View(ctx) {
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val fit = RectF()
    private val slop = ViewConfiguration.get(ctx).scaledTouchSlop
    var zoom = 1f
        private set
    private var ox = 0f
    private var oy = 0f
    private var drag = 0f
    private var last = PointF()
    private var moving = false
    private var leaving = false
    private var run: ValueAnimator? = null

    private val pinch = ScaleGestureDetector(ctx, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScale(d: ScaleGestureDetector): Boolean {
            zoomTo(zoom * d.scaleFactor, d.focusX, d.focusY)
            return true
        }
    })
    private val taps = GestureDetector(ctx, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDoubleTap(e: MotionEvent): Boolean {
            zoomTo(if (zoom > 1.05f) 1f else 2.5f, e.x, e.y)
            return true
        }

        override fun onFling(a: MotionEvent?, b: MotionEvent, vx: Float, vy: Float): Boolean {
            if (zoom > 1.05f || leaving || Math.abs(vx) < ui.dpf(600f) || Math.abs(vx) < Math.abs(vy) * 1.5f) return false
            val step = if (vx < 0) 1 else -1
            if (if (step > 0) after else before) leave(step)
            return true
        }
    })

    init {
        isFocusable = true
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        val pad = ui.dpf(16f)
        val k = minOf((w - 2 * pad) / page.width, (h - 2 * pad) / page.height).coerceAtLeast(.01f)
        fit.set((w - page.width * k) / 2, (h - page.height * k) / 2, (w + page.width * k) / 2, (h + page.height * k) / 2)
        clamp()
    }

    override fun onDraw(c: Canvas) {
        val cx = width / 2f + ox + drag
        val cy = height / 2f + oy
        val hw = fit.width() * zoom / 2
        val hh = fit.height() * zoom / 2
        c.drawBitmap(page, null, RectF(cx - hw, cy - hh, cx + hw, cy + hh), paint)
    }

    private fun clamp() {
        val mx = maxOf(0f, (fit.width() * zoom - width) / 2 + ui.dpf(16f))
        val my = maxOf(0f, (fit.height() * zoom - height) / 2 + ui.dpf(16f))
        ox = if (zoom <= 1f) 0f else ox.coerceIn(-mx, mx)
        oy = if (zoom <= 1f) 0f else oy.coerceIn(-my, my)
        invalidate()
    }

    /** Ingrandisce tenendo fermo il punto indicato. */
    fun zoomTo(value: Float, x: Float = width / 2f, y: Float = height / 2f) {
        val z = value.coerceIn(1f, 6f)
        val k = z / zoom
        ox = (x - width / 2f) * (1 - k) + ox * k
        oy = (y - height / 2f) * (1 - k) + oy * k
        zoom = z
        drag = 0f
        clamp()
    }

    /** Un passo in più o in meno, per i pulsanti, i tasti e TalkBack. */
    fun zoomBy(step: Int) {
        zoomTo(if (step > 0) zoom * 1.5f else zoom / 1.5f)
        @Suppress("DEPRECATION")
        announceForAccessibility(t("Ingrandimento {0} per cento", Math.round(zoom * 100)))
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (leaving) return true
        pinch.onTouchEvent(e)
        taps.onTouchEvent(e)
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                run?.cancel()
                last = PointF(e.x, e.y)
                moving = false
            }
            MotionEvent.ACTION_POINTER_DOWN, MotionEvent.ACTION_POINTER_UP -> {
                // Con due dita si ingrandisce: il trascinamento riparte dal dito che resta.
                val keep = if (e.actionMasked == MotionEvent.ACTION_POINTER_UP && e.actionIndex == 0) 1 else 0
                last = PointF(e.getX(keep), e.getY(keep))
                drag = 0f
                invalidate()
            }
            MotionEvent.ACTION_MOVE -> if (e.pointerCount == 1 && !pinch.isInProgress) {
                val dx = e.x - last.x
                val dy = e.y - last.y
                if (!moving && Math.hypot(dx.toDouble(), dy.toDouble()) < slop) return true
                moving = true
                parent?.requestDisallowInterceptTouchEvent(true)
                last = PointF(e.x, e.y)
                if (zoom > 1.05f) {
                    ox += dx
                    oy += dy
                    clamp()
                } else {
                    // Dove non c'è un altro foglio il dito tira a vuoto, così si capisce che si è in fondo.
                    val next = drag + dx
                    drag = if (next > 0 && !before || next < 0 && !after) drag + dx / 4 else next
                    invalidate()
                }
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> if (!leaving) {
                val far = width / 5f
                when {
                    e.actionMasked == MotionEvent.ACTION_UP && drag < -far && after -> leave(1)
                    e.actionMasked == MotionEvent.ACTION_UP && drag > far && before -> leave(-1)
                    drag != 0f -> slide(0f) {}
                }
            }
        }
        return true
    }

    private fun leave(step: Int) {
        leaving = true
        slide(-step * width.toFloat()) { go(step) }
    }

    private fun slide(to: Float, then: () -> Unit) {
        run?.cancel()
        run = ValueAnimator.ofFloat(drag, to).apply {
            duration = 160
            addUpdateListener { drag = it.animatedValue as Float; invalidate() }
            addListener(object : AnimatorListenerAdapter() {
                private var stopped = false
                override fun onAnimationCancel(a: Animator) { stopped = true }
                override fun onAnimationEnd(a: Animator) { if (!stopped) then() }
            })
            start()
        }
    }

    override fun onDetachedFromWindow() {
        super.onDetachedFromWindow()
        run?.cancel()
    }

    override fun onKeyDown(code: Int, e: KeyEvent): Boolean {
        when (code) {
            KeyEvent.KEYCODE_DPAD_LEFT, KeyEvent.KEYCODE_PAGE_UP -> if (zoom > 1.05f && code == KeyEvent.KEYCODE_DPAD_LEFT) pan(1f, 0f) else if (before) go(-1) else return super.onKeyDown(code, e)
            KeyEvent.KEYCODE_DPAD_RIGHT, KeyEvent.KEYCODE_PAGE_DOWN -> if (zoom > 1.05f && code == KeyEvent.KEYCODE_DPAD_RIGHT) pan(-1f, 0f) else if (after) go(1) else return super.onKeyDown(code, e)
            KeyEvent.KEYCODE_DPAD_UP -> if (zoom > 1.05f) pan(0f, 1f) else return super.onKeyDown(code, e)
            KeyEvent.KEYCODE_DPAD_DOWN -> if (zoom > 1.05f) pan(0f, -1f) else return super.onKeyDown(code, e)
            KeyEvent.KEYCODE_PLUS, KeyEvent.KEYCODE_EQUALS, KeyEvent.KEYCODE_NUMPAD_ADD, KeyEvent.KEYCODE_ZOOM_IN -> zoomBy(1)
            KeyEvent.KEYCODE_MINUS, KeyEvent.KEYCODE_NUMPAD_SUBTRACT, KeyEvent.KEYCODE_ZOOM_OUT -> zoomBy(-1)
            else -> return super.onKeyDown(code, e)
        }
        return true
    }

    private fun pan(dx: Float, dy: Float) {
        ox += dx * width / 6
        oy += dy * height / 6
        clamp()
    }

    override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
        super.onInitializeAccessibilityNodeInfo(info)
        if (before) info.addAction(AccessibilityNodeInfo.AccessibilityAction(R.id.precedente, t("Foglio precedente")))
        if (after) info.addAction(AccessibilityNodeInfo.AccessibilityAction(R.id.successivo, t("Foglio successivo")))
        info.addAction(AccessibilityNodeInfo.AccessibilityAction(R.id.ingrandisci, t("Ingrandisci il foglio")))
        if (zoom > 1.05f) info.addAction(AccessibilityNodeInfo.AccessibilityAction(R.id.riduci, t("Riduci il foglio")))
    }

    override fun performAccessibilityAction(action: Int, args: Bundle?): Boolean {
        when (action) {
            R.id.precedente -> go(-1)
            R.id.successivo -> go(1)
            R.id.ingrandisci -> zoomBy(1)
            R.id.riduci -> zoomBy(-1)
            else -> return super.performAccessibilityAction(action, args)
        }
        return true
    }
}

/** La foto con i quattro angoli da mettere sul foglio. Ogni angolo si trascina, oppure si sposta con le frecce o con le azioni di TalkBack. */
@SuppressLint("ViewConstructor")
class Corners(ctx: Context, private val ui: Ui, private val photo: Bitmap, start: List<PointF>, private val changed: (List<PointF>) -> Unit) : FrameLayout(ctx) {
    private val points = start.map { PointF(it.x, it.y) }
    private val area = RectF()
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val names = listOf(t("in alto a sinistra"), t("in alto a destra"), t("in basso a destra"), t("in basso a sinistra"))
    private val knobs = points.indices.map { Knob(it) }

    init {
        setWillNotDraw(false)
        knobs.forEach { addView(it, LayoutParams(ui.dp(56), ui.dp(56))) }
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        val pad = ui.dpf(28f)
        val k = minOf((w - 2 * pad) / photo.width, (h - 2 * pad) / photo.height)
        val x = (w - photo.width * k) / 2
        val y = (h - photo.height * k) / 2
        area.set(x, y, x + photo.width * k, y + photo.height * k)
        put()
    }

    private fun x(p: PointF) = area.left + p.x * area.width()
    private fun y(p: PointF) = area.top + p.y * area.height()

    private fun put() {
        knobs.forEachIndexed { i, v ->
            v.translationX = x(points[i]) - ui.dp(28)
            v.translationY = y(points[i]) - ui.dp(28)
        }
        invalidate()
    }

    private fun move(i: Int, dx: Float, dy: Float) {
        val p = points[i]
        val (ox, oy) = p.x to p.y
        p.x = (p.x + dx).coerceIn(0f, 1f)
        p.y = (p.y + dy).coerceIn(0f, 1f)
        // Un foglio non può avere i lati incrociati.
        if (!convex()) {
            p.x = ox
            p.y = oy
            return
        }
        changed(points.map { PointF(it.x, it.y) })
        put()
    }

    private fun convex() = points.indices.all { i ->
        val a = points[i]
        val b = points[(i + 1) % 4]
        val c = points[(i + 2) % 4]
        (b.x - a.x) * (c.y - b.y) - (b.y - a.y) * (c.x - b.x) > .002f
    }

    override fun onDraw(c: Canvas) {
        paint.alpha = 255
        c.drawBitmap(photo, null, area, paint)
        val quad = Path().apply {
            points.forEachIndexed { i, p -> if (i == 0) moveTo(x(p), y(p)) else lineTo(x(p), y(p)) }
            close()
        }
        c.save()
        c.clipOutPath(quad)
        paint.style = Paint.Style.FILL
        paint.color = 0x99000000.toInt()
        c.drawRect(area, paint)
        c.restore()
        // Una linea chiara dentro una scura si vede su qualunque foto.
        paint.style = Paint.Style.STROKE
        paint.color = 0xff000000.toInt()
        paint.strokeWidth = ui.dpf(5f)
        c.drawPath(quad, paint)
        paint.color = 0xffffffff.toInt()
        paint.strokeWidth = ui.dpf(2.5f)
        c.drawPath(quad, paint)
    }

    private inner class Knob(private val i: Int) : View(context) {
        private var last = PointF()

        init {
            contentDescription = t("Angolo {0}", names[i])
            isFocusable = true
        }

        override fun onDraw(c: Canvas) {
            val r = ui.dpf(if (isFocused || isPressed) 16f else 12f)
            paint.style = Paint.Style.FILL
            paint.color = 0xffffffff.toInt()
            c.drawCircle(width / 2f, height / 2f, r, paint)
            paint.style = Paint.Style.STROKE
            paint.color = if (isFocused) ui.p.focus else 0xffb23a22.toInt()
            paint.strokeWidth = ui.dpf(4f)
            c.drawCircle(width / 2f, height / 2f, r, paint)
        }

        @SuppressLint("ClickableViewAccessibility")
        override fun onTouchEvent(e: MotionEvent): Boolean {
            when (e.actionMasked) {
                MotionEvent.ACTION_DOWN -> {
                    isPressed = true
                    last = PointF(e.rawX, e.rawY)
                }
                MotionEvent.ACTION_MOVE -> {
                    move(i, (e.rawX - last.x) / area.width(), (e.rawY - last.y) / area.height())
                    last = PointF(e.rawX, e.rawY)
                }
                else -> isPressed = false
            }
            invalidate()
            return true
        }

        override fun onKeyDown(code: Int, e: KeyEvent): Boolean {
            val s = if (e.isShiftPressed) .04f else .008f
            when (code) {
                KeyEvent.KEYCODE_DPAD_LEFT -> move(i, -s, 0f)
                KeyEvent.KEYCODE_DPAD_RIGHT -> move(i, s, 0f)
                KeyEvent.KEYCODE_DPAD_UP -> move(i, 0f, -s)
                KeyEvent.KEYCODE_DPAD_DOWN -> move(i, 0f, s)
                else -> return super.onKeyDown(code, e)
            }
            return true
        }

        override fun onInitializeAccessibilityNodeInfo(info: AccessibilityNodeInfo) {
            super.onInitializeAccessibilityNodeInfo(info)
            STEPS.forEach { info.addAction(AccessibilityNodeInfo.AccessibilityAction(it.id, it.name)) }
        }

        override fun performAccessibilityAction(action: Int, args: Bundle?): Boolean {
            val s = STEPS.firstOrNull { it.id == action } ?: return super.performAccessibilityAction(action, args)
            move(i, s.dx, s.dy)
            announce(t("{0} per cento da sinistra, {1} dall'alto", Math.round(points[i].x * 100), Math.round(points[i].y * 100)))
            return true
        }

        @Suppress("DEPRECATION")
        private fun announce(s: String) = announceForAccessibility(s)
    }

    private class Step(val id: Int, val name: String, val dx: Float, val dy: Float)

    private companion object {
        val STEPS get() = listOf(Step(R.id.su, t("Sposta in su"), 0f, -.02f), Step(R.id.giu, t("Sposta in giù"), 0f, .02f),
            Step(R.id.sinistra, t("Sposta a sinistra"), -.02f, 0f), Step(R.id.destra, t("Sposta a destra"), .02f, 0f))
    }
}
