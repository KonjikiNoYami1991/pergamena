package io.github.pergamena_pdf.pergamena

import android.annotation.SuppressLint
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.ColorMatrix
import android.graphics.ColorMatrixColorFilter
import android.graphics.Paint
import android.graphics.Path
import android.graphics.Rect
import android.graphics.RectF
import android.os.Bundle
import android.util.LruCache
import android.view.GestureDetector
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.ScaleGestureDetector
import android.view.View
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityManager
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityNodeProvider
import android.widget.OverScroller
import kotlin.math.abs
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min

/** Ciò che serve sapere di una pagina oltre all'immagine. */
class PageInfo(val paragraphs: List<Paragraph>, val links: List<PageLink>, val notes: List<Note>, val fields: List<Field>)

enum class Tool { READ, HIGHLIGHT, UNDERLINE, STRIKE, INK, ERASER, TEXT, NOTE, RECT, ELLIPSE, LINE, ARROW, REDACT, EDIT, PLACE;
    /** Agiscono con un tocco: un dito che trascina continua a scorrere le pagine. */
    val taps get() = this == READ || this == TEXT || this == NOTE || this == EDIT || this == PLACE
}

/** Il riquadro con le maniglie attorno a ciò che si sposta o si ridimensiona. */
class Target(val page: Int, val box: Box, val resizable: Boolean, val ratio: Boolean)

/** Un pezzo di contenuto modificabile; [text] è vuoto per le immagini. */
class Editable(val box: Box, val text: String)

/** Le pagine una sotto l'altra: scorrimento, zoom, selezione, disegno e una descrizione completa per TalkBack. */
@SuppressLint("ViewConstructor")
class PageView(ctx: Context, private val ui: Ui, private val host: Host) : View(ctx) {
    interface Host {
        val worker: Worker
        val engine: Engine?
        fun onPage(page: Int)
        fun onTap()
        fun onLink(l: PageLink)
        fun onField(f: Field)
        fun onNote(n: Note?)
        fun onSelection(s: Selection?)
        fun onPlace(page: Int, x: Float, y: Float)
        fun onShape(page: Int, ax: Float, ay: Float, bx: Float, by: Float)
        fun onInk(page: Int, strokes: List<List<Pair<Float, Float>>>)
        fun onMark(s: Selection)
        fun onFrame(t: Target, to: Box)
        fun onEdit(page: Int, x: Float, y: Float)
        fun onErase(page: Int, x: Float, y: Float)
        fun onError(e: Throwable)
    }

    private class Shot(val bitmap: Bitmap, val version: Int, val width: Int)

    private class Detail(val bitmap: Bitmap, val version: Int, val scale: Float, val x: Int, val y: Int)

    // ---- impaginazione, in pixel con zoom 1

    private var sizes: List<Pair<Float, Float>> = emptyList()
    private var boxes: Array<RectF> = emptyArray()
    /** La parte di pagina che si vede: tutta, oppure senza i margini vuoti. */
    private var crops: List<Box>? = null
    private var totalW = 0f
    private var totalH = 0f
    var twoPages = false
        set(v) {
            if (field != v) {
                field = v
                relayout()
            }
        }
    var zoom = 1f
        private set
    private var sx = 0f
    private var sy = 0f
    private val gap = ui.dpf(12f)

    var version = 0
        private set
    val pageCount get() = sizes.size
    var page = 0
        private set

    // ---- immagini

    private val shots = object : LruCache<Int, Shot>((Runtime.getRuntime().maxMemory() / 4).coerceIn(32L shl 20, 160L shl 20).toInt()) {
        override fun sizeOf(key: Int, value: Shot) = value.bitmap.allocationByteCount
    }
    private val asked = HashMap<Int, Pair<Int, Int>>()
    private val details = HashMap<Int, Detail>()
    private val infos = HashMap<Int, Pair<Int, PageInfo>>()
    private val askedInfo = HashMap<Int, Int>()

    private val white = Paint()
    private val picture = Paint(Paint.FILTER_BITMAP_FLAG)
    private val pen = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
        strokeCap = Paint.Cap.ROUND
        strokeJoin = Paint.Join.ROUND
    }
    private val fill = Paint(Paint.ANTI_ALIAS_FLAG)
    private val label = Paint(Paint.ANTI_ALIAS_FLAG).apply { textAlign = Paint.Align.CENTER }

    var colors = "original"
        set(v) {
            field = v
            val paper = PAPER[v] ?: PAPER.getValue("original")
            white.color = paper
            picture.colorFilter = MATRIX[v]?.let { ColorMatrixColorFilter(ColorMatrix(it)) }
            invalidate()
        }

    // ---- stato

    var tool = Tool.READ
        set(v) {
            flushInk()
            field = v
            clearSelection()
            note = null
            target = null
            invalidate()
        }
    var inkColor = 0
    var inkWidth = 2f
    var hits: List<Hit> = emptyList()
        set(v) {
            field = v
            invalidate()
        }
    var currentHit = -1
    var selection: Selection? = null
        private set
    private var from = floatArrayOf(0f, 0f)
    private var to = floatArrayOf(0f, 0f)
    var note: Note? = null
        private set
    var target: Target? = null
        set(v) {
            field = v
            live = null
            invalidate()
        }
    /** Dove si trova ciò che si sta trascinando. */
    private var live: Box? = null
    private var grab = -1
    private var grabAt = floatArrayOf(0f, 0f)
    private var frames = HashMap<Int, Pair<Int, List<Editable>>>()
    private val askedFrames = HashMap<Int, Int>()
    private var generation = 0

    private val strokes = ArrayList<ArrayList<Pair<Float, Float>>>()
    private var strokePage = -1
    /** Tratti già consegnati ma non ancora visibili nell'immagine della pagina. */
    private var ghosts: List<List<Pair<Float, Float>>> = emptyList()
    private var ghostPage = -1
    private var ghostVersion = 0
    private var draft: FloatArray? = null
    private var draftPage = -1
    private var handle = 0
    private var stylus = false
    private var dragBar = false

    init {
        isFocusable = true
        isFocusableInTouchMode = true
        defaultFocusHighlightEnabled = false
        contentDescription = t("Documento")
        colors = "original"
    }

    private fun part(p: Int): Box = crops?.getOrNull(p) ?: whole(p)

    private fun whole(p: Int) = Box(0f, 0f, sizes[p].first, sizes[p].second)

    /** Pixel per punto con lo zoom attuale. */
    private fun factor(p: Int) = boxes[p].width() / part(p).width * zoom

    fun crop(list: List<Box>?) {
        crops = list?.takeIf { it.size == sizes.size }
        relayout()
    }

    val cropped get() = crops != null

    fun setDocument(pages: List<Pair<Float, Float>>, version: Int, keepPosition: Boolean) {
        val same = keepPosition && pages == sizes
        val at = page
        sizes = pages
        this.version = version
        asked.clear()
        askedInfo.clear()
        if (!same) {
            shots.evictAll()
            details.clear()
            infos.clear()
            crops = null
            relayout()
            if (keepPosition) goTo(min(at, pages.size - 1), 0f, false)
        }
        note = null
        target = null
        clearSelection()
        settle()
        invalidate()
    }

    private fun relayout() {
        if (width == 0 || sizes.isEmpty()) return
        val keep = page
        val inPage = if (boxes.size == sizes.size && page < boxes.size) (sy / zoom - boxes[page].top) / boxes[page].height() else 0f
        val side = ui.dpf(if (width > ui.dp(600)) 16f else 8f)
        val columns = if (twoPages && sizes.size > 1) 2 else 1
        val limit = if (columns == 2) (width - 3 * side) / 2 else min(width - 2 * side, max(ui.dpf(860f), height * .95f))
        val out = Array(sizes.size) { RectF() }
        var y = gap
        totalW = max(width.toFloat(), columns * limit + (columns + 1) * side)
        val left = (totalW - columns * limit - (columns - 1) * side) / 2
        var i = 0
        while (i < sizes.size) {
            var row = 0f
            for (c in 0 until columns) {
                if (i + c >= sizes.size) break
                val s = part(i + c)
                val h = limit * s.height / s.width
                val x = left + c * (limit + side)
                out[i + c].set(x, y, x + limit, y + h)
                row = max(row, h)
            }
            y += row + gap
            i += columns
        }
        totalH = y
        boxes = out
        if (keep < out.size) sy = (out[keep].top + inPage * out[keep].height()) * zoom
        clamp()
        details.clear()
        settle()
        invalidate()
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        if (boxes.isEmpty() || w != oldw) relayout() else {
            clamp()
            settle()
        }
    }

    // ---- posizione

    private fun clamp() {
        val w = totalW * zoom
        val h = totalH * zoom
        sx = if (w <= width) (w - width) / 2 else sx.coerceIn(0f, w - width)
        sy = if (h <= height) 0f else sy.coerceIn(0f, h - height)
        val middle = (sy + height * .4f) / zoom
        val p = boxes.indexOfFirst { it.bottom + gap > middle }.let { if (it < 0) boxes.size - 1 else it }
        if (p >= 0 && p != page) {
            page = p
            host.onPage(p)
        }
    }

    fun goTo(p: Int, y: Float = 0f, animate: Boolean = true) {
        if (p !in boxes.indices) return
        val b = boxes[p]
        val k = factor(p) / zoom
        val target = ((b.top + max(0f, y - part(p).y0) * k) * zoom - gap).coerceIn(0f, max(0f, totalH * zoom - height))
        scroller.forceFinished(true)
        if (animate && abs(target - sy) < height * 3 && android.animation.ValueAnimator.areAnimatorsEnabled()) {
            scroller.startScroll(sx.toInt(), sy.toInt(), 0, (target - sy).toInt(), 300)
            postInvalidateOnAnimation()
        } else {
            sy = target
            clamp()
            settle()
            invalidate()
        }
    }

    fun reveal(p: Int, b: Box) {
        if (p !in boxes.indices) return
        val r = toScreen(p, b)
        if (r.top > ui.dp(24) && r.bottom < height - ui.dp(72) && r.left >= 0 && r.right <= width) return
        val k = factor(p)
        sx = (boxes[p].left * zoom + ((b.x0 + b.x1) / 2 - part(p).x0) * k) - width / 2f
        goTo(p, max(0f, b.y0 - height / 3f / k), false)
    }

    fun zoomTo(z: Float, fx: Float = width / 2f, fy: Float = height / 2f) {
        val n = z.coerceIn(1f, 10f)
        sx = (sx + fx) * n / zoom - fx
        sy = (sy + fy) * n / zoom - fy
        zoom = n
        clamp()
        settle()
        invalidate()
    }

    private fun toScreen(p: Int, b: Box): RectF {
        val r = boxes[p]
        val k = factor(p)
        val ox = r.left * zoom - sx - part(p).x0 * k
        val oy = r.top * zoom - sy - part(p).y0 * k
        return RectF(ox + b.x0 * k, oy + b.y0 * k, ox + b.x1 * k, oy + b.y1 * k)
    }

    private fun pageAt(x: Float, y: Float): Int {
        val cx = (x + sx) / zoom
        val cy = (y + sy) / zoom
        return boxes.indexOfFirst { it.contains(cx, cy) }
    }

    private fun toPage(p: Int, x: Float, y: Float): FloatArray {
        val r = toScreen(p, whole(p))
        val k = factor(p)
        return floatArrayOf(((x - r.left) / k).coerceIn(0f, sizes[p].first), ((y - r.top) / k).coerceIn(0f, sizes[p].second))
    }

    private fun visible(): IntRange {
        if (boxes.isEmpty() || height == 0) return IntRange.EMPTY
        val top = sy / zoom
        val bottom = (sy + height) / zoom
        val a = boxes.indexOfFirst { it.bottom >= top }
        val b = boxes.indexOfLast { it.top <= bottom }
        return if (a < 0) IntRange.EMPTY else a..b
    }

    // ---- disegno delle pagine

    private fun baseWidth(p: Int) = min(boxes[p].width() * sizes[p].first / part(p).width, 1600f).toInt().coerceAtLeast(1)

    private fun ask(p: Int, priority: Int) {
        val w = baseWidth(p)
        val have = shots.get(p)
        val want = version to w
        if (have != null && have.version == version && have.width == w || asked[p] == want) return
        asked[p] = want
        val v = version
        val scale = w / sizes[p].first
        val h = max(1, Math.round(sizes[p].second * scale))
        host.worker.run(priority, {
            val e = host.engine
            if (e == null || version != v || (priority != Worker.VIEW && p !in near())) null
            else Bitmap.createBitmap(e.render(p, scale, 0, 0, w, h), w, h, Bitmap.Config.ARGB_8888)
        }) { r ->
            if (asked[p] == want) asked.remove(p)
            val b = r.getOrNull()
            if (b != null && v == version && p < boxes.size) {
                shots.put(p, Shot(b, v, w))
                if (ghostPage == p && v >= ghostVersion) dropGhosts()
                invalidate()
            }
            r.exceptionOrNull()?.let { host.onError(it) }
        }
    }

    private fun near(): IntRange = visible().let { if (it.isEmpty()) it else max(0, it.first - 1)..min(sizes.size - 1, it.last + 2) }

    private fun askInfo(p: Int) {
        if (infos[p]?.first == version || askedInfo[p] == version) return
        askedInfo[p] = version
        val v = version
        host.worker.run(Worker.INFO, {
            host.engine?.let { PageInfo(it.paragraphs(p), it.links(p), it.notes(p), it.fields(p)) }
        }) { r ->
            val i = r.getOrNull()
            if (i != null && v == version) {
                infos[p] = v to i
                if (p in visible()) {
                    tell(event(AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED))
                    invalidate()
                }
            }
        }
    }

    private fun editable(p: Int): List<Editable>? {
        if (askedFrames[p] != version) {
            askedFrames[p] = version
            val v = version
            host.worker.run(Worker.INFO, {
                host.engine?.takeIf { it.editable }?.let { e -> e.pieces(p).map { Editable(it.box, it.text) } + e.pictures(p).map { Editable(it.box, "") } }
            }) { r ->
                r.getOrNull()?.let {
                    if (v == version) {
                        frames[p] = v to it
                        tell(event(AccessibilityEvent.TYPE_WINDOW_CONTENT_CHANGED))
                        invalidate()
                    }
                }
            }
        }
        return frames[p]?.second
    }

    fun info(p: Int): PageInfo? = infos[p]?.second

    private val sharpen = Runnable {
        for (p in visible()) {
            val scale = factor(p)
            val origin = toScreen(p, whole(p))
            val whole = toScreen(p, part(p))
            if (scale * sizes[p].first <= baseWidth(p) * 1.05f || !whole.intersect(0f, 0f, width.toFloat(), height.toFloat())) {
                details.remove(p)
                continue
            }
            val x = (whole.left - origin.left).toInt()
            val y = (whole.top - origin.top).toInt()
            val w = whole.width().toInt()
            val h = whole.height().toInt()
            if (w < 1 || h < 1) continue
            val old = details[p]
            if (old != null && old.version == version && old.scale == scale && old.x == x && old.y == y) continue
            val g = ++generation
            val v = version
            host.worker.run(Worker.VIEW, {
                val e = host.engine
                if (e == null || v != version || g < generation - visible().count()) null
                else Bitmap.createBitmap(e.render(p, scale, x, y, w, h), w, h, Bitmap.Config.ARGB_8888)
            }) { r ->
                r.getOrNull()?.let {
                    if (v == version) {
                        details[p] = Detail(it, v, scale, x, y)
                        if (ghostPage == p && v >= ghostVersion) dropGhosts()
                        invalidate()
                    }
                }
            }
        }
        details.keys.retainAll(visible().toSet())
    }

    private fun settle() {
        removeCallbacks(sharpen)
        postDelayed(sharpen, 90)
    }

    override fun onDraw(c: Canvas) {
        c.drawColor(ui.p.canvas)
        val range = visible()
        for (p in range) {
            drawPage(c, p)
            ask(p, Worker.VIEW)
            askInfo(p)
        }
        for (p in near()) if (p !in range) ask(p, Worker.IDLE)
        drawBar(c)
        if (isFocused && !isInTouchMode) {
            pen.color = ui.p.focus
            pen.strokeWidth = ui.dpf(3f)
            c.drawRect(ui.dpf(1.5f), ui.dpf(1.5f), width - ui.dpf(1.5f), height - ui.dpf(1.5f), pen)
        }
    }

    private fun drawPage(c: Canvas, p: Int) {
        val dst = toScreen(p, part(p))
        fill.color = if (ui.p.dark) 0x66000000 else 0x1a1a2130
        c.drawRoundRect(dst.left - ui.dp(1), dst.top, dst.right + ui.dp(1), dst.bottom + ui.dp(3), ui.dpf(3f), ui.dpf(3f), fill)
        c.drawRect(dst, white)
        c.save()
        c.clipRect(dst)
        dst.set(toScreen(p, whole(p)))
        shots.get(p)?.let { c.drawBitmap(it.bitmap, null, dst, picture) }
        details[p]?.let { d ->
            val k = factor(p) / d.scale
            val x = dst.left + d.x * k
            val y = dst.top + d.y * k
            c.drawBitmap(d.bitmap, null, RectF(x, y, x + d.bitmap.width * k, y + d.bitmap.height * k), picture)
        }
        if (tool == Tool.EDIT) editable(p)?.let { l ->
            pen.color = ui.p.focus and 0xffffff or 0x88000000.toInt()
            pen.strokeWidth = ui.dpf(1f)
            for (x in l) c.drawRoundRect(toScreen(p, x.box).apply { inset(-ui.dpf(2f), -ui.dpf(1f)) }, ui.dpf(3f), ui.dpf(3f), pen)
        }
        info(p)?.fields?.forEach { f ->
            if (!f.readOnly && f.type != com.artifex.mupdf.fitz.PDFWidget.TYPE_BUTTON) {
                fill.color = ui.p.focus and 0xffffff or 0x26000000
                c.drawRect(toScreen(p, f.box), fill)
            }
        }
        hits.forEachIndexed { n, h ->
            if (h.page == p) for (b in h.boxes) {
                fill.color = if (n == currentHit) 0x99ff6d00.toInt() else 0x66ffd600
                c.drawRect(toScreen(p, b), fill)
            }
        }
        selection?.takeIf { it.page == p }?.let { s ->
            fill.color = 0x553f7ee8
            s.boxes.forEach { c.drawRect(toScreen(p, it), fill) }
        }
        val k = factor(p)
        if (ghostPage == p) stroke(c, dst, k, ghosts)
        if (strokePage == p) stroke(c, dst, k, strokes)
        if (draftPage == p) draft?.let { drawDraft(c, dst, k, it) }
        target?.takeIf { it.page == p }?.let { drawTarget(c, p, it) }
        c.restore()
        if (selection?.page == p) handles().forEach { (x, y) ->
            fill.color = ui.p.focus
            c.drawCircle(x, y + ui.dp(9), ui.dpf(10f), fill)
            fill.color = 0xffffffff.toInt()
            c.drawCircle(x, y + ui.dp(9), ui.dpf(4f), fill)
        }
    }

    /** Mentre si trascina, l'immagine di ciò che si muove segue il dito. */
    private fun drawTarget(c: Canvas, p: Int, t: Target) {
        val now = live ?: t.box
        val r = toScreen(p, now)
        if (live != null) shots.get(p)?.let { s ->
            val k = s.width / sizes[p].first
            val from = Rect((t.box.x0 * k).toInt(), (t.box.y0 * k).toInt(), (t.box.x1 * k).toInt() + 1, (t.box.y1 * k).toInt() + 1)
            picture.alpha = 170
            c.drawBitmap(s.bitmap, from, r, picture)
            picture.alpha = 255
        }
        r.inset(-ui.dpf(4f), -ui.dpf(4f))
        pen.color = ui.p.focus
        pen.strokeWidth = ui.dpf(2f)
        c.drawRoundRect(r, ui.dpf(4f), ui.dpf(4f), pen)
        if (t.resizable) for ((x, y) in corners(r)) {
            fill.color = 0xffffffff.toInt()
            c.drawCircle(x, y, ui.dpf(8f), fill)
            c.drawCircle(x, y, ui.dpf(8f), pen)
        }
    }

    private fun corners(r: RectF) = listOf(r.left to r.top, r.right to r.top, r.right to r.bottom, r.left to r.bottom)

    private fun stroke(c: Canvas, dst: RectF, k: Float, list: List<List<Pair<Float, Float>>>) {
        pen.color = inkColor
        pen.strokeWidth = inkWidth * k
        for (s in list) {
            val path = Path()
            s.forEachIndexed { i, (x, y) -> if (i == 0) path.moveTo(dst.left + x * k, dst.top + y * k) else path.lineTo(dst.left + x * k, dst.top + y * k) }
            if (s.size == 1) path.rLineTo(.1f, 0f)
            c.drawPath(path, pen)
        }
    }

    private fun drawDraft(c: Canvas, dst: RectF, k: Float, d: FloatArray) {
        if (tool == Tool.ERASER) return
        val ax = dst.left + d[0] * k
        val ay = dst.top + d[1] * k
        val bx = dst.left + d[2] * k
        val by = dst.top + d[3] * k
        pen.color = if (tool == Tool.REDACT) ui.p.bad else inkColor
        pen.strokeWidth = if (tool == Tool.REDACT) ui.dpf(2f) else inkWidth * k
        val r = RectF(min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))
        when (tool) {
            Tool.ELLIPSE -> c.drawOval(r, pen)
            Tool.LINE, Tool.ARROW -> c.drawLine(ax, ay, bx, by, pen)
            Tool.REDACT -> {
                fill.color = 0x66000000
                c.drawRect(r, fill)
                c.drawRect(r, pen)
            }
            else -> c.drawRect(r, pen)
        }
    }

    // ---- maniglia di scorrimento rapido

    private var barUntil = 0L

    private fun barBox(): RectF? {
        val range = totalH * zoom - height
        if (range < height * 1.5f) return null
        val h = ui.dpf(48f)
        val y = sy / range * (height - h - ui.dp(16)) + ui.dp(8)
        return RectF(width - ui.dpf(30f), y, width.toFloat(), y + h)
    }

    private fun drawBar(c: Canvas) {
        val b = barBox() ?: return
        val left = barUntil - System.currentTimeMillis()
        if (!dragBar && left <= 0) return
        fill.color = ui.p.fill
        c.drawRoundRect(b.left, b.top, b.right + ui.dp(12), b.bottom, ui.dpf(12f), ui.dpf(12f), fill)
        pen.color = ui.p.onFill
        pen.strokeWidth = ui.dpf(2f)
        for (i in -1..1) c.drawLine(b.left + ui.dp(9), b.centerY() + i * ui.dp(6), b.right - ui.dp(7), b.centerY() + i * ui.dp(6), pen)
        val s = "${page + 1} / ${sizes.size}"
        label.textSize = ui.dpf(15f) * resources.configuration.fontScale
        label.color = ui.p.text
        val w = label.measureText(s) + ui.dp(28)
        fill.color = ui.p.surface
        val r = RectF(b.left - w - ui.dp(10), b.centerY() - ui.dp(19), b.left - ui.dp(10), b.centerY() + ui.dp(19))
        c.drawRoundRect(r, ui.dpf(19f), ui.dpf(19f), fill)
        c.drawText(s, r.centerX(), r.centerY() - (label.ascent() + label.descent()) / 2, label)
        if (!dragBar) postInvalidateDelayed(left + 20)
    }

    private fun showBar() {
        barUntil = System.currentTimeMillis() + 1400
    }

    // ---- gesti

    private val scroller = OverScroller(ctx)

    override fun computeScroll() {
        if (scroller.computeScrollOffset()) {
            sx = scroller.currX.toFloat()
            sy = scroller.currY.toFloat()
            clamp()
            settle()
            postInvalidateOnAnimation()
        }
    }

    private val pinch = ScaleGestureDetector(ctx, object : ScaleGestureDetector.SimpleOnScaleGestureListener() {
        override fun onScale(d: ScaleGestureDetector): Boolean {
            zoomTo(zoom * d.scaleFactor, d.focusX, d.focusY)
            return true
        }
    }).apply { isQuickScaleEnabled = false }

    private val taps = GestureDetector(ctx, object : GestureDetector.SimpleOnGestureListener() {
        override fun onDown(e: MotionEvent) = true

        override fun onScroll(a: MotionEvent?, b: MotionEvent, dx: Float, dy: Float): Boolean {
            pan(dx, dy)
            return true
        }

        override fun onFling(a: MotionEvent?, b: MotionEvent, vx: Float, vy: Float): Boolean {
            val w = max(0, (totalW * zoom - width).toInt())
            scroller.fling(sx.toInt(), sy.toInt(), if (w == 0) 0 else -vx.toInt(), -vy.toInt(), if (w == 0) sx.toInt() else 0, if (w == 0) sx.toInt() else w,
                0, max(0, (totalH * zoom - height).toInt()))
            postInvalidateOnAnimation()
            return true
        }

        override fun onSingleTapConfirmed(e: MotionEvent): Boolean {
            tap(e.x, e.y)
            return true
        }

        override fun onDoubleTap(e: MotionEvent): Boolean {
            if (!tool.taps) return false
            val p = pageAt(e.x, e.y)
            // Su un testo l'ingrandimento porta la colonna a tutta larghezza, come nei lettori più comodi.
            val column = if (p < 0) null else toPage(p, e.x, e.y).let { q -> info(p)?.paragraphs?.filter { it.box.contains(q[0], q[1], 4f) }?.minByOrNull { it.box.width } }
            if (zoom > 1.3f) zoomTo(1f, e.x, e.y) else if (column == null) zoomTo(2.4f, e.x, e.y) else {
                zoomTo(((width - ui.dpf(24f)) / (column.box.width * factor(p)) * zoom).coerceIn(1.4f, 4f), e.x, e.y)
                val r = toScreen(p, column.box)
                sx += if (r.width() <= width) r.centerX() - width / 2f else r.left - ui.dpf(12f)
                clamp()
            }
            return true
        }

        override fun onLongPress(e: MotionEvent) {
            val p = pageAt(e.x, e.y)
            if (p < 0) return
            val (x, y) = toPage(p, e.x, e.y)
            from = floatArrayOf(x, y)
            to = floatArrayOf(x, y)
            performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS)
            select(p)
            handle = 2
        }
    })

    private fun pan(dx: Float, dy: Float) {
        sx += dx
        sy += dy
        clamp()
        showBar()
        settle()
        invalidate()
    }

    private fun tap(x: Float, y: Float) {
        val p = pageAt(x, y)
        val had = selection != null || note != null
        clearSelection()
        if (p >= 0) {
            val (px, py) = toPage(p, x, y)
            when (tool) {
                Tool.EDIT -> return host.onEdit(p, px, py)
                Tool.TEXT, Tool.NOTE, Tool.PLACE -> return host.onPlace(p, px, py)
                else -> Unit
            }
            val slack = ui.dpf(8f) / factor(p)
            val i = info(p)
            i?.fields?.lastOrNull { it.box.contains(px, py, slack / 2) }?.let { return host.onField(it) }
            i?.notes?.lastOrNull { it.box.contains(px, py, slack) }?.let { return pick(it) }
            i?.links?.lastOrNull { it.box.contains(px, py, slack / 2) }?.let { return host.onLink(it) }
        }
        if (note != null) pick(null)
        if (!had) host.onTap()
    }

    fun pick(n: Note?) {
        note = n
        target = n?.takeIf { it.movable }?.let { Target(it.page, it.box, it.resizable, it.type == com.artifex.mupdf.fitz.PDFAnnotation.TYPE_STAMP) }
        host.onNote(n)
        invalidate()
    }

    fun clearSelection() {
        generation++
        if (selection != null) {
            selection = null
            host.onSelection(null)
            invalidate()
        }
    }

    private fun select(p: Int, done: ((Selection?) -> Unit)? = null) {
        val a = from.copyOf()
        val b = to.copyOf()
        val g = ++generation
        host.worker.run(Worker.VIEW, {
            if (g != generation && done == null) null else host.engine?.select(p, a[0], a[1], b[0], b[1])
        }) { r ->
            if (g == generation || done != null) {
                val s = r.getOrNull()
                if (done == null) {
                    if (s != null || selection?.page != p) selection = s
                    if (handle == 0) host.onSelection(selection)
                    invalidate()
                } else {
                    done(s)
                }
            }
        }
    }

    /** Posizione delle due maniglie della selezione sullo schermo. */
    private fun handles(): List<Pair<Float, Float>> {
        val s = selection ?: return emptyList()
        val a = toScreen(s.page, s.boxes.first())
        val b = toScreen(s.page, s.boxes.last())
        return listOf(a.left to a.bottom, b.right to b.bottom)
    }

    fun selectionBounds(out: Rect) {
        val s = selection
        val n = target
        val r = when {
            s != null -> toScreen(s.page, s.boxes.reduce(Box::union))
            n != null -> toScreen(n.page, live ?: n.box)
            note != null -> note!!.let { toScreen(it.page, it.box) }
            else -> return
        }
        r.round(out)
        if (!out.intersect(0, 0, width, height)) out.set(width / 2, height / 2, width / 2 + 1, height / 2 + 1)
    }

    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: MotionEvent): Boolean {
        if (boxes.isEmpty()) return false
        if (e.actionMasked == MotionEvent.ACTION_DOWN) {
            requestFocus()
            scroller.forceFinished(true)
            handle = 0
            dragBar = barBox()?.let { it.contains(e.x, e.y) && System.currentTimeMillis() < barUntil } == true
            if (!dragBar && !(target != null && grabs(e.x, e.y) >= 0)) handles().forEachIndexed { i, (x, y) -> if (hypot(e.x - x, e.y - y - ui.dp(9)) < ui.dp(26)) handle = i + 1 }
        }
        if (dragBar) return dragBar(e)
        if (handle > 0 && selection != null || handle == 2) return dragHandle(e)
        if (e.getToolType(0) == MotionEvent.TOOL_TYPE_STYLUS) stylus = true
        pinch.onTouchEvent(e)
        // Con la penna in uso il dito serve a scorrere, così il palmo non lascia segni.
        val draws = !tool.taps && !(stylus && e.getToolType(0) == MotionEvent.TOOL_TYPE_FINGER && tool == Tool.INK)
        if (draws && useTool(e)) return true
        if (tool.taps && target != null && dragTarget(e)) return true
        if (!pinch.isInProgress) taps.onTouchEvent(e)
        return true
    }

    private fun dragBar(e: MotionEvent): Boolean {
        sy = ((e.y - ui.dp(32)) / max(1f, height - ui.dpf(64f))).coerceIn(0f, 1f) * (totalH * zoom - height)
        clamp()
        showBar()
        settle()
        if (e.actionMasked == MotionEvent.ACTION_UP || e.actionMasked == MotionEvent.ACTION_CANCEL) dragBar = false
        invalidate()
        return true
    }

    private fun dragHandle(e: MotionEvent): Boolean {
        val p = selection?.page ?: pageAt(e.x, e.y)
        if (p < 0) return true
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                val s = selection ?: return true
                s.boxes.first().let { from = floatArrayOf(it.x0 + 1, (it.y0 + it.y1) / 2) }
                s.boxes.last().let { to = floatArrayOf(it.x1 - 1, (it.y0 + it.y1) / 2) }
                host.onSelection(null)
            }
            MotionEvent.ACTION_MOVE -> {
                val q = toPage(p, e.x, e.y - ui.dp(if (e.eventTime - e.downTime > 0 && selection != null) 14 else 0))
                if (handle == 1) from = q else to = q
                select(p)
            }
            MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                handle = 0
                select(p)
                val cancel = MotionEvent.obtain(e).apply { action = MotionEvent.ACTION_CANCEL }
                taps.onTouchEvent(cancel)
                cancel.recycle()
            }
        }
        return true
    }

    /** Quale maniglia c'è sotto il dito: 0-3 gli angoli, 4 il riquadro intero, -1 niente. */
    private fun grabs(x: Float, y: Float): Int {
        val t = target ?: return -1
        val r = toScreen(t.page, t.box)
        val at = if (t.resizable) corners(r).withIndex().minByOrNull { (_, c) -> hypot(x - c.first, y - c.second) } else null
        if (at != null && hypot(x - at.value.first, y - at.value.second) < min(ui.dpf(26f), max(ui.dpf(14f), min(r.width(), r.height()) / 2))) return at.index
        // Le cose piccole si prendono anche toccando appena fuori.
        r.inset(-max(ui.dpf(4f), (ui.dpf(48f) - r.width()) / 2), -max(ui.dpf(4f), (ui.dpf(48f) - r.height()) / 2))
        return if (r.contains(x, y)) 4 else if (at != null && hypot(x - at.value.first, y - at.value.second) < ui.dpf(26f)) at.index else -1
    }

    private fun dragTarget(e: MotionEvent): Boolean {
        val t = target ?: return false
        if (e.pointerCount > 1) {
            grab = -1
            live = null
            invalidate()
            return false
        }
        when (e.actionMasked) {
            MotionEvent.ACTION_DOWN -> {
                grab = grabs(e.x, e.y)
                grabAt = floatArrayOf(e.x, e.y)
                // Il gesto si passa anche al riconoscitore dei tocchi: se il dito non si muove è un tocco normale.
                return false
            }
            MotionEvent.ACTION_MOVE -> {
                if (grab < 0) return false
                if (live == null) {
                    if (hypot(e.x - grabAt[0], e.y - grabAt[1]) < ui.dpf(8f)) return true
                    val cancel = MotionEvent.obtain(e).apply { action = MotionEvent.ACTION_CANCEL }
                    taps.onTouchEvent(cancel)
                    cancel.recycle()
                }
                val k = factor(t.page)
                live = drag(t, grab, (e.x - grabAt[0]) / k, (e.y - grabAt[1]) / k)
                invalidate()
                return true
            }
            MotionEvent.ACTION_UP -> {
                val to = live
                if (grab < 0 || to == null) return false
                grab = -1
                host.onFrame(t, to)
                return true
            }
            MotionEvent.ACTION_CANCEL -> {
                grab = -1
                live = null
                invalidate()
            }
        }
        return false
    }

    private fun drag(t: Target, g: Int, dx: Float, dy: Float): Box {
        val b = t.box
        val (w, h) = sizes[t.page]
        if (g == 4) return b.moved(dx.coerceIn(-b.x0, max(-b.x0, w - b.x1)), dy.coerceIn(-b.y0, max(-b.y0, h - b.y1)))
        val left = g == 0 || g == 3
        val top = g < 2
        var nw = max(8f, b.width + if (left) -dx else dx)
        var nh = max(8f, b.height + if (top) -dy else dy)
        if (t.ratio) {
            val f = max(nw / b.width, nh / b.height)
            nw = b.width * f
            nh = b.height * f
        }
        return Box(if (left) b.x1 - nw else b.x0, if (top) b.y1 - nh else b.y0, if (left) b.x1 else b.x0 + nw, if (top) b.y1 else b.y0 + nh)
    }

    private val commit = Runnable { flushInk() }

    fun flushInk() {
        removeCallbacks(commit)
        if (strokes.isEmpty()) return
        val done = strokes.toList()
        ghosts = done
        ghostPage = strokePage
        ghostVersion = version + 1
        strokes.clear()
        host.onInk(strokePage, done)
        strokePage = -1
    }

    private fun dropGhosts() {
        ghosts = emptyList()
        ghostPage = -1
    }

    private fun useTool(e: MotionEvent): Boolean {
        if (e.pointerCount > 1) {
            // Due dita scorrono e ingrandiscono: il segno appena iniziato si butta.
            draft = null
            draftPage = -1
            if (e.actionMasked == MotionEvent.ACTION_POINTER_DOWN && strokes.isNotEmpty() && strokes.last().size < 12) strokes.removeAt(strokes.size - 1)
            invalidate()
            return false
        }
        val first = e.actionMasked == MotionEvent.ACTION_DOWN
        val up = e.actionMasked == MotionEvent.ACTION_UP
        if (first) {
            draftPage = pageAt(e.x, e.y)
            if (draftPage < 0) return false
            val q = toPage(draftPage, e.x, e.y)
            draft = floatArrayOf(q[0], q[1], q[0], q[1])
            if (tool == Tool.INK) {
                removeCallbacks(commit)
                if (strokePage != draftPage) flushInk()
                strokePage = draftPage
                strokes += ArrayList<Pair<Float, Float>>().apply { add(q[0] to q[1]) }
            }
            invalidate()
            return true
        }
        val d = draft ?: return false
        val p = draftPage
        if (tool == Tool.INK) {
            for (h in 0 until e.historySize) toPage(p, e.getHistoricalX(h), e.getHistoricalY(h)).let { strokes.lastOrNull()?.add(it[0] to it[1]) }
        }
        val q = toPage(p, e.x, e.y)
        d[2] = q[0]
        d[3] = q[1]
        when (tool) {
            Tool.INK -> {
                strokes.lastOrNull()?.add(q[0] to q[1])
                if (up) postDelayed(commit, 1500)
            }
            Tool.HIGHLIGHT, Tool.UNDERLINE, Tool.STRIKE -> {
                from = floatArrayOf(d[0], d[1])
                to = q
                if (up) {
                    if (hypot(d[2] - d[0], d[3] - d[1]) > 2) select(p) { s ->
                        selection = null
                        if (s != null) host.onMark(s)
                        invalidate()
                    }
                } else {
                    handle = -1
                    select(p)
                }
            }
            Tool.ERASER -> host.onErase(p, q[0], q[1])
            else -> if (up && (abs(d[2] - d[0]) > 4 || abs(d[3] - d[1]) > 4)) host.onShape(p, d[0], d[1], d[2], d[3])
        }
        if (up || e.actionMasked == MotionEvent.ACTION_CANCEL) {
            draft = null
            draftPage = -1
            handle = 0
        }
        invalidate()
        return true
    }

    override fun onGenericMotionEvent(e: MotionEvent): Boolean {
        if (e.actionMasked != MotionEvent.ACTION_SCROLL) return super.onGenericMotionEvent(e)
        val v = e.getAxisValue(MotionEvent.AXIS_VSCROLL)
        if (e.metaState and KeyEvent.META_CTRL_ON != 0) zoomTo(zoom * if (v > 0) 1.15f else 1 / 1.15f, e.x, e.y)
        else pan(-e.getAxisValue(MotionEvent.AXIS_HSCROLL) * ui.dp(64), -v * ui.dp(64))
        return true
    }

    override fun onKeyDown(code: Int, e: KeyEvent): Boolean {
        val step = ui.dpf(64f)
        when (code) {
            KeyEvent.KEYCODE_DPAD_DOWN -> if (sy + height >= totalH * zoom - 1) return super.onKeyDown(code, e) else pan(0f, step)
            KeyEvent.KEYCODE_DPAD_UP -> if (sy <= 0) return super.onKeyDown(code, e) else pan(0f, -step)
            KeyEvent.KEYCODE_DPAD_LEFT -> if (zoom <= 1f) return super.onKeyDown(code, e) else pan(-step, 0f)
            KeyEvent.KEYCODE_DPAD_RIGHT -> if (zoom <= 1f) return super.onKeyDown(code, e) else pan(step, 0f)
            KeyEvent.KEYCODE_PAGE_DOWN -> pan(0f, height * .9f)
            KeyEvent.KEYCODE_PAGE_UP -> pan(0f, -height * .9f)
            KeyEvent.KEYCODE_SPACE -> pan(0f, height * if (e.isShiftPressed) -.9f else .9f)
            KeyEvent.KEYCODE_MOVE_HOME -> goTo(0)
            KeyEvent.KEYCODE_MOVE_END -> goTo(sizes.size - 1)
            KeyEvent.KEYCODE_PLUS, KeyEvent.KEYCODE_EQUALS, KeyEvent.KEYCODE_NUMPAD_ADD -> zoomTo(zoom * 1.25f)
            KeyEvent.KEYCODE_MINUS, KeyEvent.KEYCODE_NUMPAD_SUBTRACT -> zoomTo(zoom / 1.25f)
            KeyEvent.KEYCODE_0, KeyEvent.KEYCODE_NUMPAD_0 -> zoomTo(1f)
            else -> return super.onKeyDown(code, e)
        }
        return true
    }

    // ---- accessibilità: ogni paragrafo, collegamento, campo e nota è un elemento a sé

    private class Item(val text: String, val box: Box, val kind: String, val hint: String = "", val act: (() -> Unit)? = null, val checked: Boolean? = null)

    private fun items(p: Int): List<Item> {
        val i = info(p) ?: return listOf(Item(t("Pagina {0}, caricamento", p + 1), Box(0f, 0f, sizes[p].first, sizes[p].second), "android.view.View"))
        val out = ArrayList<Item>()
        if (tool == Tool.EDIT) editable(p)?.let { l ->
            out += Item(t("Pagina {0} di {1}, in modifica", p + 1, sizes.size), Box(0f, 0f, sizes[p].first, min(24f, sizes[p].second)), "heading")
            l.sortedBy { it.box.y0 }.mapTo(out) {
                Item(it.text.ifEmpty { t("Immagine") }, it.box, "android.widget.Button", t("modifica"), { host.onEdit(p, (it.box.x0 + it.box.x1) / 2, (it.box.y0 + it.box.y1) / 2) })
            }
            return out
        }
        out += Item(t("Pagina {0} di {1}", p + 1, sizes.size) + if (i.paragraphs.isEmpty()) t(", senza testo leggibile") else "",
            Box(0f, 0f, sizes[p].first, min(24f, sizes[p].second)), "heading")
        i.paragraphs.mapTo(out) { Item(it.text, it.box, "android.widget.TextView") }
        i.fields.mapTo(out) { f ->
            val name = f.label.ifEmpty { t("Campo senza nome") }
            when (f.type) {
                com.artifex.mupdf.fitz.PDFWidget.TYPE_CHECKBOX -> Item(name, f.box, "android.widget.CheckBox", "", { host.onField(f) }, f.on)
                com.artifex.mupdf.fitz.PDFWidget.TYPE_RADIOBUTTON -> Item(name, f.box, "android.widget.RadioButton", "", { host.onField(f) }, f.on)
                else -> Item("$name: ${if (f.password) t("nascosto") else f.value.ifEmpty { t("vuoto") }}", f.box, "android.widget.EditText", t("compila"), { host.onField(f) })
            }
        }
        i.links.mapTo(out) { l ->
            val under = i.paragraphs.firstOrNull { it.box.contains((l.box.x0 + l.box.x1) / 2, (l.box.y0 + l.box.y1) / 2) }?.text?.take(60).orEmpty()
            Item(if (l.page >= 0) t("Vai a pagina {0}. {1}", l.page + 1, under) else t("Collegamento: {0}", l.uri), l.box, "android.widget.Button", t("apri"), { host.onLink(l) })
        }
        i.notes.mapTo(out) { n ->
            Item(Engine.typeName(n.type) + if (n.text.isEmpty()) "" else ": ${n.text}", n.box, "android.widget.Button", t("modifica"), { pick(n) })
        }
        return out
    }

    private fun event(type: Int): AccessibilityEvent {
        @Suppress("DEPRECATION")
        val e = AccessibilityEvent.obtain(type)
        e.className = javaClass.name
        e.packageName = context.packageName
        return e
    }

    /** Android va in errore se riceve questi avvisi quando nessun servizio di accessibilità è acceso. */
    private fun tell(e: AccessibilityEvent) {
        if ((context.getSystemService(Context.ACCESSIBILITY_SERVICE) as AccessibilityManager).isEnabled) parent?.requestSendAccessibilityEvent(this, e)
    }

    private fun send(id: Int, type: Int) = tell(event(type).apply { setSource(this@PageView, id) })

    private var a11yFocus = -1

    private val provider = object : AccessibilityNodeProvider() {
        @Suppress("DEPRECATION")
        override fun createAccessibilityNodeInfo(id: Int): AccessibilityNodeInfo? {
            if (id == HOST_VIEW_ID) {
                val n = AccessibilityNodeInfo.obtain(this@PageView)
                onInitializeAccessibilityNodeInfo(n)
                n.contentDescription = null
                n.isScrollable = true
                n.addAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_FORWARD)
                n.addAction(AccessibilityNodeInfo.AccessibilityAction.ACTION_SCROLL_BACKWARD)
                for (p in visible()) items(p).indices.forEach { n.addChild(this@PageView, p * STRIDE + it) }
                return n
            }
            val p = id / STRIDE
            if (p !in boxes.indices) return null
            val item = items(p).getOrNull(id % STRIDE) ?: return null
            val n = AccessibilityNodeInfo.obtain(this@PageView, id)
            n.packageName = context.packageName
            n.className = if (item.kind == "heading") "android.widget.TextView" else item.kind
            if (android.os.Build.VERSION.SDK_INT >= 28 && item.kind == "heading") n.isHeading = true
            n.setParent(this@PageView)
            n.text = item.text
            n.isEnabled = true
            n.isFocusable = true
            val r = Rect()
            toScreen(p, item.box).round(r)
            n.isVisibleToUser = Rect.intersects(r, Rect(0, 0, width, height))
            n.setBoundsInParent(r)
            val at = IntArray(2)
            getLocationOnScreen(at)
            r.offset(at[0], at[1])
            n.setBoundsInScreen(r)
            item.checked?.let {
                n.isCheckable = true
                n.isChecked = it
            }
            if (item.act != null) {
                n.isClickable = true
                n.addAction(AccessibilityNodeInfo.AccessibilityAction(AccessibilityNodeInfo.ACTION_CLICK, item.hint.ifEmpty { null }))
            }
            n.isAccessibilityFocused = a11yFocus == id
            n.addAction(if (a11yFocus == id) AccessibilityNodeInfo.AccessibilityAction.ACTION_CLEAR_ACCESSIBILITY_FOCUS
                else AccessibilityNodeInfo.AccessibilityAction.ACTION_ACCESSIBILITY_FOCUS)
            return n
        }

        override fun performAction(id: Int, action: Int, args: Bundle?): Boolean {
            if (id == HOST_VIEW_ID) return performAccessibilityAction(action, args)
            val p = id / STRIDE
            if (p !in boxes.indices) return false
            val item = items(p).getOrNull(id % STRIDE) ?: return false
            when (action) {
                AccessibilityNodeInfo.ACTION_ACCESSIBILITY_FOCUS -> {
                    if (a11yFocus == id) return false
                    a11yFocus = id
                    reveal(p, item.box)
                    send(id, AccessibilityEvent.TYPE_VIEW_ACCESSIBILITY_FOCUSED)
                }
                AccessibilityNodeInfo.ACTION_CLEAR_ACCESSIBILITY_FOCUS -> {
                    if (a11yFocus != id) return false
                    a11yFocus = -1
                    send(id, AccessibilityEvent.TYPE_VIEW_ACCESSIBILITY_FOCUS_CLEARED)
                }
                AccessibilityNodeInfo.ACTION_CLICK -> {
                    (item.act ?: return false)()
                    send(id, AccessibilityEvent.TYPE_VIEW_CLICKED)
                }
                else -> return false
            }
            invalidate()
            return true
        }
    }

    override fun getAccessibilityNodeProvider(): AccessibilityNodeProvider = provider

    override fun performAccessibilityAction(action: Int, args: Bundle?): Boolean {
        when (action) {
            AccessibilityNodeInfo.ACTION_SCROLL_FORWARD -> if (sy + height < totalH * zoom - 1) pan(0f, height * .85f) else return false
            AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD -> if (sy > 0) pan(0f, -height * .85f) else return false
            else -> return super.performAccessibilityAction(action, args)
        }
        tell(event(AccessibilityEvent.TYPE_VIEW_SCROLLED))
        return true
    }

    companion object {
        private const val STRIDE = 8192
        private val PAPER = mapOf("original" to 0xffffffff.toInt(), "sepia" to 0xfff7edd8.toInt(), "night" to 0xff1c1e24.toInt(), "contrast" to 0xff000000.toInt())
        val COLOR_NAMES get() = listOf("original" to t("Originali"), "sepia" to t("Seppia"), "night" to t("Notte"), "contrast" to t("Giallo su nero"))

        private fun map(black: IntArray, white: IntArray): FloatArray {
            // Ogni canale di uscita va da «black» a «white» secondo la luminosità di partenza.
            val l = floatArrayOf(.2126f, .7152f, .0722f)
            return FloatArray(20).also { m ->
                for (c in 0..2) {
                    for (i in 0..2) m[c * 5 + i] = l[i] * (white[c] - black[c]) / 255f
                    m[c * 5 + 4] = black[c].toFloat()
                }
                m[18] = 1f
            }
        }

        private val MATRIX = mapOf(
            "sepia" to floatArrayOf(.969f, 0f, 0f, 0f, 0f, 0f, .929f, 0f, 0f, 0f, 0f, 0f, .847f, 0f, 0f, 0f, 0f, 0f, 1f, 0f),
            "night" to map(intArrayOf(0xe8, 0xea, 0xee), intArrayOf(0x1c, 0x1e, 0x24)),
            "contrast" to map(intArrayOf(0xff, 0xff, 0), intArrayOf(0, 0, 0)),
        )
    }
}
