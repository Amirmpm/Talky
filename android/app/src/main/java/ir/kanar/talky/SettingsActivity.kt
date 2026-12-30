package ir.kanar.talky

import android.os.Bundle
import android.view.View
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.Spinner
import androidx.appcompat.widget.SwitchCompat
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.appcompat.app.AppCompatDelegate
import androidx.core.os.LocaleListCompat
import java.io.File

/** The settings: the final pass, keeping the audio, the interface language (English or Persian, right-to-left); the recordings; about. */
class SettingsActivity : AppCompatActivity() {
    private lateinit var settings: Settings

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_settings)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
        settings = Settings(this)

        findViewById<SwitchCompat>(R.id.final_pass).apply {
            isChecked = settings.finalPass
            setOnCheckedChangeListener { _, checked -> settings.finalPass = checked }
        }
        findViewById<SwitchCompat>(R.id.keep_audio).apply {
            isChecked = settings.keepAudio
            setOnCheckedChangeListener { _, checked -> settings.keepAudio = checked }
        }

        // The interface language: AppCompat's per-app language (kept across restarts by AppLocalesMetadataHolderService).
        val ui = findViewById<Spinner>(R.id.ui_language)
        val tags = listOf("", "en", "fa")
        val current = AppCompatDelegate.getApplicationLocales().toLanguageTags()
        ui.adapter = ArrayAdapter(this, android.R.layout.simple_spinner_dropdown_item, listOf(getString(R.string.ui_system), "English", "فارسی"))
        ui.setSelection(tags.indexOf(current).coerceAtLeast(0), false)
        ui.onItemSelectedListener = object : AdapterView.OnItemSelectedListener {
            override fun onItemSelected(parent: AdapterView<*>?, view: View?, position: Int, id: Long) {
                val tag = tags[position]
                if (tag == AppCompatDelegate.getApplicationLocales().toLanguageTags()) return
                AppCompatDelegate.setApplicationLocales(if (tag.isEmpty()) LocaleListCompat.getEmptyLocaleList() else LocaleListCompat.forLanguageTags(tag))
            }

            override fun onNothingSelected(parent: AdapterView<*>?) {}
        }

        val deleteRecordings = findViewById<Button>(R.id.delete_recordings)
        val recordings = findViewById<TextView>(R.id.recordings_summary)
        deleteRecordings.setOnClickListener {
            File(filesDir, "recordings").listFiles()?.filter { it.isFile }?.forEach { it.delete() }
            summary(recordings)
            Toast.makeText(this, R.string.recordings_deleted, Toast.LENGTH_SHORT).show()
        }
        summary(recordings)
        findViewById<TextView>(R.id.about_version).text = TalkyNative.nativeVersion()
    }

    private fun summary(view: TextView) {
        val files = File(filesDir, "recordings").listFiles()?.filter { it.isFile } ?: emptyList()
        val mb = files.sumOf { it.length() } / 1_048_576.0
        view.text = getString(R.string.recordings_summary, files.size, mb)
    }

    override fun onResume() {
        super.onResume()
        findViewById<TextView>(R.id.recordings_summary)?.let { summary(it) }
    }

    override fun onSupportNavigateUp(): Boolean {
        finish()
        return true
    }
}
