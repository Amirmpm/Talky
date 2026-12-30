package ir.kanar.talky

import android.content.Context
import java.io.File
import java.io.FileOutputStream
import java.io.IOException
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap
import java.util.zip.GZIPInputStream
import javax.net.ssl.HttpsURLConnection

/**
 * Model files in `filesDir/models`: validated before they are ever used, downloaded from the official TinyASR sources
 * (Hugging Face, then the GitHub Pages mirror — the same files and the same sha256 pins as the web and desktop apps).
 * A download is decompressed, magic-checked and sha256-verified BEFORE it replaces anything on disk; a partial
 * download goes to `<file>.part` and is resumed with HTTP Range. The port of the desktop's `models.rs`.
 */
class ModelStore(private val context: Context, private val manifest: ModelManifest) {
    /** `onProgress(name, bytes, total)`: `bytes` of `name` received so far; `total` 0 when unknown. */
    fun interface Progress {
        fun onProgress(name: String, bytes: Long, total: Long)
    }

    /** Set by the UI to cancel the download in progress: it stops with an IOException "cancelled". */
    @Volatile
    var cancelled = false

    /** The files that verified, with the length they verified at (a file is hashed once per length). */
    private val verified = ConcurrentHashMap<String, Long>()

    val dir: File get() = File(context.filesDir, "models")

    fun pathOf(name: String): File = File(dir, name)

    fun storedSize(name: String): Long = pathOf(name).length()

    /** Is the file stored and valid? A bad file is reported as not stored, and never used. */
    fun stored(name: String): Boolean = verify(pathOf(name), name) != null

    /** The sha256 of a valid stored file, or null when it is missing or bad. */
    fun verify(file: File, name: String): String? {
        if (!file.isFile) return null
        val length = file.length()
        if (length < minBytes(name)) return null
        if (verified[name] == length) return "verified"
        val bytes = file.readBytes()
        if (!magicOk(name, bytes)) return null
        val sha = sha256Hex(bytes)
        val pin = manifest.knownSha256[name]
        if (pin != null && !pin.equals(sha, ignoreCase = true)) return null
        verified[name] = length
        return sha
    }

    /** Downloads the files of `pack` that are not stored, the shared ones first. */
    @Throws(IOException::class)
    fun ensurePack(pack: Int, progress: Progress?) {
        for (name in manifest.filesFor(pack)) {
            if (stored(name)) continue
            download(name, progress)
        }
    }

    /**
     * Downloads `name` from the official sources in order, validates the decompressed content and stores it
     * atomically. A partial download is resumed when the server supports ranges.
     */
    @Throws(IOException::class)
    fun download(name: String, progress: Progress? = null) {
        checkCancelled()
        if (!dir.isDirectory && !dir.mkdirs()) throw IOException("$name: cannot create the models directory")
        val part = File(dir, "$name.part")
        val errors = ArrayList<String>()
        for (base in listOf(manifest.hf, manifest.gh)) {
            checkCancelled()
            val url = base + name + ".gz"
            var conn: HttpsURLConnection? = null
            try {
                var got = if (part.isFile) part.length() else 0L
                conn = open(url, got)
                val status = conn.responseCode
                if (status != 200 && status != 206) throw IOException("HTTP $status")
                if (got > 0 && status != 206) got = 0L // the server ignored the range: start over
                val total = if (status == 206) got + conn.contentLengthLong else conn.contentLengthLong
                var bytes = got
                progress?.onProgress(name, bytes, total)
                FileOutputStream(part, got > 0).use { out ->
                    val input = conn.inputStream
                    val buf = ByteArray(256 * 1024)
                    while (true) {
                        checkCancelled()
                        val n = input.read(buf)
                        if (n < 0) break
                        out.write(buf, 0, n)
                        bytes += n
                        progress?.onProgress(name, bytes, maxOf(total, bytes))
                    }
                    out.flush()
                    out.fd.sync()
                }
            } catch (e: IOException) {
                conn?.disconnect()
                if (cancelled) throw IOException("cancelled", e)
                errors.add("${host(base)}: ${e.message}")
                continue // the partial file stays, for a resume from the next source
            }
            conn.disconnect()
            try {
                decodeAndStore(name, part.readBytes(), part)
                return
            } catch (e: IOException) {
                part.delete()
                errors.add(e.message ?: e.toString())
            }
        }
        throw IOException("$name: ${errors.joinToString("; ")}")
    }

    private fun open(url: String, got: Long): HttpsURLConnection {
        val conn = URL(url).openConnection() as HttpsURLConnection
        conn.connectTimeout = 20_000
        conn.readTimeout = 30_000
        conn.setRequestProperty("User-Agent", "talky-android/3.0")
        if (got > 0) conn.setRequestProperty("Range", "bytes=$got-")
        return conn
    }

    /** Decompresses gzip when the bytes are gzip (the sources store `.gz` files; a host may also have decoded them),
     * validates and moves the result into place. */
    @Throws(IOException::class)
    private fun decodeAndStore(name: String, raw: ByteArray, part: File) {
        val data = if (raw.size > 2 && raw[0] == 0x1f.toByte() && raw[1] == 0x8b.toByte()) {
            GZIPInputStream(raw.inputStream()).use { it.readBytes() }
        } else {
            raw
        }
        if (data.size.toLong() < minBytes(name)) throw IOException("$name: download too small (${data.size} bytes)")
        if (!magicOk(name, data)) throw IOException("$name: the download is not a model file")
        val sha = sha256Hex(data)
        val pin = manifest.knownSha256[name]
        if (pin != null && !pin.equals(sha, ignoreCase = true)) throw IOException("$name: sha256 mismatch (expected $pin, got $sha)")
        val dst = pathOf(name)
        val tmp = File(dir, "$name.tmp")
        tmp.writeBytes(data)
        if (!tmp.renameTo(dst)) {
            tmp.delete()
            throw IOException("$name: cannot store the file")
        }
        part.delete()
        verified[name] = dst.length()
    }

    fun remove(name: String) {
        for (suffix in listOf("", ".part", ".tmp")) File(dir, name + suffix).delete()
        verified.remove(name)
    }

    fun removeAll() {
        (manifest.aux.map { it.name } + manifest.packs.map { it.file }).forEach(::remove)
    }

    private fun checkCancelled() {
        if (cancelled) throw IOException("cancelled")
    }

    private fun host(url: String): String = url.removePrefix("https://").substringBefore('/')

    companion object {
        private const val MIN_BYTES = 1L shl 20

        /** The web app's `magicOk`: an HTML/JSON page (a misconfigured host answering 200 for a missing file) and
         * truncated files are rejected before any hash is computed. */
        fun magicOk(name: String, bytes: ByteArray): Boolean {
            if (bytes.size < 8) return false
            val head = String(bytes, 0, 8, Charsets.ISO_8859_1)
            if (head.startsWith("<") || head.startsWith("{")) return false
            fun at(i: Int): Int = bytes[i].toInt() and 0xff
            return when {
                name.endsWith(".tzf") -> at(0) == 'T'.code && at(1) == 'Z'.code && at(2) == 'F'.code && at(3) in '1'.code..'7'.code
                name.endsWith(".bin") -> head.startsWith("TLID")
                name.endsWith(".tpar") -> head.startsWith("TPAR")
                name.endsWith(".onnx") -> at(0) == 0x08
                else -> true
            }
        }

        fun minBytes(name: String): Long = if (name.endsWith(".tzf")) MIN_BYTES else 64L * 1024

        fun sha256Hex(bytes: ByteArray): String {
            val d = MessageDigest.getInstance("SHA-256").digest(bytes)
            val sb = StringBuilder(d.size * 2)
            for (b in d) sb.append(String.format("%02x", b.toInt() and 0xff))
            return sb.toString()
        }
    }
}
