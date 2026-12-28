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

/** Famiglie di strumenti: ognuna ha una tinta che aiuta l'occhio, ma il nome scritto c'è sempre. */
enum class Hue { READ, CONVERT, PAGES, SIGN, EDIT, PROTECT }

/** Le stesse quattro tavolozze della versione per computer. */
class Palette(
    val key: String, private val name: String, val dark: Boolean, bg: String, surface: String, raised: String, canvas: String, border: String,
    control: String, text: String, muted: String, accent: String, fill: String, onFill: String, tint: String,
    ok: String, warn: String, bad: String, focus: String,
    vararg hues: String,
) {
    val label get() = t(name)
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
    private val hues = hues.map(Color::parseColor)

    fun ink(h: Hue) = hues[h.ordinal * 2]
    fun back(h: Hue) = hues[h.ordinal * 2 + 1]

    companion object {
        val ALL by lazy {
            listOf(
                Palette("light", k("Chiaro"), false, "#ede8df", "#fffdf9", "#f5f1e9", "#dcd6ca", "#ded6c8", "#867b6a", "#241e17", "#5e5447",
                    "#a3341f", "#b23a22", "#ffffff", "#fae3db", "#1d6b3d", "#855000", "#b3261e", "#1c5fd1",
                    "#a3341f", "#fae3db", "#1d5a9e", "#dfeaf7", "#1d6b45", "#dcefe3",
                    "#6b3fa0", "#ece3f7", "#865000", "#f8e8cb", "#2f5d66", "#dcecee"),
                Palette("medium", k("Intermedio"), true, "#403c38", "#4b4641", "#59534d", "#34302d", "#655e57", "#b4aa9e", "#f8f5f0", "#ded7cd",
                    "#ffcdba", "#ffb39a", "#33150c", "#6a5349", "#a5e3ba", "#ffd890", "#ffc2bb", "#a9ccff",
                    "#ffcdba", "#69503f", "#c3dcff", "#40536d", "#b5ecc8", "#3d5a48",
                    "#e3d0ff", "#574a6d", "#ffe0a3", "#62532f", "#c2eaf1", "#3c585e"),
                Palette("dark", k("Scuro"), true, "#141210", "#1e1b18", "#2b2723", "#0e0c0b", "#38332d", "#857b6f", "#f1ece5", "#b3a99c",
                    "#ff9d82", "#ff8a6b", "#2c0f07", "#43271f", "#74d397", "#f2bf62", "#ff938a", "#7db4ff",
                    "#ff9d82", "#43271f", "#8fc1ff", "#1d2f47", "#7fd6a2", "#1c3527",
                    "#cdaaff", "#33264a", "#f2bf62", "#3d2f16", "#8fd3df", "#1a343a"),
                Palette("contrast", k("Alto contrasto"), true, "#000000", "#000000", "#000000", "#000000", "#ffffff", "#ffffff", "#ffffff", "#ffffff",
                    "#ffff00", "#ffff00", "#000000", "#3d3d00", "#00ff6a", "#ffff00", "#ff9c9c", "#00ffff",
                    "#ffff00", "#000000", "#ffff00", "#000000", "#ffff00", "#000000",
                    "#ffff00", "#000000", "#ffff00", "#000000", "#ffff00", "#000000"),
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
    fun touch(color: Int, radius: Int, stroke: Int = 0, selected: Boolean = true): Drawable {
        val states = StateListDrawable()
        states.addState(intArrayOf(android.R.attr.state_focused), box(color, radius, p.focus, 3))
        if (selected) states.addState(intArrayOf(android.R.attr.state_selected), box(p.tint, radius, if (p.key == "contrast") p.accent else 0))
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

    fun button(s: String, primary: Boolean = false, icon: Int = 0, click: () -> Unit): Button = object : Button(ctx) {
        // L'icona sta accanto alle parole anche quando il pulsante è largo quanto lo schermo.
        override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
            super.onLayout(changed, l, t, r, b)
            val d = compoundDrawablesRelative[0] ?: return
            val words = layout ?: return
            val free = (width - compoundPaddingLeft - compoundPaddingRight - (0 until words.lineCount).maxOf { words.getLineWidth(it) }) / 2
            val x = maxOf(0, free.toInt()) * if (layoutDirection == View.LAYOUT_DIRECTION_RTL) -1 else 1
            d.setBounds(x, 0, x + dp(20), dp(20))
        }
    }.apply {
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

    /** Riga con icona, titolo e spiegazione; con [hue] l'icona sta nel quadrato della sua famiglia. */
    fun row(icon: Int, title: String, sub: String = "", tint: Int = p.accent, trailing: View? = null, hue: Hue? = null, click: () -> Unit): LinearLayout = hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        background = touch(Color.TRANSPARENT, 14)
        minimumHeight = dp(56)
        setPadding(dp(12), dp(8), dp(12), dp(8))
        if (icon != 0) addView(if (hue == null) icon(icon, tint) else badge(icon, hue))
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

    /** Icona con il nome sotto; [fit] la adatta allo spazio che c'è. La scelta attiva si riconosce dalla pastiglia attorno all'icona, non solo dal colore. */
    fun tile(icon: Int, label: String, name: String = label, fit: Boolean = false, click: () -> Unit): LinearLayout = vbox().apply {
        gravity = Gravity.CENTER
        minimumHeight = dp(56)
        minimumWidth = dp(64)
        setPadding(dp(4), dp(4), dp(4), dp(4))
        background = touch(Color.TRANSPARENT, 14, selected = false)
        val tints = ColorStateList(arrayOf(intArrayOf(android.R.attr.state_selected), intArrayOf()), intArrayOf(p.accent, p.text))
        addView(ImageView(ctx).apply {
            setImageResource(icon)
            imageTintList = tints
            scaleType = ImageView.ScaleType.CENTER
            background = StateListDrawable().apply {
                addState(intArrayOf(android.R.attr.state_selected), box(p.tint, 15, if (p.key == "contrast") p.accent else 0))
            }
            importantForAccessibility = View.IMPORTANT_FOR_ACCESSIBILITY_NO
        }, LinearLayout.LayoutParams(dp(52), dp(30)))
        addView(text(label, 12f, weight = 600).apply {
            setTextColor(tints)
            maxLines = 1
            gravity = Gravity.CENTER
            // Con i caratteri molto grandi l'etichetta si stringe quanto basta: il nome intero resta nella descrizione e nel suggerimento.
            if (fit && ctx.resources.configuration.fontScale > 1.15f) setAutoSizeTextTypeUniformWithConfiguration(11, 24, 1, TypedValue.COMPLEX_UNIT_DIP)
        }, LinearLayout.LayoutParams(if (fit) MATCH_PARENT else WRAP_CONTENT, WRAP_CONTENT).apply { topMargin = dp(1) })
        contentDescription = name
        tooltipText = name
        isFocusable = true
        role(this, Button::class.java.name)
        setOnClickListener { click() }
    }

    /** Il quadrato colorato con l'icona di uno strumento. */
    fun badge(icon: Int, hue: Hue, size: Int = 42): FrameLayout = FrameLayout(ctx).apply {
        background = box(p.back(hue), 14, if (p.key == "contrast") p.border else 0)
        addView(icon(icon, p.ink(hue), 22), FrameLayout.LayoutParams(dp(22), dp(22), Gravity.CENTER))
        layoutParams = LinearLayout.LayoutParams(dp(size), dp(size))
    }

    /** Riquadro con icona e nome, per le griglie degli strumenti. */
    fun card(icon: Int, label: String, hue: Hue, click: () -> Unit): LinearLayout = vbox().apply {
        gravity = Gravity.CENTER_HORIZONTAL
        minimumHeight = dp(100)
        setPadding(dp(6), dp(12), dp(6), dp(10))
        background = touch(p.raised, 18, if (p.key == "contrast") p.border else 0)
        addView(badge(icon, hue))
        addView(text(label, 13f, weight = 500).apply {
            gravity = Gravity.CENTER
            setLineSpacing(0f, 1f)
        }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = dp(8) })
        isFocusable = true
        contentDescription = label
        role(this, Button::class.java.name)
        setOnClickListener { click() }
    }

    /** Dispone le viste su righe di uguale altezza; il numero di colonne cala se i caratteri sono grandi. */
    fun grid(items: List<View>, width: Int, least: Int = 104, most: Int = 6, fewest: Int = 2): LinearLayout = vbox().apply {
        val scale = ctx.resources.configuration.fontScale.coerceIn(1f, 1.6f)
        val columns = (width / (least * scale)).toInt().coerceIn(fewest, most)
        items.chunked(columns).forEach { l ->
            addView(hbox().apply {
                for (i in 0 until columns) addView(l.getOrNull(i) ?: View(ctx), LinearLayout.LayoutParams(0, MATCH_PARENT, 1f).apply {
                    setMargins(dp(4), dp(4), dp(4), dp(4))
                })
            }, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
        }
    }

    // ---- scelte e valori

    /** Alternative affiancate che vanno a capo. Quella attiva ha anche il segno di spunta. */
    fun chips(options: List<String>, selected: Int, name: String = "", change: (Int) -> Unit): Flow = Flow(ctx, dp(8)).apply {
        fun fill(now: Int) {
            removeAllViews()
            options.forEachIndexed { i, s ->
                addView(text(s, 14.5f, if (i == now) p.accent else p.text, if (i == now) 600 else 500).apply {
                    gravity = Gravity.CENTER
                    minHeight = dp(48)
                    minWidth = dp(48)
                    setPadding(dp(16), dp(8), dp(16), dp(8))
                    background = touch(if (i == now) p.tint else p.raised, 24, if (i == now) p.accent else p.control, selected = false)
                    if (i == now) ctx.getDrawable(R.drawable.ic_check)!!.mutate().let { d ->
                        d.setTint(p.accent)
                        d.setBounds(0, 0, dp(18), dp(18))
                        setCompoundDrawablesRelative(d, null, null, null)
                        compoundDrawablePadding = dp(6)
                    }
                    isFocusable = true
                    role(this, "android.widget.RadioButton", i == now)
                    if (name.isNotEmpty()) contentDescription = "$name: $s"
                    setOnClickListener {
                        fill(i)
                        getChildAt(i).sendAccessibilityEvent(android.view.accessibility.AccessibilityEvent.TYPE_VIEW_FOCUSED)
                        change(i)
                    }
                })
            }
        }
        fill(selected)
    }

    /** Un valore che cresce e cala a passi, senza dover trascinare niente. */
    fun stepper(name: String, value: Int, range: IntRange, step: Int, show: (Int) -> String, change: (Int) -> Unit): LinearLayout = hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        var now = value
        addView(text(name, 15.5f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(4) })
        val label = text(show(now), 15.5f, weight = 600).apply {
            gravity = Gravity.CENTER
            minWidth = dp(64)
            accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE
        }
        lateinit var less: View
        lateinit var more: View
        fun set(v: Int) {
            now = v.coerceIn(range)
            label.text = show(now)
            less.isEnabled = now > range.first
            more.isEnabled = now < range.last
            change(now)
        }
        less = iconButton(R.drawable.ic_minus, t("{0}, meno", name)) { set(now - step) }
        more = iconButton(R.drawable.ic_plus, t("{0}, più", name)) { set(now + step) }
        less.isEnabled = now > range.first
        more.isEnabled = now < range.last
        add(less, label, more)
    }

    /** Un numero che si scrive o si cambia di uno alla volta. Vuoto o fuori misura torna dentro i limiti, senza errori. */
    fun number(name: String, value: Int, range: IntRange, change: (Int) -> Unit): LinearLayout = hbox().apply {
        gravity = Gravity.CENTER_VERTICAL
        setPadding(0, dp(6), 0, 0)
        var now = value
        val box = field("$value", "", InputType.TYPE_CLASS_NUMBER).apply {
            gravity = Gravity.CENTER
            contentDescription = t("{0}, da {1} a {2}", name, range.first, range.last)
            setSelectAllOnFocus(true)
        }
        lateinit var less: View
        lateinit var more: View
        fun set(v: Int, write: Boolean) {
            now = v.coerceIn(range)
            if (write) box.setText("$now")
            less.isEnabled = now > range.first
            more.isEnabled = now < range.last
            change(now)
        }
        less = iconButton(R.drawable.ic_minus, t("{0}, meno", name)) { set(now - 1, true) }
        more = iconButton(R.drawable.ic_plus, t("{0}, più", name)) { set(now + 1, true) }
        box.addTextChangedListener(object : android.text.TextWatcher {
            override fun beforeTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
            override fun onTextChanged(s: CharSequence?, a: Int, b: Int, c: Int) = Unit
            override fun afterTextChanged(s: android.text.Editable?) {
                val v = s?.toString()?.toIntOrNull()
                if (v != now) set(v ?: value, false)
            }
        })
        box.setOnFocusChangeListener { _, has -> if (!has && box.text.toString() != "$now") box.setText("$now") }
        less.isEnabled = now > range.first
        more.isEnabled = now < range.last
        addView(text(name, 15.5f), LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = dp(4) })
        addView(less)
        addView(box, LinearLayout.LayoutParams(dp(84), WRAP_CONTENT))
        addView(more)
    }

    fun labeled(name: String, field: View): LinearLayout = vbox().apply {
        setPadding(0, dp(10), 0, 0)
        if (field.id == View.NO_ID) field.id = View.generateViewId()
        addView(text(name, 14f, p.muted, 600).apply {
            setPadding(dp(4), 0, 0, dp(4))
            labelFor = field.id
        })
        addView(field, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    }

    fun swatch(c: Int, name: String, on: Boolean, click: () -> Unit) = ImageButton(ctx).apply {
        background = touch(Color.TRANSPARENT, 24, selected = false)
        setImageDrawable(object : Drawable() {
            private val paint = android.graphics.Paint(android.graphics.Paint.ANTI_ALIAS_FLAG)
            override fun getIntrinsicWidth() = dp(34)
            override fun getIntrinsicHeight() = dp(34)
            override fun draw(k: android.graphics.Canvas) {
                val x = bounds.exactCenterX()
                val y = bounds.exactCenterY()
                paint.style = android.graphics.Paint.Style.FILL
                paint.color = c
                k.drawCircle(x, y, dpf(12f), paint)
                paint.style = android.graphics.Paint.Style.STROKE
                paint.color = p.control
                paint.strokeWidth = dpf(1f)
                k.drawCircle(x, y, dpf(12f), paint)
                if (!on) return
                paint.color = p.text
                paint.strokeWidth = dpf(2.5f)
                k.drawCircle(x, y, dpf(15.5f), paint)
            }
            override fun setAlpha(a: Int) = Unit
            override fun setColorFilter(f: android.graphics.ColorFilter?) = Unit
            @Deprecated("Richiesta dalla classe base")
            override fun getOpacity() = android.graphics.PixelFormat.TRANSLUCENT
        })
        contentDescription = name
        tooltipText = name
        isSelected = on
        layoutParams = LinearLayout.LayoutParams(dp(48), dp(48))
        setOnClickListener { click() }
    }

    fun colors(options: List<Pair<Int, String>>, selected: Int, change: (Int) -> Unit): LinearLayout = hbox().apply {
        fun fill(now: Int) {
            removeAllViews()
            for ((c, n) in options) addView(swatch(c, n, c == now) { fill(c); change(c) })
        }
        fill(selected)
    }

    /** Finestra per i lavori lunghi. [stop] è null se non si possono interrompere. */
    fun progress(title: String, stop: (() -> Unit)?): Progress {
        val label = text(t("Un momento…"), 16f).apply { accessibilityLiveRegion = View.ACCESSIBILITY_LIVE_REGION_POLITE }
        val bar = android.widget.ProgressBar(ctx, null, android.R.attr.progressBarStyleHorizontal).apply {
            isIndeterminate = true
            progressTintList = ColorStateList.valueOf(p.accent)
            indeterminateTintList = ColorStateList.valueOf(p.accent)
        }
        lateinit var d: Dialog
        d = sheet(title, vbox().apply {
            addView(label)
            addView(bar, LinearLayout.LayoutParams(MATCH_PARENT, dp(24)))
        }, if (stop == null) emptyList() else listOf(button(t("Interrompi")) { stop(); d.dismiss() }), closes = false)
        d.setCancelable(false)
        return Progress(d, label, bar)
    }

    fun role(v: View, className: String, checked: Boolean? = null) {
        v.accessibilityDelegate = object : View.AccessibilityDelegate() {
            override fun onInitializeAccessibilityNodeInfo(host: View, info: AccessibilityNodeInfo) {
                super.onInitializeAccessibilityNodeInfo(host, info)
                info.className = className
                if (checked != null) {
                    info.isCheckable = true
                    @Suppress("DEPRECATION")
                    info.isChecked = checked
                }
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
    fun sheet(title: String, content: View, actions: List<View> = emptyList(), scrolls: Boolean = true, closes: Boolean = true, broad: Boolean = false): Dialog {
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
            if (closes) addView(iconButton(R.drawable.ic_x, t("Chiudi")) { d.dismiss() }) else minimumHeight = dp(56)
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
            body.addView(Flow(ctx, dp(8), end = true).apply {
                setPadding(dp(16), dp(4), dp(16), dp(16))
                actions.forEach { addView(it, ViewGroup.LayoutParams(WRAP_CONTENT, WRAP_CONTENT)) }
            })
        }
        d.setContentView(body)
        if (Build.VERSION.SDK_INT >= 28) body.accessibilityPaneTitle = title
        d.window!!.apply {
            setBackgroundDrawable(ColorDrawable(Color.TRANSPARENT))
            setGravity(if (wide) Gravity.CENTER else Gravity.BOTTOM)
            setLayout(if (wide) dp(if (broad) 680 else 560) else MATCH_PARENT, WRAP_CONTENT)
            addFlags(WindowManager.LayoutParams.FLAG_DIM_BEHIND)
            setDimAmount(.45f)
            setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE)
        }
        d.show()
        return d
    }

    fun confirm(title: String, message: String, yes: String, no: String = t("Annulla"), other: Pair<String, () -> Unit>? = null, action: () -> Unit) {
        lateinit var d: Dialog
        val list = ArrayList<View>()
        list += button(no) { d.dismiss() }
        other?.let { (t, f) -> list += button(t) { d.dismiss(); f() } }
        list += button(yes, true) { d.dismiss(); action() }
        d = sheet(title, text(message, 16f), list)
    }

    fun message(title: String, message: String) {
        lateinit var d: Dialog
        d = sheet(title, text(message, 16f).apply { setTextIsSelectable(true) }, listOf(button(t("Ho capito"), true) { d.dismiss() }))
    }

    fun ask(title: String, value: String, hint: String, type: Int = InputType.TYPE_CLASS_TEXT, lines: Int = 1, ok: String = t("Conferma"), note: String = "",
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
        d = sheet(title, box, listOf(button(t("Annulla")) { d.dismiss() }, button(ok, true, click = submit)))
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

class Progress(private val d: Dialog, private val label: TextView, private val bar: android.widget.ProgressBar) {
    fun at(done: Int, total: Int, what: String) {
        label.text = what
        bar.isIndeterminate = false
        bar.max = total
        bar.progress = done
    }

    fun close() = d.dismiss()
}

/** Mette le viste una dopo l'altra e va a capo quando manca lo spazio: con i caratteri grandi niente esce dallo schermo. */
@android.annotation.SuppressLint("ViewConstructor")
class Flow(ctx: Context, private val gap: Int, private val end: Boolean = false) : ViewGroup(ctx) {
    private fun rows(width: Int): List<List<View>> {
        val out = ArrayList<ArrayList<View>>()
        var x = 0
        for (i in 0 until childCount) {
            val c = getChildAt(i)
            if (c.visibility == GONE) continue
            if (out.isEmpty() || x + c.measuredWidth > width) {
                out += ArrayList<View>()
                x = 0
            }
            out.last() += c
            x += c.measuredWidth + gap
        }
        return out
    }

    override fun onMeasure(w: Int, h: Int) {
        val room = MeasureSpec.getSize(w) - paddingLeft - paddingRight
        for (i in 0 until childCount) getChildAt(i).measure(MeasureSpec.makeMeasureSpec(room, MeasureSpec.AT_MOST), MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED))
        val r = rows(room)
        setMeasuredDimension(MeasureSpec.getSize(w), paddingTop + paddingBottom + r.sumOf { l -> l.maxOf { it.measuredHeight } } + gap * maxOf(0, r.size - 1))
    }

    override fun onLayout(changed: Boolean, l: Int, t: Int, r: Int, b: Int) {
        val room = r - l - paddingLeft - paddingRight
        var y = paddingTop
        for (row in rows(room)) {
            var x = paddingLeft + if (end) room - row.sumOf { it.measuredWidth } - gap * (row.size - 1) else 0
            val h = row.maxOf { it.measuredHeight }
            for (c in row) {
                c.layout(x, y + (h - c.measuredHeight) / 2, x + c.measuredWidth, y + (h + c.measuredHeight) / 2)
                x += c.measuredWidth + gap
            }
            y += h + gap
        }
    }
}

fun View.lp(w: Int, h: Int, weight: Float = 0f, block: LinearLayout.LayoutParams.() -> Unit = {}): View = apply {
    layoutParams = LinearLayout.LayoutParams(w, h, weight).apply(block)
}

fun ViewGroup.add(vararg views: View) = views.forEach { addView(it) }
