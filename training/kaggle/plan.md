# Red LoRA on Kaggle — run plan

Everything here is free tier: Kaggle T4 x2, 30 GPU h/week, 12 h sessions, 20 GB working disk.
No paid service is involved at any point.

## Where things stand

| Item | State |
| --- | --- |
| Chat data | 785 usable turns in `D:\RED\cache\kaggle-run\data\red-chats.jsonl` |
| Kaggle dataset | private `redischarmander/red-chats` (ready) |
| Notebook | `redischarmander/red-lora` — version 3 running |
| Bugs fixed in v2/v3/v4 | dataset now found at `/kaggle/input/datasets/redischarmander/red-chats/`; `trl` pinned to Unsloth's supported range; loss masked to Red's replies only; fp16 forced on T4 |
| Current model | Red still runs the stock Qwen3.5-4B. The tuned model does not exist locally yet — nothing changes until step 4 |

## Time estimates

Measured pieces from v1/v2 plus GPU norms for a 4B model with LoRA on one T4:

| Phase | Estimate | Measured in v3 |
| --- | --- | --- |
| Install + pin packages | 4–6 min | ok |
| Load Qwen3.5-4B in fp16 | 3–6 min | ok |
| Train, 2 epochs, 785 examples, 100 steps, batch 16 | 15–25 min | **finished** (checkpoints 50 and 100) |
| Save + zip the adapter | 1–2 min | ok |
| Merge to 16-bit (8.65 GB) | 3–5 min | 50 s |
| Convert to GGUF f16 (8.65 GB) | 4–8 min | ~2 min |
| Quantize q4_k_m | 4–8 min | failed on disk, fixed in v4 |
| **Total once a GPU is assigned** | **~40–60 min** | ~35 min to the export |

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

Download via the Output tab (batch) or the session file browser (interactive) and tell me the folder. I will move them into `D:\RED\cache\kaggle-run\out\` and verify the GGUF header and size.

## Step 5 — install it into Ollama (my job, after files land)

1. Create a Modelfile from Red's current system prompt.
2. `ollama create red-qwen3.5-4b-lora -f Modelfile`.
3. Test with a few persona prompts, then run `python -m red score --persona` and `scripts\persona_eval.py` against base vs tuned.
4. Only after that do we point Red at the new tag — and `config\.env` stays untouched unless you ask.

## If a cell goes red

Send me: the cell number and the last ~40 lines of the traceback. The three known risk points are the Unsloth/TRL import, the masking helper, and OOM at `MAX_SEQ_LENGTH=2048`. Fixes, in order of preference: lower `MAX_SEQ_LENGTH` to 1536, drop `per_device_train_batch_size` to 1 with `gradient_accumulation_steps=32`, or disable GGUF export and merge locally.

## Cleanup and privacy

- The dataset contains your own words. When the model is safely downloaded, delete `redischarmander/red-chats` (Datasets → ⋮ → Delete) — the adapter does not need it afterward.
- Revoke the Kaggle API token when we are done (Settings → API).
- Nothing from `training/data/` or `cache/kaggle-run/` is committed; both are gitignored or outside the repo.
