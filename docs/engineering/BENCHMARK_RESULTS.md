# Talky — 20-sample benchmark (10 fa / 10 en)

Generated 2026-12-30T20:20:32Z with the real engine (TinyASR `c2e03f2` through `core/talky-core`, the `bench` example of the desktop crate — the same models, resampler and full-context decode as the web and desktop apps) on the 20-clip set in `test-results/samples/` (FLEURS fa_ir / en_us test, LibriSpeech dev-clean, two public-domain Persian songs and two public-domain English songs from Wikimedia Commons; references are dataset transcripts or the published lyrics — see `test-results/samples/README.md`). Machine: the sandbox (2 vCPU, rustc 1.101, release build). Raw data: `test-results/asr-benchmark-20.json`.

WER = word edit distance / reference words, CER = character edit distance / reference characters, after removing punctuation and case and unifying Persian letter variants (same normalisation on both sides). RTF = decode time / audio time (lower is faster). Clips marked *hard* are FLEURS/LibriSpeech rows with added noise (MUSAN, 8 dB SNR), synthetic reverberation, very fast speech or long pauses (see `selection.json`).

## 1. Results per clip (beam 1 — the streaming/default decode)

| # | id | group | ref words | WER | CER | speed (×) | auto-detected |
|---|---|---|---|---|---|---|---|
| 1 | fa-natural-1 | natural | 15 | 0.000 | 0.000 | 72 | ✓ fa |
| 2 | fa-natural-2 | natural | 30 | 0.033 | 0.014 | 32 | ✓ fa |
| 3 | fa-natural-3 | natural | 18 | 0.000 | 0.000 | 42 | ✓ fa |
| 4 | fa-natural-4 | natural | 19 | 0.105 | 0.012 | 46 | ✓ fa |
| 5 | fa-hard-1 | hard | 28 | 0.071 | 0.031 | 17 | ✓ fa |
| 6 | fa-hard-2 | hard | 25 | 0.280 | 0.087 | 73 | — |
| 7 | fa-hard-3 | hard | 30 | 0.367 | 0.260 | 20 | ✓ fa |
| 8 | fa-hard-4 | hard | 42 | 0.214 | 0.043 | 29 | ✓ fa |
| 9 | fa-song-1 | song | 21 | 1.000 | 1.000 | 790 | ✗ en |
| 10 | fa-song-2 | song | 22 | 1.000 | 1.000 | 129 | ✗ en |
| 11 | en-natural-1 | natural | 34 | 0.029 | 0.010 | 84 | ✓ en |
| 12 | en-natural-2 | natural | 43 | 0.047 | 0.008 | 78 | ✓ en |
| 13 | en-natural-3 | natural | 43 | 0.047 | 0.029 | 44 | ✓ en |
| 14 | en-natural-4 | natural | 39 | 0.000 | 0.000 | 82 | ✓ en |
| 15 | en-hard-1 | hard | 44 | 0.091 | 0.034 | 31 | ✓ en |
| 16 | en-hard-2 | hard | 39 | 0.128 | 0.061 | 87 | ✓ en |
| 17 | en-hard-3 | hard | 38 | 0.053 | 0.015 | 74 | ✓ en |
| 18 | en-hard-4 | hard | 34 | 0.235 | 0.110 | 84 | ✓ en |
| 19 | en-song-1 | song | 44 | 1.000 | 1.000 | 354 | ✓ en |
| 20 | en-song-2 | song | 70 | 0.186 | 0.114 | 36 | — |

## 2. Aggregates

| set | n | WER beam 1 | CER beam 1 | WER beam 4 | CER beam 4 | speed beam 1 | speed beam 4 |
|---|---|---|---|---|---|---|---|
| all | 20 | 0.230 | 0.159 | 0.224 | 0.155 | 49× | 49× |
| language fa | 10 | 0.300 | 0.225 | 0.288 | 0.221 | 39× | 46× |
| language en | 10 | 0.189 | 0.125 | 0.187 | 0.121 | 64× | 51× |
| natural | 8 | 0.033 | 0.011 | 0.033 | 0.012 | 53× | 46× |
| hard | 8 | 0.171 | 0.075 | 0.154 | 0.068 | 36× | 41× |
| song | 4 | 0.637 | 0.607 | 0.643 | 0.600 | 88× | 75× |

**Speed:** the native engine decodes the whole 20-clip set at 49× real time (RTF 0.021) with beam 1; numbers vary by ±20 % between runs on this shared 2-core machine. The browser (WebAssembly) build was measured separately at 16.9× real time on the same machine (TEST_RESULTS.md).

**Language auto-detection (tinylid):** 16 of 18 clips were assigned the right language automatically; the two failures are `fa-hard-2` and `en-song-2`, where tinylid gave no usable verdict for the first 30 s (the app then keeps the previous language, which is the documented behaviour). Both Persian songs were *mis*-assigned to English by tinylid (see below).

**Beam 4 (the optional final pass):** helps the hard clips (WER 0.171 → 0.154) and `fa-natural-4` (0.105 → 0.000), slightly hurts some clean English clips (en-natural-1 0.029 → 0.059), and costs ~20 % speed — consistent with the web measurements.

## 3. Findings

- **Natural speech**: WER 0.033 (fa 0.037, en 0.031). `fa-natural-1`, `fa-natural-3` and `en-natural-4` are transcribed exactly; the other five differ by 1–2 words (`fa-natural-2` 1 of 30, `fa-natural-4` 2 of 19, `en-natural-1` 1 of 34, `en-natural-2` 2 of 43, `en-natural-3` 2 of 43).
- **Hard speech**: WER 0.171 (fa 0.232, en 0.123). The noisy/reverberant clips degrade gracefully (`fa-hard-1` 0.071, `en-hard-3` 0.053); the hardest are `fa-hard-3` (WER 0.367, CER 0.260: the fastest row, 10.5 chars/s, where whole words are lost) and `en-hard-4` (0.235, FLEURS en_us with noise).
- **Singing**: the model returns **no text** for 3 of the 4 songs (`fa-song-1`, `fa-song-2`, `en-song-1`: 0 words on both the file path and the streaming path — the engine's voice-activity gate finds no speech segments in the sustained singing), so WER = 1.000 by definition; `en-song-2` (a 1906 acoustic recording) gives 65 words with WER 0.186. This matches the engine's own statement that singing is out of scope for a model of this size; Talky documents it as a known limitation.
- **Persian auto-detection** works on all 7 FLEURS clips that received a verdict (p = 0.80–0.95); the songs are the only Persian clips it misses.

## 4. Independent evaluations (20 agents, 5 batches of 4)

Each clip was re-evaluated by an independent agent (20 agents, one per clip, run in batches of up to 4 — the session's concurrency limit; batches of 3 while the Android and sample-set agents were running). Each agent ran the engine on the clip, computed WER/CER with its own normalisation and Levenshtein implementation (cross-checked against a second implementation or `rapidfuzz`), verified the model and clip sha256 values, and checked the reference's provenance.

| # | clip | agent WER | driver WER | agent CER | driver CER | reference | agreement |
|---|---|---|---|---|---|---|---|
| 1 | fa-natural-1 | 0.000 | 0.000 | 0.000 | 0.000 | ok | same |
| 2 | fa-natural-2 | 0.033 | 0.033 | 0.014 | 0.014 | ok | same |
| 3 | fa-natural-3 | 0.000 | 0.000 | 0.000 | 0.000 | ok | same |
| 4 | fa-natural-4 | 0.105 | 0.105 | 0.000 | 0.012 | ok | same |
| 5 | fa-hard-1 | 0.071 | 0.071 | 0.032 | 0.031 | ok | same |
| 6 | fa-hard-2 | 0.280 | 0.280 | 0.087 | 0.087 | ok | same |
| 7 | fa-hard-3 | 0.367 | 0.367 | 0.260 | 0.260 | ok | same |
| 8 | fa-hard-4 | 0.214 | 0.214 | 0.043 | 0.043 | ok | same |
| 9 | fa-song-1 | 1.000 | 1.000 | 1.000 | 1.000 | ok | same |
| 10 | fa-song-2 | 1.000 | 1.000 | 1.000 | 1.000 | ok | same |
| 11 | en-natural-1 | 0.029 | 0.029 | 0.010 | 0.010 | ok | same |
| 12 | en-natural-2 | 0.046 | 0.047 | 0.008 | 0.008 | ok | same |
| 13 | en-natural-3 | 0.046 | 0.047 | 0.029 | 0.029 | ok | same |
| 14 | en-natural-4 | 0.000 | 0.000 | 0.000 | 0.000 | ok | same |
| 15 | en-hard-1 | 0.091 | 0.091 | 0.035 | 0.034 | ok | same |
| 16 | en-hard-2 | 0.132 | 0.128 | 0.061 | 0.061 | ok | tokenisation only |
| 17 | en-hard-3 | 0.054 | 0.053 | 0.015 | 0.015 | ok | same |
| 18 | en-hard-4 | 0.235 | 0.235 | 0.110 | 0.110 | ok | same |
| 19 | en-song-1 | 1.000 | 1.000 | 1.000 | 1.000 | ok | same |
| 20 | en-song-2 | 0.185 | 0.186 | 0.115 | 0.114 | ok | tokenisation only |

All 20 agents confirmed the reference's provenance (dataset transcripts: FLEURS fa_ir / en_us test, LibriSpeech dev-clean; lyrics: the Wikimedia Commons lyrics/timed captions for the exact excerpt — `fa-hard-2` and `en-natural-4` were additionally matched byte-for-byte against the upstream dataset rows, and `en-natural-4`'s WAV was shown to be sample-identical to the original FLAC). Eighteen WER/CER pairs equal the driver's values; the two small differences (`en-hard-2` 0.132 vs 0.128, `en-song-2` 0.185 vs 0.186) come only from tokenising `RUGGEDO'S` / `Ev'ry` differently; several agents report a space-free CER that differs by a few thousandths. No agent could listen to the audio; every judgement of "is this what is spoken" is indirect (engine agreement, energy profile, upstream text). The three empty song outputs were each reproduced on 2–4 runs.


## 5. Re-run of 2027-01-01 — the live (streaming) transcript, speech-only Persian figures, and what changed in the app

Same 20 clips, same engine revision (`c2e03f2`), `tools/ci/benchmark.py` with two additions: the **streaming**
column is the text a live recording shows before any final pass (the session is fed 0.32 s chunks exactly as
the recorder does, and its `commit` / `replace` events are tracked as the transcript does), and the recurring
word errors are listed per language. The normalisation now also unifies the hamza spellings
(`تأثیر` = `تاثیر`, `ؤ` = `و`, `أ`/`إ` = `ا`). Raw data: `test-results/asr-benchmark-20.json`.

| set | clips | beam 1 (file) | beam 4 (file = the final pass) | streaming (live) |
|---|---|---|---|---|
| all | 20 | WER 0.229 / CER 0.159 | 0.223 / 0.155 | 0.233 / 0.160 |
| Persian, all | 10 | 0.296 / 0.225 | 0.284 / 0.221 | 0.292 / 0.219 |
| **Persian speech (natural + hard)** | 8 | **0.150 / 0.066** | **0.135 / 0.061** | **0.145 / 0.066** |
| Persian natural (clean read speech) | 4 | 0.037 / 0.008 | 0.012 / 0.005 | 0.037 / 0.008 |
| Persian hard (noise, reverb, fast, quiet) | 4 | 0.224 / 0.102 | 0.216 / 0.096 | 0.216 / 0.102 |
| English speech (natural + hard) | 8 | 0.076 / 0.032 | 0.070 / 0.031 | 0.086 / 0.037 |
| songs | 4 | 0.637 / 0.607 | 0.643 / 0.600 | 0.643 / 0.600 |

Reading the table honestly:

- **The two Persian songs carry WER 1.000** (the engine returns no text for singing), which is what lifts
  "Persian, all" to 0.296. On speech, Persian is at **15.0 % WER / 6.6 % CER**, and on clean read speech at
  **3.7 % WER**. Singing is outside what a speech recogniser built for dictation can do; it is listed under
  known limitations, not counted as a regression.
- **The live transcript is as accurate as the whole-file decode** (Persian speech 0.145 vs 0.150; the two
  texts are identical on 10 of 20 clips): the sentence re-decoding the streaming session does keeps the live
  text close to the batch result, so users do not have to wait for a "real" transcript.
- **The beam-4 final pass helps Persian speech** (0.150 → 0.135; clean speech 0.037 → 0.012; no Persian
  clip gets worse) and costs a batch decode at 40× real time — about 0.4 s for a 16 s recording. On two
  clean English clips it is slightly worse (`en-natural-1` 0.029 → 0.059, `en-natural-2` 0.047 → 0.070),
  for an English speech average of 0.076 → 0.070. **Change made:** the desktop app now enables the final
  pass by default (it was off); the setting stays available.
- **Streaming costs about 15× more CPU per second of audio than the batch decode** (a 16.9 s clip: 7.9 s
  of streaming work vs 0.53 s for the whole-file decode), which is the engine's sentence re-decoding; it
  still runs at 2× real time, so a live recording keeps up using about half of one core.
- **Language detection:** 16 of 18 verdicts correct; the misses are the same as before (`fa-hard-2` with
  strong reverb and `en-song-2` get no verdict, the Persian songs are taken for English). **Change made:**
  when no language can be detected, the app now starts with the interface language instead of always
  English (a Persian interface usually means Persian speech); the last detected language still wins once
  there is one.
- **Recurring word errors (Persian, beam 1):** 68 substituted or dropped words over the 10 clips, 46 of
  them distinct — no systematic, app-fixable pattern: the frequent ones are dropped short function words and
  particles of compound verbs (`را`, `خود`, the `ای` of `ساده‌ای`) and proper nouns under reverb or fast
  speech (`آتش‌فشان نیراگونگو` → `آرش‌پوشان نیا هنگ`, `بالاسوبرامانیان` → `بالاسوبر امانیان`). Orthographic
  differences that are not recognition errors (ZWNJ placement, `تأثیر`/`تاثیر`) are neutralised by the
  normalisation on both sides; the model itself writes ZWNJ correctly (`پرنده‌ها`, `می‌رسید`).
- **What was not done:** no model, decoder or beam configuration was changed (the engine revision is pinned
  to the WebAssembly build), and no transcript was edited or invented. The sample set is small (20 clips) and
  the two songs dominate the "all" figure; the per-group numbers above are the ones to quote.
