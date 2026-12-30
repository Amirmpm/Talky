/* talky-core through its C API: load the models, find the language, transcribe a clip as a file and as a live
 * session. Build it against the built library, e.g. on Linux or macOS:
 *
 *   cc examples/c_api_smoke.c -I include -L ../../target/release -ltalky_core \
 *      -Wl,-rpath,$PWD/../../target/release -o smoke && ./smoke <models dir> <clip.f32>
 *
 * <clip.f32> holds raw 32-bit float little-endian 16 kHz mono samples (ffmpeg -f f32le -acodec pcm_f32le). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "talky_core.h"

static void progress(void *user, float done) {
    (void)user;
    printf("  progress: %3.0f%%\n", done * 100.0);
}

static int fails = 0;
#define CHECK(cond, ...)                                                                 \
    do {                                                                                 \
        if (!(cond)) {                                                                   \
            printf("FAIL: ");                                                            \
            printf(__VA_ARGS__);                                                         \
            printf("\n");                                                                \
            fails++;                                                                     \
        }                                                                                \
    } while (0)

int main(int argc, char **argv) {
    if (argc != 3) {
        fprintf(stderr, "usage: %s <models dir> <clip.f32>\n", argv[0]);
        return 2;
    }
    FILE *f = fopen(argv[2], "rb");
    if (!f || fseek(f, 0, SEEK_END) != 0) return 2;
    long bytes = ftell(f);
    rewind(f);
    size_t n = (size_t)bytes / 4;
    float *pcm = malloc(n * sizeof *pcm);
    if (!pcm || fread(pcm, 4, n, f) != n) return 2;
    fclose(f);

    char err[512], langs[128], lang[32] = "";
    float p = 0.0f;
    printf("talky-core ABI %u, engine %u\n", tc_version(), tc_engine_version());

    tc_engine *engine = tc_engine_new(argv[1], err, sizeof err);
    if (!engine) {
        printf("tc_engine_new: %s\n", err);
        return 1;
    }
    CHECK(tc_engine_set_threads(engine, 2) == TC_OK, "set_threads");
    char path[1024];
    snprintf(path, sizeof path, "%s/en-ru-uk.tzf", argv[1]);
    int id = tc_engine_load_model(engine, path, err, sizeof err);
    CHECK(id >= 0, "load_model: %s", err);
    CHECK(tc_engine_load_model(engine, path, err, sizeof err) == id, "same path, same id");
    CHECK(tc_engine_model_langs(engine, id, langs, sizeof langs) == 0, "model_langs");
    printf("pack languages: %s\n", langs);

    /* which language is spoken: sure answers are 1 */
    int rc = tc_lid_detect(engine, pcm, n, "en,ru,uk", lang, sizeof lang, &p);
    printf("tc_lid_detect: %d %s p=%.3f\n", rc, lang, p);
    CHECK(rc == 1 && strcmp(lang, "en") == 0, "English is heard");
    if (rc != 1) strcpy(lang, "en");

    /* a whole file */
    const char *words = tc_transcribe_file(engine, id, lang, 1, pcm, n, NULL, progress);
    CHECK(words != NULL, "transcribe_file: %s", tc_last_error(engine));
    printf("tc_transcribe_file: %s\n", words);

    /* a live session, 0.4 s at a time: the committed words are the final text */
    tc_session *session = tc_session_start(engine, id, lang, 1, err, sizeof err);
    CHECK(session != NULL, "session_start: %s", err);
    printf("tc_session (%s), push: ", tc_session_lang(session));
    size_t commits = 0;
    for (size_t at = 0; at < n; at += 6400) {
        size_t len = n - at < 6400 ? n - at : 6400;
        const char *events = tc_session_push(session, pcm + at, len);
        CHECK(events != NULL, "push");
        for (const char *e = events; (e = strstr(e, "\"type\":\"commit\"")) != NULL; e++) commits++;
    }
    printf("%zu commits while pushing, finish: %s\n", commits, tc_session_finish(session));
    tc_session_free(session);
    tc_session_free(NULL);

    /* audio conversion: 48 kHz stereo to 16 kHz mono, in one call and as a stream */
    float stereo[4800 * 2];
    for (size_t i = 0; i < 4800; i++) {
        stereo[2 * i] = stereo[2 * i + 1] = (float)(i % 48 < 24 ? 0.25 : -0.25);
    }
    tc_ssize_t need = tc_resample_16k(stereo, 4800, 2, 48000.0, NULL, 0);
    float *mono = malloc((size_t)need * sizeof *mono);
    CHECK(need == 1600 && tc_resample_16k(stereo, 4800, 2, 48000.0, mono, (size_t)need) == 1600, "resample_16k");
    tc_resampler *rs = tc_resampler_new(48000.0, 2);
    size_t got = 0;
    for (size_t at = 0; at < 4800; at += 700) {
        size_t frames = 4800 - at < 700 ? 4800 - at : 700;
        tc_ssize_t k = tc_resampler_process(rs, stereo + 2 * at, frames, mono, (size_t)need);
        CHECK(k >= 0, "resampler_process");
        got += (size_t)k;
    }
    got += (size_t)tc_resampler_flush(rs, mono, (size_t)need);
    tc_resampler_free(rs);
    printf("streaming resampler: %zu of 1600 samples\n", got);

    /* NULL is tolerated everywhere */
    CHECK(tc_engine_load_model(NULL, NULL, NULL, 0) < 0, "NULL engine");
    CHECK(tc_session_push(NULL, NULL, 0) == NULL, "NULL session");
    CHECK(tc_lid_detect(NULL, NULL, 0, NULL, lang, sizeof lang, &p) < 0, "NULL engine for lid");

    free(mono);
    free(pcm);
    tc_engine_unload_model(engine, id);
    tc_engine_free(engine);
    if (fails)
        printf("%d checks failed\n", fails);
    else
        puts("all checks passed");
    return fails ? 1 : 0;
}
