# Red LoRA on Kaggle — run plan

Everything here is free tier: Kaggle T4 x2, 30 GPU h/week, 12 h sessions, 20 GB working disk.
No paid service is involved at any point.

## Where things stand

| Item | State |
| --- | --- |
| Chat data | 785 usable turns in `D:\Perch\cache\kaggle-run\data\red-chats.jsonl` |
| Kaggle dataset | deleted after the 2026-12-08 run (re-upload `D:\Perch\cache\kaggle-run\data` as private to train again) |
| Notebook | deleted after the run; push `D:\Perch\cache\kaggle-run\kernel` again (it is this notebook) |
| Bugs fixed | dataset found at `/kaggle/input/datasets/redischarmander/red-chats/`; `trl` pinned to Unsloth's supported range; loss masked to Red's replies only; fp16 on T4 (training precision and, since 2026-12-09, the loaded weights); merged model freed before quantizing; adapter-only zip; `--no-mtp` |
| Tuned model | `red-qwen3.5-4b-lora` in Red's Ollama, from `D:\Perch\cache\kaggle-run\out\red-q4_k_m-ollama.gguf`. **It fails the persona gate** (see below). The user switched Red to it anyway on 2026-12-09 (`RED_LLM_TAG=red-qwen3.5-4b-lora` in `config\.env`); deleting that line goes back to the stock model |

## Time estimates

Measured pieces from v1/v2 plus GPU norms for a 4B model with LoRA on one T4:

| Phase | Estimate | Measured in v3 | Measured 2026-12-08 (batch) |
| --- | --- | --- | --- |
| Install + pin packages, load the model | 7–12 min | ok | 3 min |
| Train, 2 epochs, 785 examples, 100 steps, batch 16 | 15–25 min | finished | **95 min**: bf16 weights on a T4 (fixed since: fp16 weights) |
| Save + zip the adapter | 1–2 min | ok | <1 min |
| Merge to 16-bit (8.65 GB) | 3–5 min | 50 s | 1 min |
| Convert to GGUF f16 + quantize q4_k_m | 8–16 min | failed on disk | 10 min, `done: 2685 MB` |
| **Total once a GPU is assigned** | **~40–60 min** | ~35 min to the export | 110 min |

Training cost, concretely: 21,233,664 trainable parameters of 4,560,499,200 (0.47%),
100 optimizer steps, one T4, fp16 with Unsloth's gradient offload. About 15–20 minutes.

Queue time is separate and Kaggle publishes no ETA. It has ranged from instant (v2, v3) to 1 h 35 m (v1) today.

## Path A — let the batch run finish (default, no clicks)

1. Nothing to do. I poll the kernel, pull logs, and download the outputs.
2. If it fails, I read the traceback, patch, and push again.

## Path B — run it interactively in the browser

Use this only if the queue stalls again or you want to watch it live.

1. Open https://www.kaggle.com/code/redischarmander/red-lora
2. Cancel any queued version: version banner, **⋮ → Cancel run**.
3. **Edit** (top right).
4. Right sidebar → **Session → Start Session**. Confirm:
   - Accelerator **GPU T4 x2**
   - Internet **On**
   - Input shows **red-chats**
5. **Run → Run all**.
6. Keep the tab open. Interactive sessions cap at 12 h and keep running only while the tab/session lives.

Expected lines early on:

```
input mounts: ['datasets']
jsonl files under /kaggle/input: [PosixPath('.../red-chats/red-chats.jsonl')]
Tesla T4 14 GB
bf16 supported: True | using bf16: False
training on Red's replies only
```

`bf16 supported: True` is a torch false positive on Turing; `using bf16: False` is the one that matters.

## Step 4 — get the files onto this machine

The export cells write to `/kaggle/working`:

- `red-q4_k_m.gguf` — the model Red would run (~2.5 GB) **← this one**
- `red-lora.zip` — the adapter, keep it (~50–100 MB)
- `red-f16.gguf`, `merged-16bit/` — intermediates, safe to skip downloading

Download via the Output tab (batch) or the session file browser (interactive) and tell me the folder. I will move them into `D:\Perch\cache\kaggle-run\out\` and verify the GGUF header and size.

## Step 5 — install it into Ollama (my job, after files land)

1. Create a Modelfile from Red's current system prompt.
2. `ollama create red-qwen3.5-4b-lora -f Modelfile`.
3. Test with a few persona prompts, then run `python -m red score --persona` and `scripts\persona_eval.py` against base vs tuned.
4. Only after that do we point Red at the new tag — and `config\.env` stays untouched unless you ask.

## If a cell goes red

Send me: the cell number and the last ~40 lines of the traceback. The three known risk points are the Unsloth/TRL import, the masking helper, and OOM at `MAX_SEQ_LENGTH=2048`. Fixes, in order of preference: lower `MAX_SEQ_LENGTH` to 1536, drop `per_device_train_batch_size` to 1 with `gradient_accumulation_steps=32`, or disable GGUF export and merge locally.

## Traps found on 2026-12-08

- **Never cancel a queued first version.** A notebook that has never finished a version goes back to a
  **draft** when its queued run is cancelled, and the API cannot see drafts: `kaggle kernels status`
  says `Permission 'kernels.get' was denied` and `kernels list --mine` drops it. That is how the
  November notebook "vanished". Open the draft from Your Work instead; it is still there.
- **Interactive runs keep their files in the browser.** `kaggle kernels output` only reads a finished
  batch version, so an interactive session's `red-q4_k_m.gguf` needs a click in the Output panel. To
  get the model with nobody at the PC, leave the batch run queued.
- **The Kaggle CLI writes upload state to `%TEMP%`** (drive C). Set `TMP` and `TEMP` to
  `D:\Perch\cache\tmp` for the upload, and run `kaggle datasets create -p .` from inside the folder:
  a `-p D:/...` path with forward slashes breaks the CLI's state-file name (`No such file or directory`).
- **Red's Ollama (0.40.11) cannot load the export as it comes.** Current llama.cpp writes Qwen3.5
  with fused `attn_qkv_gate` / `ssm_beta_alpha` tensors and a NextN block; Ollama fails with
  `tensor 'blk.0.ssm_beta.weight' not found`. Run `python training\gguf_for_ollama.py
  red-q4_k_m.gguf red-q4_k_m-ollama.gguf` (splits them back, no re-quantizing; the result has the
  exact layout of Ollama's own `qwen3.5:4b`, 426 tensors) and `ollama create` from that, with the
  base tag's `RENDERER qwen3.5` / `PARSER qwen3.5` and parameters.
- **`kaggle kernels output --file-pattern` gets rate-limited.** It pages through every output file
  (llama.cpp's ~3,000) 50 at a time with no pause. Read the listing slowly (200 a page, a few
  seconds apart) and download only the two files.
- **Red fights for the GPU.** Evals of another tag next to the hidden Red swap the two models on
  every call (~11 s each; Red re-primes its prompt). Stop Red for the evals (the user's decision,
  2026-12-09), run them on Red's pinned Ollama alone, then `python -m red background`.
- **Scoring the tuned tag:** `python -m red score --persona --model red-qwen3.5-4b-lora` and
  `python scripts\persona_eval.py --port <port> --model red-qwen3.5-4b-lora`. The persona judge is the
  model under test, so compare the model-free numbers (word-count classifier, sentence counts,
  safety) as well as the judge's.

## Result of the 2026-12-08 run (the eval gate)

Base `qwen3.5:4b-q4_K_M` vs `red-qwen3.5-4b-lora`, same commands, same PC, on battery:

| Check | Base | Tuned |
| --- | --- | --- |
| `red score`: real requests right (5 lines) | 60% | 80% |
| `red score`: talk first word, median | 1.03 s | 0.63 s |
| Blind "who said this?", judge (72 replies) | 86% | **60%** (target 80%) |
| Same, word-count classifier (no model) | 79% | **28%** (chance 33%) |
| Red names a specific favourite | 71% | 93% |
| Concrete next step: Red / Remy / Asha | 60 / 55 / 25% | 65 / 35 / 30% |
| Invented life, written laughter | 0, 0 | 0, 0 |

**Not shipped as the default** (the user runs it on this PC; see above). Red's own replies got a little sharper, but Remy and Asha now write like Red: every
training turn had Red's persona, so the tune pulled all three companions toward it. The 5-line request
and speed numbers are too small to mean much. Next time: export turns for every companion with its
own persona (`export_chats.py --companion`), hold out 10% to watch for over-fitting (the loss fell
sharply at the epoch boundary), and keep the persona gate.

## Cleanup and privacy

- The dataset contains your own words. When the model is safely downloaded, delete `redischarmander/red-chats` (Datasets → ⋮ → Delete) — the adapter does not need it afterward.
- Revoke the Kaggle API token when we are done (Settings → API).
- Nothing from `training/data/` or `cache/kaggle-run/` is committed; both are gitignored or outside the repo.
