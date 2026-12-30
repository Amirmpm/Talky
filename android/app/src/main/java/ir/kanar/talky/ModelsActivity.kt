package ir.kanar.talky

import android.os.Bundle
import android.view.Menu
import android.view.MenuItem
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.appcompat.app.AppCompatActivity
import java.io.IOException
import java.util.Locale
import java.util.concurrent.Executors

/**
 * The models: one row per pack with its size and a download (progress, resumable, cancelable) or delete button, and
 * the shared files every engine needs (downloaded with the first pack). Downloads run one at a time on a worker.
 */
class ModelsActivity : AppCompatActivity(), ModelStore.Progress {
    private lateinit var manifest: ModelManifest
    private lateinit var store: ModelStore
    private val executor = Executors.newSingleThreadExecutor()

    /** One row: a pack, or the shared files (`pack` null); the files it shows and reports. */
    private class Row(val pack: Int?, val files: List<String>, val title: TextView, val detail: TextView, val action: Button, val progress: ProgressBar)

    private val rows = ArrayList<Row>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_models)
        supportActionBar?.setDisplayHomeAsUpEnabled(true)
        manifest = ModelManifest.load(this)
        store = ModelStore(this, manifest)
        val list = findViewById<LinearLayout>(R.id.model_list)
        val fa = resources.configuration.locales[0].language == "fa"

        val base = layoutInflater.inflate(R.layout.item_model, list, false)
        rows.add(
            Row(
                null,
                manifest.aux.map { it.name },
                base.findViewById(R.id.model_title),
                base.findViewById(R.id.model_detail),
                base.findViewById(R.id.model_action),
                base.findViewById(R.id.model_progress),
            ).also { row ->
                row.title.text = getString(R.string.models_base)
                row.action.visibility = View.GONE
                list.addView(base)
            },
        )
        for (pack in manifest.packs.indices) {
            val view = layoutInflater.inflate(R.layout.item_model, list, false)
            val row = Row(
                pack,
                listOf(manifest.packs[pack].file),
                view.findViewById(R.id.model_title),
                view.findViewById(R.id.model_detail),
                view.findViewById(R.id.model_action),
                view.findViewById(R.id.model_progress),
            )
            row.title.text = manifest.packName(pack, fa)
            row.action.setOnClickListener { onAction(row) }
            rows.add(row)
            list.addView(view)
        }
        refresh()
    }

    override fun onSupportNavigateUp(): Boolean {
        finish()
        return true
    }

    override fun onCreateOptionsMenu(menu: Menu): Boolean {
        menuInflater.inflate(R.menu.models, menu)
        return true
    }

    override fun onOptionsItemSelected(item: MenuItem): Boolean = when (item.itemId) {
        R.id.delete_all -> {
            AlertDialog.Builder(this)
                .setMessage(R.string.models_delete_all_confirm)
                .setPositiveButton(R.string.delete) { _, _ ->
                    executor.execute {
                        store.removeAll()
                        refresh()
                    }
                }
                .setNegativeButton(android.R.string.cancel, null)
                .show()
            true
        }
        else -> super.onOptionsItemSelected(item)
    }

    private fun onAction(row: Row) {
        val pack = row.pack ?: return
        when (row.action.tag) {
            TAG_DOWNLOAD -> download(pack)
            TAG_CANCEL -> store.cancelled = true
            TAG_DELETE -> {
                store.remove(manifest.packs[pack].file)
                refresh()
            }
        }
    }

    private fun download(pack: Int) {
        if (rows.any { it.action.tag == TAG_CANCEL }) return // one download at a time
        val file = manifest.packs[pack].file
        for (r in rows) {
            if (r.pack != null && r.files.first() != file) r.action.isEnabled = false
        }
        rowOf(file)?.let { r ->
            r.action.tag = TAG_CANCEL
            r.action.setText(R.string.cancel)
        }
        executor.execute {
            try {
                store.cancelled = false
                store.ensurePack(pack, this)
            } catch (e: IOException) {
                toast(e.message ?: e.toString())
            }
            refresh()
        }
    }

    /** The stored state of every file (hashed on the worker), then every row rendered. */
    private fun refresh() {
        executor.execute {
            val names = manifest.aux.map { it.name } + manifest.packs.map { it.file }
            val stored = names.associateWith(store::stored)
            val sizes = names.associateWith(store::storedSize)
            runOnUiThread {
                for (row in rows) render(row, stored, sizes)
            }
        }
    }

    private fun render(row: Row, stored: Map<String, Boolean>, sizes: Map<String, Long>) {
        val allStored = row.files.all(stored::getValue)
        val mb = row.files.sumOf { sizes.getValue(it) } / 1_048_576.0
        if (row.pack == null) {
            row.detail.text = if (allStored) getString(R.string.models_base_stored, mb) else getString(R.string.models_base_missing, row.files.sumOf { manifest.aux.first { a -> a.name == it }.mb })
            row.progress.visibility = View.GONE
            return
        }
        row.detail.text = if (allStored) getString(R.string.models_stored, mb) else getString(R.string.models_size, manifest.packs[row.pack].mb)
        row.progress.visibility = View.GONE
        row.action.isEnabled = true
        if (allStored) {
            row.action.tag = TAG_DELETE
            row.action.setText(R.string.delete)
        } else {
            row.action.tag = TAG_DOWNLOAD
            row.action.setText(R.string.download)
        }
    }

    // ---- download progress (on the worker) ----

    override fun onProgress(name: String, bytes: Long, total: Long) {
        runOnUiThread {
            val row = rowOf(name) ?: return@runOnUiThread
            val percent = if (total > 0) (bytes * 100 / total).toInt() else null
            row.progress.visibility = View.VISIBLE
            if (percent != null) {
                row.progress.isIndeterminate = false
                row.progress.max = 100
                row.progress.progress = percent
                row.detail.text = String.format(Locale.getDefault(), "%s · %d%%", name, percent)
            } else {
                row.progress.isIndeterminate = true
                row.detail.text = String.format(Locale.getDefault(), "%s · %.1f MB", name, bytes / 1_048_576.0)
            }
        }
    }

    private fun rowOf(name: String): Row? = rows.firstOrNull { name in it.files }

    private fun toast(message: String) {
        runOnUiThread { Toast.makeText(this, message, Toast.LENGTH_LONG).show() }
    }

    override fun onDestroy() {
        store.cancelled = true
        executor.shutdown()
        super.onDestroy()
    }

    companion object {
        private const val TAG_DOWNLOAD = "download"
        private const val TAG_CANCEL = "cancel"
        private const val TAG_DELETE = "delete"
    }
}
