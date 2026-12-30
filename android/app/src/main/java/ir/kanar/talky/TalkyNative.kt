package ir.kanar.talky

/**
 * The native engine: `libtalky_jni.so`, built from `core/talky-jni` (the talky-core of the desktop and web apps behind
 * a small JNI API). Each function here is one `external` function of that library; the documentation of the Rust side
 * (`core/talky-jni/src/lib.rs`) is the reference.
 *
 * - Handles (`Long`) are opaque: an engine, a session or a resampler, valid until it is closed; closing twice is a
 *   no-op.
 * - Audio is a `FloatArray` of samples in [-1, 1]; 16 kHz mono unless the function says otherwise.
 * - JSON strings are the web worker's: events `[{"type":"commit","words":[...]},{"type":"partial",...},{"type":"eou",...}]`
 *   and words `{"text":"Hello,","start":0.52,"end":0.90}` (plus `"join":true` when written without a space before).
 * - A failure throws: `IllegalArgumentException` (a bad argument or an unknown handle), `IllegalStateException` (a
 *   missing or bad model file, a language the pack lacks, i/o) or `RuntimeException` (an internal error).
 * - Everything runs on the calling thread; the app calls these from its recorder thread.
 */
object TalkyNative {
    init {
        System.loadLibrary("talky_jni")
    }

    /** What is loaded: the bridge, the core's ABI version, the engine version. */
    external fun nativeVersion(): String

    /** The engine of a models directory (`tinylid.bin`, `silero_vad.onnx`, `tinypar.tpar`, the `.tzf` packs). */
    external fun nativeCreate(modelsDir: String): Long

    /** Drops the engine (a no-op when closed before). */
    external fun nativeClose(engine: Long)

    /** Threads for the engine's bigger steps (1: everything on the calling thread). */
    external fun nativeSetThreads(engine: Long, threads: Int)

    /** The language codes tinylid can tell apart (the candidates of auto-detection). */
    external fun nativeLidLanguages(engine: Long): Array<String>

    /** Loads the recognizer pack at `path` (the other packs are unloaded) and answers its model id. */
    external fun nativeLoadModel(engine: Long, path: String): Int

    external fun nativeUnloadModel(engine: Long, modelId: Int)

    /**
     * Which of `candidates` is spoken in `pcm` (16 kHz mono), as `"lang|p"` when tinylid is sure (probability at least
     * `minP`), else null.
     */
    external fun nativeLidDetectSure(engine: Long, pcm: FloatArray, candidates: Array<String>, minP: Float): String?

    /** Which of `candidates` is spoken in `pcm` (16 kHz mono), as `"lang|p"` whatever the probability (also `other`),
     * else null when there is no speech or tinylid knows none of the candidates. */
    external fun nativeLidDetect(engine: Long, pcm: FloatArray, candidates: Array<String>): String?

    /** The words of a whole recording (16 kHz mono) as the words' JSON array: the final pass (`beam` 4). */
    external fun nativeTranscribe(engine: Long, modelId: Int, lang: String, beam: Int, pcm: FloatArray): String?

    /** A live session on the pack `modelId` in `lang` (one of the pack's codes), with the re-decodes' beam width (1: greedy). */
    external fun nativeSessionStart(engine: Long, modelId: Int, lang: String, beam: Int): Long

    /** Feeds audio (5120 samples = 0.32 s is the app's chunk) and answers the events' JSON array. */
    external fun nativeSessionPush(session: Long, pcm: FloatArray): String?

    /** End of audio: the last events' JSON array, everything final. */
    external fun nativeSessionFinish(session: Long): String?

    /** The pack's code of the session's language. */
    external fun nativeSessionLang(session: Long): String?

    /** Drops the session (a no-op when closed before). */
    external fun nativeSessionClose(session: Long)

    /** A streaming resampler from interleaved `channels`-channel audio at `srcRate` Hz to 16 kHz mono. */
    external fun nativeResampleCreate(srcRate: Int, channels: Int): Long

    /** Whole frames at the resampler's rate in; the 16 kHz mono samples that are complete, in order. */
    external fun nativeResampleProcess(resampler: Long, pcm: FloatArray): FloatArray?

    /** The samples still inside the filter at the end of a recording. */
    external fun nativeResampleFlush(resampler: Long): FloatArray?

    external fun nativeResampleFree(resampler: Long)

    /** The speech frames of a 16 kHz recording without the silence around them (what tinylid is asked about). */
    external fun nativeSpeechOnly(pcm: FloatArray): FloatArray?

    /** Writes 16 kHz mono audio as a 16-bit PCM WAV file (what the app plays a recording from). */
    external fun nativeWavWrite(path: String, pcm: FloatArray)
}
