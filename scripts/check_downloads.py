"""Check that every pinned download answers, without downloading anything (HEAD requests only).

    python scripts\\check_downloads.py            # all of them, prints a table, exit 1 if any fails
    python scripts\\check_downloads.py --json out.json

What it checks:
- every URL the first-run wizard's `red setup` can fetch (Whisper, Piper, Kokoro, wake word, speaker model,
  the language-model GGUFs, llama.cpp, Ollama, SearXNG) plus the installer's own pins (installer\\pins.json);
- that each answers 200 and has a size;
- that the size the settings app promises (`red.app.model_cards` size_gb) is within 20 % of the real one
  (Whisper's model.bin and the Ollama pull of each language model);
- that each Ollama tag the app pulls exists in Ollama's registry (manifest only).
The SHA-256 itself is checked when the file is downloaded (red.downloads); a HEAD cannot see it.
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

TIMEOUT = 30
AGENT = {"User-Agent": "red-download-check"}
TOLERANCE = 0.20


def head(url: str) -> tuple[int, int | None, str]:
    """(status, size in bytes or None, note). A ranged GET of one byte when the server refuses HEAD."""
    for method, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
        req = urllib.request.Request(url, method=method, headers={**AGENT, **extra})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                size = r.headers.get("Content-Length")
                crange = r.headers.get("Content-Range")
                if crange and "/" in crange:
                    size = crange.rsplit("/", 1)[1]
                if method == "GET":
                    r.read(1)
                return r.status, int(size) if size and size.isdigit() else None, ""
        except urllib.error.HTTPError as e:
            if method == "HEAD" and e.code in (403, 405, 501):
                continue
            return e.code, None, str(e.reason)
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            return 0, None, str(e)
    return 0, None, "no answer"


def collect() -> list[dict]:
    """Every (label, url, promised GB or None) the code can download."""
    from red import audio, listener, llm, llm_models, searxng, stt_models, tts, tts_kokoro, voice_match
    items: list[dict] = []

    def add(label: str, url: str, promised_gb: float | None = None, group: str = "") -> None:
        items.append({"label": label, "url": url, "promised_gb": promised_gb, "group": group})

    def files(label: str, pinned: audio.PinnedFiles, promised_gb: float | None = None) -> None:
        for asset in pinned.files:
            add(f"{label}: {asset.filename}", pinned.base_url + asset.filename,
                promised_gb if asset.filename == "model.bin" else None, label if promised_gb else "")

    from red.app import model_cards
    ears = {spec["id"]: spec["size_gb"] for spec in model_cards.EARS_MODELS}
    for name, pinned in stt_models.WHISPER_MODELS.items():
        files(f"whisper {name}", pinned, ears.get(name))
    for name, pinned in tts.PIPER_VOICES.items():
        files(f"piper {name}", pinned)
    files("kokoro", tts_kokoro.KOKORO_FILES)
    files("speaker model", voice_match.MODEL)
    files("wake features", listener.FEATURE_MODELS)
    for name, asset in listener.WAKEWORDS.items():
        add(f"wake word {name}", listener._OWW + asset.filename)

    for name, spec in llm_models.MODELS.items():              # the llama-server fallback; Ollama is the default
        for asset in spec.files:
            add(f"gguf {name}: {asset.filename}", spec.url(asset.filename))
    add("ollama", f"https://github.com/ollama/ollama/releases/download/{llm_models.OLLAMA_VERSION}/"
                  f"{llm_models.OLLAMA_ZIP.filename}")
    for kind, assets in llm_models.LLAMA_SERVER_ASSETS.items():
        for asset in assets:
            add(f"llama.cpp {kind}: {asset.filename}", llm_models._LLAMA_GH + asset.filename)
    add("searxng", searxng.ARCHIVE_URL)
    pins = json.loads((ROOT / "installer" / "pins.json").read_text(encoding="utf-8"))
    for key, pin in pins.items():
        if isinstance(pin, dict) and str(pin.get("url", "")).startswith("https://"):
            add(f"installer pin {key}", pin["url"])
    return items


def ollama_tags() -> list[tuple[str, str, float | None]]:
    """(tag, manifest URL, the GB the settings app promises) for every Ollama tag the app pulls."""
    from red import llm_models
    from red.app import model_cards
    promised = {spec["id"]: spec["size_gb"] for spec in model_cards.BRAINS}
    out = []
    for name, spec in llm_models.MODELS.items():
        model, _, tag = spec.ollama_tag.partition(":")
        out.append((spec.ollama_tag, f"https://registry.ollama.ai/v2/library/{model}/manifests/{tag}", promised.get(name)))
    return out


def manifest_size(url: str) -> tuple[int, int | None, str]:
    req = urllib.request.Request(url, headers={**AGENT, "Accept": "application/vnd.docker.distribution.manifest.v2+json"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read())
        return 200, sum(layer.get("size", 0) for layer in data.get("layers", [])), ""
    except urllib.error.HTTPError as e:
        return e.code, None, str(e.reason)
    except (urllib.error.URLError, OSError, ValueError, TimeoutError) as e:
        return 0, None, str(e)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--json", help="also write the results to this file")
    args = parser.parse_args()
    items = collect()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for item, (status, size, note) in zip(items, pool.map(lambda i: head(i["url"]), items)):
            item.update(status=status, size=size, note=note)
    tags = ollama_tags()
    with ThreadPoolExecutor(max_workers=4) as pool:
        for (tag, url, gb), (status, size, note) in zip(tags, pool.map(lambda t: manifest_size(t[1]), tags)):
            items.append({"label": f"ollama tag {tag}", "url": url, "promised_gb": gb, "group": f"ollama {tag}",
                          "status": status, "size": size, "note": note})

    problems = 0
    for item in items:
        flag = "ok"
        if item["status"] not in (200, 206):
            flag, problems = f"FAIL {item['status']} {item['note']}", problems + 1
        elif item["size"] is None:
            flag = "ok (no size)"
        mb = f"{item['size'] / 1e6:9.1f} MB" if item["size"] else "         ? MB"
        print(f"{flag:14} {mb}  {item['label']}")
    print()
    for item in items:
        gb, size = item.get("promised_gb"), item.get("size")
        if gb and size:
            off = abs(size / 1e9 - gb) / gb
            verdict = "ok" if off <= TOLERANCE else "SIZE OFF"
            problems += verdict != "ok"
            print(f"{verdict:9} promised {gb:.1f} GB, real {size / 1e9:.2f} GB  ({item['group'] or item['label']})")
    if args.json:
        Path(args.json).write_text(json.dumps(items, indent=2), encoding="utf-8")
    print(f"\n{len(items)} urls, {problems} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
