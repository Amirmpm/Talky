package ir.kanar.talky

import android.content.Context

/** The app's settings (SharedPreferences "talky"): the language, the final pass, keeping recordings. */
class Settings(context: Context) {
    private val prefs = context.getSharedPreferences("talky", Context.MODE_PRIVATE)

    /** "auto" (tinylid decides) or a language code of a pack ("fa", "en", "ru", ...). */
    var lang: String
        get() = prefs.getString("lang", "auto") ?: "auto"
        set(value) = prefs.edit().putString("lang", value).apply()

    val isAuto: Boolean get() = lang == "auto" || lang.isEmpty()

    /** The beam-4 full-context pass over the whole recording at stop, replacing the live text (slower, more exact). */
    var finalPass: Boolean
        get() = prefs.getBoolean("final_pass", false)
        set(value) = prefs.edit().putBoolean("final_pass", value).apply()

    /** Keep every recording's audio; off: only the latest one stays (for tapping words to hear them). */
    var keepAudio: Boolean
        get() = prefs.getBoolean("keep_audio", true)
        set(value) = prefs.edit().putBoolean("keep_audio", value).apply()

    /** The language auto-detection settled on last time: the start of the next auto recording. */
    var lastLang: String
        get() = prefs.getString("last_lang", "en") ?: "en"
        set(value) = prefs.edit().putString("last_lang", value).apply()
}
