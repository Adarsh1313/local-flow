# Spec: Fine-tune the speech model to the owner's voice

Status: ready-for-agent · Branch base: `project-setup` · Date: 2026-12-05
Read first: CLAUDE.md, GLOSSARY.md, docs/research/voice-fine-tuning.md (the nine settled
**Decisions**; do not re-open them), docs/research/asr-fine-tuning-best-practices.md
(background, sources), design/DESIGN.md (for the Review queue and the Settings row).

## Problem Statement

Parakeet mishears the owner's names, tools and accent in the same ways, again and
again. The Dictionary patches single words after the fact, but cannot fix a word the
model never got right. The app already keeps 13 h of recordings (opt-in), but they
cannot train anything yet:

- The label is LocalFlow's *final* text, after Dictionary swaps, digits, `$` and bullets.
  For 934 of 1,001 clips it equals what Parakeet heard, so training on it teaches nothing.
- The raw Parakeet text, engine and model version were never saved.
- Many clips are far longer than the 5-20 s a trainer wants.
- Nothing measures whether a retrained model is better, or safely switches to it.

## Solution

A local-first pipeline with one deliberate exception (Decision 1: the owner's own
recordings may go to their own Drive and Colab, for training only; the app stays offline):

```
capture -> review -> prep -> (Colab: train, export) -> evaluate -> import -> switch -> monitor
```

1. The app saves the raw Parakeet text, engine, model version and a session id with every
   clip. Old clips get their raw text back by re-transcribing them locally.
2. An in-app **Review queue** plays a clip, shows the raw text, and the owner accepts or
   edits it into a *clean label* in Parakeet's own style (Decision 3).
3. A pure, tested **prep** step normalises labels, cuts clips into segments, splits by
   day (Decision 4), writes NeMo manifests plus a data hash, and zips them for Drive.
4. A **Colab notebook** in the repo (no data in it) fine-tunes the whole model (Decision 5),
   exports onnx-asr int8 files, and writes `report.json` (Decision 6).
5. A **report** scores stock vs new on the frozen test set and applies the four ship
   gates (Decision 7).
6. A **local import command** copies `models/myvoice-YYYY-MM-DD/` from Drive, checks
   files and hash, runs the speed gate on the Ryzen, and refuses any failed gate (Decision 8).
7. **Settings** gets "Speech model: Stock / My voice (date)", manual switch, automatic
   fallback to Stock if loading fails (Decision 8).
8. **Monitoring**: Fixes per 100 dictated words per model version, shown locally;
   retrain at >= 1 h new verified audio or when it worsens, at most monthly (Decision 9).

Whisper `small.en` is out of scope (later).

## Terms (add to GLOSSARY.md when slice 1 lands)

- **Raw text**: what the speech model returned, before cleanup, Dictionary and `textfx`.
- **Label**: the checked, clean text a clip is trained on. A clip is **verified** once the
  owner accepts or edits its label in the Review queue.
- **Review queue**: the in-app list of clips waiting for a label check.
- **Model version**: a short string naming the speech model that produced a clip
  (`parakeet-tdt-0.6b-v2-int8` for stock, `myvoice-2026-12-20` for a custom one).
- **Session id**: one id per app run, so clips from one sitting stay together.
- **Ship gate**: a pass/fail rule a new model must meet before it can be switched on.

## Data layout (all under gitignored `localflow/training/`, never committed)

- `<time>.wav` - the clip (unchanged).
- `metadata.jsonl` - append-only. First line for a clip:
  `{"audio", "text", "raw", "engine", "model", "session"}`. Later lines (a Fix) add
  `{"audio", "text"}`; the last `text` wins, `raw` and the rest come from the first.
  Old lines without `raw` stay valid.
- `review.jsonl` - append-only verdicts, last per clip wins:
  `{"audio", "label", "status": "accepted" | "edited" | "rejected", "at"}`.
  `rejected` = silence, music, another speaker; never trained on.
- `prep/<hash>/` - output of data prep (manifests, segments, zip, `data.json`).

Day for the split comes from the clip's file name (`YYYYMMDD-...`); no new field needed.

## User Stories

### Capture
1. As the owner, I want every new clip saved with Parakeet's raw text, the engine, the
   model version and a session id, so that I can later build a clean label and trace it.
2. As the owner, I want my 1,001 existing clips to get their raw text back by running
   Parakeet over them on this PC, so that the old hours are not wasted.
3. As the owner, I want old and new `metadata.jsonl` lines to keep working together.

### Review
4. As the owner, I want a Review queue that plays a clip and shows the raw text, so that
   I can fix it to what I really said.
5. As the owner, I want to accept, edit, reject or skip a clip with one key each.
6. As the owner, I want clips with a Fix, a Dictionary word or low confidence first.
7. As the owner, I want to see how many hours are verified out of the 1 h needed for the
   first run.

### Data prep
8. As the owner, I want labels normalised the same way every time (no bullets, `$`,
   Dictionary swaps, fillers, unknown characters), so that runs are comparable.
9. As the owner, I want long clips cut at pauses to <= 16 s segments.
10. As the owner, I want a day-based split (about 40 min train, 5 min validation, a
    frozen 15 min test set) plus 200 LibriSpeech test-clean clips, and the test set
    never changing between rounds.
11. As the owner, I want a data hash and one zip to upload to Drive, with a run
    reproducible from the hash.

### Train, evaluate, ship
12. As the owner, I want a notebook with exact steps and a 10-compute-unit cap per run,
    that resumes if Colab cuts it off.
13. As the owner, I want a report with WER (and a bootstrap interval resampling whole
    sessions), Dictionary-word recall, LibriSpeech change and speed, with each gate
    marked pass or fail.
14. As the owner, I want a command that imports a trained model, refuses any failed
    gate, and keeps Stock plus the last two custom models.
15. As the owner, I want a "Speech model" setting that lists only passed models, switches
    by hand, and falls back to Stock with a one-time notice if loading fails.
16. As the owner, I want Fixes per 100 words per model version, so that I can see
    whether the new model is better in real use.

## Implementation Decisions

- **Modules** (pure and tested unless noted): `clips.py` (capture, backfill, merged
  entries), `review.py` (queue order, verdict log, verified-hours), `dataprep.py`
  (normalise, segment, split, manifests, hash, zip), `evalreport.py` (scoring, bootstrap,
  gates), `modelstore.py` (import, validate, list, retention, fallback choice),
  `notebooks/voice_finetune.ipynb` (no data, no outputs), thin UI/wiring in `localflow.py`.
- **Raw text** is the string returned by `session.finish()` before `llm_cleanup` and
  `textfx.postprocess`. Engine name from the `Engine`; model version from a new
  `Engine.version` (stock id, or the custom folder name).
- **Session id**: 8 hex chars generated once per app run.
- **Backfill** uses the loaded stock engine, one clip at a time, resumable (skips clips
  that already have `raw`); marks `"raw_source": "retranscribed"`. Run from a Settings
  button or `python clips.py backfill`.
- **Normalise** (dataprep): drop `- ` bullets and line breaks, `$`, `%`-style Dictionary
  output is *not* reversed (those clips are only trusted after review); strip fillers
  and immediate repeats; keep case and punctuation; remove characters outside the
  tokenizer's set (`vocab.txt` letters, digits, basic punctuation). Scoring normalisation
  (lowercase, no punctuation) lives in `evalreport` only.
- **Segment**: <= 16 s. Cut at the longest silence (energy) near the target length, with a
  Parakeet word-timestamp pass to assign label words to segments. Clips that cannot be
  aligned confidently are excluded and counted in `data.json`, never guessed.
- **Split**: by day, deterministic from the clip names; test = frozen list stored in
  `training/prep/test_days.json` once chosen; train/validation never include test days.
- **LibriSpeech** forgetting set and LibriSpeech-PC replay are fetched inside the Colab
  notebook (public data), never by the app.
- **Colab**: NeMo 2.7.x pinned, LR 1e-5 to 3e-5, cosine, warm-up, best epoch by validation
  WER, 10-20% replay, L4 default, fp16 smoke test on a free T4, checkpoints to Drive each
  epoch with `resume_if_exists`, TensorBoard only. The notebook ends by writing
  `models/myvoice-YYYY-MM-DD/` in the onnx-asr int8 layout plus `report.json` and a model card.
- **Gates** (Decision 7), all on the int8 model: own test WER >= 10% relative better with a
  bootstrap interval excluding zero; Dictionary+Starter recall >= stock; LibriSpeech WER
  up <= 0.5 absolute; time per clip <= 110% of stock and int8 WER <= fp32 + 0.3.
- **Model store**: `localflow/models/` (add to .gitignore). Each folder's `report.json` holds its gate results (no separate index). `config.json` gets `speech_model` ("stock" or a
  folder name). Retention: Stock + last two custom.
- **Fallback**: `Engine` tries the chosen custom model; on any exception it loads stock,
  logs it, and the UI shows a one-time notice.
- **Monitoring**: `history.jsonl` lines gain `"model"`; a Fix already records which
  dictation it came from. Metric = Fixes / words x 100, grouped by model, shown in
  Settings next to the model picker.
- **Privacy**: nothing in the app uploads. Only the owner moves the zip to Drive. No
  user data (anything under `localflow/training/`, `localflow/models/`) is committed.

## Testing Decisions

- Pytest, run from `localflow/`: `.venv\Scripts\python -m pytest ..\tests`.
- Pure modules get tests first (tdd): normalisation rules, split by day (no leakage, test
  frozen), manifests and hash stability, WER and bootstrap on tiny known cases, each gate
  pass and fail, model import validation, fallback choice.
- UI slices: logic in pure modules is tested; the tkinter wiring is checked by running the
  app. Colab and real training are never run by the agent.
- No test touches the owner's real `training/` folder; use `tmp_path`.

## Out of Scope

- Whisper fine-tuning, adapters, a larger test set, automatic switching, any upload from
  the app, a cloud experiment tracker.

## Waiting on the owner

- `/design-grill` for the Review queue and the Settings "Speech model" row (DESIGN.md has
  no section for either) before slice 2 UI and slice 7 UI.
- Reviewing 1 h of clips, running the Colab notebook, copying the model back, switching.

## Owner steps (until the screens exist)

Run these from `localflow\` with `.venv\Scripts\python localflow.py <flag>` (stop the app first
for the first two; they load the speech model):

1. `--backfill-raw`: re-transcribe old clips (13 h of audio; leave it running).
2. Review ~1 h of clips in the Review queue (screen pending).
3. `--prep-data`: copy the printed zip to Drive `LocalFlow-training/data/`.
4. Colab: open `notebooks/voice_finetune.ipynb`, set `DATA_ZIP`, L4 GPU, Run all.
5. Copy `LocalFlow-training/models/myvoice-<date>/` to the PC, then `--import-model <folder>`.
6. Switch model by setting `"speech_model": "myvoice-<date>"` in config.json (Settings row pending).
7. `--model-stats` shows Fixes per 100 words per model and whether to train again.

## Progress

- [x] 1. Capture: `clips.py` saves raw text, engine, model version, session id; old
      clips get raw text by local re-transcription (`localflow.py --backfill-raw`, run by the owner)
- [x] 2. Review page (Settings > Review): progress card, older-clips Prepare, one clip at a
      time with Accept / Skip / Reject and keys, Training data, Models import (`ReviewPage` in
      `localflow.py`; wording and state in `speechui.py`, tested). Low confidence is not
      stored by onnx-asr, so "Fixed first, then Dictionary words" is the priority.
      Waiting on the owner: the real 1 h of checking.
- [x] 3. Local data prep (`dataprep.py`, tested; run by the owner after Review): normalise, segment, split by day, NeMo manifests, data hash, zip
- [x] 4. Colab notebook in the repo, no data in it (`notebooks/voice_finetune.ipynb`;
      written, parses, **not yet run**: the first Colab run is its test)
- [x] 5. Evaluation and ship-gate report (`evalreport.py`, tested; shipped inside the data
      zip as `tools/`, speed gate filled in by the import command)
- [x] 6. Local model import command plus the speed gate (`modelstore.py`, tested;
      `localflow.py --import-model <folder>`)
- [ ] 7. Settings "Speech model: Stock / My voice (date)" with fallback to Stock.
      Done: `speech_model` setting, `modelstore.choose/load`, Engine falls back to Stock with
      a notice. Waiting: the Settings row (needs `/design-grill`).
- [ ] 8. Monitoring: Fixes per 100 words per model version.
      Done: `monitor.py` records and scores per model, `retrain_due`, `localflow.py
      --model-stats`. Waiting: showing it in Settings (needs `/design-grill`).
