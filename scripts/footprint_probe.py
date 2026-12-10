"""Find where the model runner's memory goes (docs/archive/plan-v1.md A2c step 2): one runner flag at a time.

    python scripts\\footprint_probe.py                  # every variant, one after the other
    python scripts\\footprint_probe.py --only mmap,text # some of them

Runs Ollama's own llama-server.exe (the same binary and flags Ollama starts) directly, one variant
at a time, so each flag can be changed alone. Only while the hidden Red is stopped: its Ollama is
gone then, so this never runs next to a second one. For each variant: the runner's commit, RAM in
use and VRAM after 4 turns of a ~5,600-token cached prompt, the prompt re-read time per turn (the
one call's 0.2 s) and the decode speed (~30 tokens/s on the GPU). Results go to
RED_HOME\\cache\\footprint\\<date-time>\\probe.json and probe.md.
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from red import footprint  # noqa: E402

HOME = Path(os.environ.get("RED_HOME") or r"D:\Perch")
OLLAMA = HOME / "bin" / "ollama" / "v0.40.11" / "lib" / "ollama"
BLOBS = HOME / "models" / "ollama" / "blobs"
MODEL = BLOBS / "sha256-a9d0a3e1d8c91732a3812becd31f8d4a8ff57414903f226306069f0437e2ac50"     # qwen3.5:4b-q4_K_M
MMPROJ = BLOBS / "sha256-e56a899b1540860385465756dd308c84417410b94dbc1c380adffd20a921ca60"
PORT = 18555

# What Ollama 0.40.11 starts for qwen3.5:4b-q4_K_M with num_ctx 8192 (the runner's command line, 2026-11-14)
OLLAMA_FLAGS = ["--model", str(MODEL), "--no-webui", "--offline", "-c", "8192", "-np", "1", "--no-jinja",
                "--chat-template", "chatml", "--mmproj", str(MMPROJ), "--load-mode", "none",
                "--flash-attn", "auto", "-b", "1024", "-ub", "1024", "--context-shift", "--keep", "4",
                "--log-verbosity", "4"]


def _swap(flags: list[str], name: str, value: str | None) -> list[str]:
    """flags with `name`'s value replaced (None: the flag and its value removed)."""
    out, i = [], 0
    while i < len(flags):
        if flags[i] == name:
            if value is not None:
                out += [name, value]
            i += 2
            continue
        out.append(flags[i])
        i += 1
    if value is not None and name not in flags:
        out += [name, value]
    return out


def variants() -> dict[str, list[str]]:
    base = OLLAMA_FLAGS
    mmap = _swap(base, "--load-mode", "mmap")
    text = _swap(mmap, "--mmproj", None)
    b512 = _swap(_swap(text, "-b", "512"), "-ub", "512")
    kv8 = _swap(_swap(b512, "--cache-type-k", "q8_0"), "--cache-type-v", "q8_0")
    return {
        "ollama": base,                                   # what runs today
        "mmap": mmap,                                     # memory-mapped weights
        "text": text,                                     # + no vision projector
        "b512": b512,                                     # + batch 512
        "kv8": kv8,                                       # + q8_0 KV cache
        "text_only": _swap(base, "--mmproj", None),       # no projector alone, weights not mapped
        "b512_only": _swap(_swap(base, "-b", "512"), "-ub", "512"),
        # round 2: the candidate (no projector, batch 512, weights not mapped) and the RAM caches
        "pick": (pick := _swap(_swap(_swap(base, "--mmproj", None), "-b", "512"), "-ub", "512")),
        "pick_cram0": _swap(pick, "--cache-ram", "0"),
        "pick_ub256": _swap(pick, "-ub", "256"),
        "pick_cp4": _swap(pick, "--ctx-checkpoints", "4"),
        "pick_cram0_cp4": _swap(_swap(pick, "--cache-ram", "0"), "--ctx-checkpoints", "4"),
    }


def system_prompt() -> str:
    text = (ROOT / "docs" / "architecture.md").read_text(encoding="utf-8")
    return ("You are Milo, a companion on the user's PC. Reply in one or two short sentences.\n\n"
            + text[:21000])


def chatml(system: str, turns: list[tuple[str, str]], user: str) -> str:
    out = f"<|im_start|>system\n{system}<|im_end|>\n"
    for u, a in turns:
        out += f"<|im_start|>user\n{u}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n{a}<|im_end|>\n"
    return out + f"<|im_start|>user\n{user}<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


USERS = ["What are you up to?", "Tell me one thing you like about this PC.",
         "Can you say that again but shorter?", "Okay, what's two plus two?"]


def _post(path: str, body: dict, timeout: float = 300) -> dict:
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def _healthy(timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=3) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001 - still loading
            pass
        time.sleep(0.5)
    return False


def run_variant(name: str, flags: list[str], out_dir: Path) -> dict:
    env = dict(os.environ, PATH=f"{OLLAMA / 'cuda_v13'};{OLLAMA};{os.environ.get('PATH', '')}",
               GGML_BACKEND_PATH=str(OLLAMA / "cuda_v13" / "ggml-cuda.dll"))
    log = (out_dir / f"{name}.log").open("w", encoding="utf-8")
    cmd = [str(OLLAMA / "llama-server.exe"), "--host", "127.0.0.1", "--port", str(PORT)] + flags
    t0 = time.perf_counter()
    proc = subprocess.Popen(cmd, env=env, stdout=log, stderr=subprocess.STDOUT, cwd=str(OLLAMA),
                            creationflags=footprint.CREATE_NO_WINDOW)
    row: dict = {"name": name, "flags": " ".join(f for f in flags if not f.startswith(str(BLOBS)))}
    try:
        if not _healthy(240):
            row["error"] = "never became healthy"
            return row
        row["load_s"] = round(time.perf_counter() - t0, 1)
        system, turns, reads = system_prompt(), [], []
        for i, user in enumerate(USERS):
            r = _post("/completion", {"prompt": chatml(system, turns, user), "n_predict": 40, "temperature": 0,
                                      "cache_prompt": True, "stop": ["<|im_end|>"]})
            t = r.get("timings") or {}
            reads.append({"prompt_n": t.get("prompt_n"), "prompt_ms": round(t.get("prompt_ms") or 0, 1),
                          "decode_tps": round(t.get("predicted_per_second") or 0, 1)})
            turns.append((user, (r.get("content") or "").strip()))
        row["turns"] = reads
        row["cold_read_s"] = round(reads[0]["prompt_ms"] / 1000, 2)
        row["reread_s"] = round(statistics.median(x["prompt_ms"] for x in reads[1:]) / 1000, 3)
        row["decode_tps"] = round(statistics.median(x["decode_tps"] for x in reads), 1)
        time.sleep(2)
        p = footprint.fill(footprint.Proc(proc.pid, 0, "llama-server.exe"))
        gpu = footprint.gpu_memory_by_pid().get(proc.pid, (0, 0))
        row.update(commit_gb=round(p.commit / footprint.GB, 2), ram_gb=round(p.ram / footprint.GB, 2),
                   vram_gb=round(gpu[0] / footprint.GB, 2), shared_gpu_gb=round(gpu[1] / footprint.GB, 2))
        free, _, used, limit = footprint.system_memory()
        row.update(pc_free_gb=round(free / footprint.GB, 2), pc_commit_gb=round(used / footprint.GB, 2))
        # another prompt (the memory learner, a tool) replaces the cached one twice, then the conversation goes on
        other = "You pull facts about the user out of a chat. Answer in JSON.\n\n" + system[3000:15000]
        for u in ("I like lofi beats.", "My sister is called Mia."):
            _post("/completion", {"prompt": chatml(other, [], u), "n_predict": 20, "temperature": 0,
                                  "cache_prompt": True})
        r = _post("/completion", {"prompt": chatml(system, turns, "And what's three plus three?"), "n_predict": 20,
                                  "temperature": 0, "cache_prompt": True, "stop": ["<|im_end|>"]})
        t = r.get("timings") or {}
        row["back_read_s"] = round((t.get("prompt_ms") or 0) / 1000, 2)      # the first turn after the switch
        row["back_prompt_n"] = t.get("prompt_n")
        time.sleep(2)
        p = footprint.fill(footprint.Proc(proc.pid, 0, "llama-server.exe"))
        row["commit_after_switch_gb"] = round(p.commit / footprint.GB, 2)
        row["ram_after_switch_gb"] = round(p.ram / footprint.GB, 2)
        return row
    except Exception as e:  # noqa: BLE001 - one broken variant must not stop the rest
        row["error"] = f"{type(e).__name__}: {e}"
        return row
    finally:
        proc.terminate()
        try:
            proc.wait(20)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()
        time.sleep(3)


def render(rows: list[dict]) -> str:
    lines = ["| variant | commit | RAM in use | VRAM | GPU mem in RAM | load | cold read | re-read | decode "
             "| after a prompt switch: commit, RAM, first read |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if "error" in r:
            lines.append(f"| {r['name']} | {r['error']} ||||||||| ")
            continue
        lines.append(f"| {r['name']} | {r['commit_gb']} GB | {r['ram_gb']} GB | {r['vram_gb']} GB | "
                     f"{r['shared_gpu_gb']} GB | {r['load_s']} s | {r['cold_read_s']} s | {r['reread_s']} s | "
                     f"{r['decode_tps']} tok/s | {r.get('commit_after_switch_gb', '?')} GB, "
                     f"{r.get('ram_after_switch_gb', '?')} GB, {r.get('back_read_s', '?')} s |")
    return "\n".join(lines) + "\n"


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--only", default="", help="comma-separated variant names")
    args = p.parse_args()
    running = {p.exe.lower() for p in footprint.snapshot()}
    red = [pid for pid, role in footprint.roots_from(HOME).items() if role == "Red"]
    if red or {"ollama.exe", "llama-server.exe"} & running:
        print("Red or an Ollama is running: stop it first (python -m red stop), so no second runner starts.")
        return 1
    all_v = variants()
    names = [n for n in args.only.split(",") if n] or list(all_v)
    out_dir = HOME / "cache" / "footprint" / datetime.now().strftime("%Y-%m-%d-%H%M%S")
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for n in names:
        print(f"{n}...", flush=True)
        rows.append(run_variant(n, all_v[n], out_dir))
        print("  " + json.dumps({k: v for k, v in rows[-1].items() if k not in {"turns", "flags"}}), flush=True)
    (out_dir / "probe.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    (out_dir / "probe.md").write_text(render(rows), encoding="utf-8")
    print(render(rows))
    print(f"Saved in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
