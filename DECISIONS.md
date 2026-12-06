# Decisions

The choices behind LocalFlow, one line each. Longer reasoning lives in [docs/specs/](docs/specs/) and [docs/research/](docs/research/).

## Speech

- **Parakeet TDT 0.6B on the CPU, not Whisper small on the GPU**, because it was faster on this laptop (0.15 s against 0.58 s), punctuated better and left the 3 GB GPU free. Whisper stays for other languages.
- **Transcribe while you talk, cutting at pauses, not once at the end**, because one pass took 3.2 s for 16 s of speech and 17 s for a minute on this CPU. The cost was false sentence breaks, fixed with join-repair rules and a 0.7 s pause threshold.
- **A dictionary that fixes words after recognition, not hotword boosting**, because hotword decoding for Parakeet returned empty or garbled text about one time in five.
- **Ollama clean-up is optional and local-only**, because the default path must work with no extra install and no network.

## Text

- **Rule-based lists, numbers and fillers, not an LLM**, because rules are predictable, offline and take about 1 ms. An LLM would add 1 to 3 s to every dictation.
- **Common words only swap next to the words they were learned with**, because learning "New → Neu" once turned every "new" into "Neu". Edits between two everyday words are only learned the second time.
- **About 350 built-in Starter words**, because names like ChatGPT or Bengaluru should be right on day one.

## Controls

- **Right Ctrl, not Fn**, because on most Windows laptops Fn is handled by the keyboard and never reaches Windows.
- **Ctrl+Alt+V for recent transcripts, not Alt+Shift+V**, because overlay apps swallowed Alt shortcuts. Found by testing.
- **Keep the mic open for a minute after dictating**, because Bluetooth earbuds take about a second to switch modes and were cutting off first words. Trade-off: the Windows mic icon stays on, so it's a setting.
- **A wake-word model for "Hey Jarvis", not matching short bursts of speech**, because burst matching needed a raised voice. The model hears a normal voice and only runs while there's sound, so idle CPU stays near zero.
- **Voice Commands run offline with no AI**, because the point is a fast, private replacement for what "Hey Cortana" used to do. [Spec](docs/specs/voice-commands.md)

## Build and privacy

- **Build my own, not reverse-engineer Wispr Flow**, because its speech runs in the cloud, so there is no local model to take, and I wanted something I could own and open-source.
- **No cloud calls, accounts or telemetry**, because the whole reason for the project is that voice stays on the machine. Only `setup.bat` downloads, once.
- **Personal recordings, history and dictionary are git-ignored**, because open-source code should never carry anyone's data.
- **All audio restarts run on one dedicated thread**, because Windows audio objects belong to the thread that creates them. Doing it elsewhere made every mic report "not available".
- **A Tkinter UI drawn from design tokens (the "Graphite Capsule" look)**, because it should feel native on Windows 11, and a token file keeps the code and the design in step. Picked from three rendered directions. [Design](design/DESIGN.md)
- **Logic split into small tested modules** (clean-up, dictionary, Commands, wake word), with the UI still in one file, because the pure parts are the ones worth testing.
