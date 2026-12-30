package ir.kanar.talky

import org.json.JSONArray
import org.json.JSONObject

/** A word as the engine gave it: its text, the time it starts and ends in the recording, whether it is written without a space before it. */
class Word(val text: String, val start: Double, val end: Double, val join: Boolean)

/**
 * The transcript model, built only from the engine's events exactly as the web and desktop apps fold them: `commit`
 * words are appended and never change, a `partial` replaces the previous partial, a `replace` rewrites everything.
 */
class Transcript {
    val committed = ArrayList<Word>()

    /** The words that are not final yet; shown after the committed ones. */
    var partial: List<Word> = emptyList()
        private set

    fun clear() {
        committed.clear()
        partial = emptyList()
    }

    /** Folds an events array; `reset` first (a language switch replays the recording in the new language). */
    fun fold(events: JSONArray, reset: Boolean) {
        if (reset) clear()
        for (i in 0 until events.length()) {
            val e = events.getJSONObject(i)
            when (e.getString("type")) {
                "commit" -> committed.addAll(words(e.getJSONArray("words")))
                "replace" -> {
                    committed.clear()
                    committed.addAll(words(e.getJSONArray("words")))
                    partial = emptyList()
                }
                "partial" -> partial = words(e.getJSONArray("open")) + words(e.getJSONArray("tail"))
                // "eou": the sentence ends here — nothing to store
            }
        }
    }

    /** Every word in order: the final ones, then the partial ones. */
    val all: List<Word> get() = if (partial.isEmpty()) committed else committed + partial

    /** The final text: a space before each word unless it is joined or follows a line break. */
    fun text(): String = wordsText(committed)

    companion object {
        fun words(array: JSONArray): List<Word> = (0 until array.length()).map { i ->
            val w = array.getJSONObject(i)
            Word(w.getString("text"), w.getDouble("start"), w.getDouble("end"), w.optBoolean("join", false))
        }

        /** The web app's `plain`: tinypar's `"\n"` / `"\n\n"` words are line breaks. */
        fun wordsText(words: List<Word>): String {
            val out = StringBuilder()
            var first = true
            for (w in words) {
                if (w.text == "\n" || w.text == "\n\n") {
                    out.append(w.text)
                    first = true
                    continue
                }
                if (!first && !w.join) out.append(' ')
                out.append(w.text)
                first = false
            }
            return out.toString()
        }

        /** A single event of the given type, as the final pass answers one. */
        fun replaceEvent(wordsJson: String): JSONArray = JSONArray().put(JSONObject().put("type", "replace").put("words", JSONArray(wordsJson)))
    }
}
