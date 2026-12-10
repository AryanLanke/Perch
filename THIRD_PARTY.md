# Third-party code and assets, and their licences

Perch's own code is GPL-3.0-or-later ([LICENSE](LICENSE), and `license = "GPL-3.0-or-later"` in
[pyproject.toml](pyproject.toml)). GPL-3.0 is what lets Perch bundle `piper-tts` (GPL-3.0) and its espeak-ng
phonemizer; the MIT, BSD, Apache-2.0 and LGPL packages below are all compatible with it.
Everything Perch ships, or downloads for you, is listed here with its licence. **Read "Licences that must be
settled before publishing" at the end before any public release.**

The Python packages are the ones the installer bundles (`installer/requirements-lock.txt`, 54 packages,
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
| comtypes | MIT | Windows COM for the microphone guard |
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
| psutil | BSD-3-Clause | identifies the owner of a capture session |
| pycaw | MIT | Windows Core Audio capture sessions |
| pycparser | BSD-3-Clause | |
| pynput | LGPL-3.0 | global hotkey; unmodified wheel, replaceable |
| PySide6-Essentials | LGPL-3.0 (Qt for Python also offers GPL-3.0 and a commercial licence) | unmodified wheels, shipped as separate files next to Perch so they can be replaced |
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

## Models, voices and sounds Perch downloads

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
| Kokoro-82M (`kokoro-v1.0.int8.onnx`, `voices-v1.0.bin`) | Perch's speaking voices | Apache-2.0 (the weights); the phonemizer's espeak-ng data is GPL-3.0 — see the warning | hexgrad, https://huggingface.co/hexgrad/Kokoro-82M ; ONNX files by thewh1teagle, https://github.com/thewh1teagle/kokoro-onnx |
| Piper voices (`en_US-lessac-medium` and the others pinned in `red/tts.py`) | the fallback voice | each voice's own licence on its model card (mostly CC BY 4.0 or public domain) | https://huggingface.co/rhasspy/piper-voices |
| openWakeWord phrase models `hey_mycroft`, `hey_rhasspy`, `alexa` | **optional** alternative wake phrases (`RED_WAKEWORD`) | **CC BY-NC-SA 4.0** (openWakeWord's pretrained models; non-commercial, share-alike) | https://github.com/dscripka/openWakeWord |

The default wake phrase, **"Hey Perch"**, uses no openWakeWord model: it is Whisper `base.en` on a voice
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
| Perch's pictures (`companions/perch/look/`, drawn by `scripts/perch_render/render.py` from the Perch app icon) | the character on screen | GPL-3.0-or-later, part of this repository | this repository |
| The companion text (`companion.toml`, `persona.md`: Perch; on the shelf: Milo, Remy, Asha, Bruno, Winston) | personality and voice choice | MIT, part of this repository | this repository |
| The rendered picture frames (`models\companion\<id>\`, made by `scripts/avatar_render`) | the character on screen | rendered from VRoid Studio's sample models (`AvatarSample_A` Remy, `AvatarSample_B` Asha, `AvatarSample_C` Milo); their model licence allows use, changes and redistribution without credit — **check it on each model's VRoid Hub page** | VRoid Studio / VRoid Hub, pixiv |
| Bruno and Winston | personalities only (no picture frames rendered yet) | MIT | this repository |

## Looked at and not used

- **VOICEVOX** (Japanese voices): its engine is unsigned native code that Windows Smart App Control blocks
  on the development PC, and each character's terms (credit format, redistribution of the audio) could not
  be confirmed from the official pages. Not shipped.
- **CC0 vocal packs (OpenGameArt, Freesound) other than the clips in `sounds/sources.toml`:** not used.
- **Anime, games and paid voice packs:** never ripped, never used.
- **Unity-chan and Live2D sample characters:** allowed with credit or under per-character terms, but not
  needed. Not used.
- **Mixamo animation files:** their licence forbids standalone redistribution. No animation file is
  bundled; every movement is procedural.

## Licences that must be settled before publishing

These are the gaps the audit found.
(this session may not edit `installer/NOTICES.md`).

1. **Settled: `piper-tts` 1.8.0 is GPL-3.0-or-later**, with espeak-ng (GPL-3.0). The installer distributes
   it and `red/tts_kokoro.py` uses its phonemizer, so Perch as a whole is GPL-3.0-or-later (decided by the
   owner on 2026-12-09; `LICENSE`, `pyproject.toml`, the README, the release notes and the store texts say
   so). The installer shows `LICENSE` before installing and the source is public, which is what the GPL asks.
2. **openWakeWord's pretrained phrase models are CC BY-NC-SA 4.0** (non-commercial). They are only
   downloaded if the user chooses `hey_mycroft`, `hey_rhasspy` or `alexa`. Perch is free and has no paid
   edition, so a strict reading allows this, but it should be said in the README and the app's About page,
   and the option could be removed for 1.0 instead.
3. **Kokoro's phonemizer path needs espeak-ng data (GPL-3.0)** even without Piper; covered by item 1.
4. **No `LICENSE-assets.txt`.** `docs/architecture.md` §5 says every avatar asset gets a line in
   `LICENSE-assets.txt` and in the app's About page. Neither exists: the avatar sources are recorded in
   the old progress log only (in git history), and no app page shows the credits.
5. **Qwen3.5's model card** should be read (4B, 9B, 2B) and its licence written into the table above
   before the release notes claim MIT for the whole download set.
