# Architecture

LocalFlow is one Python process: a keyboard hook, an audio thread, a speech model and a Tkinter UI.

## Code map

| File | What it does |
|---|---|
| `localflow/localflow.py` | The app: settings, microphone and audio thread, recording session, speech engines, paste, the Tk UI (pill, hover bar, settings, picker, tray). About 4,500 lines; search it by class or function. |
| `localflow/textfx.py` | Pure text clean-up: fillers, numbers as digits, spoken lists, joining phrases |
| `localflow/dictionary.py` | The self-learning dictionary and its guardrails for everyday words |
| `localflow/starter.py` | The built-in Starter words |
| `localflow/wake.py` | The "Hey Jarvis" wake-word listener (openWakeWord model) |
| `localflow/commands.py` | Voice Commands logic: pure, tested |
| `localflow/winactions.py` | The Windows side of Commands: apps, media, volume, places |
| `localflow/clips.py` | Optional recordings kept with corrected text, for later training |
| `design/` | `DESIGN.md`, `tokens.css`, `system.html`. The constants block in `localflow.py` mirrors the tokens |
| `tests/` | pytest. `test_winactions.py` drives the real desktop and is opt-in (`-m windows`) |

## One dictation

```mermaid
flowchart LR
    K[Hold key / double-tap / wake word] --> S[Session<br/>cuts audio at pauses]
    M[Microphone<br/>WASAPI, kept warm] --> S
    S -->|phrases while you talk| P[Parakeet TDT 0.6B<br/>ONNX int8, CPU]
    P --> J[Join phrases<br/>repair false breaks]
    J --> Q{Command?}
    Q -->|yes| A[Windows actions]
    Q -->|no| T[Clean-up<br/>fillers, dictionary, numbers, lists]
    T --> V[Paste into the app you were in]
    V --> C[Correction watcher<br/>UI Automation]
    C -->|names you fix| D[(Dictionary)]
    D --> T
    V --> H[(History)]
```

1. **Capture.** `sounddevice` over WASAPI. The mic stays open for a minute after use, with a 0.3 s pre-roll, so Bluetooth switching doesn't eat first words.
2. **Cut.** The session splits audio at pauses (0.7 s) and sends each phrase to the model while you keep talking.
3. **Recognise.** `onnx-asr` runs Parakeet (int8) on the CPU. `faster-whisper` is the GPU and multilingual option.
4. **Decide.** After the wake word, the text is checked for a Command. If it is one, Windows acts and nothing is pasted.
5. **Clean and paste.** Rules tidy the text, then it goes in via the clipboard and Ctrl+V. The clipboard is restored later, and only if unchanged.
6. **Learn.** A UI Automation watcher reads back what you corrected in the target field and teaches the dictionary.

## Safety nets

- **Audio hangs:** all audio-system restarts run on one dedicated thread, stuck opens are time-limited, and a hung mic start is detected and retried once.
- **Bluetooth stalls:** streams are aborted rather than stopped, with a fall-back to the laptop mic.
- **Sleep and wake:** the see-through windows are rebuilt after a resume gap, because Windows stops compositing them.
- **Privacy:** the only network use is the optional Ollama call on `localhost`. User data files are git-ignored.
