# Talky 20-sample benchmark set

A small, lawfully redistributable benchmark for the TinyASR Persian and English models:
20 clips (8-45 s, 16 kHz mono 16-bit WAV) with reference transcripts that were **not**
written, corrected or produced by an ASR model. Every reference either comes from the
dataset the clip was taken from (`reference_status: "dataset"`) or is the lyrics /
caption text that the source publishes for exactly the excerpt used (`"lyrics"`).
No clip needs `"unverified"`.

Files:

| file | content |
|---|---|
| `metadata.json` | array `samples` of 20 objects: `id`, `language` (`fa`/`en`), `type` (`natural`/`hard`/`song`), `duration_sec`, `reference`, `reference_status`, `source_url`, `licence`, `licence_url`, `authors`, `dataset`, `processing`, `sha256` (of the WAV) plus provenance fields (`source_file`, `source_sha256`/`source_sha1`, FLEURS text id, LibriSpeech speaker id, excerpt times, processing parameters) |
| `<id>.wav` | the clips, named `fa-natural-1..4`, `fa-hard-1..4`, `fa-song-1..2`, `en-natural-1..4`, `en-hard-1..4`, `en-song-1..2` |
| `selection.json` | which FLEURS test rows and MUSAN noise files were picked, and why |
| `../../tools/ci/build_samples.py` | builds the set from the sources (below) |
| `../../tools/ci/check_samples.py` | validates metadata and WAVs (`python3 tools/ci/check_samples.py`) |

## The 20 samples

<!-- sample-table-start -->
| id | type | duration (s) | source clip | reference status | processing |
|---|---|---|---|---|---|
| `fa-natural-1` | natural | 11.04 | FLEURS fa_ir 17342611941501474641.wav (text id 2005) | dataset | clean (16 kHz mono resample) |
| `fa-natural-2` | natural | 16.92 | FLEURS fa_ir 3868803746415015485.wav (text id 1714) | dataset | clean (16 kHz mono resample) |
| `fa-natural-3` | natural | 11.40 | FLEURS fa_ir 9190629676692668058.wav (text id 1949) | dataset | clean (16 kHz mono resample) |
| `fa-natural-4` | natural | 10.62 | FLEURS fa_ir 3489438708598302564.wav (text id 1770) | dataset | clean (16 kHz mono resample) |
| `fa-hard-1` | hard | 15.60 | FLEURS fa_ir 13460042915233419043.wav (text id 1900) | dataset | mixed MUSAN noise noise-free-sound-0020.wav at 8 dB SNR |
| `fa-hard-2` | hard | 18.16 | FLEURS fa_ir 2026006993333182018.wav (text id 1919) | dataset | simulated room reverb (synthetic IR, RT60 0.7 s, DRR 6 dB) |
| `fa-hard-3` | hard | 11.88 | FLEURS fa_ir 11182929400495354002.wav (text id 1892) | dataset | fast speech |
| `fa-hard-4` | hard | 31.56 | FLEURS fa_ir 14890906748085497354.wav (text id 1759) | dataset | pauses, quiet recording |
| `fa-song-1` | song | 16.50 | joje_jooje_talaee.ogg, 24.0-40.5 s | lyrics | جوجه طلایی (Golden Chick), Persian children's song |
| `fa-song-2` | song | 17.50 | joje_jooje_talaee.ogg, 85.0-102.5 s | lyrics | جوجه طلایی (Golden Chick), Persian children's song |
| `en-natural-1` | natural | 15.56 | LibriSpeech 2803/154320/2803-154320-0001.flac (speaker 2803) | dataset | clean (16 kHz mono resample from FLAC) |
| `en-natural-2` | natural | 16.35 | LibriSpeech 1462/170138/1462-170138-0024.flac (speaker 1462) | dataset | clean (16 kHz mono resample from FLAC) |
| `en-natural-3` | natural | 12.90 | LibriSpeech 6313/66129/6313-66129-0021.flac (speaker 6313) | dataset | clean (16 kHz mono resample from FLAC) |
| `en-natural-4` | natural | 14.94 | LibriSpeech 422/122949/422-122949-0023.flac (speaker 422) | dataset | clean (16 kHz mono resample from FLAC) |
| `en-hard-1` | hard | 15.90 | LibriSpeech 3536/23268/3536-23268-0001.flac (speaker 3536) | dataset | mixed MUSAN noise noise-free-sound-0441.wav at 8 dB SNR |
| `en-hard-2` | hard | 15.47 | LibriSpeech 1272/135031/1272-135031-0024.flac (speaker 1272) | dataset | simulated room reverb (synthetic IR, RT60 0.7 s, DRR 6 dB) |
| `en-hard-3` | hard | 9.40 | LibriSpeech 6241/66616/6241-66616-0010.flac (speaker 6241) | dataset | fast speech |
| `en-hard-4` | hard | 20.74 | FLEURS en_us 6923678949967639873.wav (text id 1983) | dataset | pauses |
| `en-song-1` | song | 30.80 | daisy_bell_favor_denoised.ogg, 36.0-66.8 s | lyrics | Daisy Bell (Harry Dacre, 1892), sung by Edward M. Favor (1894 wax cylinder, denoised transfer) |
| `en-song-2` | song | 30.00 | grand_old_flag_murray.ogg, 54.5-84.5 s | lyrics | You're a Grand Old Flag (George M. Cohan, 1906), sung by Billy Murray (1906 Edison cylinder) |
<!-- sample-table-end -->

## Sources and licences

| dataset | used for | licence | attribution |
|---|---|---|---|
| FLEURS (`fa_ir` and `en_us`, test split) - official release tarballs `https://storage.googleapis.com/xtreme_translations/FLEURS102/<config>.tar.gz`, also published as `google/fleurs` on Hugging Face | 9 speech clips (8 Persian, 1 English) | CC BY 4.0, https://creativecommons.org/licenses/by/4.0/ | FLEURS: Alexis Conneau, Min Ma, Simran Khanuja, Yu Zhang, Vera Axelrod, Siddharth Dalmia, Juan Pino, Michael Auli (Meta AI), 2022. FLEURS publishes no speaker ids; a row is identified by its file name and its FLEURS text id (several speakers may read the same text id). |
| LibriSpeech `dev-clean` - `https://www.openslr.org/resources/12/dev-clean.tar.gz` (sha256 `76f87d09...728ab3`) | 8 English speech clips | CC BY 4.0, https://creativecommons.org/licenses/by/4.0/ | LibriSpeech: Vassil Panayotov, Guoguo Chen, Daniel Povey, Sanjeev Khudanpur (2015). The recordings are LibriVox public-domain audiobooks; LibriSpeech identifies readers by speaker id only. |
| MUSAN, noise subset - `https://www.openslr.org/17/` (`musan/noise/`) | background noise for `fa-hard-1` and `en-hard-1` | CC BY 4.0, https://creativecommons.org/licenses/by/4.0/ | MUSAN: David Snyder, Guoguo Chen, Daniel Povey (2015); the noise recordings come from freesound.org contributors. |
| Wikimedia Commons: [جوجه طلایی (Golden Chick)](https://commons.wikimedia.org/wiki/File:%D8%AC%D9%88%D8%AC%D9%87_%D8%B7%D9%84%D8%A7%DB%8C%DB%8C.S85105.ogg) | `fa-song-1`, `fa-song-2` | Public domain - anonymous work made available to the public more than 50 years ago (Commons tags `PD-anon-50`, `PD-anon-70-EU`) | unknown author (Persian children's song, early 20th century); file uploaded by Commons user Golhaye Behesht, Persian timed captions by user EstherLoer |
| Wikimedia Commons: [Daisy Bell sung by Edward M. Favor (denoised)](https://commons.wikimedia.org/wiki/File:Daisy_Bell_sung_by_Edward_M._Favor_denoised.ogg) | `en-song-1` | Public domain - composition `PD-old`, performance `PD-US` + `PD-US-record-expired` (as tagged on Commons) | Harry Dacre (words and music, 1892); Edward M. Favor (performance, 1894 wax cylinder); denoising by Commons user Artoria2e5 |
| Wikimedia Commons: [Billy Murray - You're a Grand Old Flag](https://commons.wikimedia.org/wiki/File:Billy_Murray_-_You%27re_a_Grand_Old_Flag.ogg) | `en-song-2` | Public domain - composition and recording expired (Commons tags `PD-old-auto-record-expired`, `PD-old-auto-expired`) | George M. Cohan (music and lyrics, 1906); Billy Murray (performance, 1906 Edison cylinder) |

Every clip keeps its attribution in `metadata.json` (`authors`, `licence`, `licence_url`).
No NC, ND or ShareAlike material is used.

## Reference transcripts - where they come from

* **FLEURS** (`reference_status: "dataset"`): `reference` is the dataset's `transcription`
  column (punctuation removed, digits in Persian/ASCII form as FLEURS normalises them);
  `reference_raw` is FLEURS' `raw_transcription`. Both are copied verbatim from the
  release's `test.tsv`.
* **LibriSpeech** (`"dataset"`): the utterance line of the archive's `*.trans.txt`,
  verbatim (upper case, no punctuation, as LibriSpeech publishes it).
* **Songs** (`"lyrics"`): the lyrics text published on the Wikimedia Commons file page
  (جوجه طلایی) or the English timed captions published with the file (Daisy Bell,
  You're a Grand Old Flag). The excerpt of each clip is exactly the time window that the
  source's own timed captions give for that stanza / chorus, so the reference text is the
  text the source assigns to the audio in the clip. The lyrics themselves are public
  domain (1892, 1906, anonymous early 20th century).

## Processing

All clips are resampled to 16 kHz mono with ffmpeg and stored as 16-bit PCM.

* `clean` - nothing else is changed (levels are the source's).
* `mixed MUSAN noise <file> at 8 dB SNR` - a segment of the MUSAN noise file (offset
  recorded in `processing_detail.noise_offset_sec`) is added to the clean speech. The
  noise gain is set so that `10*log10(mean square of the speech / mean square of the
  noise segment) = 8 dB` over the whole clip; the result is peak-limited to -1 dBFS only
  if it would clip (`processing_detail.peak_limited`). The reference stays the clean
  transcript.
* `simulated room reverb` - the clean speech is convolved with a synthetic impulse
  response: a direct path plus exponentially decaying Gaussian noise with RT60 0.7 s and a
  direct-to-reverberant energy ratio of 6 dB (`numpy.random.default_rng(1234)`); the
  reverberant tail (up to 1 s) is kept, the result is peak-limited to -1 dBFS if needed.
* `excerpt` (songs) - a time range of the source recording (`source_start_sec`,
  `source_end_sec`); nothing else is changed. The song clips are therefore historical
  recordings (wax cylinders / early 20th century) with the noise of their medium.

## Regenerating the set

The clips that cannot be fetched directly everywhere are exported by
`.github/workflows/datasets.yml` (GitHub Actions; Hugging Face answers HTTP 429 to the
development sandbox, so HF-hosted data must go through a runner). The FLEURS loader
`gcs` streams the official tarballs and works from anywhere.

```sh
S=~/talky-sources                      # scratch directory for the sources
mkdir -p "$S"

# 1. FLEURS test rows listed in selection.json (streams ~3 GB fa_ir + ~1.8 GB en_us once)
python3 tools/ci/fleurs_export.py extract --loader gcs \
    --selection test-results/samples/selection.json --out-dir "$S/fleurs-clips"

# 2. MUSAN noise files listed in selection.json (streams the 11 GB archive once)
python3 tools/ci/musan_catalog.py extract \
    --selection test-results/samples/selection.json --out-dir "$S/musan-noise" --max-sec 60

# 3. LibriSpeech dev-clean (sha256-checked archive) and the three Commons
#    recordings (sha1-checked) are downloaded by --fetch; then the set is built
#    into test-results/samples and the table above is regenerated
python3 tools/ci/build_samples.py --sources "$S" --fetch --readme test-results/samples/README.md

# 4. Validate
python3 tools/ci/check_samples.py
```

Steps 1-2 are the `extract` stage of the workflow (artifact `fleurs-clips` and
`musan-noise`); `workflow_dispatch` with stage `catalog` produces the catalogues that were
used to pick the clips (annotations and acoustic statistics of every FLEURS test row,
statistics of every MUSAN noise file) without exporting audio. To pick other clips, edit
`selection.json` (`fleurs` and `musan` lists, the roles and the noise plan), run the two
extract commands and rebuild.

The catalogue used for the choice was produced with
`python3 tools/ci/fleurs_export.py catalog --loader gcs --configs fa_ir en_us --split test --out fleurs-catalog.json`
and `python3 tools/ci/musan_catalog.py catalog --out musan-noise-catalog.json`.

## Notes and limitations

* FLEURS has no speaker ids. The four Persian natural clips were chosen with different
  F0 medians (a crude proxy for different voices) and different text ids; it is not
  guaranteed that they are four different speakers.
* `fa-song-1` and `fa-song-2` are two stanzas of the same recording: it is the only
  Persian vocal recording with a public-domain status and lyrics published by the source
  that was found on Wikimedia Commons. Other Persian songs there are CC BY-SA, disputed,
  or public domain in Iran only.
* `en-hard-4` is the only English FLEURS clip; the other English speech clips are
  LibriSpeech read speech (studio quality), so the English "natural" set is easier than
  the Persian one, which comes from crowd-sourced FLEURS recordings.
* No transcript was checked by listening; the dataset transcripts and the source captions
  are used as published.
