package io.github.pergamena_pdf.pergamena

import android.annotation.SuppressLint
import android.content.ClipData
import android.text.InputType
import android.view.DragEvent
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.GridView
import android.widget.LinearLayout

/** Griglia per riordinare, ruotare, togliere, duplicare ed estrarre pagine. */
@SuppressLint("ViewConstructor")
class Organizer(private val ui: Ui, private val host: Host) : LinearLayout(ui.ctx) {
    interface Host {
        val thumbs: Thumbs
        val state: DocState
        fun <T> change(block: (Engine) -> T, done: (T) -> Unit)
        fun extract(pages: List<Int>)
        fun insertFile(at: Int)
        fun undo()
        fun close()
    }

    private val chosen = sortedSetOf<Int>()
    private val needing = ArrayList<View>()
    private val title = ui.heading("", 18f).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
    private val actions = ui.hbox()
    private val pages = PageAdapter(ui, host.thumbs, { host.state }, t("scelta"), if (ui.wide) 190 else 132) { it in chosen }
    private val grid = GridView(ui.ctx).apply {
        numColumns = GridView.AUTO_FIT
        columnWidth = ui.dp(if (ui.wide) 160 else 108)
        stretchMode = GridView.STRETCH_COLUMN_WIDTH
        horizontalSpacing = ui.dp(6)
        verticalSpacing = ui.dp(6)
        clipToPadding = false
        setPadding(ui.dp(12), ui.dp(12), ui.dp(12), ui.dp(12))
        adapter = pages
    }

    /** Sta sopra al documento: i tocchi nei punti vuoti non devono arrivargli. */
    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: android.view.MotionEvent) = true

    init {
        orientation = VERTICAL
        setBackgroundColor(ui.p.bg)
        addView(ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            setBackgroundColor(ui.p.surface)
            setPadding(ui.dp(4), ui.dp(4), ui.dp(4), ui.dp(4))
            addView(ui.iconButton(R.drawable.ic_arrow_left, t("Torna al documento")) { host.close() })
            addView(title, LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(8) })
            addView(ui.iconButton(R.drawable.ic_undo_2, t("Annulla l'ultima modifica")) { chosen.clear(); host.undo() })
            addView(ui.iconButton(R.drawable.ic_square_check, t("Seleziona tutte o nessuna")) {
                if (chosen.size == host.state.sizes.size) chosen.clear() else chosen += host.state.sizes.indices
                update()
            })
        })
        add(ui.line())
        addView(grid, LayoutParams(MATCH_PARENT, 0, 1f))
        add(ui.line())
        addView(ui.strip(actions).apply { setBackgroundColor(ui.p.surface) }, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        action(R.drawable.ic_rotate_cw, t("Ruota")) { l -> host.change({ it.rotate(l, 90) }) { update() } }
        action(R.drawable.ic_arrow_left, t("Indietro")) { l -> move(l, l.first() - 1) }
        action(R.drawable.ic_arrow_right, t("Avanti")) { l -> move(l, l.last() + 2) }
        action(R.drawable.ic_move, t("Sposta a…")) { l ->
            ui.ask(t("Sposta le pagine scelte"), "", t("Numero"), InputType.TYPE_CLASS_NUMBER, ok = t("Sposta"),
                note = t("Prima di quale pagina? Scrivi {0} per metterle in fondo.", host.state.sizes.size + 1)) { s ->
                val n = s.toIntOrNull()
                if (n == null || n !in 1..host.state.sizes.size + 1) t("Serve un numero da 1 a {0}", host.state.sizes.size + 1) else {
                    move(l, n - 1)
                    null
                }
            }
        }
        action(R.drawable.ic_copy, t("Duplica")) { l -> host.change({ it.duplicate(l) }) { chosen.clear(); update() } }
        action(R.drawable.ic_file_output, t("Estrai")) { l -> host.extract(l) }
        action(R.drawable.ic_trash_2, t("Elimina")) { l ->
            if (l.size == host.state.sizes.size) ui.toast(t("Nel documento deve restare almeno una pagina"))
            else host.change({ it.deletePages(l) }) {
                chosen.clear()
                update()
                ui.toast(if (l.size == 1) t("Pagina eliminata, si può annullare") else t("{0} pagine eliminate, si può annullare", l.size))
            }
        }
        actions.addView(View(context).apply { setBackgroundColor(ui.p.border) }.lp(ui.dp(1), ui.dp(40)) { gravity = Gravity.CENTER_VERTICAL })
        button(R.drawable.ic_file_plus, t("Pagina bianca")) { val at = after(); host.change({ it.insertBlank(at) }) { chosen.clear(); update() } }
        button(R.drawable.ic_file_plus_2, t("Da un file")) { host.insertFile(after()) }
        grid.setOnItemClickListener { _, _, i, _ ->
            if (!chosen.remove(i)) chosen += i
            update()
        }
        grid.setOnItemLongClickListener { _, v, i, _ ->
            chosen += i
            update()
            v.startDragAndDrop(ClipData.newPlainText("pagine", ""), DragShadowBuilder(v), chosen.toList(), 0)
            true
        }
        grid.setOnDragListener { _, e -> drag(e) }
        update()
    }

    private fun after() = (chosen.lastOrNull() ?: (host.state.sizes.size - 1)) + 1

    private fun drag(e: DragEvent): Boolean {
        val list = (e.localState as? List<*>)?.filterIsInstance<Int>() ?: return false
        when (e.action) {
            DragEvent.ACTION_DRAG_LOCATION -> {
                val edge = ui.dp(64)
                if (e.y < edge) grid.smoothScrollBy(-ui.dp(80), 100) else if (e.y > grid.height - edge) grid.smoothScrollBy(ui.dp(80), 100)
            }
            DragEvent.ACTION_DROP -> {
                val i = grid.pointToPosition(e.x.toInt(), e.y.toInt())
                if (i < 0) return false
                val cell = grid.getChildAt(i - grid.firstVisiblePosition)
                move(list, if (e.x > cell.left + cell.width / 2) i + 1 else i)
            }
        }
        return true
    }

    private fun move(list: List<Int>, before: Int) {
        val to = before.coerceIn(0, host.state.sizes.size)
        host.change({ it.movePages(list, to) }) { at ->
            chosen.clear()
            chosen += at until at + list.size
            update()
        }
    }

    private fun button(icon: Int, name: String, click: () -> Unit): View = ui.tile(icon, name, click = click).apply {
        minimumWidth = ui.dp(76)
        setPadding(ui.dp(10), ui.dp(4), ui.dp(10), ui.dp(4))
        actions.addView(this)
    }

    private fun action(icon: Int, name: String, run: (List<Int>) -> Unit) {
        needing += button(icon, name) { if (chosen.isNotEmpty()) run(chosen.toList()) }
    }

    fun update() {
        chosen.removeAll { it >= host.state.sizes.size }
        title.text = when (chosen.size) {
            0 -> t("Tocca le pagine da scegliere")
            1 -> "1 pagina scelta"
            else -> t("{0} pagine scelte", chosen.size)
        }
        needing.forEach {
            it.isEnabled = chosen.isNotEmpty()
            it.alpha = if (chosen.isEmpty()) .45f else 1f
        }
        pages.notifyDataSetChanged()
    }
}
