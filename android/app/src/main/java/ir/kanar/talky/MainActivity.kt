package ir.kanar.talky

import android.Manifest
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.ImageButton
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import org.json.JSONArray
import java.io.File
import java.util.Locale

/**
 * The one screen: the record button, the status line, the transcript (words appear live; tapping a word plays the
 * recording from its start to its end), the language selector. Recording runs on the recorder's thread; this class
 * only receives its messages and renders them on the main thread.
 */
class MainActivity : AppCompatActivity(), Recorder.Listener {
    private lateinit var manifest: ModelManifest
    private lateinit var store: ModelStore
    private lateinit var settings: Settings
    private lateinit var transcript: Transcript
    private lateinit var recorder: Recorder
    private lateinit var player: WordPlayer

    private lateinit var status: TextView
    private lateinit var recordButton: ImageButton
    private lateinit var language: Spinner
    private lateinit var progress: ProgressBar
    private lateinit var emptyHint: TextView
    private lateinit var transcriptView: TranscriptView
    private lateinit var scroll: ScrollView

    /** The language codes of the selector's items; item 0 is "auto". */
    private var languageCodes = listOf("auto")

    private val ui = Handler(Looper.getMainLooper())
    private var statusText = ""
    private var recordingSince = 0L

    private val tick = object : Runnable {
        override fun run() {
            if (recorder.isRunning) {
                renderStatus()
                ui.postDelayed(this, 500)
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)
        manifest = ModelManifest.load(this)
        store = ModelStore(this, manifest)
        settings = Settings(this)
        transcript = Transcript()
        player = WordPlayer()
        recorder = Recorder(manifest, store, settings, File(filesDir, "recordings"), this)

        status = findViewById(R.id.status)
        recordButton = findViewById(R.id.record_button)
        language = findViewById(R.id.language)
        progress = findViewById(R.id.progress)
        emptyHint = findViewById(R.id.empty_hint)
        transcriptView = findViewById(R.id.transcript)
        scroll = findViewById(R.id.transcript_scroll)

        languageCodes = listOf("auto") + manifest.languages
        val names = listOf(getString(R.string.lang_auto)) + manifest.languages.map { manifest.langName(it) }
        language.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, names)
        language.setSelection(languageCodes.indexOf(settings.lang).coerceAtLeast(0), false)
        language.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                settings.lang = languageCodes[position]
            }

            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }

        transcriptView.onWordClick = { start, end ->
            if (player.hasSource) {
                transcriptView.highlight(start, end)
                player.play(start, end)
            }
        }
        player.onFinished = { transcriptView.clearHighlight() }

        recordButton.setOnClickListener {
            if (recorder.isRunning) recorder.stop() else startRecording()
        }
        setStatus(getString(R.string.status_ready), false)
    }

    private fun startRecording() {
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.RECORD_AUDIO), REQUEST_MIC)
            return
        }
        transcript.clear()
        transcriptView.clear()
        player.setSource(null)
        if (recorder.start(settings.lang)) {
            recordButton.setImageResource(R.drawable.ic_stop)
            recordButton.contentDescription = getString(R.string.stop)
            recordButton.isActivated = true
            language.isEnabled = false
            recordingSince = SystemClock.elapsedRealtime()
            ui.post(tick)
        }
    }

    override fun onRequestPermissionsResult(requestCode: Int, permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQUEST_MIC) {
            if (grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED) startRecording()
            else setStatus(getString(R.string.status_no_microphone_permission), true)
        }
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.main, menu)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean = when (item.itemId) {
        R.id.copy -> {
            val text = transcript.text()
            if (text.isNotEmpty()) {
                (getSystemService(CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("Talky", text))
                Toast.makeText(this, R.string.copied, Toast.LENGTH_SHORT).show()
            }
            true
        }
        R.id.share -> {
            val text = transcript.text()
            if (text.isNotEmpty()) {
                val intent = Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text)
                startActivity(Intent.createChooser(intent, getString(R.string.share)))
            }
            true
        }
        R.id.models -> {
            startActivity(Intent(this, ModelsActivity::class.java))
            true
        }
        R.id.settings -> {
            startActivity(Intent(this, SettingsActivity::class.java))
            true
        }
        else -> super.onOptionsItemSelected(item)
    }

    override fun onStop() {
        // No background recording: leaving the screen ends it (the audio captured so far is still transcribed).
        if (recorder.isRunning) recorder.stop()
        super.onStop()
    }

    override fun onDestroy() {
        recorder.stop()
        recorder.release()
        player.release()
        super.onDestroy()
    }

    // ---- the recorder's messages (on its thread): shown on the main thread ----

    private fun setStatus(text: String, error: Boolean) {
        statusText = text
        status.text = text
        status.setBackgroundResource(if (error) R.drawable.bg_pill_error else R.drawable.bg_pill)
    }

    private fun renderStatus() {
        val seconds = ((SystemClock.elapsedRealtime() - recordingSince) / 1000).toInt()
        status.text = String.format(Locale.getDefault(), "%s · %02d:%02d", statusText, seconds / 60, seconds % 60)
    }

    private fun idle() {
        recordButton.setImageResource(R.drawable.ic_mic)
        recordButton.contentDescription = getString(R.string.record)
        recordButton.isActivated = false
        language.isEnabled = true
        progress.visibility = View.GONE
    }

    override fun onStatus(state: Recorder.State, lang: String?, p: Float?, detail: String?) {
        ui.post {
            val name = lang?.let { manifest.langName(it) }
            val percent = p?.let { (it * 100).toInt() }
            progress.visibility = View.GONE
            val text = when (state) {
                Recorder.State.LOADING -> getString(R.string.status_loading, name ?: "")
                Recorder.State.RECORDING -> getString(R.string.status_recording, name ?: "") + (detail ?: "")
                Recorder.State.DETECTED -> getString(R.string.status_detected, name ?: "", percent ?: 0)
                Recorder.State.SWITCHING -> getString(R.string.status_switching, name ?: "", percent ?: 0)
                Recorder.State.UNMODELLED -> getString(R.string.status_unmodelled, name ?: "", percent ?: 0, detail ?: "")
                Recorder.State.FINALIZING -> getString(R.string.status_finalizing)
            }
            setStatus(text, state == Recorder.State.UNMODELLED)
        }
    }

    override fun onDownload(name: String, bytes: Long, total: Long) {
        ui.post {
            progress.visibility = View.VISIBLE
            if (total > 0) {
                progress.isIndeterminate = false
                progress.max = 100
                progress.progress = (bytes * 100 / total).toInt()
            } else {
                progress.isIndeterminate = true
            }
            val percent = if (total > 0) (bytes * 100 / total).toInt().toString() + "%" else (bytes / 1_048_576).toString() + " MB"
            setStatus(getString(R.string.status_downloading, name, percent), false)
        }
    }

    override fun onEvents(events: JSONArray, reset: Boolean, lang: String) {
        ui.post {
            transcript.fold(events, reset)
            transcriptView.setWords(transcript.committed, transcript.partial)
            emptyHint.visibility = if (transcript.all.isEmpty()) View.VISIBLE else View.GONE
            scroll.post { scroll.fullScroll(View.FOCUS_DOWN) }
        }
    }

    override fun onWarning(message: String) {
        ui.post { Toast.makeText(this, message, Toast.LENGTH_LONG).show() }
    }

    override fun onStopped(text: String, lang: String, wav: File?, seconds: Double, imperfect: Boolean) {
        ui.post {
            idle()
            player.setSource(wav)
            var s = getString(R.string.status_done, transcript.committed.size, seconds)
            if (imperfect) s += " " + getString(R.string.status_imperfect)
            setStatus(s, false)
        }
    }

    override fun onError(message: String) {
        ui.post {
            idle()
            setStatus(message, true)
        }
    }

    companion object {
        private const val REQUEST_MIC = 1
    }
}
