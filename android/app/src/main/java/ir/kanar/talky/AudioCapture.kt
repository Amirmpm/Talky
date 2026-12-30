package ir.kanar.talky

import android.annotation.SuppressLint
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit

/**
 * The microphone through `AudioRecord`, read on its own thread into a queue the recorder drains: 16 kHz mono PCM16
 * when the device offers it, else 48 or 44.1 kHz mono (the engine's resampler converts). Released the moment
 * recording stops.
 */
class AudioCapture private constructor(private val record: AudioRecord, private val buffer: ShortArray) : Runnable {
    /** The sample rate of the chunks (`rate / 50` samples each: 20 ms). */
    val rate: Int = record.sampleRate

    /** Always mono: the channel count the recorder gives the resampler. */
    val channels: Int = 1

    private val queue = ArrayBlockingQueue<ShortArray>(QUEUE)

    /** Chunks that were dropped because the recorder did not keep up (it happens when the engine is slow). */
    @Volatile
    var dropped = 0
        private set

    @Volatile
    private var running = true

    /** Why the capture ended by itself (a read error), or null. */
    @Volatile
    var error: String? = null
        private set

    private var thread: Thread? = null

    @Volatile
    private var closed = false

    val isAlive: Boolean get() = thread?.isAlive == true && !closed

    /** Opens the microphone at the first of these rates the device supports, or answers null. */
    companion object {
        // 4096 x 20 ms: like the desktop app's channel, 80 s of audio before anything is dropped (a pack download
        // during a language switch can take that long)
        private const val QUEUE = 4096

        @SuppressLint("MissingPermission") // RECORD_AUDIO is checked by the caller before the capture is opened
        fun open(): AudioCapture? {
            for (rate in intArrayOf(16000, 48000, 44100)) {
                val min = AudioRecord.getMinBufferSize(rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
                if (min <= 0) continue
                val bytes = maxOf(min * 4, rate * 2) // at least one second of room
                var record: AudioRecord? = null
                try {
                    record = AudioRecord(MediaRecorder.AudioSource.MIC, rate, AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT, bytes)
                    if (record.state != AudioRecord.STATE_INITIALIZED) {
                        record.release()
                        continue
                    }
                    return AudioCapture(record, ShortArray(maxOf(min / 2, rate / 50)))
                } catch (e: IllegalArgumentException) {
                    record?.release()
                } catch (e: SecurityException) {
                    record?.release()
                    throw e
                }
            }
            return null
        }
    }

    fun start() {
        thread = Thread(this, "talky-microphone").also { it.start() }
    }

    override fun run() {
        try {
            record.startRecording()
            while (running) {
                val n = record.read(buffer, 0, buffer.size)
                if (n <= 0) {
                    error = "microphone read error $n"
                    break
                }
                val chunk = buffer.copyOf(n)
                // full: the oldest chunk makes room (what an overrun drops)
                while (!queue.offer(chunk)) {
                    queue.poll()
                    dropped++
                }
            }
        } catch (e: IllegalStateException) {
            error = e.message ?: e.toString()
        } finally {
            try {
                record.stop()
            } catch (_: IllegalStateException) {
            }
        }
    }

    /** The next chunk, or null after `ms` without one. */
    fun poll(ms: Long): ShortArray? = queue.poll(ms, TimeUnit.MILLISECONDS)

    /** Stops the thread and releases the microphone (once). */
    fun close() {
        if (closed) return
        closed = true
        running = false
        thread?.join(1000)
        record.release()
    }
}
