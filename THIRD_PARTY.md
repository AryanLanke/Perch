# Third-party code and assets, and their licences

Red's own code is MIT ([LICENSE](LICENSE), and `license = "MIT"` in [pyproject.toml](pyproject.toml)).
Everything Red ships, or downloads for you, is listed here with its licence. **Read "Licences that must be
settled before publishing" at the end before any public release.**

The Python packages are the ones the installer bundles (`installer/requirements-lock.txt`, 51 packages,
hash-pinned, wheels only). Each licence is the one its own wheel declares (`*.dist-info\METADATA`); the
files stay in `python\Lib\site-packages` inside the installed copy, so the text travels with the package.
`installer/NOTICES.md` says what the installer puts there and how (CPython, the wheels, Inno Setup).

## Python packages in the installer

| Package | Licence | Note |
|---|---|---|
| anyio | MIT | |
| attrs | MIT | |
| av | BSD-3-Clause | PyAV, the FFmpeg bindings |
| certifi | MPL-2.0 | file-level copyleft; unmodified |
| cffi | MIT-0 | |
| charset-normalizer | MIT | |
| click | BSD-3-Clause | |
| cloudpickle | BSD-3-Clause | |
| colorama | BSD-3-Clause | |
| ctranslate2 | MIT | Whisper's runtime |
| faster-whisper | MIT | |
| filelock | MIT | |
| flatbuffers | Apache-2.0 | |
| fsspec | BSD-3-Clause | |
| h11 | MIT | |
| hf-xet | Apache-2.0 | |
| httpcore2 | BSD-3-Clause | as its wheel declares |
| httpx2 | BSD-3-Clause | as its wheel declares |
| huggingface-hub | Apache-2.0 | |
| idna | BSD-3-Clause | |
| joblib | BSD-3-Clause | |
| jsonschema | MIT | checks every tool call |
| jsonschema-specifications | MIT | |
| narwhals | MIT | |
| numpy | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | the wheel's own composite statement |
| onnxruntime | MIT | |
| openwakeword | Apache-2.0 | code only; see the models below |
| packaging | Apache-2.0 OR BSD-2-Clause | |
| pathvalidate | MIT | |
| pillow | MIT-CMU (HPND) | |
| **piper-tts** | **GPL-3.0-or-later** | **bundles espeak-ng (GPL-3.0); see the warning at the end** |
| protobuf | BSD-3-Clause | |
| pycparser | BSD-3-Clause | |
| pynput | LGPL-3.0 | global hotkey; unmodified wheel, replaceable |
| PySide6-Essentials | LGPL-3.0 (Qt for Python also offers GPL-3.0 and a commercial licence) | unmodified wheels, shipped as separate files next to Red so they can be replaced |
| shiboken6 | LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only | as PySide6 |
| python-dotenv | BSD-3-Clause | |
| PyYAML | MIT | |
| referencing | MIT | |
| requests | Apache-2.0 | |
| rpds-py | MIT | |
| scikit-learn | BSD-3-Clause | openWakeWord dependency |
| scipy | BSD-3-Clause | openWakeWord dependency |
| six | MIT | |
| sounddevice | MIT | bundles PortAudio (MIT) |
| threadpoolctl | BSD-3-Clause | |
| tokenizers | Apache-2.0 | |
| tqdm | MPL-2.0 AND MIT | |
| truststore | MIT | |
| typing-extensions | PSF-2.0 | |
| urllib3 | MIT | |

Build tools that are **not** in the installer: Inno Setup 6 (`installer/pins.json`) under the Inno Setup
Licence, which allows free use including commercial installers; `installer/lock.py` and the
`scripts/avatar_render` npm packages (three.js and three-vrm, MIT) run only on a development PC.

## Models, voices and sounds Red downloads

Downloaded on first run or on request, each pinned to a version and a SHA-256 and never shipped inside the
installer.

| Asset | Used for | Licence | Credit / source |
|---|---|---|---|
| Qwen2.5 3B Instruct, 7B Instruct (GGUF) | the language model on Lite and older tiers | Apache-2.0, as the model cards state | Qwen, https://huggingface.co/Qwen |
| Qwen3.5 2B, 4B, 9B (GGUF, Unsloth's conversions) | the language model on the newer tiers | per the Qwen3.5 model card (Qwen's models have been Apache-2.0; **check the card for 3.5**) | https://huggingface.co/unsloth |
| Ollama (the model runtime) | runs the language model | MIT | https://github.com/ollama/ollama |
| llama.cpp (the fallback runtime) | runs the language model without Ollama | MIT | https://github.com/ggml-org/llama.cpp |
| Whisper `base.en`, `small.en`, `large-v3-turbo`, `distil-large-v3` (faster-whisper conversions) | speech to text, and the wake phrase | MIT (Whisper weights and code) | OpenAI Whisper; CTranslate2 conversions by Systran, https://huggingface.co/Systran |
| Silero VAD (ships inside faster-whisper) | finds speech before the wake check | MIT | https://github.com/snakers4/silero-vad |
| Kokoro-82M (`kokoro-v1.0.int8.onnx`, `voices-v1.0.bin`) | Red's speaking voices | Apache-2.0 (the weights); the phonemizer's espeak-ng data is GPL-3.0 — see the warning | hexgrad, https://huggingface.co/hexgrad/Kokoro-82M ; ONNX files by thewh1teagle, https://github.com/thewh1teagle/kokoro-onnx |
| Piper voices (`en_US-lessac-medium` and the others pinned in `red/tts.py`) | the fallback voice | each voice's own licence on its model card (mostly CC BY 4.0 or public domain) | https://huggingface.co/rhasspy/piper-voices |
| openWakeWord phrase models `hey_mycroft`, `hey_rhasspy`, `alexa` | **optional** alternative wake phrases (`RED_WAKEWORD`) | **CC BY-NC-SA 4.0** (openWakeWord's pretrained models; non-commercial, share-alike) | https://github.com/dscripka/openWakeWord |

The default wake phrase, **"Hey Milo"**, uses no openWakeWord model: it is Whisper `base.en` on a voice
activity detector (`red/wakeword.py`). openWakeWord's models are downloaded only if you ask for one of the
other phrases.

### Reaction sounds and voice clips

The packs are built on a development PC by `scripts/sound_search.py`, `sound_assign.py` and
`make_sounds.py` from the sources recorded in [sounds/sources.toml](sounds/sources.toml): 138 clips from
Freesound, 80 under CC0 1.0, 47 under CC BY 4.0 and 11 under CC BY 3.0. Every clip's page, author, licence
and SHA-256 are in that file, and the credit lines the licences ask for are shown in the app
(`red.sounds.credits`). The clips themselves are not in git. The generated packs are also available in
Kokoro voices (`jp-male-1`, `jp-male-2`, `jp-female-1`, `jp-female-2`), which are Apache-2.0 audio made
with Kokoro-82M and credited as such.

## Companions

| Asset | Used for | Licence | Credit / source |
|---|---|---|---|
| The companion text (`companion.toml`, `persona.md`: Milo, Remy, Asha, Bruno, Winston) | personality and voice choice | MIT, part of this repository | this repository |
| The rendered picture frames (`models\companion\<id>\`, made by `scripts/avatar_render`) | the character on screen | rendered from VRoid Studio's sample models (`AvatarSample_A` Remy, `AvatarSample_B` Asha, `AvatarSample_C` Milo); their model licence allows use, changes and redistribution without credit — **check it on each model's VRoid Hub page** | VRoid Studio / VRoid Hub, pixiv |
| Bruno and Winston | personalities only (no picture frames rendered yet) | MIT | this repository |

## Looked at and not used

- **VOICEVOX** (Japanese voices): its engine is unsigned native code that Windows Smart App Control blocks
  on the development PC, and each character's terms (credit format, redistribution of the audio) could not
  be confirmed from the official pages. Not shipped.
- **CC0 vocal packs (OpenGameArt, Freesound) other than the clips in `sounds/sources.toml`:** not used.
- **Anime, games and paid voice packs:** never ripped, never used.
- **Desktop Mate's characters:** licensed per character, so they can't be redistributed. Not used.
- **Unity-chan and Live2D sample characters:** allowed with credit or under per-character terms, but not
  needed. Not used.
- **Mixamo animation files:** their licence forbids standalone redistribution. No animation file is
  bundled; every movement is procedural.
- **A fine-tuned Qwen LoRA from the training scripts:** only if the user runs the training themselves; not
  shipped.

## Licences that must be settled before publishing

These are the gaps the audit found. They are also written up for session C in `docs/ship/deepseek.md`
(this session may not edit `installer/NOTICES.md`).

1. **GPL-3.0 code in an MIT product: `piper-tts` 1.8.0.** The wheel declares
   **GPL-3.0-or-later** (`Home-page: github.com/OHF-voice/piper1-gpl`) and bundles espeak-ng, which is
   GPL-3.0. It is in `installer/requirements-lock.txt`, so the installer distributes it; `red/tts.py`
   imports it for the Piper fallback voice, and `red/tts_kokoro.py` imports **piper's bundled espeak-ng**
   (`piper.espeakbridge`, `piper.phonemize_espeak`) to phonemize text for Kokoro. A distributed work that
   links GPL-3.0 code has to be GPL-3.0 as a whole, which contradicts the MIT licence in `LICENSE`,
   `pyproject.toml`, the README and every store listing. Three ways out, and the user has to choose:
   relicense Red as GPL-3.0 (simplest, and honest), replace the phonemizer with a permissive one and drop
   piper, or ship no copy of espeak/piper at all. Until then Red should not be published as MIT.
2. **openWakeWord's pretrained phrase models are CC BY-NC-SA 4.0** (non-commercial). They are only
   downloaded if the user chooses `hey_mycroft`, `hey_rhasspy` or `alexa`. Red is free and has no paid
   edition, so a strict reading allows this, but it should be said in the README and the app's About page,
   and the option could be removed for 1.0 instead.
3. **Kokoro's phonemizer path needs espeak-ng data (GPL-3.0)** even without Piper; item 1 covers it as long
   as `red/tts_kokoro.py` imports it from `piper`.
4. **No `LICENSE-assets.txt`.** `docs/architecture.md` §5 says every avatar asset gets a line in
   `LICENSE-assets.txt` and in the app's About page. Neither exists: the avatar sources are recorded in
   `docs/archive/progress.md` only, and no app page shows the credits.
5. **Qwen3.5's model card** should be read (4B, 9B, 2B) and its licence written into the table above
   before the release notes claim MIT for the whole download set.
