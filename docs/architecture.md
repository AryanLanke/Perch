# Red: architecture

How Red is built: the parts, what each owns, the formats between them, how it's tested and shipped.
The old v1 plan (in git history) said *what to do and when*; this file says *how it's built*. When the two disagree, fix this file
first, then the plan. Written 2026-11-14 for v0.5 (the first public preview) and kept current after.

Contents: 1 Goals and limits · 2 The parts · 3 Runtime and threads · 4 Companions · 5 Avatars ·
6 Wake words · 7 Speech and emotion · 8 Memory · 9 Hardware tiers · 10 Settings · 11 Files ·
12 Shipping · 13 Testing · 14 Safety and privacy · 15 Licences · 16 Spikes and risks

---

## 1. Goals and limits

| Goal | Measured as |
|---|---|
| Feels like a person | First sound ≤ 0.3 s after you stop; first real word ≤ 1 s (Plus tier); chat eval: 0 invented body/place/time lines |
| Several companions | 4 shipped companions, each with its own name (= wake word), personality, voice, look; switch by voice or the tray |
| Any Windows PC | Lite (no GPU, 8 GB RAM) to Max (8 GB+ GPU); a feature that doesn't fit a tier turns off, nothing breaks |
| Local and private | No cloud model at runtime; memory, voice, screen never leave the PC; optional sign-ins only |
| Installable by anyone | One download, double-click, a working companion, no command line; uninstaller leaves nothing unasked |
| Safe | Model text never reaches a shell; risky actions read back; keys pressed only from fixed combos |

**Hard limits:**
- Windows 10/11 only, English only.
- Smart App Control: no unsigned native DLLs, so the code is pure Python, signed Windows APIs, signed Qt, and Ollama.
- $0 budget.
- The minimum is 8 GB RAM. 4 GB of system RAM is not supported (Windows itself uses ~3 GB).

---

## 2. The parts

```
┌──────────────────────────── Red process (python -m red, one per user) ───────────────────────────────┐
│                                                                                                       │
│  SHELL (Qt main thread)        COMPANION RUNTIME            CORE                    SERVICES            │
│  ├ tray icon                   ├ active companion pack ──►  ├ listener (wake/hotkey)  ├ memory          │
│  ├ avatar window  ◄── events ──┤ persona prompt            ├ STT + transcript filter ├ history         │
│  ├ chat window                 ├ voice profile + clip bank ├ gate → fast path →      ├ reminders       │
│  ├ glow (optional)             ├ wake names                │   one call → executor   ├ greeter         │
│  └ settings app (same exe)     └ avatar spec               ├ chat (persona+memory)   ├ learner (idle)  │
│                                                            ├ speech (tags→voice)     └ plugins         │
│        ▲                                                   └ senses (screen)                          │
│        └──────────────── event bus (red/events.py): state, mouth level, emotion, reply text ─────────┘
│  PLATFORM: desk (keys, clipboard, windows), secrets (DPAPI), config (settings registry), logs        │
└───────────────────────────────────────────────────────────────────────────────────────────────────────┘
   children (Job Object, die with Red): Ollama · Red's SearXNG · (Max tier) expressive TTS worker
```

| Part | Modules (✅ exists, ⏳ new) | Owns | Must not |
|---|---|---|---|
| Listener | `listener.py` ✅, `wakeword.py` ✅, `audio.py` ✅, `voice_match.py` ✅ | mic, wake names, hotkey, end of speech | know about companions beyond their wake names |
| STT | `stt.py` ✅, transcript filter ⏳ in `smalltalk.py` | text from audio, dropping noise and loops | route |
| Gate | ⏳ `red/gate.py` | chat vs command in < 5 ms, no model | call a model |
| Understand | `understand.py` ✅, `router.py` ✅, `fastpath.py` ✅ | one streamed model call that either talks or picks a tool, on one fixed prompt with the conversation as real turns (the router alone for several commands and debates) | run a tool itself |
| Executor | `executor.py` ✅ | confirm, run, log | speak by itself |
| Chat | `chat.py` ✅ | the reply in the companion's character | pick tools |
| Companion runtime | ✅ `red/companions.py` | loading packs, the active one, switching | render anything |
| Speech | `speech.py` ✅, `tts*.py` ✅, ⏳ `red/expressive.py` | turning tagged text into sound; clips; engines | decide what to say |
| Senses | `screen.py` ✅, `tools/screen.py` ✅, `windows.py` `foreground_app()` ✅ | window title always, what kind of window is in front (call, mail_compose, game, editor, terminal, full_screen, browser, desktop, other; from the program, its folder, the title, the class and whether it covers its monitor), a look on demand | keep screenshots, read a window's contents to sort it |
| Memory | `memory.py` ✅, ⏳ `red/history.py` | facts, profile, relationship notes, past chats | leave the PC |
| Shell | `overlay.py` ✅, `chat_window.py` ✅, ⏳ `red/avatar/`, ⏳ `red/tray.py` | everything on screen | block the voice loop |
| Settings | `config.py` ✅, ⏳ `red/settings_registry.py`, `red/app/` ✅ | every setting's type, default, page, label | be edited in two places |
| Setup | `hardware.py` ✅, `red/bench.py` ✅, `installer/` ✅ | the tier, downloads, first run, updates | run without the user seeing it |
| Plugins | `plugins.py` ✅, `red/plugins/*` ✅ | extra tools | bypass the Executor |

**One rule for all of them:** parts talk through function calls on one thread, or through the **event
bus** across threads. Nothing reaches into another part's private state. That's what lets three sessions
build in parallel without breaking each other.

### The event bus (`red/events.py`, new, ~80 lines)
A thread-safe publish/subscribe in one process. Producers never block on a slow subscriber; Qt subscribers
get the event delivered on the Qt thread.

| Event | From | Used by |
|---|---|---|
| `state(name)`: idle, listening, thinking, speaking, confirm, error | voice loop | glow, avatar, tray |
| `mouth(level 0–1)` 30×/s | speech player | avatar lip sync |
| `emotion(name, strength)`: happy, laugh, angry, sad, surprised, thinking, shy | speech (from tags) | avatar face |
| `said(text)` / `heard(text)` | voice loop | chat window, history, the companion's bubble (`heard`: grey italic "you: ..."; `said`: a piece of Red's reply, shown when its audio starts) |
| `mic(muted)` | `Listener.mute` (or `avatar.mic_control`) | the companion's crossed-mic badge |
| `companion(id)` | companion runtime | everything (voice, avatar, prompt, wake names) |
| `memory_saved(fact)` | memory | chat window ("Memory updated") |
| `notice(text)` | anything | tray balloon |

Today the overlay and chat window are fed ad hoc (`overlay.set_state`, `VoiceApp.out` mirroring). v0.5 moves
both to the bus; old calls stay as thin adapters until they're gone.

---

## 3. Runtime and threads

| Thread | Does | Never |
|---|---|---|
| Qt main | tray, avatar, chat window, glow, settings | wait on audio or a model |
| Listener | mic stream, VAD, wake check | run a tool |
| Turn worker (one at a time, `VoiceApp._turn`) | transcribe → gate → fast path or the one call → act → speak | overlap another turn |
| Speech stream | synthesise next sentence while one plays; mouth levels | decide content |
| Idle workers | greeter, learner, avatar idle animations | run while a turn is active |
| Children | Ollama, SearXNG, expressive TTS (Max) | outlive Red (Job Object) |

**Latency budget per turn (Plus tier):**
- End of speech: ≤ 0.5 s.
- Whisper: ≤ 0.5 s.
- Gate: ≤ 5 ms.
- Reaction clip: ≈ 0.2 s.
- Chat first token: ≤ 0.6 s (prompt cached).
- First sentence voice: ≤ 0.3 s.
- **Result:** first real word ≤ 1.0 s.

Every turn logs a `Timing` line, and the benchmark (§13) fails the build if the median regresses by > 20%.

---

## 4. Companions

> **2026-12-10: Perch is the only companion for now.** `companions/perch/` ships alone; the five below are on
> the shelf (`shelf/companions/`, kept whole) until they come back. A shelved id is skipped by `available()`
> (also the user's edits of it in `RED_HOME\companions`), refused by `set_active()`, and a saved choice of it
> falls back to Perch (`active_id()`). Perch's look ships in its pack (`companions/perch/look/`, see §17
> Companion); its story, tastes and songs are still to come. The rest of this section describes the
> several-companion design, which still works and is tested (`with_shelf`).

A companion is **data, not code**: a folder that the companion runtime loads. Red ships four; users can add
more by dropping in a folder (same idea as plugins).

```
companions/
  red/
    companion.toml      name, wake names, voice, personality, defaults, avatar, credits
    persona.md          the character bible: who they are, how they talk, 6 example exchanges
    clips/              reaction and expressive clips in this companion's voice (laugh, sigh, mm-hmm, cough…)
    avatar/             model.vrm  (or sprites/  for 2D), thumbnail.png
    LICENSE-assets.txt  the licence and credit of every asset in this folder
```

```toml
# companions/remy/companion.toml (example)
id = "remy"
name = "Remy"
wake = ["hey remy", "remy"]              # the name is the wake word; 2–3 syllables wake best
tagline = "Lives for music. Will judge your playlist."
voice = { engine = "kokoro", id = "af_bella", speed = 1.05, blend = { af_nova = 0.3 } }
humour = "normal"                        # off | light | normal | cheeky
chattiness = "chatty"                    # quiet | friendly | chatty | companion
temper = "low"                           # how quickly they get annoyed (for the grumpy one: "high")
likes = ["music", "concerts", "playlists"]
avatar = { kind = "vrm", file = "avatar/model.vrm", scale = 1.0 }   # or kind = "sprites"
tools_first = ["play_online", "spotify_search", "whats_playing"]    # hints for the gate and suggestions
```

**The four shipped companions** (names, looks and voices are suggestions; the user picks, see the old v1 plan in git history, §15):
| Companion | Personality | Voice (Kokoro, picked by ear) | Wake |
|---|---|---|---|
| **Red** (default) | dry wit, warm underneath, the friend good with computers | `af_heart` | "Hey Red" |
| **Remy** | music lover: hums, drops song references, suggests tracks, gets excited about concerts | `af_bella` + a brighter blend | "Hey Remy" |
| **Bruno** | grumpy and blunt: complains, gets angry *at bugs, slow Wi-Fi and bad decisions*, never cruel to you, secretly caring | `am_fenrir` or `am_onyx`, slower | "Hey Bruno" |
| **Winston** | a gentleman: polite, formal, understated British humour, calls you by name, never rushes | `bm_george` | "Hey Winston" |

**Rules for every companion:**
- Same safety and honesty rules as Red.
- Anger is a style: it's aimed at situations, never at protecting groups or at the user's real struggles. It stops the moment the user is upset.
- Each persona.md must pass the chat eval (§13).
- No companion copies a real, trademarked or fictional character (no Jarvis, Friday-from-Marvel, Alfred, Miku…).

**What's shared and what's per companion:**
- **Shared (it's about the user):** user memory (facts, profile), reminders, to-dos, plugins, settings.
- **Per companion:**
  - persona, voice, clip bank and avatar;
  - wake names;
  - humour, chattiness and temper defaults;
  - a short **relationship note** in `memory/companions/<id>.md` (in-jokes, how long you've talked, what landed).

**Switching:** "Hey Bruno" wakes Bruno directly (all companions' wake names are always listened for; the one
you call becomes active). "Switch to Winston" or the tray menu also switches. One companion is on screen at a
time; the user can pin one.

---

## 5. Avatars (the face, instead of the glow)

**Sources, legally.**
- Shippable sources, in order:
  1. **CC0 VRM avatars**: the 100Avatars / open-source-avatars collections (about 300 avatars, public domain, VRM format).
  2. **Unity-chan**, which allows redistribution under its guideline, with credit.
  3. **Live2D sample characters**: free for individuals and businesses under ¥10M a year, with per-character terms. The Cubism SDK has its own licence, and its native core needs a Smart App Control check.
  4. Assets commissioned or made later.
- Every asset gets a line in `LICENSE-assets.txt` and in the app's About page.
- "Free to download" is not the same as "free to redistribute": only CC0 or an explicit redistribution grant gets shipped.

**Renderer interface** (`red/avatar/__init__.py`), so the backend can change without touching the rest:
```python
class AvatarView(Protocol):
    def load(self, spec: AvatarSpec) -> None: ...
    def set_state(self, state: str) -> None: ...            # idle, listening, thinking, speaking, sleeping
    def set_emotion(self, name: str, strength: float) -> None: ...
    def set_mouth(self, level: float) -> None: ...          # 0..1, from the speech loudness, 30 Hz
    def look_at(self, x: float, y: float) -> None: ...      # the cursor, softly
    def show(self) -> None: ... ; def hide(self) -> None: ...
```

**Backends:**
| Backend | How | Tier | Status |
|---|---|---|---|
| **VRM 3D** | a frameless, transparent, click-through Qt window hosting QtWebEngine with **three-vrm** (MIT) and a tiny local HTML page; Python drives it over a `QWebChannel` | Standard and up | ⏳ spike first (Smart App Control with PySide6-Addons, GPU/CPU use, transparency, click-through) |
| **Sprites 2D** | PNG frame sets per state/emotion, drawn with QPainter | Lite, and the fallback | ⏳ frames **pre-rendered from the same VRM at build time**, so every companion has both |
| Glow | today's screen-edge glow | any | ✅ kept as an option |

**Animation without licensed animation files:**
- All movement is procedural: breathing, blinking, idle sway, head turn toward the cursor, lean-in when listening, look-up when thinking.
- Mouth open follows the speech loudness.
- Expressions come from VRM blendshapes (joy, angry, sorrow, surprised, relaxed) driven by `emotion` events.
- No Mixamo files are bundled (their licence forbids standalone redistribution).
- Free VRMA motion packs only if their licence allows.

**Behaviour:**
> **Since 2026-12-11 Perch sits at the notch** (top centre, under the camera, 48/60/76 px wide) and only its
> eyes are alive; see §17 "Companion". The rest of this list is the old window of the shelved companions, kept in
> `shelf/avatar/` with its tests in `shelf/tests/`.
- Sits on the taskbar, in a corner, hanging from the top, or **anywhere on the left or right edge** (B-2): dropped
  on a side above the bottom corner's reach (`side_height`, `CORNER_SNAP` 180 px), it holds the edge at that height
  instead of falling to the corner. `side_y` (the picture's top) is saved next to `side` in `cache/companion.json`
  (`"y"`, null in a corner); the corner frames are used (`cornerL/R`), faded out over their bottom quarter
  (`_faded`, `FADE_FROM`) because the bottom edge that cuts them isn't there. Any named place (menu, idle "corner"
  move, the app) clears it.
- Click opens the chat window; right-click gives the menu (switch companion, mute, settings, tuck away, hide).
- **Tucked away** (B-3, menu "Tuck away"): the window shrinks to a 96×10 px bar in the companion's accent colour on
  the screen edge it sits at (`_tuck_rect`: along the bottom or top edge, down a side edge at its saved height).
  The mouse resting on it for 0.3 s (`TUCK_HOVER_SECONDS`; passing over does nothing), a click, the summon hotkey,
  its name or "Hey Red" (the wake events reach `come_out`), a note or anything it says bring it back
  (`untuck`: slide out and wave). A tucked companion isn't picked up and has no idle life; the state is saved as
  `"tucked"` in `cache/companion.json`.
- Hides during full-screen apps and games (`fullscreen_app_in_front`, through `foreground_app()` below); sleeps
  after 5 minutes of idle.
- **Called while hidden** ("Hey Red", the summon hotkey, Red starting to talk): it slides out from behind its edge
  (`come_out`, `SLIDE_IN_SECONDS` 0.35, eased) and waves. **Another companion named** while one is on screen: the
  one there waves and slides off (`hand_over`, 0.25 s), then the named one slides in waving. The app's own setting,
  a hidden or a carried companion just change the look. Measured on the real window with real timers: on screen in
  0.05 s, all the way out in 0.35 s; the handover all the way out in 0.69 s.
- **One size everywhere:** every frame set is drawn at the same pixels per metre (`SIZES`: small 204, medium 255,
  large 323, 85% of the first sizes), so the head is as big on the edge as when carried (0.99 for all three).
- **Hover is silent:** a wave, a smile, a curious look or a shy one, taking turns (`HOVER_LOOKS`), no mark over
  the head. Sounds play only when it's poked, picked up or dropped, at most one a second.
- **Carried:** the window holds everywhere the body can reach while it swings (31° either way) and stretches
  (`carry_box`), so hands and feet are never cut.
- **The mic button** sits against the body at shoulder height, on the side away from the screen's edge (measured
  once per frame set from its idle frame). A zipped mouth shows a little zip on the companion's mouth: `mouth_offset(prefix, frame)` gives the spot from the head mark (the set's `MOUTH` step, moved for a turned or tipped head, or `None` where a hand, the collar or a laugh hides it), `_on_picture` carries it through the same scale/hop/slide transform as the picture, and it is drawn in the companion's accent colour (`Sprites.accent`, from `frames.json` or `COMPANIONS`).
- **Never cut, never a jump** (B-4): `scripts/avatar_render/audit.py` finds frames where a hand (skin, not a sleeve
  or hair) runs off a picture border that isn't the screen's edge and flags them `"cut": true` in `frames.json`
  (today: the stretch frames on the edge and top sets, Red's corner wave_2 and stretch, `body_drag_fun`). The
  window never shows a flagged frame (`uncut`: a whole sibling of the same movement, else the set's idle frame) and
  doesn't start an idle action that needs one. A head that moves more than 3 px between two frames of a set
  (falling asleep, a stretch) is blended over 0.18 s instead of snapped. A companion re-rendered with a wider crop
  (`add.py`) has no flags and gets its frames back. The tool also lists the jumps.
- **Switching** takes about 0.05 s: pictures load when first shown, into a cache shared by all companions, and a
  timer preloads this companion's frames and the other companions' current set and carried frames, 4 at a time.
- `scripts/avatar_render/check_window.py` draws the real window offscreen and reports these numbers with a sheet
  (`RED_HOME\cache\avatar-check\`).
- Budget: < 2% CPU idle, < 150 MB RAM, GPU only while animating; under 1% when asleep (frames paused).

---

## 6. Wake words (several names)

> **2026-12-10:** the wake phrase is **"Hey Perch"** (`WAKE_HOTWORDS`); `NAMES` holds only Perch, with its
> guessed mishearings (only after "hey" unless in `NAME_ALONE_CLOSE`). The shelved companions' names wait in
> `SHELVED_NAMES` / `SHELVED_MERGED`. A voice profile now records the phrase it was learned for
> (`"phrase"`); one without it was learned for "Hey Milo" and `profile_phrases()` ignores it until voice-setup
> runs again. The tuning numbers below were measured with "Hey Milo".

- **Today:** "Hey Red" = openWakeWord custom model, then a Whisper check, then voice match. One-syllable "Red" is part of why it misses; 2–3-syllable names wake better.
- **v0.5: names come from companions.** The listener gets the set of wake names from every installed companion, plus custom names from settings.
  1. **Stage 1 (cheap, always on):** VAD finds a short burst, Whisper `tiny.en` transcribes it with the names as hotwords, and a fuzzy match against all wake names follows. This works for any name the user types, with no training. Personal spellings from voice-setup ("Headed" → Red) apply.
  2. **Stage 2 (shipped companions only, later):** an openWakeWord model per shipped name, trained with the existing `scripts/train_hey_red` pipeline on Kokoro voices and the user's clips. It runs first as a fast filter, so the Whisper check runs less often.
  3. **Voice match** (CAM++) on every wake when it's on: owner only.
- **Names without "Hey" (A-3, 2026-11-20):** a name alone ("Red.", "Remy!"), or first and set off by a comma ("Asha, what's up?"), always woke. Whisper often writes no comma ("Remy switched", "Asa switch to ring" scored 0 live), so a name first now also counts when the next word is one said *to* someone (`ADDRESS_NEXT`: switch, open, can, what, tell...; "switched", "opens" too), and never before "is", "was", "and" ("Red is my favourite colour"). A few close spellings count first or alone too (`NAME_ALONE_CLOSE`: "Raid", "Rami", "Asa"); Red's "read", "rad", "rid" and the common name "Usha" only count after "Hey". The same rules hold hidden or visible: the listener has no name gate. On 5,944 logged wake checks (269 h of red.log) this added 3 wakes, all real calls, and 0 false ones.
- **The user's own name for the assistant (A-5, `RED_ASSISTANT_NAME`):** one word ("Nova"), checked by `config.assistant_name` (letters only, 2-16, not a common word or a companion's name; a bad value is ignored, never an error). `HeyRedDetector.create` adds it to `NAMES` under the id `wakeword.ASSISTANT`, so "Hey Nova", "Nova." and "Nova, open..." wake by the same rules as the companions' names. That id switches no one: whoever is on duty answers. The prompt gets one line after the persona ("The user may also call you Nova"), and the "for me?" check counts it as Red's own name. The wizard's and Settings' field for it are track B's.
- Result: `wake(name)` decides which companion answers.
- **Dictation branches off here (W7 step 3, `red/dictation.py`):** `KeyWatch` (pynput press and release, started by `VoiceApp.run`) feeds `HoldDetector`: hold `RED_DICTATION_HOTKEY` (Ctrl+Win) to talk, double-tap to lock it on, tap again to stop; a lone tap or another key pressed with it (Windows' own Ctrl+Win+D) cancels. `Dictation` takes the window in front as the target, records with the voice loop's recorder until the key is released (a pause never ends it) while the wake word is paused, transcribes with the same Whisper, cleans it with `clean_transcript`, then, only if the same window is still in front, sets the clipboard, presses Ctrl+V (its only key) and puts the old clipboard text back (`desk.get_clipboard`). No model touches the words. It emits `dictation` (on/off) for the companion's typing pose (track B).
- **Owner:** session 1 (`wakeword.py`, `listener.py`). The companion runtime only hands over the names.

---

## 7. Speech and emotion

**Tags are the contract.** The chat model writes inline tags from a fixed list; nothing else in Red cares
which voice engine is underneath.
```
[laugh] [chuckle] [sigh] [mm-hmm] [hmm] [cough] [gasp] [pause] [whisper] [angry] [happy] [sad] [excited]
```
- `red/expressive.py` parses a sentence into segments: `("text", "No way."), ("clip", "laugh"), ("pause", 0.4)`, with an emotion for the text.
- **Per voice engine, a capability set:**
  - Kokoro: text plus emotion as voice blend, speed and pitch; clips for the sounds.
  - An expressive engine (Max tier): renders the tags live.
- Unsupported tags become a clip, then a pause, then nothing. **A tag is never read aloud.**
- Each tag also fires an `emotion` event, so the avatar laughs, frowns or sighs in time.
- **Clip banks** (per companion, about 20–30 MB):
  - Contents: laughs, chuckles, sighs, "mm-hmm", "hmm", a cough, a gasp, short reactions.
  - Rendered **once, at build time**, by an expressive engine cloned to the companion's Kokoro voice, and shipped in the installer. So every tier gets real expressive sounds at no runtime cost.
  - A listening test decides if the match is good enough. The user's earlier laugh clips failed on voice mismatch; this is exactly what the test checks.
- **Backchannel:** during a long user turn, when a pause of 0.6–1.2 s isn't the end of the sentence, the companion may play a quiet "mm-hmm" (at most every 8 s). Owner: session 1's listener sends `pause_mid_turn`; speech plays the clip.
- **Live expressive engine** (Max tier only, the old v1 plan in git history, §6): one engine for all speech, so there's no mismatch; it runs as a child process so a crash can't take Red down.

---

## 8. Memory (like ChatGPT's, but local)

| Layer | File | Exists |
|---|---|---|
| Profile (name, people, projects, likes) | `memory/profile.md` | ✅ |
| Facts in the user's voice | `memory/facts.jsonl` | ✅ |
| Learned in the background when idle | the learner | ✅ |
| Relationship note per companion | `memory/companions/<id>.md` | ⏳ |
| **Past conversations** (searchable) | `memory/history/YYYY-MM.jsonl` | ⏳ |
| "Memory updated" shown in the chat window | `memory_saved` event | ⏳ |
| Temporary chat (nothing saved) | a chat-window toggle and "don't remember this" | ⏳ |
| Edit, delete, export everything | the Memory page | ✅ edit/delete, ⏳ export |

**Recall order for a reply:**
1. The profile (system prompt).
2. The companion's relationship note (system prompt).
3. The top 5 facts by word overlap.
4. On "remember when…" / "last time…", the top 3 matching past-chat snippets (word overlap; a small local embedding model only if overlap measures weak).

The fixed prompt always comes first, for Ollama's cache.

---

## 9. Hardware tiers

`red/bench.py` ✅ (`python -m red bench`) runs after the first-run downloads (the wizard's download page runs
`red.bench --apply`) and from the command line (about 12 s here once the models are on disk). It measures, on
Red's own models:
- Kokoro: the time to a reply's short first sentence, and its real-time factor;
- Whisper: a spoken user line (Kokoro's `am_adam`), on the device the tier would use;
- the tier's model: two fixed lines after Red's real chat prompt, through the Ollama Red already runs (never a
  second one), on the context already loaded (so the user's model is never reloaded). Tokens/s and the time to a
  14-token first sentence come from Ollama's own numbers.

First word = hearing + model + voice. The tier is what `red/hardware.py` allows, stepped down to Lite when the
model isn't on the GPU or is slower there than Lite's target. It's saved in `config\tier.json` (an `override` there
wins; the app's Hardware page shows it), with a copy in `cache\bench\`. `--hide-gpu` is a what-if that never
becomes the PC's tier; `--lite-run` plays real talk lines through the real turn loop with the GPU hidden and 4 CPU
threads (a 4-core laptop) and writes `cache\bench\lite-<date>\lite.md`.

| Tier | Typical PC | Chat model | STT | Voice | Target first word | Measured here (2026-11-14) |
|---|---|---|---|---|---|---|
| **Lite** | no GPU, 8 GB RAM | qwen2.5-3b, CPU | base.en, CPU | Kokoro, CPU + clips | ≤ 2.5 s | quick bench 2.0 s; real loop **3.9 s** median (10 lines) |
| **Standard** | 4 GB GPU (RTX 3050 laptop) | qwen3.5-4b, GPU | base.en, CPU | Kokoro + clips | ≤ 1.0 s | (no such GPU here) |
| **Plus** | 6 GB+ GPU (this RTX 4050) | qwen3.5-4b (9b from 8 GB) | base.en, CPU (small.en GPU from 8 GB) | the live expressive engine if the bake-off passes, else Kokoro + clips | ≤ 1.0 s | quick bench **2.0 s** |

The quick bench is the floor (fixed lines, no profile or facts, no router); the Lite run is the real loop. Where
the time goes on Lite (cache\bench\lite-2026-11-14-1932): hearing 0.34 s, the model's first sentence 2.8 s (the
per-turn part of the chat prompt is re-read on the CPU each time), Kokoro 0.74 s on 4 threads; a turn that goes
through the router took 78 s, because the 3.5k-token router prompt isn't cached next to the chat prompt. On Plus the
model's 1.2 s was mostly Qwen3.5 re-reading the prompt, at 27 tokens/s: the router's and the chat's prompts swapped
Ollama's one cache every turn. **The one call** (`red/understand.py`, A2) ended that: one fixed prompt (chat rules,
the companion, the tools) and the conversation sent as turns that are only ever added to, so a turn re-reads only
what is new: 0.16 to 0.22 s for 5,500 to 6,400 tokens, and the first sentence 0.8 to 0.94 s in a warm conversation.

**Light on the PC** (the old v1 plan in git history, 1g; `python -m red footprint`, `red/footprint.py`): Red's own Ollama chats on a
text-only entry of a vision model (`text_only_tag`: the same blobs without the projector; images go to the full
model with a 1-minute keep-alive) and gets `OWN_OLLAMA_OPTIONS` (`num_batch` 512, `use_mmap`) plus `runner_env()`
(a 1 GiB prompt cache, 4 checkpoints). Everyone who talks to that model (the sim, the evals, the bench) sends the
same entry and options, or Ollama reloads it. `red/light.py` (`RunnerTrim` on a `Watch` thread) empties a new
runner's working set once its load settles, only when the weights are in VRAM. `red/__init__.py` sets
`OPENBLAS_NUM_THREADS=1` (numpy's import committed 0.49 GB), and the hotkey watcher imports `red/hotkeys.py`, never
`red.listener`. On Windows every byte in VRAM is also charged as commit, so a loaded runner commits at least its
VRAM. Measured 2026-11-15 (A2c): all of Red 4.59 GB committed (9.0 GB on 11-14), 0.63 GB of RAM in use. How long
the model stays loaded is the user's choice in the first-run wizard ("Faster answers or a lighter PC?",
`RED_KEEP_LOADED`: always, 15m, 5m, talking; not set: 15 minutes with a graphics card, 5 without); the unload
rules themselves (idle, a game or full screen in front through `foreground_app()`, another GPU app) are A2c2.

What scales with the tier:
- The model, the context size and the number of tool groups the router sees (two-step routing keeps the router prompt about 1.5k tokens, which small models need).
- How much the gate and fast path answer without a model (more on Lite). Since 2026-11-20 (A-1) the fast path also takes the everyday commands: windows (close, minimise, maximise, restore, snap, show the desktop, switch to a known app), volume in every common form ("volume up to 60", "sixty five percent", "a bit louder", "max volume"), timers with a length, and reminders with a length or an am/pm or 24-hour time. A vague one ("set a timer", "remind me at 3") still goes to the model, which asks.
- The avatar backend, and whether vision and the live engine are offered.

The tier is shown on the Home page with the reason. Whatever doesn't fit a tier turns off cleanly.

---

## 10. Settings (one registry, many pages)

Today a setting lives in `config.py`, `.env.example`, a page in `red/app/pages.py` and sometimes a test,
written by hand in each. v0.5 adds `red/settings_registry.py`: **each setting is declared once.**
```python
Setting("RED_CHATTINESS", kind="choice", choices=("quiet", "friendly", "chatty", "companion"),
        default="friendly", page="Personality", label="Chattiness",
        help="How often your companion speaks without being asked.", restart=False)
```
From the registry:
- `load_settings()` validates.
- `.env.example` is generated (a test checks it's current).
- Most app pages are generated: a choice becomes a combo box, a bool a switch, a path a picker.
- The first-run wizard uses the same entries.

Hand-made pages remain only where generated ones can't do the job: Memory, Plugins, Companions, the mic meter, voice samples.

**Settings app pages (v0.5):** Home (status, tier, talk button) · Companions (pick, preview voice, preview the avatar, wake names) · Personality (humour, chattiness, temper, custom text) · Voice (voice per companion, speed, earcons, expressive sounds) · Listening (mic, wake test, train my voice, voice match, hotkeys) · Memory · Plugins (on/off, sign-ins) · Models (tier, re-test, downloads) · Screen and privacy · General (start with Windows, updates, logs, about and credits).

**The model picker (W5 step 1, ✅):** the Settings "Models" tab and the wizard's "Brain and ears" step share one
widget, `red/app/model_picker.py` (`ModelPicker`), over plain data in `red/app/model_cards.py` (`catalog()` builds
`Card`s from injected `PcFacts`, what is installed, and the tier benchmark's measured first word). One line for this
PC ("This PC: NVIDIA GeForce RTX 4050 Laptop GPU (6 GB), 15 GB of RAM"), then a card per language model
(Qwen3.5 4B, 9B, Qwen2.5 3B) and speech model (Whisper small.en, large-v3-turbo): name, size, what it adds in plain
words, a fit line (Best for this PC / Fits / May run slowly / Needs more memory, from `hardware.recommend()` and
the card's needs) and a speed line (measured for the one in use, compared in words for the rest). Choices are
explicit and nothing happens silently: **Download** runs `python -m red setup` for that model alone (one at a
time, through env `RED_LLM_MODEL` / `RED_WHISPER_MODEL`), **Use this** only marks the choice (`values()` → written
by the app's Save, or by the wizard's Finish; the wizard starts with the best card chosen and downloads in its
next step), **Remove** asks twice, never touches the model in use, and deletes through Ollama (`/api/delete`) or
the model's own folder under `models\whisper`. Every card and button has an accessible name ("Download Qwen3.5
9B") for screen readers and automation. The look is `red/ui_theme.py` (colours, one card stylesheet, the
companion's accent), which the reminder cards and the tile menu will use.

**System Check, one window, and what a Save changes (W5 step 4, ✅):** the Settings window has a **System Check**
tab (`red/app/system_check.py`): "Red is running" (pid file and a live process) followed by everything
`red/doctor.py` finds, problems first, then warnings, then what is fine, each with its fix; it only looks, runs off
the screen's thread the first time the tab is opened, and every row has an accessible name. **One window at a
time** (`red/app/single.py`): the first copy of the app (or the wizard) listens on a named pipe for this RED_HOME
(`QLocalServer`, this user only); a second launch connects, says "show", waits for the "ok" and exits, and the first
brings its window to the front (checked across two real processes). **What applies live:** all of
`config\.env` is read when Red starts, so the Save line now names exactly what changed ("Red uses the new hotkey,
voice after it restarts") and says the companion's look, size and place (`cache/companion.json`, which the running
companion watches) apply at once. Making `.env` settings apply to a running Red needs a reload in Red's core (track
A: a settings watcher); the app side is ready to say so.

**The assistant's own name (A-5's field, ✅):** the wizard's Hello page ("What do you want to call your assistant?")
and Settings → General ("Assistant's name") write `RED_ASSISTANT_NAME` to `config\.env`. `assistant_check`
(`red/app/pages.py`) runs `red.config.assistant_name` as the user types and says either what to say ("Say “Hey
Nova”, or just “Nova”. Red hears a new name after it restarts.") or why it won't work (one word of letters, not Red,
a companion's name or a common word). A bad name writes nothing; an unchanged field writes nothing; a cleared one
empties the key.

**The companion's cards (W5 step 2, ✅):** `red/avatar/dialogs.py` — `ReminderCard`, `TaskCard`, `TodoCard` (the old
`*_dialog` names still work) — replace the form dialogs. A card opens next to the companion with a tail in its accent
colour pointing at it, never blocks, goes on Esc and can be dragged. The reminder card has **one** field
("drink water in 10 minutes"): `split_reminder` (`red/avatar/actions.py`) splits the words from the time (a time at
the end, at the start, with or without "at"/"in", "remind me to" dropped), chips ("in 10 min", "in 1 hour", "at 6 pm",
"tomorrow") swap the time and keep the words, and a live preview says exactly what will be set ("Remind you to
“drink water” at 10:10 PM, in 10 minutes."). Set is enabled once the preview is complete; Enter does the same. A
reminder takes two taps after opening the card (a chip, Set). The backend is unchanged (`MenuActions.remind` → the
scheduler; tasks in the todo plugin's file). Every field and button has an accessible name.

**The tile menu (W5 step 3, ✅):** the right-click menu is `MenuCard` (`red/avatar/dialogs.py`, opened by
`CompanionWindow.open_menu`): a popup card next to the companion (a click outside closes it) with the actions as
tiles in groups (Talk · Do · Place · State · Red, the groups of the old menu's separators). It is built from the
QMenu that `build_menu()` still builds, so **every action is still there**, in the same order, enabled or not the
same way, and fires the same callback; a checkable one (Quiet mode) shows its state; Move, Switch companion and Size
open their choices as a row of chips under the group. Each tile and each choice has an accessible name that is its
label ("Size: Large"), which a screen reader or the UIA tools (W10) read.

---

## 11. Files (`RED_HOME`, default `%LOCALAPPDATA%\Red`)

```
bin\           Ollama, llama.cpp (pinned, hashed)
models\        llm, whisper, kokoro, piper, wakeword, speaker, (vision, expressive on Max)
companions\    the user's own companions (the shipped ones load from the install folder)
plugins\       the user's plugins (+ _examples)
config\        .env, allowlist.toml, contacts.toml, repos.toml, plugins.json, personality.txt, secrets\ (DPAPI)
memory\        profile.md, facts.jsonl, todo.json, greetings.json, companions\, history\
cache\         rendered clips, voice samples, wake corpus, downloads, pytest temp folders
logs\          red.log, commands.jsonl (rotated at 10 MB, kept 5)
```

The install folder (read-only to Red) holds the embedded Python, `red`, the shipped companions and plugins.
**Never in git or sent anywhere:** `memory\`, `config\secrets\`, `logs\`, the wake corpus, voice clips.

---

## 12. Shipping

**Build** (`installer/build.ps1`, run by CI and by hand):
1. Embeddable Python 3.11 and pinned wheels (hash-checked).
2. The `red` package, companions (with clip banks and avatars), plugins.
3. A compile check, then the unit tests run on the built tree.
4. **Inno Setup** makes `Red-Setup-<version>.exe`: per user, no admin.
5. SHA-256 of every artefact.
6. Signing (SignPath for open source, once approved).

**Install:**
- Copies the files, adds Start menu entries, offers start with Windows.
- Launches the first-run wizard (`red/app/first_run.py`): hello (your name, what you do and what you'd like help with go into `profile.md` as `Name:`, `Work:`, `Help with:`; anything else becomes facts) → your PC → **faster answers or a lighter PC** (`RED_KEEP_LOADED`: always, 15m, 5m, talking; not set means the tier's default, 15 minutes with a graphics card and 5 without) → mic → **how Red listens** (`RED_MIC_MODE`: name, always, button; the dictation key `RED_DICTATION_HOTKEY`, Ctrl+Win by default) → companion pick (voice sample, personality) → downloads and the tier test → done (how to call the companion you picked). A setting left at its default isn't written, so the default lives only in `config.py`. Later: "say the wake name ten times", plugins and sign-ins.

**Update:** the app checks the GitHub releases feed (one request, no tracking), downloads, verifies the hash, installs on the next restart. Memory and settings are untouched.

**Uninstall:** removes the program; asks whether to keep memory, settings and downloaded models.

**CI** (GitHub Actions, free for public repos, `windows-latest`):
- `.github/workflows/installer.yml` (by hand, and on main when `installer/**` or `requirements*.txt` change): build the installer, then `installer/sandbox_test.ps1 -Mode guest` on the clean VM; the result is an artifact. This is the clean-machine install check, because the PC Red is built on can't run one (Windows 11 Home has no Sandbox; Smart App Control blocks the unsigned exe).
- Planned: unit tests on every push; on a tag, attach the installer and hashes to a GitHub Release.
- Models aren't downloaded in CI; tests use fakes.

**Install test** (`installer/sandbox_test.ps1`, result in `result.json`): silent install with the start-with-Windows task → program files, Start menu and Startup shortcuts → `red doctor` on the embedded Python (Python, core, voice and overlay packages and RED_HOME must be ok; the missing models are expected) → `plugins list`, the wizard/companion/tray imports → uninstall keeping memory (program and shortcuts gone, memory kept) → install again over it → uninstall with `/DELETEDATA=1` (folder gone). Modes: `guest` (any clean Windows), `host` (starts Windows Sandbox from `installer/sandbox-test.wsb`: offline, no GPU, no mic, results folder the only writable mapping), `staged` (copies the build's staged tree into a test folder instead of running the exe; never touches the Start menu, Startup folder or registry), `auto` (host if Sandbox exists, else staged).

**Nightly** (`red/nightly.py`, `python -m red nightly on|off|run`): a Task Scheduler task "Red nightly" at 03:00 that starts only after 10 idle minutes (waits up to 4 h), never on battery, never wakes the PC, runs as the signed-in user without admin, at most 12 h. A run fetches origin and tests origin/main in a detached worktree (`RED_HOME\worktrees\nightly`), so the user's checkout and the hidden Red are untouched; the task itself starts from that worktree, so the nightly code is main's too. Steps, each logged to `RED_HOME\cache\nightly\<date>\<step>.log`: `unit`, `replay`, `score`, `sim` (no cap when the user is away, else 10), `installer-build` (work and output in `RED_HOME\cache\installer`), `installer-test` (`-Mode auto`). A step whose file doesn't exist yet is skipped. Then `results.json` and `report.md` (step table, what got worse since the last run, the 5 worst simulator conversations); `morning_line(home)` is the one line the morning greeting says. Contract for `python -m red score`: print `Red Score: <n>/10`; the nightly folder is in `RED_NIGHTLY_DIR`. New layers (voice simulator, soak) are new entries in `STEPS`.

**Publish:** GitHub Releases (source of truth) → SourceForge, itch.io, winget, Scoop, later Chocolatey and the Microsoft Store (the old v1 plan in git history, §13).

---

## 13. Testing

| Level | What | Where | When it must pass |
|---|---|---|---|
| **Unit** | every module with fakes (no mic, speakers, windows, keys, network) | `tests/`, `pytest` | every commit (1,760 today) |
| **Contract** | event bus payloads; companion.toml schema; settings registry ↔ .env.example ↔ pages; plugin manifests; the voice loop's printed lines (the chat window reads them) | `tests/test_contracts_*.py` | every commit |
| **UI snapshots** | offscreen renders of every page, the chat window, each companion's avatar in each state, compared to approved PNGs within a tolerance | `tests/snapshots/` | every commit (Qt offscreen, Windows fonts) |
| **Real-model** | routing on 150 real sentences from `commands.jsonl` (≥ 95% right); chat eval of 40 lines per companion (0 invented-life lines, ≤ 10% over 2 sentences, persona checks: Bruno grumpy, Winston formal…); learner extraction | `RED_INTEGRATION=1`, `scripts/route_eval.py`, `scripts/chat_eval.py` | before a release; after any prompt or model change |
| **Speech** | wake corpus replay per name (≥ 95% hits, 0 false wakes on 10 min of talk and a TV clip); STT on recorded clips; tag→segment parsing; no tag ever spoken | `red wake-test --replay`, unit | before a release |
| **Performance** | `scripts/bench_turns.py`: 20 scripted turns through the real pipeline with recorded audio, Timing medians per tier; fails on > 20% regression | real models | nightly on this PC; before a release |
| **Listening tests** | blind A/B of voices and clip banks, 10 lines each; humour ratings | the user, 15 min | per voice/persona change |
| **Install** | silent install → `red doctor` → uninstall keeping data → reinstall → uninstall deleting data (§12 Install test); later the wizard, a wake and a reply, and an upgrade over a running Red | `installer/sandbox_test.ps1`: Windows Sandbox, the CI VM, or staged on this PC | nightly (staged here), the CI VM when the installer changes; before a release |
| **Manual checklist** | 30 steps the user does in 15 minutes (wake each companion, switch, ask the screen, a reminder, a code request, memory story) | `docs/release-checklist.md` | before a release |

Tests never touch the user's memory, plugins, secrets or real windows (`tests/conftest.py` guards, kept current).

**Replies that fit (A2f).** The chat rules (`red/chat.py` `CHAT_SYSTEM`) and the router's tool notes
(`red/understand.py`) carry four rules: a request is done, not discussed (a vague "give me a song" plays
the companion's own pick, no question after); never reuse the persona's example words; never claim the
user mentioned something that isn't in the conversation; a remark of 8 words or fewer gets one or two
sentences. The deterministic backstop is `red/fastpath.py` `_VAGUE_PLAY` (plays before the model is asked)
and `red/taste.py` `wants_own_pick`. The sim and replay grade these by rule (`red/sim/rules.py`):
`parroted` (6+ words shared with the system prompt), `invented_reference` ("you mentioned X" when X was
never said), `too_long_for_remark` (>2 sentences to a short remark; the once-ever name question is a fixed
system line and is set aside), `question_after_action` (a question after playing), and the stock lines
("I'm here when you're ready" and the like). The night's real lines (2026-11-15) are replay tests.

**Never cut off mid-thought (A2g).** `record_command` (`red/audio.py`) measures each
mid-sentence pause you talk through (`on_pause`) and `red/pauses.py` learns your own pause lengths
(last 10 in `cache/pauses.json`, median + 0.5 s clamped to 2-3 s). An unfinished transcript waits
`RED_UNFINISHED_WAIT` (or the learned wait) instead of the plain silence spell, keeping the speculative
transcript. `ResumeWatch` (`red/audio.py`) holds the mic open for `RED_CUT_LOG_SECONDS` after a cut:
speech resuming within `RED_TAKE_BACK_SECONDS` can cancel the pending reply and join both parts
(`joined()`). The watch ends at the start of playback, including streamed replies, so speaker echo cannot restart the answer.
`VoiceApp._exchange` starts the watch after each recording (`Voice.mic_factory` supplies the mic;
the tests' fakes leave it None) and checks it at three checkpoints: after routing (nothing said or
remembered yet), after the one call (the half answer may be streaming), and after the reply. A cut
rolls the half exchange out of the histories it reached — `Chat.drop_last()` and `OneCall.drop_last()`,
each checkpoint dropping only what that turn added — and `_rejoin` answers both parts joined, once
(the rejoin starts no new watch). The next recording and shutdown expire any watch left over.
**Button mode** (`RED_MIC_MODE=button`, the wizard's "How should I listen?" and Settings → General →
Listening; default `name`): no wake word at all — the hotkey and the mic button start a turn, and the
second tap (the conversation zip, `conversation.stop`) ends the recording. A pause never ends it: no
speculative ending, and the endpointer's quiet spell is longer than the recording itself. No take-back
watch starts, since the cut is the user's own tap.

---

## 14. Safety and privacy

- **Model text never reaches a shell:**
  - Tools take schema-checked arguments.
  - Launches use argument lists.
  - Links use fixed schemes with quoted parts.
  - Keys come from fixed combos, pressed only when the right window is in front.
- **Read back before:** sending anything as the user (mail, WhatsApp, an agent task), deleting, shutting down, forgetting memory.
- **Hands** (`red/tools/hands.py`, W7 step 4): `type_into` pastes the user's own words into an open app (or the window in front) through the clipboard, putting the old clipboard back, then may press one key; `press_keys` presses one key. Keys only from `hands.KEYS` (Enter, Tab, Esc, arrows, Page Up/Down, Home/End, F1-F12, Ctrl+S/Z/Y/A/C/V/F/T/W/Tab, Alt+Tab), checked by the schema's enum and again before pressing. It waits for 2 s with no typing (up to 30 s), checks the target is in front before the paste and again before the key, and never types into the Run box or Red's own windows. A terminal (Windows Terminal, PowerShell, cmd...) runs what is typed, so typing or pressing a key there is read back first: `destructive_for(**args)`, a per-call check the Executor now honours, which can add a question and never removes one. do_later (at a set time) is still to come.
- **Windows are closed, never killed** (the `window` tool, `red/tools/window.py` on `red/window_control.py`; the user's decision, 2026-11-20): "close this window" / "close VS Code" asks no question, because it is the window's own close (`WM_CLOSE`, the X button's message) and the app shows its own "Save changes?". No process is ever terminated, the desktop and taskbar classes are never touched, and Red's own windows are not in the list. Its only key presses are Win+Left, Win+Right and Win+D (snap and show the desktop). An app name is only a lookup key (the well-known apps' exe names, the allowlist, the exe's own name, a word in a title).
- **Screen:**
  - The window title is always available, but there's an off switch.
  - A screenshot is read locally and discarded.
  - Password managers, banking pages and password fields are never read.
- **Companions can't change the rules:** a persona file adds tone only; the safety lines are appended after it and win.
- **Secrets:** DPAPI, per plugin, deleted on sign-out.
- **Logs:** local, rotated; "report a problem" makes a *redacted* bundle the user sends themselves.
- **Children:** in a Job Object; ports bound to 127.0.0.1 only.

---

## 15. Licences (check before every release; record in `THIRD_PARTY.md`)

Every package, model, voice, sound and companion with its licence is in [THIRD_PARTY.md](../THIRD_PARTY.md); this
table is the short version, and the open problems with it.

| Thing | Licence (as understood; verify) | Note |
|---|---|---|
| Perch's code | GPL-3.0-or-later (`LICENSE`, `pyproject.toml`) | settled 2026-12-09: the installer carries GPL-3.0 code (`piper-tts`, espeak-ng), so Perch is GPL too |
| Qwen models | per model card | Qwen2.5 is Apache-2.0; read the Qwen3.5 cards |
| Whisper / faster-whisper | MIT | |
| Kokoro weights | Apache-2.0 | its phonemizer path (eSpeak-NG data) is GPL, and Red gets it from `piper` |
| `piper-tts` (the fallback voice) | **GPL-3.0-or-later**, and it bundles espeak-ng (GPL-3.0) | in `installer/requirements-lock.txt`; `red/tts_kokoro.py` phonemizes with it. This is why Perch is GPL-3.0-or-later |
| Piper voices | per voice | |
| openWakeWord | code Apache-2.0; **pretrained phrase models CC BY-NC-SA** | no trained model of ours ships; "Hey Milo" is Whisper, and the openWakeWord phrases are optional downloads (non-commercial terms) |
| SearXNG | AGPL-3.0 | downloaded at setup, run separately, not modified beyond the documented patch |
| Avatars | VRoid Studio's sample models (`AvatarSample_A/B/C`) | rendered to frames by `scripts/avatar_render`; no `LICENSE-assets.txt` and no credits page yet |
| Freesound reaction clips | CC0 and CC BY (see `sounds/sources.toml`) | CC BY clips need the credit shown in the app (`red.sounds.credits`) |
| three-vrm, Qt | MIT; LGPL (PySide6) | LGPL: ship Qt as separate DLLs (it already is) |

---

## 16. Spikes and risks (each has a deadline and a pass/fail line)

| Spike | Pass when | If it fails |
|---|---|---|
| **VRM in QtWebEngine** | runs under Smart App Control; transparent and click-through; < 2% CPU idle and < 15% while talking on a 4 GB 3050-class GPU; mouth follows audio | sprites for everyone in v0.5, VRM in v0.6 |
| **Clip bank by a cloned expressive engine** | the user can't tell the clip from Kokoro's voice in 7 of 10 blind pairs | clips from the user's choice of the closest Kokoro voice, fewer sound types |
| **Multi-name wake via Whisper tiny** | ≥ 90/100 per name, 0 false wakes on 10 min of TV, CPU < 15% on Lite | ship with Red + one more name; trained models in v0.6 |
| **Lite tier (no GPU)** | first word ≤ 2.5 s median on a 4-core laptop CPU with the 3B model | Lite uses a 1.5B model and more canned replies. **2026-11-14: 3.9 s** (`red bench --lite-run`, 4 threads, 10 real talk lines); one-call understanding (A2) must keep one cached prompt on Lite before the 1.5B fallback is tried |
| **Two-step routing** | ≥ 95% on the 150-sentence set, router prompt ≤ 1.5k tokens | keep one-step with merged tools |
| **SignPath approval** | a signed installer | ship unsigned with unblocking steps in the README |

## 17. Developer reference: how the code is wired

Moved here word for word from AGENTS.md (2026-12-09) so agents do not load it every session. Read the bullet for the part you are changing.

The flow in `red/__main__.py`: `load_settings()` → `llm.connect(settings)` → `Router(default_registry(), llm)`. Then, by mode:
- **Voice (the default):** `run_with_overlay(worker)` gives Qt the main thread. The worker builds a `VoiceApp`, which starts a `Listener`: the hotkey plus the wake word, or the hotkey only if the wake word fails. Each trigger runs `VoiceApp.handle()` on the listener's thread, with `overlay.set_state()` at each step:
  1. `chime()` and `record_command()`
  2. `Transcriber.transcribe()`
  3. `router.route()`
  4. `Executor.execute()`
  5. `Speaker.say()`
- **Typed, `run`, `--dry-run` and `route`** need no voice packages and no Qt.

The voice and UI modules are imported lazily, through `load_voice()` and inside functions, so the core and its tests work without them. `VoiceApp` takes every part in its constructor (`Voice`, the overlay, the typed fallback), and the `tests/test_voice_*.py` files drive it with the fakes in `tests/voice_support.py`.

- **Tools** (`red/tools/`): each one subclasses `Tool` and has `name`, `description`, `args_schema` and `destructive`. Register it in `default_registry()` in `tools/__init__.py`. The `description` and `args_schema` are inserted directly into the router's system prompt, so their wording changes routing; the one call reads the tool's short line in `red/tool_lines.py` `BRIEF` instead (a new tool needs one there: `tests/test_tool_lines.py` checks). The schema bounds are also the safety limits; for example, `MAX_DELAY_MINUTES` caps shutdown delays. `none` is a reserved pseudo-tool for "no tool fits" (its args are `{"reply": ...}`), and the registry rejects a tool with that name.
- **Router** (`red/router.py`): `route()` tries `red/fastpath.py` first, then the model. `route_many()` splits "mute and lock the PC" (`split_commands`: "and", "then" or a comma before a command word, up to 4 parts) and routes each part; if any part is chat, it routes the whole sentence instead. `VoiceApp._run_steps` runs the parts in order and stops at the first error or "no". The router builds an `anyOf` JSON schema from the registry. The backend uses it to constrain generation, and `Router.parse()` checks it again with `jsonschema`, because a server may ignore the schema. `parse()` needs no LLM, so most router tests call it directly.
- **One call** (`red/understand.py`, on unless `RED_ONE_CALL=off`): in the voice loop, a sentence the fast path doesn't know goes to one streamed model call instead of the router and then the chat. Its system prompt is the chat rules, who the companion is, then one short line per tool (`red/tool_lines.py`: what it does, the words that tell it from its neighbours, arguments by name; the router keeps its long lines, and the JSON schema still holds every bound); the model writes `{"say": ...}` (spoken as it streams, through `Chat.speak_sentences`) or a tool call, which goes through `Router.parse()` and the Executor like any routed call. The conversation is sent as real turns (`history=` on both clients) that are only ever added to, with the model's reply put back exactly as written, so Ollama reads only what is new (0.16 to 0.22 s a turn here, against 3.5 s for a different prompt). What happened outside the call (a tool's result, a fast-path reply) goes into the next message as a note (`Chat.remember` → `OneCall.note`). The gate (`red/gate.py`) only narrows the schema to `say`. Debates and several commands in one sentence keep the old path. `reserve_context()` sizes Ollama's context (6,144 here, 3,800 prompt tokens; `context_size()` is the size the sim and the evals send, or the one the model is loaded with) before the model loads, and `VoiceApp._keep_cache` primes the prompt again between turns after another prompt replaced it (`client.requests`). Tests run with it off (`tests/conftest.py`), since their fakes answer the router's and the chat's prompts; `tests/test_understand.py` turns it on.
- **LLM backends** (`red/llm.py`): every client implements the `LLM` protocol (`complete_json(system, user, schema) -> str`). `connect()` tries them in this order:
  1. `RED_LLM_URL` (any OpenAI-compatible server)
  2. An Ollama already running on `127.0.0.1:11434`
  3. Red's own pinned Ollama
  4. With `RED_LLM_BACKEND=auto`, a llama.cpp `llama-server` as a fallback

  `RED_LLM_TAG` (`use_local_tag`) chats on a local Ollama tag instead (for example a fine-tune you made yourself), while `RED_LLM_MODEL`'s spec still decides thinking and its tag takes the screenshots; a tag Ollama doesn't list is never pulled, and Red stays on the model's own. Ollama receives the schema as `format`. OpenAI-compatible servers receive it as `response_format` json_schema. Model names map to an Ollama tag and Hugging Face GGUF files in `MODELS`. The default is `qwen3.5-4b` (`DEFAULT_MODEL` in `red/config.py`); `python -m red setup` picks one for the PC with `red/hardware.py`. A `ModelSpec` with `thinking=True` (Qwen3.5) always gets thinking turned off (`"think": false`), and one with `vision=True` gets a screenshot from `describe_screen`.
- **Pinned downloads** (`red/llm.py` and `red/downloads.py`): every binary and GGUF is pinned to a version and a SHA-256. If you change a version, update its hash. A download is written to `.part` and moved to its final path only after the checksum matches, so an existing file there is always verified. Installs write an `.installed` marker. Zips go through `safe_extract`, which blocks paths that would escape the target folder.
- **Child servers** (`red/process.py`): `ManagedServer` starts a backend inside a Windows Job Object set to kill on close, so Ollama and its model runner die with Red, even after a crash. Whoever calls `connect()` owns the returned server and must `stop()` it in a `finally` block. `keep_ollama_alive()` wraps Red's own Ollama in an `OllamaKeeper` (it has `stop()` too): the first timed-out reply, route or keep-warm ping (`is_stall`, 90 s for a warm-up) stops it, starts a fresh one, repoints the client and loads the model, in the background, at most every 3 minutes. Someone else's Ollama is never restarted.
- **Light on the PC** (the old v1 plan in git history, 1g; `python -m red footprint`, `red/footprint.py`): Red's own Ollama chats on a text-only entry of a vision model (`text_only_tag`: the same blobs without the projector; images go to the full model with a 1-minute keep-alive) and gets `OWN_OLLAMA_OPTIONS` (`num_batch` 512, `use_mmap`) plus `runner_env()` (a 1 GiB prompt cache, 4 checkpoints). Everyone who talks to that model (the sim, the evals, the bench) sends the same entry and options, or Ollama reloads it. `red/light.py` (`RunnerTrim` on a `Watch` thread) empties a new runner's working set once its load settles, only when the weights are in VRAM. `red/__init__.py` sets `OPENBLAS_NUM_THREADS=1` (numpy's import committed 0.49 GB), and the hotkey watcher imports `red/hotkeys.py`, never `red.listener`. On Windows every byte in VRAM is also charged as commit, so a loaded runner commits at least its VRAM. **The unload rules** (`ModelHold` in `red/light.py`, voice mode with Red's own Ollama, ticked on the same `Watch`): the model is unloaded (`OllamaClient.unload`, `keep_alive: 0`; the text and vision entries share one runner, so one unload frees both) after `RED_KEEP_LOADED` with no words (always, 15m, 5m, talking = 45 s; unset: 15m with a GPU tier, 5m on Lite), and, whatever the setting, 2 s after the last words when a game or full-screen app is in front (`foreground_app()`) or another program (not dwm) holds 1 GB of VRAM. Never during a turn (`VoiceApp.model_busy`). While unloaded, keep-warm, `_keep_cache` and the memory `Learner` don't load it (`wanted()`); `VoiceApp.handle` and `typed_turn` call `wake_model()`, which loads it and primes the one call's prompt while the user is still talking (`prime(reloaded=True)`: an unload empties Ollama's cache without a prompt going out). After an unload for idle time, the first keyboard or mouse input after 2 minutes with none (`input_idle`, GetLastInputInfo) loads it too, so it's ready when they speak; never with a game, full screen or another GPU program, and not with *talking*.
- **Config** (`red/config.py`): all paths come from `Settings`, which is built on `RED_HOME`. Never hard-code a path. Environment variables win over `RED_HOME\config\.env`. `RED_HOME` itself is only read from the environment. Every `RED_*` setting is a `Settings` field and is listed in `.env.example`. The paths are `allowlist_path`, `repos_path` and `command_log_path`.
- **Executor** (`red/executor.py`): asks through `confirm()` before a destructive tool, runs the tool, and writes one line to `logs\commands.jsonl`. A `ToolError` message becomes the reply; any other exception becomes a short apology. A tool's `last_details` (for example, one line per repo) goes into `Executor.last_details`, and from there to the overlay and the log.
- **Confirmation** (`red/confirm.py`): `Ask = (question, timeout) -> answer | None`. `typed_ask` reads the console with a timeout; `voice_confirm.spoken_ask` speaks the question and transcribes the answer. `with_fallback(spoken, typed_ask)` switches to typing only if the spoken ask raises. `is_yes` is the only yes check.
- **Voice** (`red/audio.py`, `stt.py`, `tts.py`, `listener.py`, `voice_confirm.py`):
  - recording with sounddevice, stopping on silence
  - faster-whisper, loaded once: `red/hardware.py` picks large-v3-turbo on a 6 GB+ NVIDIA GPU (int8, the full 30 s window, beam 5, given back with the model's memory by `VoiceApp.free_ears`; small.en stands in when the GPU can't run it) and small.en on the CPU otherwise (`default_beam`, `CPU_FALLBACK` in `red/stt.py`). **Hear at once** (`RED_HEAR_AT_ONCE`, A2h): when the big model has its CPU stand-in on disk (`hear_first_model`), `load_voice` starts with the stand-in so the first commands are heard at once, and `SpeechLoad._upgrade` swaps the big model in (`Transcriber.upgrade_to`) when it has loaded; a failed swap keeps the stand-in.
  - Piper for speech
  - a pynput hotkey, and the wake word on its own thread

  **Ask when unsure** (`red/unsure.py`, `RED_ASK_WHEN_UNSURE`): the voice loop transcribes commands with `Transcriber.hear()`, which also returns the beam's other hypotheses (`num_hypotheses` through `_Hypotheses`, a thin wrapper around CTranslate2's `generate` inside faster-whisper; free) scored as whole sentences, and optionally each word's probability (`word_timestamps`, first 30 s window only: past it faster-whisper decodes the silence and makes up "Thank you."). `doubt()` asks "Did you say 'date', or 'tell'?" only when another hypothesis close enough in score has a different word that matters there; case, punctuation, digits, contractions, fillers, two spellings of a name, the wake words and Whisper's hotwords are never a question, and a "not" more or less always is. Short sentences only (12 words). `settle()` reads the answer ("tell", "no, tell", "yes", a plain "no" asks once more, within 30 s); each fix goes to `logs\heard-fixes.jsonl` (text only) for training the ears. `scripts/hearing_confidence.py` measures it.

  **Hearing in context** (`RED_HEAR_IN_CONTEXT`): what Red said in the last minute (`VoiceApp._context`, `CONTEXT_SECONDS`) goes to Whisper as `initial_prompt` after the hotwords (`red/stt.py` `context_prompt`, its last 30 words). A transcript that repeats 3-4 of the prompt's words in a row (`reads_back`) is decoded again without it, and the plain reading wins unless it still holds them (then the user picked from Red's words: "In an hour." to "now, or in an hour?"). `scripts/hearing_context.py` measures it (`tests/fixtures/voice/context.json`).

  **Red's own voice out of the wake check** (`red/echo.py`): `tap_speaker` puts a `PlaybackTap` around the speaker's player (the loudness of everything played, 32 ms at a time, with when it played); `VoiceApp._keep_own_voice_out` sets the wake detector's `own_voice` to an `EchoCheck`, which compares a clip's loudness with Red's playback at the best delay and skips Whisper for a clip that is only Red ("Wake skip: Red's own voice"). It learns the echo's delay and gain from clips that are surely Red's alone, so a voice over Red is sound the playback doesn't explain. The cut is cautious on purpose: a missed interrupt costs more than a Whisper run. `scripts/echo_check.py` measures it in software.

  **The microphone level** (`red/mic_level.py`): the peak of the last 10 commands (numbers only, `cache\mic-level.json`); when their median is under 0.1, Red says once a week after a reply how to turn the mic up. No gain goes in front of Whisper (`scripts/hearing_gain.py`: it didn't help).

  The `Listener` calls `on_trigger` on one worker thread and pauses the wake word while it runs, except while Red talks: `VoiceApp` calls `listener.allow_interrupt(True)` then, and "Hey Red" or the hotkey calls `VoiceApp.interrupt()`, which stops the speech and listens for the next command. Models are pinned (`PinnedFiles`) under `RED_HOME\models\{whisper,piper,wakeword}`.
- **Voice match** (`red/voice_match.py`): with `RED_VOICE_MATCH=on` and a profile from voice-setup, `HeyRedDetector` checks the voice of each clip whose words matched (CAM++ ONNX speaker embedding on onnxruntime, numpy fbank, cosine against the owner's average). Not the owner: the score becomes 0 and Red stays silent. The hotkey never goes through it. A failing model lets the clip through rather than lock the owner out.
- **Speaking while the model writes** (`red/speech.py`): `VoiceApp` opens a `SpeechStream` for each command and makes it current on its thread (`speaking_to`). `ask_model` (answer, look_up, describe_screen) and `Chat.reply` then call the client's `stream_json`, read the JSON string field as it arrives (`JsonFieldReader`), cut it into sentences, and `SpeechStream.say()` each one; The speaker makes the next sentence while the last one plays. Kokoro keeps short replies and normal-length sentences together so it can carry their intonation through the punctuation. The tool still returns the whole text, so the log and memory don't change. Clients and fakes without `stream_json`, and typed mode (no stream), work as before.
- **Reminders:** `attach_reminders()` in `__main__.py` sets `red.scheduler.default_scheduler().on_due` behind a try-import. In voice mode, `VoiceApp.announce()` waits for the current command (`_turn` lock), pauses the wake word and speaks; typed mode prints. The scheduler stats `data\reminders.json` on each poll and re-reads it when its modification time changes, so a reminder another process wrote (`python -m red mcp`) is picked up without a restart.
- **MCP server** (`red/mcp_server.py`, `python -m red mcp`): a hand-rolled Model Context Protocol server over stdio (JSON-RPC 2.0, one JSON message per line; no new dependency), for an MCP client such as Claude Desktop to use Red's tools. It exposes only the allowlist in `mcp_server.ALLOWED` (timers, reminders, `todo`, `remember`, `what_you_know`, `tell_status`), arguments checked against the tool's own `args_schema` with `jsonschema`, and it shares the running Red's files. **Destructive tools are never exposed** (`forget` included), and neither is anything that opens apps, types, presses keys, sends mail or shuts the PC down. It starts no model, no Ollama, no microphone and no Qt at startup (the client may sit open all day); only a specific `what_you_know` question starts the local model, on demand and once, so it can answer from memory. It logs to `logs\mcp.log`: stdout is the protocol.
- **Doctor** (`red/doctor.py`): each check takes a `System` of injected functions (package lookup, HTTP, subprocess, sounddevice), so `tests/test_doctor.py` needs no hardware.
- **Bringing windows to the front** (`red/windows.py`): `open_app`, `open_folder`, `open_url` and `play_online` call `watch(target)` before launching (a snapshot of the top-level windows), then hand the watcher to `Tool.finish_later()`. `web_search` doesn't: its results open behind the user's work, so a search never takes focus (2026-12-08). While Red speaks, it waits up to 5 s for the new window (by pid, exe or title; browsers may reuse an existing window) and fronts it with `AttachThreadInput`, then the Alt-key trick. `tests/conftest.py` swaps `watch` for a no-op in every test.
- **Gmail and Calendar** (`red/google_auth.py`, `red/tools/gmail.py`, `red/tools/calendar.py`): registered by `default_registry()` only when `RED_HOME\config\google-token.json` exists. Plain urllib to fixed `googleapis.com` addresses (`GoogleApi` refuses others), PKCE loopback sign-in, the access token refreshed from the stored refresh token. `send_mail`, `reply_mail` and `calendar_cancel` are destructive (read back once, the user's choice); they check their arguments in `prepare()`, which the Executor calls before asking, so an unknown recipient fails without a question. Tests use a fake API (`tests/test_google.py`).
- **Look-up sources** (`red/tools/sources.py`): `look_up` asks Wikipedia and the web at the same time (`Gather`, 6 s budget) and answers first, then cites (`cross_check_system`). The web is a SearXNG on this PC, searched with the user's own words; the top three pages are read (`read_top_pages`), one page per site, no videos or social posts. `search_url()` accepts only loopback `RED_SEARCH_URL` addresses. Nothing is said while the web answers within 2 s (`STILL_LOOKING_AFTER`); a slower one gets a line of the companion's own (`still_looking` in companion.toml), never "I'm searching"; offline (`Offline` from Wikipedia) the model answers from its own knowledge at once. DuckDuckGo instant answers, arXiv and Wikidata were tried and left out (see the module docstring).
- **Red's own SearXNG** (`red/searxng.py`): `python -m red setup` downloads a pinned commit (SHA-256), unpacks only `searx/`, `requirements.txt` and `LICENSE`, patches `pwd` for Windows, and makes its own venv under `RED_HOME\searxng\red-<commit>`. Voice, background and typed mode start it in a thread (`WebSearch`) on a free port as a `ManagedServer` and set `RED_SEARCH_URL` for this process; if it fails, Red carries on with Wikipedia only. `RED_WEB_SEARCH=off` turns it off; a user's own `RED_SEARCH_URL` wins. `tests/conftest.py` replaces `start` and `install`, so no test downloads or starts it.
- **Personality and memory** (`red/chat.py`, `red/memory.py`, `red/tools/memory.py`): `make_chat(llm, settings)` builds the Chat both loops use. Its system prompt is the fixed `CHAT_SYSTEM`, then the user's `config\personality.txt`, then the profile from `RED_HOME\memory\profile.md` (fixed part first, for Ollama's prompt cache). The facts that share the most words with the sentence go into the chat prompt. A `Learner` thread pulls facts from chats once Red has been quiet for 20 s. `bind_conversation` hands the memory to the `remember`, `what_you_know` and `forget` tools. Tests never touch the real memory (`tests/conftest.py`).
- **Plugins** (`red/plugins.py`): `default_registry()` adds the tools of every plugin that's on, from `red/plugins/<name>/` (Red's own; never give that folder an `__init__.py`) and `RED_HOME\plugins\<name>\` (`plugin.toml` + `tools.py`). A broken plugin is skipped and logged, never fatal. `python -m red plugins list`. New features that can be turned off go in as plugins.
- **Greetings and the chat window** (`red/greeter.py`, `red/chat_window.py`): `VoiceApp.run` starts both. Perch defaults to quiet and gives brief answers without automatic greetings or extra follow-up questions. At a more conversational level (`RED_CHATTINESS`), the greeter can say hello at the start of the day and after 30+ minutes away when Perch is free. The chat window (Ctrl+Alt+Space, or the `open_chat` tool) shares the voice loop's `Chat`. Typed turns run through `typed_turn`, and spoken ones are mirrored from `VoiceApp.out` lines. `tests/conftest.py` stops both from starting in tests.
- **Overlay** (`red/overlay.py`): PySide6, frameless, click-through and never focused. `set_state()` is safe to call from any thread. If Qt can't start, Red falls back to Windows toast notifications.
- **Perch's look** (2026-12-10): `scripts/perch_render/render.py` draws Perch with QPainter and Pillow from the icon's shapes (`perch-icon.svg`, 703-unit canvas, one unit = one pixel, crop 633x443) into `companions/perch/look/`: a `peek_*` set (every frame `pick_frame` asks for: idle, blink, looks, listen, think, talk 1-3, the emotions, wave, sleep, yawn...) and a `body_*` set for being carried, plus `frames.json` (`pxPerMetre` 950, about 170 px wide at medium; `opacity` 0.6). There is no white square and the whole picture is at 60% alpha, so Perch sits pale on the desktop. Perch has no mouth: it talks by bobbing its eyes up out of the pocket; happy is ^ ^, closed is a curve, a lid is a dark band. Corners and the top fall back to the peek set (`FALLBACK`). `companion_folder()` takes pictures rendered on this PC first (`RED_HOME\models\companion\<id>`), else the pack's `look\`; `available_companions()` lists both. The "Switch companion" menu is hidden while there is only one.
- **Companion** (`red/avatar/`, the default `RED_OVERLAY=companion`), since 2026-12-11: Perch sits upright at the "notch", the top centre of the primary screen's full geometry, the pocket's two raised corners against the top edge (under the camera) and the eyes between them. The window (`red/avatar/window.py`, no mixins) lays the eyes, drawn live with QPainter (`red/avatar/perch_draw.py`, the icon's shapes; `scripts/perch_render/render.py` draws the peek pictures with the same code), under the pocket picture `notch_pocket.png` (frames.json `notch`: its corners raised to `NOTCH_TOP` 280 icon units, the screen's edge), and paints the whole at the pack's opacity (0.6). `SIZES` = small 48, medium 60, large 76 px wide. What the eyes do is `red/avatar/notch.py` `Eyes` (no Qt): they are always out and mostly rest (the owner found moving eyes distracting). No eyelids (the owner's choice): `at_notch` drops every pose's lid and shut-lid shape (only the ^ ^ and > < of a feeling stay), and there is no blink; even still, the eyes stay open. After `TUCK_AFTER` 60 s with nothing going on (no voice state, feeling, hover or cursor watching) Perch tucks itself away: the drawing slides up into the top edge over `TUCK_SECONDS` 0.45 s (eased), leaving a `SLIVER` of 5 px of the pocket's bottom; the mouse on the sliver, a voice state, a click, the menu or the summon hotkey bring it back. While away there are no look-arounds and the timer runs at 250 ms. About once a minute (`LOOK_EVERY` 50-70 s) the eyes look around: `LOOKS` 2 different glances (left/right/up) of `LOOK_FOR` 1.6 s each, gliding (`GLIDE_LOOK` 0.22 s), then back to the middle. The mouse resting on Perch for `WATCH_DWELL` 0.5 s (passing by does nothing) makes it watch the cursor anywhere on the screen (the window reads `QCursor.pos()` each frame and `look_toward` turns it into a pupil offset) while the mouse is on it and `WATCH_AFTER` 4 s after it leaves, then back to resting. They rise a little on a spring while Perch listens, thinks or talks, bob with the voice (`TALK_BOB`) and keep a feeling from the reply `EMOTION_HOLD` 4 s. Poses come from `perch_draw.POSES`, fitted under the screen's edge (`at_notch`: rises x0.6, capped, pupils a little low). The timer runs at 16 ms while anything moves or watches the cursor, 50 ms when still. A companion without a notch pocket shows its peek pictures (`pick_frame`). Click opens the chat; right-click is the tile menu (`build_menu`: talk to me / zip it, talk, open chat, reminder, task, to-do, music, size, microphone, settings, hide, quit) in `dialogs.MenuCard`; a note from a menu action is the tooltip and the log (no bubbles). Hidden while a full-screen app or game is in front (`fullscreen_app_in_front`, every 2 s); the summon hotkey shows or hides it; a voice state shows a hidden one. The size goes to `cache/companion.json` and a size the app writes there is followed within 2 s. The Companions page hides its "Where it sits" row. Removed for now and kept on the shelf (`shelf/avatar/`, tests in `shelf/tests/`, `shelf/scripts/check_window.py`): bubbles, marks, the mic badge and button, the zip, hearts, sleep, hover looks, dragging, falling, waving, walking, idle actions, tucking, placements, switching and sounds. Tests: `tests/test_notch.py` (offscreen, a fake clock).
- **One Perch at a time** (`red/single.py`, 2026-12-11): the voice mode takes the named mutex `Local\Perch-voice` (`single.take()`) before connecting the model; if another Perch holds it, the second start logs it, removes its `red.pid` and exits 0. Two copies (the hotkey launcher starting one while another ran) talked over each other, re-answered cut-off sentences and ran the GPU out of memory. The launcher (`background._start_if_needed`) and the watchdog (`Watchdog.check`) also ask `single.running()`, so a Perch with a stale pid file is never started twice. Typed, `run` and `--dry-run` never take it. Tests replace it with a fake (`tests/conftest.py`), except `tests/test_single.py`.

- **Conversation mode** (`red/conversation.py`): the companion's mic button, Ctrl+Alt+R or "Talk to me" starts it (`VoiceApp.toggle_conversation`); every sentence is for Red until a click, "that's all", "zip it" or `RED_CONVERSATION_IDLE`. A zipped mouth (mic.json `zipped`) ignores conversation until a click or "Hey Red". After every reply the follow-up window (`RED_FOLLOW_UP_SECONDS`, 10) stays open. A check-in gives the user at least 20 seconds to answer when follow-ups are enabled. A short decline such as ?no? leaves a follow-up window open so the user can make a different request. Not for Red: its own echo, "Claude, ...", and any time another app has the mic (`OtherAppGuard`). Every 250 ms the guard checks the Windows microphone consent store and checks Core Audio capture sessions for Wispr Flow. When detected, it pauses wake and follow-up listening and discards any recording that overlapped the pause. "For me", "can you ...", a name or "I said ..." always reach Red (`asks_red`); what only sounds like dictation with an editor in front gets "For me?" and is kept for a yes or a repeat, never dropped silently. The wake stage knows every companion's name (`wakeword.NAMES`).
