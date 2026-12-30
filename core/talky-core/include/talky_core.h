/* talky-core: Talky's shared native speech-to-text core (desktop via Tauri, Android via JNI) on the tinyasr engine.
 *
 * Audio into the engine is mono float32, 16 kHz, in [-1, 1]. One language per recognition: tinyasr never guesses
 * it; tinylid (tc_lid_detect) picks it once, before a session or a file transcription starts.
 *
 * Error handling. Every function returns 0 on success and an error code below 0 on failure (TC_ERR_*), and writes
 * the reason, NUL-terminated and cut to fit, into the `err` buffer it is given (which may be NULL). Functions that
 * fill a caller's buffer (tc_engine_model_langs, tc_resample_16k, tc_resampler_*) return the size needed, above 0,
 * when the buffer is NULL or too small, and write nothing then. Functions that return a pointer return NULL on
 * failure; tc_last_error gives the reason of the last failed call on an engine or one of its sessions. Every
 * function accepts NULL for its object and for its pointers: it then does nothing and returns the error code, NULL
 * or 0. A Rust panic inside the library never reaches the host: it is reported as TC_ERR_PANIC.
 *
 * Strings are UTF-8 and NUL-terminated. Text returned by a session (tc_session_push, tc_session_finish) is owned by
 * that session and valid until its next call; tc_transcribe_file's text is valid until that thread's next
 * tc_transcribe_file; tc_session_lang's and tc_last_error's, until the object's next call of that kind.
 *
 * Threads. An engine may be used from several threads at once (loading and unloading models is serialized inside);
 * sessions keep the model they run on alive, so a pack may be unloaded while one uses it. A session is used by one
 * thread at a time (it may be moved between threads). tc_engine_set_threads is the exception: it must not run while
 * a session or a file transcription does (it answers TC_ERR_STATE and changes nothing then).
 */
#ifndef TALKY_CORE_H
#define TALKY_CORE_H
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* ssize_t is POSIX; ptrdiff_t is the same type on every platform we build for. */
typedef ptrdiff_t tc_ssize_t;

typedef struct tc_engine tc_engine;
typedef struct tc_session tc_session;
typedef struct tc_resampler tc_resampler;

/* Error codes (and the ABI version). */
enum {
    TC_OK = 0,
    TC_ERR_ARG = -1,      /* a NULL or invalid argument */
    TC_ERR_IO = -2,       /* a file could not be read or written */
    TC_ERR_MODEL = -3,    /* a model file could not be loaded */
    TC_ERR_LANG = -4,     /* no language, several, or one the pack lacks */
    TC_ERR_STATE = -5,    /* the engine's state does not allow the call */
    TC_ERR_TOOSMALL = -6, /* an output buffer is too small */
    TC_ERR_PANIC = -99    /* an internal error (a caught Rust panic) */
};

/* How sure tinylid must be for tc_lid_detect to answer 1: the probability of its best language among the
 * candidates (the bar the Talky web app switches languages on). */
#define TC_LID_SURE_P 0.8f

/* Version of this ABI (1). */
uint32_t tc_version(void);
/* Version of the tinyasr engine (its API and the model files it reads): 10 for the pinned upstream revision. */
uint32_t tc_engine_version(void);

/* Loads tinylid.bin from models_dir (required) and remembers where silero_vad.onnx (given to tinylid now when it
 * exists, and to every pack loaded later) and tinypar.tpar (optional: paragraph formatting) live. Returns NULL with
 * the reason in err when models_dir is not a directory or tinylid.bin is missing or invalid. */
tc_engine *tc_engine_new(const char *models_dir, char *err, size_t err_len);
/* Frees the engine. Sessions still alive keep running on the model they hold (free them anyway). */
void tc_engine_free(tc_engine *engine);

/* Loads a recognizer pack (.tzf, uncompressed) with the engine's silero_vad.onnx and, when models_dir has it,
 * tinypar.tpar, and returns its id (>= 0). Loading the same path again returns the same id. The id stays valid until
 * the pack is unloaded. Returns an error code (the reason in err) when the pack cannot be read or is corrupted. */
int tc_engine_load_model(tc_engine *engine, const char *tzf_path, char *err, size_t err_len);
/* Unloads a pack. Sessions still running on it keep it alive until they are freed; a later load of the same path is
 * a new load (a new id). */
int tc_engine_unload_model(tc_engine *engine, int model_id);
/* The pack's language codes as a JSON array of strings, e.g. ["en","ru","uk"]: the ones a recognition in it can take.
 * Writes out_len bytes at most; returns 0, or the bytes needed when out_json is NULL or too small. */
int tc_engine_model_langs(tc_engine *engine, int model_id, char *out_json, size_t out_len);
/* Split the engine's bigger steps (matrix products, attention heads) over up to `threads` threads (0 or 1: the
 * calling thread only, the default). Applied to tinylid and to packs loaded later; to a loaded pack only while no
 * session uses it (TC_ERR_STATE otherwise). Results are the same for any count. */
int tc_engine_set_threads(tc_engine *engine, uint32_t threads);
/* The reason of the last failed call on the engine or one of its sessions ("" after tc_engine_new). */
const char *tc_last_error(const tc_engine *engine);

/* A live session on pack model_id, in exactly one language: a code of tc_engine_model_langs (any case), or a plain
 * language the pack has variants of ("uz": its first). NULL, "", a list ("en,ru") or a language the pack lacks:
 * NULL, with the reason in err. beam: the width of the full-context passes, 0 for the default (4); 1 is greedy and
 * fastest (streaming text is always greedy). The pack must stay loaded for as long as the session lives. */
tc_session *tc_session_start(tc_engine *engine, int model_id, const char *lang, uint32_t beam, char *err, size_t err_len);
/* Feeds n samples of 16 kHz mono audio and returns the events as a JSON array (the shape of tinyasr's own C API):
 *   {"type":"commit","words":[{"text":"Hello,","start":0.52,"end":0.90}, ...]}   final words, appended
 *   {"type":"replace","words":[...]}   at finish when tinypar is set: replaces every committed word of the session
 *                                      with the fully formatted text
 *   {"type":"partial","open":[...],"tail":[...]}   the words not final yet; replaces the previous partial ("open":
 *                                      the full-context re-decode, "tail": the streaming pass, newest and least sure)
 *   {"type":"eou","at":3.10,"p":0.930}   the end-of-turn head at a pause (> 0.5: the sentence ends)
 * A word is {"text","start","end"} (seconds since the session's start) plus "join":true when it is written without a
 * space before it (Khmer syllables, Chinese characters, tinypar's "\n" and "\n\n" line breaks). Final text is all
 * committed words in order, replaced by a "replace" event's when one comes. NULL on failure. */
const char *tc_session_push(tc_session *session, const float *pcm, size_t n);
/* End of audio: the last events, everything final. Nothing changes after it. NULL on failure. */
const char *tc_session_finish(tc_session *session);
/* The pack's code of the session's language, valid while the session lives. */
const char *tc_session_lang(const tc_session *session);
/* Bias the full-context re-decodes towards rare words and names of the recording's context: the chat or contact
 * title (highest priority), its description, a media caption; any may be NULL. Common one-piece words are filtered
 * out. A score that is not positive uses the engine's default; all NULL clears the bias. */
void tc_session_set_context(tc_session *session, const char *title, const char *description, const char *caption,
                            float score);
void tc_session_free(tc_session *session);

/* Called from tc_transcribe_file on the calling thread with the share of the audio decoded (0 .. 1). It must not
 * call back into the engine. */
typedef void (*tc_progress)(void *user, float done);
/* Transcribes a whole recording (n samples, 16 kHz mono) with the full-context pass, piece by piece, and returns
 * its words as a JSON array of {"text","start","end"} (times in seconds; "join":true as above). lang and beam as for
 * tc_session_start (errors: NULL, with the reason in tc_last_error). progress may be NULL. */
const char *tc_transcribe_file(tc_engine *engine, int model_id, const char *lang, uint32_t beam, const float *pcm,
                               size_t n, void *user, tc_progress progress);

/* Which of the languages in langs_csv (comma-separated codes as the packs name them, "en,ru,uk"; NULL or "": every
 * language tinylid knows) is spoken in n samples of 16 kHz mono audio: only its speech is heard (Silero VAD), and
 * only its first 30 s. Writes the code to lang_out (lang_len bytes; 32 are enough) and its probability among the
 * candidates to p_out (may be NULL).
 * Returns 1 when tinylid is sure (probability >= TC_LID_SURE_P, and not "other"), 0 when it is not: no speech heard
 * (lang_out is then ""), or speech in a language it cannot place with that certainty (lang_out and p_out still hold
 * its likeliest answer, for the host to show or to accept with a lower bar). Below 0: an error (lang_out too small:
 * TC_ERR_TOOSMALL). */
int tc_lid_detect(tc_engine *engine, const float *pcm, size_t n, const char *langs_csv, char *lang_out,
                  size_t lang_len, float *p_out);
/* tc_lid_detect with the caller's bar: sure at a probability of at least min_p. */
int tc_lid_detect_ex(tc_engine *engine, const float *pcm, size_t n, const char *langs_csv, float min_p,
                     char *lang_out, size_t lang_len, float *p_out);

/* Audio at any rate to the engine's format, in one call: `frames` interleaved frames of `channels` channels at
 * src_rate Hz (1 .. 768000, integer or not) become 16 kHz mono in out16k (at most out_cap samples): the channels
 * are averaged, then band-limited by a windowed-sinc polyphase filter (Kaiser window, 80 dB stopband; the kernel and
 * its cut-off follow the rates: everything above 8 kHz is removed before 48 kHz audio is decimated). Returns the
 * number of samples written; when out16k is NULL or out_cap is too small, the number needed (above 0) and nothing
 * is written; below 0, an error. For a microphone, prefer the tc_resampler_* below: it has no edge transients
 * between chunks. */
tc_ssize_t tc_resample_16k(const float *interleaved, size_t frames, uint32_t channels, double src_rate,
                           float *out16k, size_t out_cap);

/* A resampler for a stream: frames at a fixed src_rate with `channels` channels, fed in chunks of any size, come out
 * as 16 kHz mono exactly as if the whole recording were converted at once. NULL on a bad rate or channel count. */
tc_resampler *tc_resampler_new(double src_rate, uint32_t channels);
/* How many samples the next tc_resampler_process with `frames` input frames will write: size the output with it. */
size_t tc_resampler_expected(const tc_resampler *rs, size_t frames);
/* Takes `frames` frames of `input` (frames * channels samples) and writes the outputs that are complete to out16k.
 * Returns the number written; when out16k is NULL or out_cap is too small, the number needed and nothing is taken;
 * below 0, an error. */
tc_ssize_t tc_resampler_process(tc_resampler *rs, const float *input, size_t frames, float *out16k, size_t out_cap);
/* End of a recording: the outputs still inside the filter (fewer than tc_resampler_expected(rs, 4096)); the same
 * returns as tc_resampler_process. Only for the end: audio fed after it has a short silence before it. */
tc_ssize_t tc_resampler_flush(tc_resampler *rs, float *out16k, size_t out_cap);
void tc_resampler_free(tc_resampler *rs);

/* n 16-bit PCM samples to float32 in [-1, 1) (dst[i] = src[i] / 32768). dst must hold n floats. */
int tc_pcm16_to_float(const int16_t *src, size_t n, float *dst);
/* Writes n samples of 16 kHz mono float32 to path as a 16-bit PCM WAV file (clamped to [-1, 1]): what the apps play
 * a recording from. Returns 0, or an error code with the reason in err. */
int tc_wav_write_16k_mono(const char *path, const float *pcm, size_t n, char *err, size_t err_len);

#ifdef __cplusplus
}
#endif
#endif
