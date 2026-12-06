# LocalFlow

*Dictation that never leaves your laptop.*

> You're mid-sentence in an email, hands on the keys, and the thought won't wait for you to type it.
> The apps that fix this send your voice to a server, and stop after a few thousand free words.

LocalFlow is hold-to-talk dictation for Windows: hold a key, speak, let go, and clean punctuated text appears wherever your cursor is. It runs entirely on the laptop, in about 0.2 seconds once you stop talking.

![Hold Right Ctrl and talk: your speech is cut at pauses, turned into text by a local model, cleaned up and pasted](docs/assets/hero.png)

## Why I built it

I dictate a lot: emails, prompts for AI tools, notes. Wispr Flow showed me how good dictation can feel. But it sends audio to the cloud, and the free tier stops at 2,000 words a week.

My laptop is a 2019 budget gaming machine: a 4-core CPU and a GPU with 3 GB of memory. Everything people call fast dictation assumes better hardware than that.

So I asked a different question: what is the best dictation I can get from a machine that "shouldn't" run it? The answer turned out to be a small speech model on the CPU, started while you are still talking.

Private, free, and on the laptop I actually own.

## What it does

- **Hold to talk, anywhere.** Hold Right Ctrl, speak, release. Or double-tap for hands-free.
- **Text that's already tidy.** Punctuation and casing, no "um", spoken lists become real lists, "twenty twenty six" becomes 2026.
- **A dictionary that learns.** Fix a misheard name once and it's right from then on.
- **Say "Hey Jarvis" to run the PC.** "Open Spotify", "pause", "volume 30", "close everything". Offline, like the rest.
- **A smart microphone.** It picks the best mic, survives Bluetooth hiccups and switches when a headset connects.

## How it's built

Python 3.12, a Tkinter UI, and a local speech model.

- **NVIDIA Parakeet on the CPU**, not Whisper on the GPU: faster here (0.15 s against 0.58 s) and it keeps the GPU free. Whisper stays as the option for other languages.
- **Transcribe while you talk.** Audio is cut at pauses and sent off in pieces, so a long dictation is as quick as a short one.
- **Rules, not an LLM, for formatting.** Lists, numbers and fillers take about 1 ms and work offline.
- **Nothing leaves the machine.** Only `setup.bat` downloads anything (packages and models), once.

The reasoning behind each choice: [DECISIONS.md](DECISIONS.md). How the code fits together: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Run it yourself

Windows 10 or 11 and Python 3.12. An NVIDIA GPU is optional.

```bat
git clone https://github.com/Adarsh1313/local-flow.git
cd local-flow\localflow
setup.bat
run.bat
```

The first setup downloads the speech model (about 650 MB), once. Then hold Right Ctrl and talk. Windows only for now; English-first.

<details>
<summary><b>Speed numbers, privacy and more docs</b></summary>

### Time from releasing the key to text on screen

| | Short (7 s) | Long (21 s) |
|---|---|---|
| First version: Whisper small on the GPU | 1.3 s | ~1.5 s |
| Whisper small, tuned | 0.58 s | 0.15 s |
| **Parakeet on the CPU + transcribe while you talk (shipped)** | **0.15 s** | **0.25 s** |

Those are clean recordings on an idle machine. Real daily use, 171 dictations over 90 minutes of speech:

| Length | Median | 90th percentile |
|---|---|---|
| Under 10 s | 0.7 s | 1.6 s |
| 10 to 30 s | 1.3 s | 3.4 s |
| Over 30 s | 1.7 s | 4.2 s |

The gap is the CPU being shared with a browser and an IDE. Footprint: about 800 MB of RAM, about 4% of one core when idle, a 650 MB model.

### Privacy

Audio is processed on your machine. The app makes no network requests; the optional AI clean-up talks only to Ollama on `localhost`. History, dictionary, notes and optional training recordings stay in the app's folder and are git-ignored.

### Tests and docs

```bat
cd localflow
.venv\Scripts\python -m pytest ..\tests
```

Add `-m windows` to also run the tests that drive the real desktop.

- [User guide](docs/user-guide.md): every setting and shortcut
- [Comparison with Wispr Flow](docs/wispr-comparison.md)
- [Design system](design/DESIGN.md) · [Words we use](GLOSSARY.md)
- Settings screenshots: [`docs/screenshots/`](docs/screenshots/)

LocalFlow is independent and not affiliated with Wispr. It contains no Wispr code.

</details>

## Where it's going

- A speech model fine-tuned on my own voice and corrected text, kept on the laptop.
- Local AI rewrites: select text, say "make this shorter".
- Different tone for different apps: casual in chat, formal in email.

---

I wanted dictation that is mine: no account, no meter, no server listening. Now it's just a key I hold.

Code licensed under the [MIT License](LICENSE).
