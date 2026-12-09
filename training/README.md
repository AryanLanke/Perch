# Training Red's voice, for free

Everything here uses free tiers and open-source tools only: **Kaggle's free GPU**, **Unsloth** and **TRL**
(Apache-2.0), **llama.cpp** (MIT) and, if you want a backup copy, a **private Hugging Face repo** (free).
No Colab Pro, no RunPod, no API keys that cost money.

## Is Qwen3.5 licensed for this? Yes.

`Qwen/Qwen3.5-4B` is **Apache-2.0** (the licence file in the model repo is the Apache 2.0 text, and the model
card says `license: apache-2.0`). That means you may fine-tune it, merge the adapter, quantize it and
redistribute the result, provided you keep the licence and attribution notices. The base model Red already
runs (`qwen3.5:4b`) is the same licence, so nothing changes for shipping Red with the model downloaded at
run time.

## What Kaggle gives you (free tier, 2026)

| Limit | Value |
|---|---|
| GPUs | T4 x2, 16 GB each |
| GPU time | ~30 hours a week, reset Saturday 00:00 UTC |
| Session | 12 hours, then the kernel stops |
| Disk | 20 GB in `/kaggle/working` |
| Internet | on/off per notebook (on for `pip install`) |

Use **one** T4. A 4B bf16 LoRA needs about 10 GB, so the second card adds nothing to a single training job.
Kaggle's P100 was retired in September 2026; T4 is the free card now. Unsloth advises **against QLoRA for
Qwen3.5** (the quantized base drifts), and bf16 fits, so do not enable 4-bit. T4 has no bf16 hardware, so the
notebook trains in fp16.

## The path

1. **Measure the base model first.** On your PC:

   ```
   python -m red score --persona
   python scripts\persona_eval.py --port <the hidden Red's Ollama port> --suite all
   python scripts\chat_eval.py --port <the same port>
   ```

   Write the numbers down. A fine-tune is only worth shipping if these improve.

2. **Export your own conversations** (they stay local until you upload them):

   ```
   python scripts\export_chats.py --home %RED_HOME% --out training\data\red-chats.jsonl
   ```

   It reads `logs/commands.jsonl` and `cache/sim/*/results.jsonl`, drops stock assistant lines and
   duplicates, and attaches Red's real system prompt (rules + companion persona) to every turn.
   `training\data\` is gitignored. **Read the file**: it is your own words.

3. **Upload it as a private Kaggle dataset.** Kaggle -> Datasets -> New Dataset -> upload
   `red-chats.jsonl`, name it `red-chats`, visibility **Private**. Never public.

4. **Run `training/kaggle/red-lora.ipynb`.** Create a Kaggle notebook, enable the GPU (T4 x2; the notebook
   uses one) and Internet, add the dataset, and Run All. Roughly: install 5 min, train 20–60 min for
   2 epochs on ~800 turns, merge + GGUF ~20 min. Keep the session under 12 hours; checkpoints save every
   50 steps.

5. **Bring the model home.** Download `red-q4_k_m.gguf` from the notebook's Output tab. Red's pinned
   Ollama (0.40.11) can't load current llama.cpp's Qwen3.5 layout as it comes, so rewrite it first
   (splits fused tensors back, nothing is re-quantized), then create the tag:

   ```
   python training\gguf_for_ollama.py red-q4_k_m.gguf red-q4_k_m-ollama.gguf
   ollama create red-qwen -f Modelfile
   ```

   with `Modelfile` containing `FROM ./red-q4_k_m-ollama.gguf`, `RENDERER qwen3.5`, `PARSER qwen3.5`
   and the base tag's parameters (`ollama show --modelfile qwen3.5:4b-q4_K_M`). Set
   `RED_LLM_TAG=red-qwen` in `config\.env` (keep `RED_LLM_MODEL=qwen3.5-4b`: it still turns thinking off
   and takes the screenshots) and restart Red.

6. **Judge it, don't trust it.** Run the same eval commands from step 1 with `--model red-qwen` (`red score`,
   `persona_eval.py`; stop the hidden Red first, or the two models swap on the GPU every call). Keep the stock
   `qwen3.5:4b` tag so switching back is one line. Keep the adapter only if persona_eval and chat_eval both
   improve; delete it otherwise.

## How much data

Today's logs export to about **785 usable turns**. That is enough to see whether the pipeline works, not
enough to change a personality. Aim for **2,000+** turns: keep using Red, write 30 minutes of curated
exchanges yourself (the lines you wish Red had said), and add them in the same format. The best data is
your real chats with the replies you edited to sound right.

Do the free tuning first: `config\personality.txt` (the app's General page) and a handful of hand-written
example exchanges in `CHAT_SYSTEM` shape move realism for zero GPU hours. Fine-tuning is for the last 10%.

## What this is not

- **Not a wake-word model.** `cache\train_hey_red` and `requirements-train.txt` train the "Hey Red"
  classifier, a different thing.
- **Not trainable on the laptop's 4050 (6 GB).** 4B bf16 LoRA needs ~10 GB; QLoRA on Qwen3.5 is the path
  Unsloth warns against. Kaggle's free T4 is the sensible free option; a 2B on the 4050 would fit but is a
  downgrade in quality.
- **Not verified end to end here.** The notebook's code cells parse, and the exporter's tests pass, but no
  GPU was available in this session, so the Unsloth/TRL API names are pinned to the current docs and may
  need a one-line tweak on Kaggle. Read the first error, not the whole traceback.

## Free alternatives

Colab's free T4 is the same class of card (shorter sessions, less quota). Hugging Face's free private repos
hold the adapter for backup. If you ever want a 9B, Kaggle still fits it in bf16 LoRA (~18 GB across both
T4s is not enough; it needs more than the free tier offers), so 4B is the free ceiling.
