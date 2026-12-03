# Fine-tuning the speech model to one voice

Research note, 2026-12-03. Question: should LocalFlow fine-tune Parakeet (and Whisper as
the fallback engine) on the owner's voice, and what would a production-grade pipeline for
that look like?

## Answer

Yes. Fine-tuning the speech model is the right way to fix mishearings. The Qwen "AI
cleanup" option is a different stage: a text model that rewrites the transcript after
the speech model has produced it. It can fix grammar and self-corrections, but it never
hears the audio, so it can't recover a word the speech model got wrong. The two can
coexist. Fine-tuning comes first because it fixes the root cause.

The two hardest parts are not GPU time:

1. **Labels.** The 13 hours already recorded are labelled with LocalFlow's own output,
   not with what was said.
2. **Privacy.** Training in Colab means uploading voice recordings, which breaks the
   "everything stays on the machine" rule. This needs an explicit decision.

## What we already have

Measured from `localflow/training/` on 2026-12-03:

| | |
|---|---|
| Clips | 1,001 (1,068 metadata lines) |
| Audio | 13.2 hours, 16 kHz mono WAV |
| Median clip | 30 s; 534 clips are longer than 30 s, the longest 473 s |
| Labels corrected by a Fix | 67 clips |
| Labels containing the bad "tWo" swap | 50 |
| Labels with list formatting (line breaks) | 65 |

The label problem has three parts:

- **Labels are LocalFlow's own output.** For 934 of 1,001 clips the label is exactly
  what Parakeet heard, so training on it teaches the model nothing new. At worst it
  reinforces its mistakes (self-training).
- **Labels are post-processed.** They include Dictionary swaps (including the bad
  "tWo"), digits, `$`, `%`, ranges and `- ` bullets. The model should learn to write
  what Parakeet writes before `textfx.postprocess`, because postprocess runs again
  after it.
- **Clips are too long.** Many clips run past 30 s. Training wants segments of about
  5–20 s, so long clips must be cut using word timestamps.

## Compute

- **Google AI Pro includes Colab compute.** Since 2026-09-22, paid Google AI Pro plans
  are reported to include about 200 Colab compute units a month. That is roughly 13–30
  A100 hours, or more on an L4. It's not included during a free trial, and it rolls out
  gradually. Check the balance in Colab → Resources. All of this comes from secondary
  sources; I didn't find Google's own page.
- **Free Colab** gives a T4 (16 GB, fp16 only), but GPUs are not guaranteed and
  sessions can be cut off. That's usable if checkpoints are saved to Drive often.
- **Expected job size.** About 10–15 h of audio, a few epochs, and a 0.6B model: about
  1–2 hours on an A100 or L4, and roughly 3–5× longer on a T4. One run costs a small
  share of the monthly units.
- **The local GTX 1050 (3 GB) can't fine-tune a 0.6B model.** It only runs inference,
  as today.

## Pipeline

```
capture → label → curate → segment → split → train → evaluate → export → ship → monitor
   ↑                                                                             │
   └───────────────────────── next round, about monthly ─────────────────────────┘
```

1. **Capture (app change).** Save the *raw* Parakeet text in `metadata.jsonl`
   alongside the final text, plus the engine, the model version and a session id.
   Without the raw text there is no way to get a clean label.
2. **Label (app change).** Add a review queue: play a clip, show the raw text, and
   accept or edit it. The edit becomes a verified label in Parakeet's own style
   (punctuated and capitalised, numbers as spoken words or digits, no lists). History
   Fixes feed this queue too. Target: 2–3 h of verified audio to start. Prioritise
   clips with a Fix, with names from the Dictionary, or with low confidence.
3. **Curate.** Drop clips that are silence, music or another speaker, and drop
   labels the model would never produce (bullets, `$`). Normalise labels with one
   script that runs the same way every time and has tests.
4. **Segment.** Cut clips over 20 s at pauses, using Parakeet word timestamps (or the
   NeMo forced aligner on the verified text). Write a NeMo JSON manifest:
   `{"audio_filepath", "duration", "text"}`.
5. **Split.** Split by **day or session**, not by clip, so near-duplicate sentences
   don't leak into the test set. Hold out about 45 min of verified audio as the test
   set and never train on it. Add a small public English test set (for example a
   LibriSpeech test-clean subset) to catch forgetting.
6. **Train (Colab).**
   - NeMo `speech_to_text_finetune.py`, starting from `nvidia/parakeet-tdt-0.6b-v2`.
   - Keep the tokenizer, so the vocabulary and decoder stay the same and the export
     path doesn't change.
   - Learning rate 1e-5 to 5e-5 (NeMo suggests 1e-4 to 1e-5 for fine-tuning) with
     warm-up, SpecAugment on, a few epochs, and early stopping on held-out WER.
     Mixed precision: fp16 on a T4, bf16 on an L4 or A100.
   - Compare against **adapters** (NeMo ASR adapters, similar to LoRA). They are
     small and forget less, and they are the safer choice with only a few hours of
     verified audio.
   - Pin the NeMo and PyTorch versions and the data snapshot hash in the notebook, so
     a run can be repeated.
7. **Evaluate.** Ship only if all four checks pass:
   - WER on your held-out test set improves clearly (for example by 15% or more,
     relative).
   - The error rate on Dictionary and Starter words improves. These are the words
     that matter most.
   - WER on the public set doesn't get more than about 5% worse (relative).
   - Speed after int8 export on the Ryzen 5 3550H is unchanged. It should be, since
     the architecture is the same.
8. **Export.** `ASRModel.restore_from(...).export(...)` produces separate
   encoder and decoder-joint ONNX graphs and `vocab.txt`. Then apply ONNX Runtime
   dynamic int8 quantisation. onnx-asr loads a local folder:
   `onnx_asr.load_model("nemo-parakeet-tdt-0.6b-v2", "<dir>", quantization="int8")`.
   Confirm the exact file names against the onnx-asr conversion guide.
9. **Ship (app change).** Add a setting: "Speech model: Stock / My voice (date)". The
   app keeps the stock model and switches back automatically if the custom one fails
   to load. Models are versioned folders.
10. **Monitor.** The live metric is **Fixes per 100 dictated words**, per model
    version. It's local and needs no telemetry. If it gets worse, switch back.

## Whisper (fallback engine)

The same data and manifests work for Whisper. Train `small.en` with Hugging Face
`transformers` plus LoRA, merge the adapter, then convert to CTranslate2 with int8 for
faster-whisper. Do this only after Parakeet works, because Whisper is not the default
engine.

## Decisions for the owner

1. **Privacy.** Allow uploading your own recordings to your Google Drive and Colab
   for training only? The alternative is renting a GPU and deleting it afterwards,
   which has the same problem. No local option exists with this hardware.
2. **Verification effort.** Are you willing to review about 2–3 h of clips in a
   review queue? Without verified labels the gains will be small.
3. **Scope.** Parakeet only first (recommended), Whisper later.

## Sources

- NVIDIA NeMo ASR fine-tuning docs: https://docs.nvidia.com/nemo/speech/latest/asr/fine_tuning.html
- Parakeet TDT 0.6B v2 model card: https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2
- onnx-asr (local models, conversion guide): https://pypi.org/project/onnx-asr/ · https://istupakov.github.io/onnx-asr
- Example Parakeet fine-tune exported for onnx-asr: https://huggingface.co/OpenVoiceOS/primeline-parakeet-onnx
- Google AI Pro Colab units (secondary reports): https://dijitalturk.com/en/blog/google-is-giving-google-ai-pro-subscribers-200-colab-compute-credits-e/ · https://www.aipromonow.com/en/promos/google-ai-plan-colab-premium-benefits-sep2026
- Colab free tier limits: https://freakyjolly.com/google-colab-free-gpu-limits/
