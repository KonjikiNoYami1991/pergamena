package io.github.pergamena_pdf.pergamena

import android.annotation.SuppressLint
import android.content.Context
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.BaseAdapter
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.TextView
import java.text.BreakIterator
import java.util.Locale

/** Il testo del documento in colonna, grande quanto serve, che si può anche ascoltare. */
@SuppressLint("ViewConstructor")
class EasyReading(private val ui: Ui, private val start: Int, private val onClose: () -> Unit, private val onPage: (Int) -> Unit) : LinearLayout(ui.ctx) {
    private val texts = ArrayList<Paragraph>()
    private var current = -1
    private var playing = false
    private var placed = false
    private var engine: TextToSpeech? = null
    private var ready = false
    private var turn = 0
    private val font = ui.ctx.resources.getFont(R.font.atkinson)
    private val status = ui.text(t("Preparo il testo…"), 14f, ui.p.muted).apply { gravity = Gravity.CENTER }
    private val play = ui.iconButton(R.drawable.ic_play, t("Leggi ad alta voce"), ui.p.onFill) { toggle() }.apply {
        background = ui.touch(ui.p.fill, 28)
        layoutParams = LayoutParams(ui.dp(56), ui.dp(56))
    }

    private val rows = object : BaseAdapter() {
        override fun getCount() = texts.size
        override fun getItem(i: Int) = texts[i]
        override fun getItemId(i: Int) = i.toLong()
        override fun getView(i: Int, old: View?, parent: ViewGroup): View {
            val v = old as? LinearLayout ?: ui.vbox().apply {
                setPadding(ui.dp(20), ui.dp(6), ui.dp(20), ui.dp(6))
                addView(ui.text("", 13f, ui.p.muted, 600).apply { setPadding(ui.dp(10), ui.dp(16), 0, ui.dp(6)) })
                addView(TextView(ui.ctx).apply {
                    typeface = font
                    setPadding(ui.dp(10), ui.dp(8), ui.dp(10), ui.dp(8))
                })
            }
            val t = texts[i]
            (v.getChildAt(0) as TextView).apply {
                val first = i == 0 || texts[i - 1].page != t.page
                visibility = if (first) View.VISIBLE else View.GONE
                text = t("Pagina {0}", t.page + 1)
            }
            (v.getChildAt(1) as TextView).apply {
                text = t.text
                setTextColor(ui.p.text)
                setTextSize(TypedValue.COMPLEX_UNIT_SP, ui.prefs.readerSize.toFloat())
                setLineSpacing(0f, ui.prefs.readerSpacing / 100f)
                background = if (i == current) ui.box(ui.p.tint, 12, ui.p.accent) else null
            }
            return v
        }
    }

    private val list = ListView(ui.ctx).apply {
        divider = null
        adapter = rows
        selector = ui.touch(0, 12)
        // Righe non più lunghe di quanto l'occhio segue comodamente.
        val side = maxOf(0, (resources.displayMetrics.widthPixels - ui.dp(760)) / 2)
        setPadding(side, ui.dp(8), side, ui.dp(24))
        clipToPadding = false
        scrollBarStyle = View.SCROLLBARS_OUTSIDE_OVERLAY
        setOnItemClickListener { _, _, i, _ -> if (playing) speak(i) else mark(i) }
    }

    /** Sta sopra al documento: i tocchi nei punti vuoti non devono arrivargli. */
    @SuppressLint("ClickableViewAccessibility")
    override fun onTouchEvent(e: android.view.MotionEvent) = true

    init {
        orientation = VERTICAL
        setBackgroundColor(ui.p.surface)
        addView(ui.hbox().apply {
            gravity = Gravity.CENTER_VERTICAL
            setPadding(ui.dp(4), ui.dp(4), ui.dp(4), ui.dp(4))
            addView(ui.iconButton(R.drawable.ic_arrow_left, t("Torna al documento")) { onClose() })
            addView(ui.heading(t("Lettura facile"), 18f), LayoutParams(0, WRAP_CONTENT, 1f).apply { marginStart = ui.dp(8) })
            addView(ui.iconButton(R.drawable.ic_minus, t("Testo più piccolo")) { size(-2) })
            addView(ui.iconButton(R.drawable.ic_plus, t("Testo più grande")) { size(2) })
            addView(ui.iconButton(R.drawable.ic_pilcrow, t("Spazio tra le righe")) {
                val steps = listOf(130, 150, 180, 210)
                ui.choose(t("Spazio tra le righe"), listOf(t("Stretto"), t("Normale"), t("Ampio"), t("Molto ampio")), steps.indexOf(ui.prefs.readerSpacing)) {
                    ui.prefs.readerSpacing = steps[it]
                    rows.notifyDataSetChanged()
                }
            })
        })
        add(ui.line())
        addView(list, LayoutParams(MATCH_PARENT, 0, 1f))
        add(ui.line())
        addView(status, LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { topMargin = ui.dp(6) })
        addView(ui.hbox().apply {
            gravity = Gravity.CENTER
            setPadding(ui.dp(8), ui.dp(4), ui.dp(8), ui.dp(10))
            addView(ui.iconButton(R.drawable.ic_skip_back, t("Paragrafo precedente")) { step(-1) })
            addView(play.lp(ui.dp(56), ui.dp(56)) { setMargins(ui.dp(16), 0, ui.dp(16), 0) })
            addView(ui.iconButton(R.drawable.ic_skip_forward, t("Paragrafo successivo")) { step(1) })
            addView(ui.iconButton(R.drawable.ic_gauge, t("Velocità della voce")) {
                val steps = listOf(60, 80, 100, 125, 150, 200)
                ui.choose(t("Velocità della voce"), steps.map { "${it / 100},${"%02d".format(it % 100)}×".replace(",00", "") }, steps.indexOf(ui.prefs.speechRate)) {
                    ui.prefs.speechRate = steps[it]
                    if (playing) speak(current)
                }
            }.lp(ui.dp(48), ui.dp(48)) { marginStart = ui.dp(16) })
        })
    }

    private fun size(by: Int) {
        ui.prefs.readerSize = (ui.prefs.readerSize + by).coerceIn(13, 49)
        rows.notifyDataSetChanged()
    }

    /** Il testo arriva una pagina alla volta, così anche un libro si apre subito. */
    fun append(more: List<Paragraph>, done: Int, total: Int) {
        texts += more.filter { it.text.isNotBlank() }
        rows.notifyDataSetChanged()
        if (!placed) texts.indexOfFirst { it.page >= start }.takeIf { it >= 0 }?.let {
            placed = true
            current = it
            list.setSelection(it)
        }
        if (!playing) status.text = when {
            done < total -> t("Preparo il testo: pagina {0} di {1}", done, total)
            texts.isEmpty() -> t("Qui non c'è testo: forse le pagine sono scansioni. Il riconoscimento del testo c'è in Pergamena per computer.")
            else -> t("Tocca un paragrafo per cominciare da lì")
        }
        if (done == total && !placed && texts.isNotEmpty()) {
            placed = true
            mark(texts.size - 1)
        }
    }

    private fun mark(i: Int) {
        if (i !in texts.indices) return
        current = i
        rows.notifyDataSetChanged()
        if (i <= list.firstVisiblePosition || i >= list.lastVisiblePosition) list.smoothScrollToPositionFromTop(i, ui.dp(72))
        onPage(texts[i].page)
    }

    private fun step(by: Int) {
        val i = (current + by).coerceIn(0, texts.size - 1)
        if (texts.isEmpty()) return
        if (playing) speak(i) else mark(i)
    }

    // ---- voce

    private val audio = ui.ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager
    private val focus = AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN)
        .setAudioAttributes(AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA).setContentType(AudioAttributes.CONTENT_TYPE_SPEECH).build())
        .setOnAudioFocusChangeListener { if (it < 0) pause() }.build()

    private fun toggle() {
        if (playing) return pause()
        if (texts.isEmpty()) return
        val e = engine
        if (e != null && ready) return speak(maxOf(current, 0))
        status.text = t("Preparo la voce…")
        e?.shutdown()
        engine = TextToSpeech(ui.ctx) { s ->
            post {
                ready = s == TextToSpeech.SUCCESS
                if (ready) {
                    engine?.setOnUtteranceProgressListener(progress)
                    speak(maxOf(current, 0))
                } else {
                    status.text = t("Su questo dispositivo manca una voce: si aggiunge in Impostazioni, Accessibilità, Sintesi vocale.")
                }
            }
        }
    }

    private val progress = object : UtteranceProgressListener() {
        override fun onStart(id: String) = Unit
        override fun onDone(id: String) {
            post { if (playing && id == "$turn/fine") if (current + 1 < texts.size) speak(current + 1) else pause() }
        }

        @Deprecated("Serve alle versioni vecchie")
        override fun onError(id: String) {
            post { if (id.startsWith("$turn/")) problem() }
        }

        override fun onError(id: String, code: Int) {
            post { if (id.startsWith("$turn/")) problem() }
        }
    }

    private fun problem() {
        pause()
        status.text = t("La voce si è interrotta. Tocca di nuovo per riprovare.")
    }

    private fun speak(i: Int) {
        val e = engine ?: return
        if (i !in texts.indices) return
        turn++
        mark(i)
        if (!playing) audio.requestAudioFocus(focus)
        playing = true
        button()
        val text = texts[i].text
        val lang = guess(text)
        if (e.setLanguage(lang) < TextToSpeech.LANG_AVAILABLE) e.setLanguage(Locale.getDefault())
        e.setSpeechRate(ui.prefs.speechRate / 100f)
        e.stop()
        val parts = sentences(text, lang)
        parts.forEachIndexed { n, s -> e.speak(s, TextToSpeech.QUEUE_ADD, null, "$turn/" + if (n == parts.size - 1) "fine" else "$n") }
        status.text = t("Leggo la pagina {0}", texts[i].page + 1)
    }

    fun pause() {
        if (!playing) return
        playing = false
        turn++
        engine?.stop()
        audio.abandonAudioFocusRequest(focus)
        button()
        status.text = t("In pausa")
    }

    private fun button() {
        play.setImageResource(if (playing) R.drawable.ic_pause else R.drawable.ic_play)
        play.contentDescription = if (playing) t("Metti in pausa") else t("Leggi ad alta voce")
        keepScreenOn = playing
    }

    fun close() {
        pause()
        engine?.shutdown()
        engine = null
    }

    companion object {
        private val WORDS = mapOf(
            Locale.ITALIAN to setOf("il", "di", "che", "è", "per", "con", "della", "non", "una", "gli", "sono", "del", "alla", "nel"),
            Locale.ENGLISH to setOf("the", "of", "and", "is", "to", "with", "that", "for", "are", "this", "from", "was", "be"),
            Locale.FRENCH to setOf("le", "les", "des", "et", "est", "une", "dans", "pour", "que", "pas", "sur", "du", "au"),
            Locale.GERMAN to setOf("der", "die", "und", "das", "ist", "nicht", "ein", "mit", "zu", "den", "von", "für", "auf"),
            Locale("es") to setOf("el", "los", "las", "y", "es", "una", "para", "que", "por", "con", "del", "se", "como"),
        )

        fun guess(text: String): Locale {
            val w = text.lowercase().split(Regex("[^\\p{L}]+"))
            val best = WORDS.maxByOrNull { (_, s) -> w.count { it in s } }!!
            return if (w.count { it in best.value } < 2) Locale.getDefault() else best.key
        }

        /** Le frasi, spezzate ancora se superano quello che un motore vocale accetta in una volta. */
        fun sentences(text: String, lang: Locale): List<String> {
            val b = BreakIterator.getSentenceInstance(lang).apply { setText(text) }
            val out = ArrayList<String>()
            var a = b.first()
            var e = b.next()
            while (e != BreakIterator.DONE) {
                text.substring(a, e).trim().chunked(1500).filterTo(out) { it.isNotEmpty() }
                a = e
                e = b.next()
            }
            return out.ifEmpty { listOf(text) }
        }
    }
}
