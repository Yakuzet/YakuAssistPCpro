$\color{gray}{\scriptsize\textsf{AI copilot used}}$

# YakuAssistPCpro

An offline voice assistant for Windows desktops. Say the wake phrase, speak naturally, and the assistant
answers out loud and acts on your PC: it opens apps, controls volume and media, searches the web,
plays YouTube videos, manages files and types for you. Speech recognition, the language model and
speech synthesis all run locally on your own machine; no cloud account or API key is needed.

> **Language:** the assistant currently understands and speaks **Turkish only**. The interface,
> voice and prompts are Turkish. Other languages may come later.

## Features

- **Wake word** ("hey yaku" by default, customisable) detected with a fuzzy match on a small Whisper model
- **Speech recognition** with [faster-whisper](https://github.com/SYSTRAN/faster-whisper), on the GPU (CUDA) when available
- **Local language model** through [Ollama](https://ollama.com), picked automatically from your hardware
- **Natural Turkish voice** with [Piper](https://github.com/OHF-Voice/piper1-gpl) (`tr_TR-dfki-medium`)
- **Desktop tools**: launch and close apps (learns where unknown apps live), system volume and media keys,
  web search, Windows search, files and folders (Turkish folder names work on English Windows),
  keyboard and window automation
- **YouTube control** in your browser: play a video by its title, slow scroll, pause, fullscreen and theater mode
- **YouTube Music**: open the app (or its taskbar shortcut) and play one of your playlists by name, or search and play
- **Game stores**: install games from Steam or Epic Games by name, and switch between your remembered Steam accounts
- **Discord**: join a voice channel by name, leave it, mute and deafen
- **Audio output switching**: say "headphones" or "speaker" and it picks the right device, asking when there are several
- **Live chat mode** started by voice, and personas you can write yourself or with the assistant's help
- **Small desktop widget** pinned to the top-right corner, with an animated orb, a chat panel, a settings window,
  a setup wizard and a first-run tour
- **Optional start with Windows**, per user, no administrator rights

## Hardware requirements

| | Minimum | Recommended |
|---|---|---|
| OS | Windows 10/11 64-bit | Windows 11 64-bit |
| RAM | 8 GB | 16 GB or more |
| GPU | none (CPU only, slower) | NVIDIA GPU with 6 GB or more VRAM |
| Disk | about 6 GB free | about 15 GB free |
| Audio | microphone and speakers | headset or a good USB microphone |

The app picks models from what it finds:

| VRAM | Language model | Speech recognition |
|---|---|---|
| 5.5 GB or more | `gemma4:e4b-it-qat` | `large-v3-turbo` on CUDA (float16) |
| 4.5 GB or more, or 24 GB RAM | `gemma4:e4b-it-qat` | `large-v3-turbo` on CUDA (int8), or `small` on CPU |
| less | `qwen3.5:4b` | `small` or `base` on CPU |

The language model is kept small on purpose: `gemma4:e4b-it-qat` takes about 3 GB of VRAM, so the whole assistant stays around 4.5 GB and leaves room for games. Larger models can be picked in Settings. If a model cannot be downloaded, the next alternative is tried.

## First run

Models are not shipped with the app. The first time you start it, a setup wizard prepares everything
and skips anything that is already in place:

1. **Hardware detection**: GPU, VRAM, RAM and CUDA support, which decide the model plan above.
2. **Ollama**: if Ollama is not installed, the wizard asks for your permission, then downloads the
   official `OllamaSetup.exe` from ollama.com and installs it silently for the current user.
3. **Ollama server**: started in the background if it is not already running.
4. **Language model**: pulled through Ollama (several GB, with progress shown).
5. **Turkish voice**: the Piper voice is downloaded from Hugging Face.
6. **Speech recognition**: the Whisper model(s) are downloaded from Hugging Face.
7. **Settings**: the chosen models are saved and setup is marked done.

Downloads need an internet connection once. After that the assistant works fully offline.

Settings, models and logs are stored in `%LOCALAPPDATA%\YakuAssistPCpro`. For a portable install,
create an empty file `data\.portable` next to `YakuAssistPCpro.exe` and everything is kept in that
`data` folder instead. The `YAKUPC_HOME` environment variable overrides both.

## Running from source

Requires Python 3.13 on Windows.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m yakupc
```

When run from source, data is stored in a `data` folder in the repository.

## Building

The build makes a PyInstaller one-folder app at `dist\YakuAssistPCpro\YakuAssistPCpro.exe`. It bundles
the Python runtime, Qt, faster-whisper (with the Silero VAD model), Piper with its espeak-ng data,
ONNX Runtime, CTranslate2, and the NVIDIA cuBLAS and cuDNN DLLs when those packages are installed.
Language, voice and Whisper models are not bundled; they are downloaded on first run.

```powershell
.\build.ps1
```

Options:

- `-Python <path>`: use a specific Python interpreter (default: `.venv\Scripts\python.exe`, then `python`)
- `-SkipInstall`: do not install or update dependencies before building
- `-Portable`: create `data\.portable` in the output so the build keeps its data next to the exe
- `-Zip`: also write `dist\YakuAssistPCpro-win64.zip`

With the CUDA libraries included, the output folder is about 3 GB. Leave out `nvidia-cublas-cu12` and
`nvidia-cudnn-cu12` for a much smaller CPU-only build.

## Project layout

- `yakupc/audio`: microphone capture, voice activity detection, wake word, speech recognition, speech synthesis
- `yakupc/brain`: Ollama client, agent loop and persona
- `yakupc/tools`: desktop actions the agent can call
- `yakupc/ui`: widget, chat panel, settings, tour and setup wizard
- `yakupc/setup_flow.py`: first-run setup logic
- `yakupc/autostart.py`: start with Windows
- `yakupc/hardware.py`: hardware detection and the model plan

## License

See the repository for license information. Models downloaded at first run are under their own
licenses (Ollama models, Piper voices and Whisper models each have their own terms).
