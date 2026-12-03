# Fine-tuning a speech model to one voice: best practices

Research note, 2026-12-03. A teaching companion to
[voice-fine-tuning.md](voice-fine-tuning.md), which maps LocalFlow's own data and
pipeline. Each stage below says what the idea is in plain words, shows a LocalFlow
example, and gives current practice (2025–2026) with sources. Anything I could not
confirm from a primary source is marked **(unverified)**.

## Decision on record: training data may leave the machine

The owner decided on 2026-12-03 that their **own recordings may be uploaded to their
own Google Drive and used in Google Colab, for training only**. This is a deliberate
exception to the project rule "everything stays on the machine". The app itself stays
offline: it never uploads anything, and the trained model runs locally as today. No
experiment tracker that uploads data (Weights & Biases, ClearML) is used; logs stay in
TensorBoard or local MLflow files inside the Drive folder.

## The short version

- **It works, and people have done exactly this.** Two public projects fine-tuned
  Parakeet TDT 0.6B v2 on one person's voice. With about 5.3 h of their voice (plus 0.6 h of general English), word error
  rate on that person's tech sentences fell from 7.5% to 4.0% (about 47% fewer
  errors), and recall of their special terms rose from 65% to 80%. General English
  stayed about the same (1.23% → 1.47% on LibriSpeech). [Fritter]
- **Labels matter more than hours.** Training on the model's own output teaches it
  nothing about its own mistakes. The gain comes from corrected transcripts.
- **Start with full fine-tuning at a low learning rate, plus about 10% "replay" of
  general English.** That is what both public runs did. Adapters forget less, but
  there is no documented way to export them to the ONNX files LocalFlow loads.
- **Measure on a test set you never train on, split by recording session.**
- **Export to ONNX + int8 in the same file layout as the stock model** and onnx-asr
  loads it like the stock one.

## Words you'll meet

| Word | Plain meaning | LocalFlow example |
|---|---|---|
| Fine-tuning | Keep training a finished model on a small, specific dataset | Teach Parakeet your voice and your words |
| Label / transcript | The correct text for a clip | What you actually said in `20261201-0932.wav` |
| Epoch | One pass over all training clips | 2 h of clips, read once = 1 epoch |
| Learning rate (LR) | How big each weight update is | 3e-5 = tiny nudges, so it doesn't forget English |
| WER | Word error rate: (wrong + missing + extra words) ÷ words said | 4 errors in 100 words = 4% |
| Relative improvement | How much of the old error went away | 8% → 6% WER = 25% relative |
| Overfitting | Memorising the training clips instead of learning the voice | Perfect on training clips, worse on new ones |
| Catastrophic forgetting | Getting worse at what it knew before | Your voice improves, someone else's gets worse |
| Checkpoint | A saved copy of the model mid-training | Saved to Drive each epoch, so a Colab cut-off loses little |
| Manifest | NeMo's list of training clips, one JSON line each | `{"audio_filepath": "...", "duration": 9.4, "text": "..."}` |
| Adapter / LoRA | A small add-on trained instead of the whole model | ~1% of the weights; the rest stay frozen |
| Quantisation (int8) | Storing weights as 8-bit integers to run faster on CPU | The 2.4 GB encoder becomes 652 MB |

## Stage by stage

### 1. Capture

**Idea.** Every training example is audio plus text. Save enough about each clip to
make a good label later and to trace it back.

**LocalFlow today.** `clips.py` saves the WAV and `{"audio", "text"}` where `text` is
the *final* text, after the Dictionary and `textfx` have changed it.

**Best practice.**
- Store the raw model output, the final text, the engine and model version, and a
  session id. Raw output is what a label should be compared with; the session id is
  needed for a fair split (stage 5).
- Decide **verbatim or clean** targets up front. Fritter trained clean targets on
  disfluent takes, and the model learned to drop some "um"s and repeats. [Fritter]
  For dictation, clean (without fillers) is usually what you want.

### 2. Label

**Idea.** The model can only learn what the label says. If the label is its own
guess, it learns nothing new and may reinforce its mistakes (this is called
*self-training*, or *pseudo-labelling*).

**LocalFlow today.** 934 of 1,001 labels equal Parakeet's own output. Only 67 were
corrected.

**Best practice.**
- Pseudo-labels work at scale only with strict filtering: Distil-Whisper kept only
  pseudo-labels that passed a WER filter. [Distil-Whisper] Parakeet v2 itself was
  trained on ~110k h of pseudo-labels plus ~10k h of human labels. [model card]
- For one person, the gain comes from **human-corrected transcripts of the cases the
  model gets wrong**. Prioritise clips with a Fix, Dictionary words or low confidence.
- A practical review pattern: show the raw text, play the audio, accept or edit.
  Auto-accept only when two engines agree (for example Parakeet and Whisper within a
  small WER) and send disagreements to review. [sizeup #728, a design, not a measured
  result]
- **How much?** Fritter got a 47% relative gain on tech sentences with 5.3 h of own voice. Google's Euphonia work
  (disordered speech, a harder case) saw most speakers reach the target with
  18–20 min. [Euphonia] Adapter tutorials claim results from 30 min. [NeMo adapters]
  So 1–3 h of verified audio is a realistic first target; more helps. (Fritter's numbers are for its v1.0 run; later versions are not benchmarked.)

### 3. Curate and normalise

**Idea.** Remove clips that would teach the wrong thing, and make every label follow
one consistent style.

**Best practice.**
- Drop silence, music, other speakers, clips whose label and model output disagree
  wildly (very high CER), and clips with an implausible characters-per-second rate.
  (Common practice; no single authoritative threshold, **unverified**.)
- **Two kinds of normalisation, don't mix them up:**
  - *Training targets* follow the model's own output style. Parakeet v2 writes
    punctuation and capitals, so targets are cased and punctuated, and contain only
    characters its tokenizer knows. A character outside the tokenizer silently becomes
    `⁇`. [NeMo issue 14140] For LocalFlow: no `- ` bullets, no `$`, no Dictionary
    swaps, because `textfx.postprocess` adds those after the model.
  - *Scoring* lowercases and strips punctuation on both sides before WER, Open ASR
    Leaderboard style. [Open ASR Leaderboard] [HF Audio Course]
- Do normalisation in one script with tests, so every run uses the same rules.

### 4. Segment

**Idea.** Training works best on short clips. A 5-minute clip uses a lot of GPU memory
and gives the model one blurry example instead of many sharp ones.

**LocalFlow today.** Median clip is 30 s; 534 clips are longer; the longest is 473 s.

**Best practice.**
- Cut long clips at pauses into segments of roughly 5–16 s. NeMo's example config
  drops anything over 16.7 s, and Whisper can't take more than 30 s. [NeMo configs]
  [HF Audio Course]
- To know where each word is, use **forced alignment**: given audio and the correct
  text, find each word's start and end. The NeMo Forced Aligner works only with CTC or
  hybrid models, **not** pure TDT models like Parakeet v2. [NFA docs] Use a hybrid
  model (for example `stt_en_fastconformer_hybrid_large_pc`) for alignment only.
  Using Parakeet's own word timestamps instead is possible but **unverified** as a
  practice.

### 5. Split

**Idea.** Keep some data the model never sees, so you can tell whether it learned your
voice or just memorised your clips. Three parts:
- **train**: the model learns from it.
- **validation**: checked after each epoch, to pick the best checkpoint.
- **test**: checked once at the end, to decide whether to ship.

**The trap for one speaker.** If you dictate the same sentence twice in one session
and one copy lands in train and the other in test, the test score looks great and
means nothing. This is called *leakage*.

**Best practice.**
- Split by **session or day**, not by clip. The public Parakeet runs used a random
  1-in-16 split, which probably flatters their validation scores. [Fritter] [Sabich]
- Keep the test set fixed across rounds so model versions are comparable.
- Small test sets are noisy. Report a **bootstrap confidence interval**: resample the
  test set many times and see how much WER moves. Resample whole sessions, not single
  clips, because clips from one session are alike. [Bisani & Ney] [Liu & Peng]
- Keep a small **public forgetting set** (Fritter used 200 LibriSpeech clips) to catch
  the model getting worse at English in general.

### 6. Train

**Idea.** Start from the stock Parakeet weights and nudge them with your data for a few
epochs, keeping the best checkpoint.

**Full fine-tuning vs adapters**

| | Full fine-tuning | Adapters (NeMo) / LoRA (Whisper) |
|---|---|---|
| What trains | All ~600M weights | ~0.5–1% extra weights; the rest frozen |
| Ceiling | Higher | A bit lower ("learns less, forgets less") |
| Forgetting risk | Higher; manage with low LR, few epochs, replay | Lower |
| GPU memory | More | Less |
| Export to onnx-asr | Same graph as stock: documented path | NeMo adapters: no documented export or merge (**unverified** that it works) |
| Used by the public Parakeet runs | Yes | No |

For Whisper, LoRA *can* be merged back into the weights before conversion, so the
export problem doesn't exist there. [PEFT int8 ASR guide]

**Recipe the public Parakeet v2 runs used** [Fritter] [Sabich]:
- NeMo 2.7.3, `speech_to_text_finetune.py`, `init_from_pretrained_model=nvidia/parakeet-tdt-0.6b-v2`.
- Tokenizer unchanged (so `vocab.txt` and the decoder stay the same).
- AdamW, LR 3e-5, cosine schedule, 10% warm-up, 20 epochs, batch 16, bf16.
- About 10% general English ("replay") mixed in: LibriSpeech-PC, cased and
  punctuated. Sabich also used 0.9×/1.1× speed perturbation.
- Best epoch was 17–18 of 20. Time: 38 min (6.5 h data incl. replay) and 91 min (21.6 h) on one
  48 GB L40S.
- NeMo docs give LR 1e-4 to 1e-5 for fine-tuning, and warn to replace a Noam schedule
  with cosine or constant so warm-up doesn't push the LR high again. [NeMo fine-tuning]

**On Colab's GPUs.**
- T4 (free): Turing, **no bf16**, so use fp16 (`trainer.precision=16-mixed`). The model
  card doesn't list Turing as supported, and fp16 with the RNNT loss can be fragile.
  Whether a full fine-tune fits in 15 GB is **unverified**. Memory levers: small batch
  plus gradient accumulation, `max_duration` ≈ 16 s, `fuse_loss_wer: true` with a small
  `fused_batch_size`. [NeMo configs]
- L4 (22.5 GB) or A100: bf16, the setting the public runs used. Safer first choice.
- Expect about 1–2 GPU hours on L4/A100 for 2–13 h of audio (scaled from the runs above).

**Forgetting, in one list.** Low LR, few epochs, best-epoch early stopping, ~10%
replay of general English, or adapters. Even with replay, Fritter lost a little on
LibriSpeech (+0.24 points) and long-form audio (+1.1). [Fritter]

### 7. Evaluate

**Idea.** Decide with numbers, written down before training, whether the new model is
better.

**Metrics.**
- **WER** with `jiwer`, after scoring normalisation. Also CER (same idea per character).
- **Term error rate.** There is no single standard. Two published definitions:
  *Entity Error Rate* = 1 − recall of terms, where a term counts only if all its words
  are right; *Keyword Error Rate* counts misses and extra insertions over the term
  occurrences. [arXiv 2604.00610] [arXiv 2611.10852] The Parakeet runs report term
  recall. For LocalFlow, the term list is the Dictionary and Starter words.
- **Forgetting:** WER on the public set.
- **Speed:** time per clip on the Ryzen after int8 export.

A *gate* is a pass/fail rule like "own-voice WER improves by at least 15% relative and
LibriSpeech WER worsens by at most 5% relative". Decide the gates before the first run.

### 8. Export

**Idea.** Training produces a `.nemo` file (PyTorch). LocalFlow runs ONNX through
onnx-asr, so convert it, then shrink it to int8.

**Best practice.** [onnx-asr conversion guide] [istupakov/parakeet-tdt-0.6b-v2-onnx]
- `model.export(...)` on the fine-tuned model, then write `vocab.txt` and `config.json`
  as the onnx-asr guide shows.
- Match the published v2 layout exactly: `encoder-model.onnx` (+ `.onnx.data`),
  `decoder_joint-model.onnx`, `encoder-model.int8.onnx`,
  `decoder_joint-model.int8.onnx`, `vocab.txt`, `config.json`
  (`"model_type": "nemo-conformer-tdt"`, `features_size` 128, `subsampling_factor` 8).
- Whether NeMo's export writes the two prefixed files directly from one call is
  **unverified**: check the output folder.
- int8: onnxruntime `quantize_dynamic`, the recommended mode for transformer-style
  models. "Quantization is not a loss-less transformation", and there is no published
  WER for Parakeet int8, so measure fp32 vs int8 on your own test set. [onnxruntime]
- Whisper: merge LoRA, then `ct2-transformers-converter --quantization int8`.
  [faster-whisper README] [CTranslate2]

### 9. Ship

**Idea.** Let the app use the new model without risking the old one.

**Best practice.** Versioned model folders, a setting to choose stock or custom, and an
automatic fall back to stock if the custom model fails to load. Keep every shipped
model's folder until the next one has proven itself. (Standard practice; no single
source.)

### 10. Monitor and retrain

**Idea.** Test-set scores are a forecast. Real use is the truth.

**Best practice.** Track a live, local metric per model version: in LocalFlow, Fixes
per 100 dictated words. Retrain when enough new verified audio has built up, not on a
calendar alone; keep the test set fixed so rounds compare fairly.

## Experiment tracking

**Idea.** Every training run should be repeatable and comparable: what data, what
settings, what result.

- NeMo's `exp_manager` writes TensorBoard logs by default; MLflow, W&B and ClearML are
  off by default. Local TensorBoard or MLflow keeps everything in your Drive folder.
  [NeMo exp_manager]
- Log per run: the resolved config, a hash of the manifests, the git commit, NeMo and
  PyTorch versions, the seed, validation WER per epoch, and the final test report.
  The public model cards record exactly these. [Fritter] [Sabich]
- `exp_dir` on mounted Drive plus `resume_if_exists: true` lets a cut-off Colab session
  continue from the last checkpoint.

## Colab compute

- Google's FAQ confirms Google AI plans include a monthly allotment of Colab compute
  units, pooled with any Colab Pro units; the amount isn't stated there. [Colab FAQ]
  "200 units a month" comes from third-party reports (**unverified**): check
  Colab → Resources.
- Burn rates (third-party, 2026): T4 ~1.2 units/h, L4 ~1.7–1.9, A100 40 GB ~5.4.
  [McCormick] [Copes] So 200 units ≈ 117 L4 hours, or ≈ 37 A100 hours: plenty for a
  few runs a month.
- Free notebooks run up to 12 h and can be cut off when idle. [Colab FAQ]

## Learning path

1. Hugging Face Audio Course, unit 5 (fine-tuning ASR and evaluating with WER): the
   clearest beginner walk-through, using Whisper. [HF Audio Course]
2. NeMo ASR fine-tuning docs, then the ASR adapters notebook. [NeMo fine-tuning]
   [NeMo adapters]
3. The Fritter and Sabich model cards: short, honest, real numbers for this exact model.
4. Open ASR Leaderboard paper, for how to measure fairly. [Open ASR Leaderboard]

## Open questions to settle by experiment

1. Does a full fp16 fine-tune run on a free T4 without running out of memory or
   producing NaN? At what batch size?
2. How much accuracy does int8 lose on the owner's test set?
3. Does `model.export()` write onnx-asr's file names directly?
4. Does the Colab balance actually show the Google AI Pro units?

## Sources

- [model card] Parakeet TDT 0.6B v2: https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2
- [NeMo fine-tuning] https://docs.nvidia.com/nemo/speech/latest/asr/fine_tuning.html
- [NeMo configs] https://docs.nvidia.com/nemo/speech/latest/asr/configs.html
- [NeMo exp_manager] https://docs.nvidia.com/nemo/speech/latest/core/exp_manager.html
- [NFA docs] https://docs.nvidia.com/nemo/speech/latest/tools/nemo_forced_aligner.html
- [NeMo adapters] https://github.com/NVIDIA-NeMo/Speech/blob/main/tutorials/asr/asr_adapters/ASR_with_Adapters.ipynb
- [NeMo issue 14140] https://github.com/NVIDIA-NeMo/Speech/issues/14140
- NeMo issue 16446 (single-speaker v2 fine-tune discussion): https://github.com/NVIDIA-NeMo/Speech/issues/16446
- [Fritter] https://huggingface.co/Fritter-ASR/Fritter
- [Sabich] https://huggingface.co/Hebrish/Sabich · white paper (figures only partly readable): https://hebrish.app/whitepaper/hebrish-release-1-whitepaper.pdf
- [sizeup #728] https://github.com/actualsecurity/sizeup/issues/728
- [onnx-asr] https://github.com/istupakov/onnx-asr · source: https://raw.githubusercontent.com/istupakov/onnx-asr/main/src/onnx_asr/models/nemo.py
- [onnx-asr conversion guide] https://istupakov.github.io/onnx-asr/conversion/
- [istupakov/parakeet-tdt-0.6b-v2-onnx] https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx
- [onnxruntime] https://onnxruntime.ai/docs/performance/model-optimizations/quantization.html
- [PEFT int8 ASR guide] https://huggingface.co/docs/peft/main/task_guides/int8-asr
- [HF Audio Course] https://huggingface.co/learn/audio-course/chapter5/fine-tuning
- [faster-whisper README] https://github.com/SYSTRAN/faster-whisper
- [CTranslate2] https://opennmt.net/CTranslate2/quantization.html
- Adapters against forgetting in E2E ASR: https://arxiv.org/abs/2203.16082
- Residual adapters for atypical/accented speech: https://arxiv.org/abs/2109.06952
- [Euphonia] https://arxiv.org/abs/2110.04612 · https://research.google/blog/personalized-asr-models-from-a-large-and-diverse-disordered-speech-dataset/
- LoRA Learns Less and Forgets Less: https://arxiv.org/abs/2405.09673
- [Distil-Whisper] https://arxiv.org/abs/2311.00430
- [Liu & Peng] blockwise bootstrap for WER: https://arxiv.org/pdf/1912.09508
- [Bisani & Ney] bootstrap CIs for WER: https://www-i6.informatik.rwth-aachen.de/~bisani/bootlog.html
- [Open ASR Leaderboard] https://arxiv.org/html/2510.06961v2
- [arXiv 2611.10852] keyword error rate: https://arxiv.org/pdf/2611.10852
- [arXiv 2604.00610] entity error rate (abstract only, **unverified** in full)
- [Colab FAQ] https://research.google.com/colaboratory/faq.html
- [McCormick] https://mccormickml.com/2024/04/23/colab-gpus-features-and-pricing/
- [Copes] https://flaviocopes.com/google-colab.md
- T4/bf16 note: https://huggingface.co/lightware-dev/parakeet-tdt-0.6b-v3
- fp16 RNNT segfault report: https://discuss.huggingface.co/t/help-needed-segmentation-fault-when-fine-tuning-nemo-stt-fa-fastconformer-hybrid-large/169486
- NVIDIA Riva Parakeet fine-tune tutorial (page returned 404 when fetched): https://docs.nvidia.com/deeplearning/riva/user-guide/docs/tutorials/asr-finetune-parakeet-nemo.html
- DrivenData Parakeet fine-tune tutorial (search snippet only): https://community.drivendata.org/t/new-tutorial-finetuning-parakeet-with-nemo/11384
