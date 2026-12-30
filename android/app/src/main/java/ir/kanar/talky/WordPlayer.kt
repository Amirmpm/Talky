package ir.kanar.talky

import android.media.MediaPlayer
import android.os.Handler
import android.os.Looper
import java.io.File

/**
 * Plays a word of the recording: from `start - 0.12 s` to `end + 0.08 s` of the recording's WAV file, through
 * MediaPlayer. The player stays prepared while the recording is the same, so a tap on the next word is instant.
 */
class WordPlayer {
    private var player: MediaPlayer? = null
    private var source: String? = null
    private var prepared = false
    private val handler = Handler(Looper.getMainLooper())

    /** Called when a word's playback ends (or is interrupted by another one). */
    var onFinished: (() -> Unit)? = null

    private val finish = Runnable {
        player?.takeIf { it.isPlaying }?.pause()
        onFinished?.invoke()
    }

    /** Whether a recording is set to play from. */
    val hasSource: Boolean get() = source != null

    /** The recording to play from (the WAV the recorder wrote); a new one resets the player. */
    fun setSource(file: File?) {
        val path = file?.absolutePath
        if (path == source) return
        handler.removeCallbacks(finish)
        player?.release()
        player = null
        source = path
        prepared = false
    }

    /** Plays the recording from `startSec` to `endSec` (seconds since the recording's start). */
    fun play(startSec: Double, endSec: Double) {
        val path = source ?: return
        handler.removeCallbacks(finish)
        onFinished?.invoke()
        val from = ((startSec - 0.12).coerceAtLeast(0.0) * 1000).toInt()
        val length = (((endSec - startSec) + 0.12 + 0.08) * 1000).toInt().coerceAtLeast(150)
        val mp = player ?: MediaPlayer().also { created ->
            created.setAudioAttributes(
                android.media.AudioAttributes.Builder()
                    .setUsage(android.media.AudioAttributes.USAGE_MEDIA)
                    .setContentType(android.media.AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build(),
            )
            player = created
        }
        try {
            if (!prepared) {
                mp.reset()
                mp.setDataSource(path)
                mp.setOnPreparedListener { it.seekTo(from); it.start() }
                mp.setOnErrorListener { _, _, _ -> prepared = false; false }
                mp.prepareAsync()
                prepared = true
            } else {
                mp.seekTo(from)
                mp.start()
            }
        } catch (e: Exception) {
            prepared = false
            return
        }
        handler.postDelayed(finish, length.toLong())
    }

    fun release() {
        handler.removeCallbacks(finish)
        onFinished = null
        player?.release()
        player = null
        prepared = false
        source = null
    }
}
