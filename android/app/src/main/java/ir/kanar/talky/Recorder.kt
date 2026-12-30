package ir.kanar.talky

import android.util.Log
import org.json.JSONArray
import java.io.File
import java.io.IOException

/**
 * Microphone capture -> streaming recognition, the desktop app's pipeline (`desktop/src-tauri/src/recorder.rs`):
 * AudioRecord at the device's rate, the engine's streaming resampler to 16 kHz mono, pushes of 0.32 s (5120 samples)
 * to the session, the events to the UI, the web app's language auto-detection schedule (a sure answer in another
 * language replays the recording in that language's pack), and the optional beam-4 final pass. One dedicated thread.
 */
class Recorder(
    private val manifest: ModelManifest,
    private val store: ModelStore,
    private val settings: Settings,
    private val recordingsDir: File,
    private val listener: Listener,
) {
    /** What the recorder tells the UI, on the recorder thread (the UI posts to its own thread). */
    interface Listener {
        /** A model download's progress (`total` 0 when unknown). */
        fun onDownload(name: String, bytes: Long, total: Long)

        /** The status line: the state, and the language / its probability / a detail when there is one. */
        fun onStatus(state: State, lang: String? = null, p: Float? = null, detail: String? = null)

        /** Engine events to fold into the transcript; `reset` when they rewrite it (a language switch). */
        fun onEvents(events: JSONArray, reset: Boolean, lang: String)

        /** Something went wrong that does not change the text (the final pass failed, the recording could not be saved). */
        fun onWarning(message: String)

        /** The recording ended: its text, the language it was recognised in, the WAV file (what words are played
         * from), its length in seconds, and whether the result may be imperfect (audio was dropped, or the
         * language was switched mid-recording). */
        fun onStopped(text: String, lang: String, wav: File?, seconds: Double, imperfect: Boolean)

        /** The recording could not start, or ended before anything was recognised. */
        fun onError(message: String)
    }

    enum class State { LOADING, RECORDING, DETECTED, SWITCHING, UNMODELLED, FINALIZING }

    /** tinylid's answer about some speech: the likeliest of the candidates and its probability (0..1). */
    class Verdict(val lang: String, val p: Float) {
        /** The web app's `sure`: at least `minP`, and a language (never "other"). */
        fun sure(minP: Float): Boolean = p >= minP && lang != "other"
    }

    @Volatile
    private var stopRequested = false

    @Volatile
    private var thread: Thread? = null

    /** The engine of the models directory: made once the files exist, kept for the app's lifetime. */
    private var engine = 0L

    val isRunning: Boolean get() = thread?.isAlive == true

    @Synchronized
    private fun engine(): Long {
        if (engine == 0L) engine = TalkyNative.nativeCreate(store.dir.absolutePath)
        return engine
    }

    /** Drops the engine (when no recording runs; the next one makes it again). */
    @Synchronized
    fun release() {
        if (engine != 0L && !isRunning) {
            TalkyNative.nativeClose(engine)
            engine = 0L
        }
    }

    /** Starts a recording; `requested` is "auto" or a language code (null: the setting). */
    fun start(requested: String? = null): Boolean {
        if (isRunning) return false
        val lang = requested ?: settings.lang
        stopRequested = false
        thread = Thread({ run(lang) }, "talky-recorder").also { it.start() }
        return true
    }

    /** Ends the recording: the audio captured so far is finished (the final pass included). */
    fun stop() {
        stopRequested = true
    }

    private fun run(requested: String) {
        var capture: AudioCapture? = null
        var session = 0L
        var resampler = 0L
        try {
            val m = manifest
            val auto = requested == "auto" || requested.isEmpty()
            val startLang = if (auto) (settings.lastLang.takeIf { m.packOfLang(it) != null } ?: "en") else requested
            var pack = m.packOfLang(startLang) ?: throw IOException("no model pack for language $startLang")
            listener.onStatus(State.LOADING, startLang)
            store.cancelled = false
            store.ensurePack(pack) { name, bytes, total -> listener.onDownload(name, bytes, total) }
            val eng = engine()
            TalkyNative.nativeSetThreads(eng, minOf(4, Runtime.getRuntime().availableProcessors().coerceAtLeast(1)))
            var modelId = loadPack(eng, pack)
            var lang = startLang
            var code = m.code(pack, lang)

            capture = AudioCapture.open() ?: throw IOException("No microphone is available")
            capture.start()
            session = TalkyNative.nativeSessionStart(eng, modelId, code, 1)
            resampler = TalkyNative.nativeResampleCreate(capture.rate, capture.channels)
            val micNote = if (capture.rate == RATE) "" else " (${capture.rate} Hz)"
            listener.onStatus(State.RECORDING, lang, detail = micNote)

            val pcm = FloatBuffer()
            val mirror = Transcript()
            var pushed = 0
            var step = 0
            var confirmed = !auto
            var askedAt = -1 // the recording's size when the current step last asked (at most one ask per second of new audio)
            var switched = false
            val candidates = if (auto) TalkyNative.nativeLidLanguages(eng) else emptyArray()

            /** The session's events of a push, folded into the mirror and sent to the UI. */
            fun emit(json: String, reset: Boolean) {
                val events = JSONArray(json)
                mirror.fold(events, reset)
                listener.onEvents(events, reset, lang)
            }

            /** The web app's `switchTo`: a session in the new language replays the whole recording; its events rewrite the transcript. */
            fun switch(target: String): JSONArray {
                val p = m.packOfLang(target) ?: throw IOException("no model pack for language $target")
                store.ensurePack(p) { name, bytes, total -> listener.onDownload(name, bytes, total) }
                val newModel = loadPack(eng, p)
                val newCode = m.code(p, target)
                val fresh = TalkyNative.nativeSessionStart(eng, newModel, newCode, 1)
                TalkyNative.nativeSessionClose(session)
                session = fresh
                modelId = newModel
                pack = p
                lang = target
                code = newCode
                val events = JSONArray()
                var at = 0
                while (pcm.size - at >= PUSH) {
                    concat(events, JSONArray(TalkyNative.nativeSessionPush(session, pcm.slice(at, PUSH))))
                    at += PUSH
                }
                return events
            }

            // ---- capture loop: resample, accumulate, push 0.32 s chunks, ask tinylid on the schedule ----
            while (true) {
                val chunk = if (stopRequested) capture.poll(0) else capture.poll(40)
                if (chunk == null) {
                    if (stopRequested || !capture.isAlive) break
                    continue
                }
                val floats = FloatArray(chunk.size) { chunk[it] / 32768f }
                val out = TalkyNative.nativeResampleProcess(resampler, floats) ?: throw IOException("resampler: no output")
                pcm.add(out)
                while (pcm.size - pushed >= PUSH) {
                    emit(TalkyNative.nativeSessionPush(session, pcm.slice(pushed, PUSH)) ?: throw IOException("session: no events"), false)
                    pushed += PUSH
                }
                if (auto && step < LID_AT.size) {
                    val (sec, minP) = LID_AT[step]
                    if (pcm.size >= sec * RATE && pcm.size - askedAt >= RATE) {
                        askedAt = pcm.size
                        val speech = TalkyNative.nativeSpeechOnly(pcm.array()) ?: FloatArray(0)
                        val v = ask(eng, speech, sec, candidates)
                        // the web app's autoStep: the step moves on once the ask could be made, sure or not
                        if (v != null) {
                            step++
                            if (v.sure(minP)) {
                                if (m.packOfLang(v.lang) == null) {
                                    listener.onStatus(State.UNMODELLED, v.lang, v.p, lang)
                                } else if (v.lang == lang) {
                                    confirmed = true
                                    settings.lastLang = lang
                                    listener.onStatus(State.DETECTED, lang, v.p)
                                } else if (!confirmed || v.p >= 0.8f) {
                                    confirmed = true
                                    settings.lastLang = v.lang
                                    listener.onStatus(State.SWITCHING, v.lang, v.p)
                                    val events = switch(v.lang)
                                    pushed = pcm.size
                                    switched = true
                                    mirror.fold(events, true)
                                    listener.onEvents(events, true, lang)
                                }
                                listener.onStatus(State.RECORDING, lang)
                            }
                        }
                    }
                }
            }

            // ---- stop: the microphone first, then the end of the audio ----
            val micError = capture.error
            val dropped = capture.dropped
            capture.close()
            val resampled = pcm.size
            TalkyNative.nativeResampleFlush(resampler)?.let { pcm.add(it) }
            var fin = JSONArray()
            while (pcm.size - pushed >= PUSH) {
                concat(fin, JSONArray(TalkyNative.nativeSessionPush(session, pcm.slice(pushed, PUSH))))
                pushed += PUSH
            }
            if (pcm.size > pushed) concat(fin, JSONArray(TalkyNative.nativeSessionPush(session, pcm.slice(pushed, pcm.size - pushed))))
            concat(fin, JSONArray(TalkyNative.nativeSessionFinish(session)))

            // ---- final language check (auto): a sure verdict switches, else the likeliest language moves the text ----
            if (auto && !confirmed && !pcm.isEmpty) {
                val speech = TalkyNative.nativeSpeechOnly(pcm.array()) ?: FloatArray(0)
                val sec = speech.size / RATE
                if (sec in 1..30) {
                    val v = ask(eng, speech, sec, candidates)
                    val target = when {
                        v == null -> null
                        v.sure(0.6f) -> v.lang
                        v.p >= LID_MOVE -> v.lang
                        else -> null
                    }
                    if (target != null && target != lang && m.packOfLang(target) != null) {
                        fin = switch(target)
                    }
                }
            }

            // ---- optional final pass (beam 4): the full-context decode replaces the live text ----
            val finalPass = settings.finalPass
            if (finalPass && !pcm.isEmpty) {
                listener.onStatus(State.FINALIZING, lang)
                try {
                    val words = TalkyNative.nativeTranscribe(eng, modelId, code, 4, pcm.array()) ?: throw IOException("no words")
                    fin = Transcript.replaceEvent(words)
                } catch (e: RuntimeException) {
                    listener.onWarning("final pass: ${e.message}")
                }
            }
            mirror.fold(fin, false)
            listener.onEvents(fin, false, lang)

            // ---- the recording as a WAV (what words are played from) ----
            var wav: File? = null
            if (!pcm.isEmpty) {
                try {
                    wav = writeWav(pcm.array())
                } catch (e: Exception) {
                    listener.onWarning("cannot save the recording: ${e.message}")
                }
            }
            val seconds = pcm.size / RATE.toDouble()
            val imperfect = dropped > 0 || switched || micError != null
            Log.i(TAG, "recording: ${seconds}s audio ($dropped dropped, resampled $resampled), lang $lang, ${mirror.committed.size} words${if (micError != null) ", $micError" else ""}")
            listener.onStopped(mirror.text(), lang, wav, seconds, imperfect)
        } catch (e: Exception) {
            Log.e(TAG, "recording failed", e)
            listener.onError(e.message ?: e.toString())
        } finally {
            if (session != 0L) TalkyNative.nativeSessionClose(session)
            if (resampler != 0L) TalkyNative.nativeResampleFree(resampler)
            capture?.close()
        }
    }

    /** Loads the pack into the engine (its files must be stored); the pack that is loaded answers its id again. */
    private fun loadPack(engine: Long, pack: Int): Int =
        TalkyNative.nativeLoadModel(engine, store.pathOf(manifest.packs[pack].file).absolutePath)

    /** The web app's `verdict`: the first `sec` seconds of `speech` to tinylid; null when there is less than that
     * (nothing was asked), else the likeliest of the candidates with its probability. */
    private fun ask(engine: Long, speech: FloatArray, sec: Int, candidates: Array<String>): Verdict? {
        if (speech.size < sec * RATE) return null
        val answer = TalkyNative.nativeLidDetect(engine, speech.copyOfRange(0, sec * RATE), candidates) ?: return null
        val bar = answer.indexOf('|')
        if (bar <= 0) return null
        return Verdict(answer.substring(0, bar), answer.substring(bar + 1).toFloat())
    }

    /** Writes the recording into the recordings directory; without "keep audio" it is the only one kept. */
    private fun writeWav(pcm: FloatArray): File {
        if (!recordingsDir.isDirectory && !recordingsDir.mkdirs()) throw IOException("cannot create the recordings directory")
        val keep = settings.keepAudio
        if (!keep) recordingsDir.listFiles()?.filter { it.isFile && it.name.endsWith(".wav") }?.forEach { it.delete() }
        val file = File(recordingsDir, "${System.currentTimeMillis()}.wav")
        TalkyNative.nativeWavWrite(file.absolutePath, pcm)
        return file
    }

    /** A growable float array: the recording's 16 kHz audio. */
    private class FloatBuffer {
        var data = FloatArray(1 shl 16)
            private set
        var size = 0
            private set

        val isEmpty: Boolean get() = size == 0

        fun add(x: FloatArray) {
            if (size + x.size > data.size) data = data.copyOf(maxOf(data.size * 2, size + x.size))
            System.arraycopy(x, 0, data, size, x.size)
            size += x.size
        }

        fun slice(at: Int, n: Int): FloatArray = data.copyOfRange(at, at + n)

        fun array(): FloatArray = data.copyOf(size)
    }

    companion object {
        private const val TAG = "TalkyRecorder"

        /** Samples of 16 kHz audio per second. */
        const val RATE = 16000

        /** Samples per session push (0.32 s): the web app's and the desktop app's chunk. */
        const val PUSH = 5120

        /** (seconds of speech, minimum probability): the web app's `LID_AT`. */
        val LID_AT: Array<Pair<Int, Float>> = arrayOf(1 to 0.85f, 2 to 0.75f, 5 to 0.6f, 10 to 0.6f, 20 to 0.6f)

        /** At the end of a recording that auto-detection never settled, the likeliest language moves the text to its pack when its probability is at least this. */
        const val LID_MOVE = 0.4f

        fun concat(target: JSONArray, source: JSONArray) {
            for (i in 0 until source.length()) target.put(source.get(i))
        }
    }
}
