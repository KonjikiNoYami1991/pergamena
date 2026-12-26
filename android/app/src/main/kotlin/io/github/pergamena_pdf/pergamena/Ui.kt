package io.github.pergamena_pdf.pergamena

import android.app.Activity
import android.app.Dialog
import android.content.Context
import android.content.res.ColorStateList
import android.content.res.Configuration
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.ColorDrawable
import android.graphics.drawable.Drawable
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.graphics.drawable.StateListDrawable
import android.os.Build
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.Window
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.WindowManager
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.HorizontalScrollView
import android.widget.ImageButton
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView

/** Le stesse quattro tavolozze della versione per computer. */
class Palette(
    val key: String, val label: String, val dark: Boolean, bg: String, surface: String, raised: String, canvas: String, border: String,
    control: String, text: String, muted: String, accent: String, fill: String, onFill: String, tint: String,
    ok: String, warn: String, bad: String, focus: String,
) {
    val bg = Color.parseColor(bg)
    val surface = Color.parseColor(surface)
    val raised = Color.parseColor(raised)
    val canvas = Color.parseColor(canvas)
    val border = Color.parseColor(border)
    val control = Color.parseColor(control)
    val text = Color.parseColor(text)
    val muted = Color.parseColor(muted)
    val accent = Color.parseColor(accent)
    val fill = Color.parseColor(fill)
    val onFill = Color.parseColor(onFill)
    val tint = Color.parseColor(tint)
    val ok = Color.parseColor(ok)
    val warn = Color.parseColor(warn)
    val bad = Color.parseColor(bad)
    val focus = Color.parseColor(focus)

    companion object {
        val ALL by lazy {
            listOf(
                Palette("light", "Chiaro", false, "#eceff3", "#ffffff", "#f3f5f8", "#d9dee6", "#d3d9e2", "#7b8696", "#1a2130", "#525e70",
                    "#a3341f", "#b23a22", "#ffffff", "#fbe6e0", "#1d7040", "#8a5300", "#b3261e", "#1c5fd1"),
                Palette("medium", "Intermedio", true, "#3a404b", "#454c58", "#525a68", "#2f343d", "#5d6675", "#a9b2c1", "#f5f6f8", "#d8dde5",
                    "#ffcdba", "#ffb39a", "#33150c", "#665552", "#a5e3ba", "#ffd890", "#ffc2bb", "#a9ccff"),
                Palette("dark", "Scuro", true, "#13151a", "#1c1f26", "#282c35", "#0d0f13", "#323742", "#727c8e", "#eceef2", "#a5aebd",
                    "#ff9d82", "#ff8a6b", "#2c0f07", "#40261f", "#74d397", "#f2bf62", "#ff938a", "#7db4ff"),
                Palette("contrast", "Alto contrasto", true, "#000000", "#000000", "#000000", "#000000", "#ffffff", "#ffffff", "#ffffff", "#ffffff",
                    "#ffff00", "#ffff00", "#000000", "#3d3d00", "#00ff6a", "#ffff00", "#ff9c9c", "#00ffff"),
            )
        }

        fun of(ctx: Context, key: String): Palette = ALL.firstOrNull { it.key == key } ?: run {
            val night = ctx.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK == Configuration.UI_MODE_NIGHT_YES
            ALL.first { it.key == if (night) "dark" else "light" }
        }
    }
}

/** Mattoni dell'interfaccia: tutto ciò che si tocca è alto almeno 48 dp e ha un nome per i lettori di schermo. */
class Ui(val ctx: Activity) {
    val prefs = Prefs(ctx)
    var p = Palette.of(ctx, prefs.theme)
        private set

    fun reload() {
        p = Palette.of(ctx, prefs.theme)
    }

    private val density get() = ctx.resources.displayMetrics.density
    fun dp(v: Int) = (v * density + .5f).toInt()
    fun dpf(v: Float) = v * density

    /** Tablet, pieghevole aperto o finestra larga: c'è posto per il pannello laterale. */
    val wide get() = ctx.resources.configuration.screenWidthDp >= 720

    @Suppress("DEPRECATION")
    fun window(onInsets: (Int, Int, Int, Int) -> Unit, root: View) {
        val w = ctx.window
        w.setBackgroundDrawable(ColorDrawable(p.bg))
        val light = !p.dark
        if (Build.VERSION.SDK_INT >= 30) {
            w.setDecorFitsSystemWindows(false)
            val flags = WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS
            w.decorView.windowInsetsController?.setSystemBarsAppearance(if (light) flags else 0, flags)
        } else {
            var f = View.SYSTEM_UI_FLAG_LAYOUT_STABLE or View.SYSTEM_UI_FLAG_LAYOUT_FULLSCREEN or View.SYSTEM_UI_FLAG_LAYOUT_HIDE_NAVIGATION
            if (light) f = f or View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
            w.decorView.systemUiVisibility = f
        }
        root.setOnApplyWindowInsetsListener { _, i ->
            if (Build.VERSION.SDK_INT >= 30) {
                val b = i.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.displayCutout() or WindowInsets.Type.ime())
                onInsets(b.left, b.top, b.right, b.bottom)
            } else {
                onInsets(i.systemWindowInsetLeft, i.systemWindowInsetTop, i.systemWindowInsetRight, i.systemWindowInsetBottom)
            }
            i
        }
        root.requestApplyInsets()
    }

    // ---- sfondi

    fun box(color: Int, radius: Int = 0, stroke: Int = 0, width: Int = 1): GradientDrawable = GradientDrawable().apply {
        setColor(color)
        cornerRadius = dp(radius).toFloat()
        if (stroke != 0) setStroke(dp(width), stroke)
    }

    /** Sfondo di un controllo: onda al tocco e bordo ben visibile quando ci si arriva da tastiera. */
    fun touch(color: Int, radius: Int, stroke: Int = 0): Drawable {
        val states = StateListDrawable()
        states.addState(intArrayOf(android.R.attr.state_focused), box(color, radius, p.focus, 3))
        states.addState(intArrayOf(android.R.attr.state_selected), box(p.tint, radius, if (p.key == "contrast") p.accent else 0))
        states.addState(intArrayOf(), box(color, radius, stroke))
        val wave = p.accent and 0xffffff or 0x33000000
        return RippleDrawable(ColorStateList.valueOf(wave), states, box(Color.WHITE, radius))
    }

    // ---- elementi

    fun text(s: CharSequence, size: Float = 16f, color: Int = p.text, weight: Int = 400): TextView = TextView(ctx).apply {
        text = s
        setTextSize(TypedValue.COMPLEX_UNIT_SP, size)
        setTextColor(color)
        weight(this, weight)
        setLineSpacing(0f, 1.15f)
    }

    fun weight(v: TextView, weight: Int) {
        v.typeface = inter
        v.fontVariationSettings = "'wght' $weight"
    }

    private val inter: Typeface by lazy { ctx.resources.getFont(R.font.inter) }

    fun heading(s: String, size: Float = 22f) = text(s, size, weight = 700).apply {
        if (Build.VERSION.SDK_INT >= 28) isAccessibilityHeading = true
    }

    fun section(s: String) = heading(s, 14f).apply {
        setTextColor(p.muted)
        setPadding(dp(4), dp(18), dp(4), dp(8))
    }

    fun icon(res: Int, color: Int = p.text, size: Int = 24): ImageView = ImageView(ctx).apply {
        setImageResource(res)
        imageTintList = ColorStateList.valueOf(color)
        layoutParams = LinearLayout.LayoutParams(dp(size), dp(size))
        importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
    }

    fun iconButton(res: Int, name: String, color: Int = p.text, click: () -> Unit): ImageButton = ImageButton(ctx).apply {
        setImageResource(res)
        imageTintList = ColorStateList(arrayOf(intArrayOf(-android.R.attr.state_enabled), intArrayOf(android.R.attr.state_selected), intArrayOf()),
            intArrayOf(p.muted and 0xffffff or 0x66000000, p.accent, color))
        background = touch(Color.TRANSPARENT, 14)
        contentDescription = name
        tooltipText = name
        scaleType = ImageView.ScaleType.CENTER
        layoutParams = LinearLayout.LayoutParams(dp(48), dp(48))
        setOnClickListener { click() }
    }

    fun button(s: String, primary: Boolean = false, icon: Int = 0, click: () -> Unit): Button = Button(ctx).apply {
        text = s
        isAllCaps = false
        stateListAnimator = null
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 15f)
        weight(this, 600)
        val c = if (primary) p.onFill else p.text
        setTextColor(c)
        background = if (primary) touch(p.fill, 14) else touch(p.raised, 14, p.control)
        minHeight = dp(48)
        minimumHeight = dp(48)
        setPadding(dp(18), dp(8), dp(18), dp(8))
        if (icon != 0) {
            val d = ctx.getDrawable(icon)!!.mutate()
            d.setTint(c)
            d.setBounds(0, 0, dp(20), dp(20))
            setCompoundDrawablesRelative(d, null, null, null)
            compoundDrawablePadding = dp(10)
        }
        setOnClickListener { click() }
    }

    fun field(value: String, hint: String, type: Int = InputType.TYPE_CLASS_TEXT, lines: Int = 1): EditText = EditText(ctx).apply {
        inputType = type
        setText(value)
        setSelection(text.length)
        this.hint = hint
        contentDescription = null
        setTextColor(p.text)
        setHintTextColor(p.muted)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
        typeface = inter
        val s = StateListDrawable()
        s.addState(intArrayOf(android.R.attr.state_focused), box(p.raised, 12, p.focus, 2))
        s.addState(intArrayOf(), box(p.raised, 12, p.control))
        background = s
        setPadding(dp(14), dp(12), dp(14), dp(12))
        minHeight = dp(48)
        if (lines > 1) {
            minLines = lines
            maxLines = 8
            gravity = Gravity.TOP
        } else {
            maxLines = 1
        }
    }

    fun check(s: String, on: Boolean, change: (Boolean) -> Unit = {}): CheckBox = CheckBox(ctx).apply {
        text = s
        isChecked = on
        setTextColor(p.text)
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 16f)
        typeface = inter
        buttonTintList = ColorStateList.valueOf(p.accent)
        minHeight = dp(48)
        setPadding(dp(8), 0, 0, 0)
        setOnCheckedChangeListener { _, v -> change(v) }
    }

    /** Riga con icona, titolo e spiegazione. */
    fun row(icon: Int, title: String, sub: String = "", tint: Int = p.accent, trailing: View? = null, click: () -> Unit): LinearLayout = hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        background = touch(Color.TRANSPARENT, 14)
        minimumHeight = dp(56)
        setPadding(dp(12), dp(8), dp(12), dp(8))
        if (icon != 0) addView(icon(icon, tint))
        val col = vbox().apply {
            addView(text(title, 16f, weight = 500))
            if (sub.isNotEmpty()) addView(text(sub, 13.5f, p.muted))
        }
        addView(col, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(if (icon != 0) 16 else 4) })
        trailing?.let { addView(it) }
        isFocusable = true
        setOnClickListener { click() }
        role(this, Button::class.java.name)
    }

    /** Icona con il nome sotto, per le barre in basso. */
    fun tile(icon: Int, label: String, name: String = label, click: () -> Unit): LinearLayout = vbox().apply {
        gravity = Gravity.CENTER
        minimumHeight = dp(56)
        background = touch(Color.TRANSPARENT, 14)
        addView(icon(icon, p.text, 22))
        addView(text(label, 12f, weight = 500).apply {
            maxLines = 1
            gravity = Gravity.CENTER
        }, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(2) })
        contentDescription = name
        isFocusable = true
        role(this, Button::class.java.name)
        setOnClickListener { click() }
    }

    fun role(v: View, className: String) {
        v.accessibilityDelegate = object : View.AccessibilityDelegate() {
            override fun onInitializeAccessibilityNodeInfo(host: View, info: AccessibilityNodeInfo) {
                super.onInitializeAccessibilityNodeInfo(host, info)
                info.className = className
            }
        }
    }

    fun vbox(pad: Int = 0): LinearLayout = LinearLayout(ctx).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(dp(pad), dp(pad), dp(pad), dp(pad))
    }

    fun hbox(): LinearLayout = LinearLayout(ctx).apply { orientation = LinearLayout.HORIZONTAL }

    fun line(): View = View(ctx).apply {
        setBackgroundColor(p.border)
        layoutParams = LinearLayout.LayoutParams(MATCH_PARENT, maxOf(1, dp(1)))
    }

    fun scroll(content: View): ScrollView = ScrollView(ctx).apply {
        isVerticalFadingEdgeEnabled = true
        addView(content)
    }

    fun strip(content: View): HorizontalScrollView = HorizontalScrollView(ctx).apply {
        isHorizontalScrollBarEnabled = false
        addView(content)
    }

    // ---- finestre

    /** Foglio dal basso sui telefoni, riquadro al centro sugli schermi larghi. */
    fun sheet(title: String, content: View, actions: List<View> = emptyList(), scrolls: Boolean = true): Dialog {
        val d = Dialog(ctx, android.R.style.Theme_Material_Light_Dialog_NoActionBar)
        d.requestWindowFeature(Window.FEATURE_NO_TITLE)
        val body = vbox()
        body.background = if (wide) box(p.surface, 24, p.border) else GradientDrawable().apply {
            setColor(p.surface)
            val r = dpf(24f)
            cornerRadii = floatArrayOf(r, r, r, r, 0f, 0f, 0f, 0f)
            if (p.key == "contrast") setStroke(dp(1), p.border)
        }
        body.clipToOutline = true
        val head = hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(20), dp(12), dp(8), dp(4))
            addView(heading(title, 19f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(iconButton(R.drawable.ic_x, "Chiudi") { d.dismiss() })
        }
        body.addView(head)
        val inner = FrameLayout(ctx).apply {
            setPadding(dp(16), dp(4), dp(16), dp(12))
            addView(content)
        }
        val max = (ctx.resources.displayMetrics.heightPixels * .8f).toInt() - dp(if (actions.isEmpty()) 64 else 136)
        val middle = object : FrameLayout(ctx) {
            override fun onMeasure(w: Int, h: Int) {
                val room = if (View.MeasureSpec.getMode(h) == View.MeasureSpec.UNSPECIFIED) max else minOf(max, View.MeasureSpec.getSize(h))
                super.onMeasure(w, View.MeasureSpec.makeMeasureSpec(room, View.MeasureSpec.AT_MOST))
            }
        }
        middle.addView(if (scrolls) scroll(inner) else inner)
        // Con la tastiera aperta è il contenuto a stringersi: i pulsanti restano visibili.
        body.addView(middle, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, 1f))
        if (Build.VERSION.SDK_INT >= 30) body.setOnApplyWindowInsetsListener { v, i ->
            v.setPadding(0, 0, 0, i.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime()).bottom)
            i
        }
        if (actions.isNotEmpty()) {
            body.addView(hbox().apply {
                gravity = Gravity.END
                setPadding(dp(16), dp(4), dp(16), dp(16))
                actions.forEach { a -> addView(a, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { marginStart = dp(8) }) }
            })
        }
        d.setContentView(body)
        if (Build.VERSION.SDK_INT >= 28) body.accessibilityPaneTitle = title
        d.window!!.apply {
            setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
            setGravity(if (wide) Gravity.CENTER else Gravity.BOTTOM)
            setLayout(if (wide) dp(560) else MATCH_PARENT, WRAP_CONTENT)
            addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND)
            setDimAmount(.45f)
            setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        }
        d.show()
        return d
    }

    fun confirm(title: String, message: String, yes: String, no: String = "Annulla", other: Pair<String, () -> Unit>? = null, action: () -> Unit) {
        lateinit var d: Dialog
        val list = ArrayList<View>()
        list += button(no) { d.dismiss() }
        other?.let { (t, f) -> list += button(t) { d.dismiss(); f() } }
        list += button(yes, true) { d.dismiss(); action() }
        d = sheet(title, text(message, 16f), list)
    }

    fun message(title: String, message: String) {
        lateinit var d: Dialog
        d = sheet(title, text(message, 16f).apply { setTextIsSelectable(true) }, listOf(button("Ho capito", true) { d.dismiss() }))
    }

    fun ask(title: String, value: String, hint: String, type: Int = InputType.TYPE_CLASS_TEXT, lines: Int = 1, ok: String = "Conferma", note: String = "",
        done: (String) -> String?) {
        lateinit var d: Dialog
        val f = field(value, hint, type, lines)
        val error = text("", 14f, p.bad).apply {
            visibility = View.GONE
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        val submit = {
            val e = done(f.text.toString())
            if (e == null) d.dismiss() else {
                error.text = e
                error.visibility = View.VISIBLE
            }
        }
        val box = vbox().apply {
            if (note.isNotEmpty()) addView(text(note, 15f, p.muted).apply { setPadding(0, 0, 0, dp(10)) })
            addView(f, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(error)
        }
        if (lines == 1) f.setOnEditorActionListener { _, _, _ -> submit(); true }
        d = sheet(title, box, listOf(button("Annulla") { d.dismiss() }, button(ok, true, click = submit)))
        d.window!!.setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE or WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE)
        f.requestFocus()
    }

    fun choose(title: String, options: List<String>, selected: Int, done: (Int) -> Unit) {
        lateinit var d: Dialog
        val box = vbox()
        options.forEachIndexed { i, s ->
            val r = row(if (i == selected) R.drawable.ic_check else 0, s) { d.dismiss(); done(i) }
            if (i != selected && selected >= 0) (r.getChildAt(0).layoutParams as LinearLayout.LayoutParams).marginStart = dp(40)
            r.isSelected = i == selected
            box.addView(r)
        }
        d = sheet(title, box)
    }

    fun toast(s: String) = android.widget.Toast.makeText(ctx, s, android.widget.Toast.LENGTH_LONG).show()
}

fun View.lp(w: Int, h: Int, weight: Float = 0f, block: LinearLayout.LayoutParams.() -> Unit = {}): View = apply {
    layoutParams = LinearLayout.LayoutParams(w, h, weight).apply(block)
}

fun ViewGroup.add(vararg views: View) = views.forEach { addView(it) }
