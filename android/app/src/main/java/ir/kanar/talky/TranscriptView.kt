package ir.kanar.talky

import android.content.Context
import android.graphics.Color
import android.text.SpannableStringBuilder
import android.text.Spanned
import android.text.TextPaint
import android.text.style.BackgroundColorSpan
import android.text.style.CharacterStyle
import android.util.AttributeSet
import android.view.MotionEvent
import android.widget.TextView

/**
 * The transcript as one TextView of words: every word is a span that plays the recording from its start to its end
 * when tapped. Rendering is incremental: committed words are appended to the text as they arrive (their spans are
 * kept), the partial text at the end is replaced with each `partial` event, and only a rewrite (a language switch,
 * the final pass's `replace`) rebuilds the text. Taps are resolved here rather than with a movement method, so the
 * transcript still scrolls with a drag that starts on a word.
 */
class TranscriptView @JvmOverloads constructor(context: Context, attrs: AttributeSet? = null) : TextView(context, attrs) {
    /** Called when a word is tapped, with the word's start and end in the recording (seconds). */
    var onWordClick: ((start: Double, end: Double) -> Unit)? = null

    /** A word's span: where in the recording it is, and whether it is still partial. */
    private inner class WordSpan(val start: Double, val end: Double, val partial: Boolean) : CharacterStyle() {
        override fun updateDrawState(tp: TextPaint) {
            if (partial) tp.color = partialColor
        }
    }

    private val builder = SpannableStringBuilder()

    /** The committed words in the text. */
    private var rendered = ArrayList<Word>()
    private var partialStart = -1
    private var afterBreak = true
    private var highlight: BackgroundColorSpan? = null
    private var highlightRange: IntArray? = null
    private val committedColor = currentTextColor
    private val partialColor: Int
    private val highlightColor: Int

    init {
        val c = committedColor
        partialColor = Color.argb(150, Color.red(c), Color.green(c), Color.blue(c))
        highlightColor = Color.argb(90, 64, 120, 255)
        text = builder
        setTextIsSelectable(false)
        isClickable = false
    }

    /** Shows the model's words; only what changed is edited into the text when the committed words grew. */
    fun setWords(committed: List<Word>, partial: List<Word>) {
        // the words rendered so far are the start of the new list: append; anything else: rebuild
        fun same(i: Int) = rendered[i].text == committed[i].text && rendered[i].start == committed[i].start && rendered[i].end == committed[i].end
        val grown = rendered.size <= committed.size && rendered.indices.all { same(it) }
        if (!grown) {
            rebuild(committed, partial)
            return
        }
        if (partialStart >= 0) builder.delete(partialStart, builder.length)
        partialStart = -1
        var i = rendered.size
        while (i < committed.size) {
            append(committed[i], false)
            rendered.add(committed[i])
            i++
        }
        appendPartial(partial)
        text = builder
    }

    fun clear() {
        builder.clear()
        rendered = ArrayList()
        partialStart = -1
        afterBreak = true
        highlight = null
        highlightRange = null
        text = builder
    }

    private fun rebuild(committed: List<Word>, partial: List<Word>) {
        builder.clear()
        rendered = ArrayList()
        partialStart = -1
        afterBreak = true
        highlight = null
        highlightRange = null
        for (w in committed) {
            append(w, false)
            rendered.add(w)
        }
        appendPartial(partial)
        text = builder
    }

    private fun appendPartial(partial: List<Word>) {
        partialStart = builder.length
        for (w in partial) append(w, true)
    }

    private fun append(w: Word, partial: Boolean) {
        if (w.text == "\n" || w.text == "\n\n") {
            builder.append(w.text)
            afterBreak = true
            return
        }
        if (builder.isNotEmpty() && !afterBreak && !w.join) builder.append(' ')
        val start = builder.length
        builder.append(w.text)
        builder.setSpan(WordSpan(w.start, w.end, partial), start, builder.length, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        afterBreak = false
    }

    /** Highlights the word spoken right now. */
    fun highlight(start: Double, end: Double) {
        clearHighlight()
        val span = wordSpan(start, end) ?: return
        val s = builder.getSpanStart(span)
        val e = builder.getSpanEnd(span)
        val bg = BackgroundColorSpan(highlightColor)
        builder.setSpan(bg, s, e, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE)
        highlight = bg
        highlightRange = intArrayOf(s, e)
    }

    fun clearHighlight() {
        val bg = highlight ?: return
        builder.removeSpan(bg)
        highlight = null
        highlightRange = null
    }

    private fun wordSpan(start: Double, end: Double): WordSpan? {
        for (span in builder.getSpans(0, builder.length, WordSpan::class.java)) {
            if (span.start == start && span.end == end) return span
        }
        return null
    }

    override fun onTouchEvent(event: MotionEvent): Boolean {
        if (event.actionMasked == MotionEvent.ACTION_DOWN) return true
        if (event.actionMasked == MotionEvent.ACTION_UP) {
            val layout = layout
            if (layout != null) {
                val x = event.x - totalPaddingLeft + scrollX
                val y = event.y - totalPaddingTop + scrollY
                val offset = layout.getOffsetForHorizontal(layout.getLineForVertical(y.toInt()), x)
                val span = builder.getSpans(0, builder.length, WordSpan::class.java).firstOrNull { offset >= builder.getSpanStart(it) && offset < builder.getSpanEnd(it) }
                if (span != null) {
                    onWordClick?.invoke(span.start, span.end)
                    return true
                }
            }
        }
        return super.onTouchEvent(event)
    }
}
