package ir.kanar.talky

import android.content.Context
import org.json.JSONObject

/**
 * The model manifest (`assets/models.json`, a copy of `desktop/models.json`): the packs, their languages, the official
 * download sources and the pinned sha256 values. The same rules as the desktop's `manifest.rs`.
 */
class ModelManifest(json: String) {
    /** A recognizer pack: one `.tzf` file and the languages it serves. */
    class Pack(val file: String, val fa: String, val en: String, val langs: List<String>, val mb: Double)

    /** A file every engine needs (`tinylid.bin`, `silero_vad.onnx`, `tinypar.tpar`). */
    class Aux(val name: String, val mb: Double)

    val packs: List<Pack>
    /** The shared files, in download order. */
    val aux: List<Aux>
    /** sha256 of the files that were verified against the official source. */
    val knownSha256: Map<String, String>
    /** tinylid language -> index into [packs]. */
    val modelOf: Map<String, Int>
    val hf: String
    val gh: String
    /** tinylid language -> the code its pack spells it with. */
    val codes: Map<String, String>
    /** language code (base) -> the language's name in itself. */
    val names: Map<String, String>

    init {
        val root = JSONObject(json)
        val models = root.getJSONArray("models")
        packs = (0 until models.length()).map { i ->
            val p = models.getJSONObject(i)
            val langs = p.getJSONArray("langs")
            Pack(p.getString("file"), p.getString("fa"), p.getString("en"), (0 until langs.length()).map(langs::getString), p.getDouble("mb"))
        }
        val a = root.getJSONObject("aux")
        aux = a.keys().asSequence().map { Aux(it, a.getDouble(it)) }.toList()
        knownSha256 = stringMap(root.getJSONObject("known_sha256"))
        modelOf = root.getJSONObject("model_of").let { o -> o.keys().asSequence().associateWith(o::getInt) }
        val src = root.getJSONObject("src")
        hf = src.getString("hf")
        gh = src.getString("gh")
        codes = stringMap(root.getJSONObject("codes"))
        names = stringMap(root.getJSONObject("names"))
    }

    /** The pack recognising a tinylid language, if any. */
    fun packOfLang(lang: String): Int? = modelOf[lang]

    /** A language's name in itself (`fa` -> "فارسی"), or its code when the manifest has no name. */
    fun langName(code: String): String = names[code.substringBefore('-')] ?: code

    /** The pack's title in the interface language. */
    fun packName(pack: Int, fa: Boolean): String = if (fa) packs[pack].fa else packs[pack].en

    /**
     * The code a session on `pack` must be given for tinylid language `lang` (the desktop's `code()`): the alias when
     * one exists, the language itself when the pack lists it, else the pack's first variant of it.
     */
    fun code(pack: Int, lang: String): String {
        val p = packs[pack]
        val l = codes[lang] ?: lang
        if (l in p.langs) return l
        return p.langs.firstOrNull { sameBase(it, l) } ?: l
    }

    /** The files to download for a pack: the shared ones, then the pack. */
    fun filesFor(pack: Int): List<String> = aux.map { it.name } + packs[pack].file

    /** The total size of a pack's download in MB (the shared files included when they are not stored). */
    fun mbFor(pack: Int, stored: (String) -> Boolean): Double =
        filesFor(pack).filterNot(stored).sumOf { name -> aux.firstOrNull { it.name == name }?.mb ?: packs[pack].mb }

    /** Every language the packs cover, in the manifest's order: the language selector's list after "auto". */
    val languages: List<String> get() = modelOf.keys.toList()

    private fun sameBase(a: String, b: String): Boolean = a.substringBefore('-').equals(b.substringBefore('-'), ignoreCase = true)

    private fun stringMap(o: JSONObject): Map<String, String> = o.keys().asSequence().associateWith(o::getString)

    companion object {
        fun load(context: Context): ModelManifest = ModelManifest(context.assets.open("models.json").bufferedReader().use { it.readText() })
    }
}
