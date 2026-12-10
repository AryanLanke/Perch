"""Local LLM backends and clients.

Backends, in the order Perch tries them (RED_LLM_BACKEND=auto):

1. RED_LLM_URL, if set: any OpenAI-compatible server you run yourself.
2. Ollama. If one is already running on 127.0.0.1:11434, Perch uses it.
   Otherwise Perch starts its own pinned, code-signed Ollama build from
   RED_HOME\\bin, keeps models in RED_HOME\\models\\ollama, and stops it on exit.
3. Bundled llama.cpp llama-server. Unsigned, so Windows Smart App Control
   blocks it on PCs where that's turned on.

All downloads are pinned to exact versions and verified by SHA-256.
"""

from __future__ import annotations

import json
import logging
import secrets
import shutil
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Iterator, Protocol

from .config import Settings
from .downloads import download, safe_extract
from .logs import move_aside
from .process import ManagedServer, ServerExited, child_env, free_port, http_ok

from .llm_models import (  # noqa: F401 - still read from here by the tests and other modules
    Asset, LLAMA_CPP_BUILD, LLAMA_SERVER_ASSETS, LLMError, MODELS, ModelSpec, OLLAMA_VERSION, OLLAMA_ZIP, _LLAMA_GH,
    _model_spec
)
from .llm_gpu import (  # noqa: F401 - still read from here by the tests and other modules
    GPU_LIBRARY_FILE, RUNNER_ENV, gpu_library_from_log, learn_gpu_library, ollama_gpu_env, runner_env
)
from .llm_files import (  # noqa: F401 - still read from here by the tests and other modules
    PROJECTOR, TEXT_SUFFIX, _find, detect_gpu, ensure_gguf, ensure_llama_server, manifest_path, text_only_tag
)


log = logging.getLogger(__name__)

SAC_BLOCKED = 0xC0E90002  # STATUS_SYSTEM_INTEGRITY_POLICY_VIOLATION
WARM_TIMEOUT_SECONDS = 90.0       # a model load takes 6-25 s on this PC; longer means stuck
UNLOAD_TIMEOUT_SECONDS = 30.0     # an unload answers at once; the runner ends behind it
RESTART_GAP_SECONDS = 180.0       # OllamaKeeper starts Ollama again at most this often
VISION_KEEP_ALIVE = "1m"          # how long the full (vision) model stays after describe_screen
# Sent with every request to Perch's own Ollama. num_batch 512 (Ollama's -b/-ub 1024): 0.5 GB less committed
# and 0.08 GB less VRAM, the same 0.07 s re-read and 53 tokens/s (footprint_probe.py, 2026-11-14).
# use_mmap: Ollama then leaves out `--load-mode none`, so the weights are mapped from the file instead
# of copied into 0.5 GB of pinned RAM (the runner commits 0.4 GB less, 0.48 GB less locked RAM);
# red/light.py gives the mapped pages back after the load.
OWN_OLLAMA_OPTIONS = {"num_batch": 512, "use_mmap": True}


# --- Clients -----------------------------------------------------------------

DEFAULT_MAX_TOKENS = 256     # a tool call or a few sentences


class LLM(Protocol):
    def complete_json(self, system: str, user: str, schema: dict, temperature: float = 0.0,
                      max_tokens: int | None = None) -> str:
        """Return the model's reply, constrained to the JSON schema.

        Clients whose model can see (vision = True) also take images: a list
        of base64 pictures that go with the user's message.

        Routing uses temperature 0 (the same command, the same tool); chat
        uses a little more, so Perch doesn't sound like a form letter.
        max_tokens (default DEFAULT_MAX_TOKENS) is raised for long answers.
        """
        ...


def complete(llm, system: str, user: str, schema: dict, *, temperature: float = 0.0,
             max_tokens: int | None = None, images: list[str] | None = None) -> str:
    """llm.complete_json with options, for clients (and test fakes) that may not take them."""
    options = {k: v for k, v in (("temperature", temperature), ("max_tokens", max_tokens),
                                 ("images", images))
               if v not in (None, 0.0, [])}
    if not options:
        return llm.complete_json(system, user, schema)
    try:
        return llm.complete_json(system, user, schema, **options)
    except TypeError as e:
        if "unexpected keyword" not in str(e):
            raise
        return llm.complete_json(system, user, schema)


def _post_json(url: str, body: dict, headers: dict | None = None, timeout: float = 120) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise LLMError(f"LLM server error {e.code}: {e.read().decode(errors='replace')[:500]}") from e
    except urllib.error.URLError as e:
        raise LLMError(f"Cannot reach LLM server at {url} ({e.reason})") from e


def _stream_lines(url: str, body: dict, headers: dict | None = None, *, sse: bool = False,
                  timeout: float = 120) -> Iterator[dict]:
    """POST and yield each JSON line of the reply as it arrives (Ollama NDJSON, or SSE)."""
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            for raw in r:
                line = raw.decode("utf-8", errors="replace").strip()
                if sse:
                    if not line.startswith("data:"):
                        continue
                    line = line[5:].strip()
                    if line == "[DONE]":
                        return
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except json.JSONDecodeError:
                    continue
    except urllib.error.HTTPError as e:
        raise LLMError(f"LLM server error {e.code}: {e.read().decode(errors='replace')[:500]}") from e
    except urllib.error.URLError as e:
        raise LLMError(f"Cannot reach LLM server at {url} ({e.reason})") from e
    except (TimeoutError, OSError) as e:
        raise LLMError(f"The LLM server stopped answering ({e})") from e


def is_stall(error: BaseException | None) -> bool:
    """True when a request was taken and never answered (a read or connect timeout).

    A refused connection or an HTTP error is not a stall: the server said something.
    """
    seen: set[int] = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        if isinstance(error, TimeoutError):             # socket.timeout is TimeoutError
            return True
        if isinstance(error, urllib.error.URLError) and isinstance(error.reason, TimeoutError):
            return True
        error = error.__cause__ or error.__context__
    return False


def _messages(system: str, user: str, history: list[dict] | None = None) -> list[dict]:
    """The system prompt, then `history` (earlier {"role", "content"} turns, oldest first), then `user`.

    With history the conversation is sent as real turns, so a server that caches the prompt
    (Ollama) only reads what is new since the last call (red/understand.py).
    """
    turns = [{"role": m["role"], "content": m["content"]} for m in history or ()
             if m.get("role") in ("user", "assistant")]
    return [{"role": "system", "content": system}, *turns, {"role": "user", "content": user}]


class OllamaClient:
    """Ollama's native /api/chat, with the JSON schema passed as `format`."""

    def __init__(self, base_url: str, model: str, keep_alive: str = "5m", *,
                 thinking: bool = False, vision: bool = False, options: dict | None = None,
                 vision_model: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.model, self.keep_alive = model, keep_alive
        self.thinking = thinking          # a model that thinks unless told not to
        self.vision = vision              # it can look at images (describe_screen)
        # The same weights with the vision projector, for a request with images only: `model` is then
        # the text-only entry (text_only_tag), 0.85 GB less VRAM and 1 GB less committed all day.
        self.vision_model = vision_model
        self.options = dict(options or {})   # extra Ollama options, e.g. {"num_gpu": 0}
        # Called with the reason when a request times out (OllamaKeeper starts Ollama again).
        self.on_stall: Callable[[str], object] | None = None
        # How many prompts were sent: Ollama keeps only the last one cached, so red/understand.py
        # can tell when another call (a tool, the memory learner) has replaced its own.
        self.requests = 0

    def _stalled(self, error: BaseException) -> None:
        if self.on_stall is not None and is_stall(error):
            try:
                self.on_stall(str(error) or type(error).__name__)
            except Exception:  # noqa: BLE001 - the caller's own error is the one to report
                log.exception("Ollama stall handler failed")

    def _body(self, system: str, user: str, schema: dict, temperature: float,
              max_tokens: int | None, images: list[str] | None, stream: bool,
              history: list[dict] | None = None) -> dict:
        self.requests += 1
        messages = _messages(system, user, history)
        looks = bool(images and self.vision)
        if looks:
            messages[-1]["images"] = list(images)
        see = looks and bool(self.vision_model)
        body = {
            "model": self.vision_model if see else self.model,
            "messages": messages,
            "format": schema,
            "stream": stream,
            # the full model goes again soon after a look, so it never sits in VRAM next to the text one
            "keep_alive": VISION_KEEP_ALIVE if see else self.keep_alive,
            "options": {"temperature": temperature, "num_predict": max_tokens or DEFAULT_MAX_TOKENS,
                        "num_ctx": 4096, **self.options},
        }
        if self.thinking:
            body["think"] = False         # answer at once; thinking costs seconds
        return body

    def complete_json(self, system: str, user: str, schema: dict, temperature: float = 0.0,
                      max_tokens: int | None = None, images: list[str] | None = None,
                      history: list[dict] | None = None) -> str:
        body = self._body(system, user, schema, temperature, max_tokens, images, stream=False,
                          history=history)
        try:
            data = _post_json(f"{self.base_url}/api/chat", body)
        except Exception as e:
            self._stalled(e)
            raise
        try:
            return data["message"]["content"]
        except (KeyError, TypeError) as e:
            raise LLMError(f"Unexpected Ollama response: {str(data)[:500]}") from e

    def stream_json(self, system: str, user: str, schema: dict, temperature: float = 0.0,
                    max_tokens: int | None = None, images: list[str] | None = None,
                    history: list[dict] | None = None) -> Iterator[str]:
        """The same call as complete_json, yielding the reply as the model writes it.

        Closing the generator early closes the connection, and Ollama stops writing.
        """
        body = self._body(system, user, schema, temperature, max_tokens, images, stream=True,
                          history=history)
        try:
            for msg in _stream_lines(f"{self.base_url}/api/chat", body):
                if "error" in msg:
                    raise LLMError(f"Ollama error: {str(msg['error'])[:300]}")
                piece = (msg.get("message") or {}).get("content") or ""
                if piece:
                    yield piece
                if msg.get("done"):
                    return
        except Exception as e:
            self._stalled(e)
            raise

    def warm(self) -> None:
        """Load the model into memory now, and keep it there for keep_alive.

        Ollama loads a model when it gets a request with no prompt, and
        generates nothing. Loading takes several seconds the first time, so
        doing it ahead keeps the first command fast.

        It loads the model with the same options as every real call (the context
        size above all). Without them Ollama loaded it at 4,096 tokens, and the next
        command, at the router's 8,192, reloaded it and read the whole prompt again:
        that was the 4 to 32 s "route" on 2026-11-13 after the plugins made the
        prompt longer.

        It gives up after WARM_TIMEOUT_SECONDS: a load takes 6 to 25 s here, and a
        server that hasn't answered in 90 s is stuck (OllamaKeeper starts it again).
        """
        try:
            _post_json(f"{self.base_url}/api/generate",
                       {"model": self.model, "keep_alive": self.keep_alive,
                        "options": {"num_ctx": 4096, **self.options}}, timeout=WARM_TIMEOUT_SECONDS)
        except Exception as e:
            self._stalled(e)
            raise

    def unload(self) -> None:
        """Take the model out of memory (and VRAM) now: red/light.py's unload rules.

        `keep_alive: 0` with no prompt only ends the runner; a model that isn't loaded isn't loaded
        first (Ollama answers done_reason "unload" at once). The text-only entry and the full vision
        model share their blobs and one runner, so unloading either frees both (measured 2026-11-15,
        Ollama 0.40.11).
        """
        _post_json(f"{self.base_url}/api/generate", {"model": self.model, "keep_alive": 0},
                   timeout=UNLOAD_TIMEOUT_SECONDS)

    def loaded(self) -> bool | None:
        """Whether Ollama has this model in memory now (/api/ps); None when it doesn't answer."""
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/ps", timeout=5) as r:
                models = json.load(r).get("models") or []
        except (urllib.error.URLError, OSError, ValueError):
            return None
        names = {self.model, self.vision_model}
        return any(m.get("name") in names or m.get("model") in names for m in models)

    def has_model(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.base_url}/api/tags", timeout=10) as r:
                tags = json.load(r)
        except (urllib.error.URLError, OSError) as e:
            raise LLMError(f"Cannot reach Ollama at {self.base_url} ({e})") from e
        return any(m.get("name") == self.model for m in tags.get("models", []))

    def pull(self) -> None:
        """Download the model through Ollama, showing progress."""
        req = urllib.request.Request(
            f"{self.base_url}/api/pull", data=json.dumps({"model": self.model}).encode(),
            headers={"Content-Type": "application/json"})
        last = ""
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                for line in r:
                    msg = json.loads(line)
                    if "error" in msg:
                        raise LLMError(f"Ollama pull failed: {msg['error']}")
                    status = msg.get("status", "")
                    if msg.get("total"):
                        pct = msg.get("completed", 0) * 100 // msg["total"]
                        status = f"{status} {pct}% of {msg['total'] / 1e9:.2f} GB"
                    if status != last:
                        print(f"\r  {self.model}: {status:<60}", end="", file=sys.stderr, flush=True)
                        last = status
        except urllib.error.URLError as e:
            raise LLMError(f"Ollama pull failed ({e})") from e
        print(file=sys.stderr)


class OpenAICompatClient:
    """/v1/chat/completions with JSON-schema output (llama-server, LM Studio, ...)."""

    def __init__(self, base_url: str, model: str, api_key: str | None = None, *,
                 thinking: bool = False):
        self.base_url = base_url.rstrip("/")
        self.model, self.api_key = model, api_key
        self.thinking = thinking
        self.requests = 0                 # prompts sent (see OllamaClient.requests)

    def _body(self, system: str, user: str, schema: dict, temperature: float,
              max_tokens: int | None, stream: bool, history: list[dict] | None = None) -> dict:
        self.requests += 1
        return {
            "model": self.model,
            "messages": _messages(system, user, history),
            "temperature": temperature,
            "max_tokens": max_tokens or DEFAULT_MAX_TOKENS,
            "response_format": {"type": "json_schema",
                                "json_schema": {"name": "route", "strict": True, "schema": schema}},
            # llama-server reads this for Qwen3.5's chat template; others ignore it.
            **({"chat_template_kwargs": {"enable_thinking": False}} if self.thinking else {}),
            **({"stream": True} if stream else {}),
        }

    def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}

    def complete_json(self, system: str, user: str, schema: dict, temperature: float = 0.0,
                      max_tokens: int | None = None, history: list[dict] | None = None) -> str:
        data = _post_json(f"{self.base_url}/chat/completions",
                          self._body(system, user, schema, temperature, max_tokens, False, history),
                          self._headers())
        try:
            return data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"Unexpected LLM response: {str(data)[:500]}") from e

    def stream_json(self, system: str, user: str, schema: dict, temperature: float = 0.0,
                    max_tokens: int | None = None, history: list[dict] | None = None) -> Iterator[str]:
        """Server-sent events ("data: {...}" lines), yielding the reply as it's written."""
        body = self._body(system, user, schema, temperature, max_tokens, True, history)
        for msg in _stream_lines(f"{self.base_url}/chat/completions", body, self._headers(), sse=True):
            try:
                piece = msg["choices"][0].get("delta", {}).get("content") or ""
            except (KeyError, IndexError, TypeError, AttributeError):
                continue
            if piece:
                yield piece


# --- Ollama backend ----------------------------------------------------------

OLLAMA_DEFAULT_URL = "http://127.0.0.1:11434"


def ensure_ollama(settings: Settings) -> Path:
    target = settings.bin_dir / "ollama" / OLLAMA_VERSION
    marker = target / ".installed"
    if not marker.exists():
        url = f"https://github.com/ollama/ollama/releases/download/{OLLAMA_VERSION}/{OLLAMA_ZIP.filename}"
        z = download(url, settings.cache_dir / "downloads" / f"ollama-{OLLAMA_VERSION}.zip",
                     OLLAMA_ZIP.sha256)
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)
        safe_extract(z, target)
        marker.write_text(OLLAMA_VERSION)
        z.unlink(missing_ok=True)
    exe = target / "ollama.exe"
    if not exe.exists():
        raise LLMError(f"ollama.exe not found in {target}")
    return exe


OLLAMA_START_TIMEOUT = 120.0   # a cold boot's GPU discovery has taken up to 48 s


def start_ollama(settings: Settings) -> tuple[str, ManagedServer | None]:
    """Use a running Ollama, or start Perch's own. Returns (base_url, server or None)."""
    if http_ok(f"{OLLAMA_DEFAULT_URL}/api/version"):
        log.info("Using the Ollama already running at %s", OLLAMA_DEFAULT_URL)
        return OLLAMA_DEFAULT_URL, None

    exe = ensure_ollama(settings)
    library_file = settings.cache_dir / GPU_LIBRARY_FILE
    log_path = settings.logs_dir / "ollama.log"
    move_aside(log_path)          # Ollama appends forever; keep one .old copy of a big one
    for attempt in range(2):
        port = free_port()
        base_url = f"http://127.0.0.1:{port}"
        home = settings.cache_dir / "ollama-home"
        home.mkdir(parents=True, exist_ok=True)
        gpu_env = ollama_gpu_env(library_file, exe.parent / "lib" / "ollama")
        env = child_env(
            OLLAMA_HOST=f"127.0.0.1:{port}",
            OLLAMA_MODELS=str(settings.models_dir / "ollama"),
            OLLAMA_KEEP_ALIVE=settings.llm_keep_alive,
            USERPROFILE=str(home),                         # Ollama's ~/.ollama goes to RED_HOME
            CUDA_CACHE_PATH=str(settings.cache_dir / "cuda"),
            **gpu_env,
            **runner_env(),
        )
        server = ManagedServer("ollama", [str(exe), "serve"], f"{base_url}/api/version", log_path, env)
        offset = log_path.stat().st_size if log_path.exists() else 0
        started = time.perf_counter()
        server.start(timeout=OLLAMA_START_TIMEOUT)
        log.info("Startup: Ollama answered in %.1f s (%s)", time.perf_counter() - started,
                 ", ".join(f"{k}={v}" for k, v in gpu_env.items()) or "no GPU settings")
        try:
            with log_path.open("rb") as f:
                f.seek(offset)
                new_text = f.read().decode("utf-8", "replace")
        except OSError:
            break
        pinned = "OLLAMA_LLM_LIBRARY" in gpu_env
        if learn_gpu_library(library_file, new_text, pinned) or attempt:
            break
        # The pinned library found no GPU (a new driver?): start again and let Ollama choose.
        log.warning("Ollama found no GPU with %s; starting it again without the pin.",
                    gpu_env["OLLAMA_LLM_LIBRARY"])
        server.stop()
    return base_url, server


class OllamaKeeper:
    """Starts Perch's own Ollama again when it stops answering.

    On 2026-11-14 Perch's Ollama hung at 03:04: it still answered /api/tags, but no
    chat request reached the model again. Every warm-up waited 300 s and every
    reply 120 s ("Sorry, I lost my train of thought") for five hours, until Perch was
    quit. Now the first timed-out request (a reply, a route or the keep-warm ping)
    calls `stalled()`: the old server is stopped (its Job Object ends the runner
    too), a fresh one starts, the client points at it and the model loads again,
    all on a background thread, at most once every RESTART_GAP_SECONDS.

    Only for the Ollama Perch started. Someone else's Ollama is never restarted.
    It has a `stop()`, so it stands in for the server wherever Perch stops that.
    """

    def __init__(self, settings: Settings, client: OllamaClient, server: ManagedServer, *,
                 start: Callable[[Settings], tuple[str, ManagedServer | None]] | None = None,
                 clock: Callable[[], float] = time.monotonic,
                 min_gap: float = RESTART_GAP_SECONDS):
        self.settings, self.client, self.server = settings, client, server
        self._start = start or start_ollama
        self._clock, self._min_gap = clock, min_gap
        self._lock = threading.Lock()
        self._last: float | None = None
        self._busy = self._stopped = False
        self.restarts = 0
        client.on_stall = self.stalled

    def stalled(self, reason: str) -> threading.Thread | None:
        """Start Ollama again in the background. Returns the thread, or None if not now."""
        with self._lock:
            now = self._clock()
            if self._stopped or self._busy or (
                    self._last is not None and now - self._last < self._min_gap):
                return None
            self._busy, self._last = True, now
        thread = threading.Thread(target=self._restart, args=(reason,), name="red-ollama-restart",
                                  daemon=True)
        thread.start()
        return thread

    def _restart(self, reason: str) -> None:
        began = time.perf_counter()
        try:
            log.warning("Ollama stopped answering (%s): starting it again", reason)
            with self._lock:
                old, self.server = self.server, None
            if old is not None:
                old.stop()
            base_url, server = self._start(self.settings)
            with self._lock:
                if self._stopped:              # Perch is quitting
                    if server is not None:
                        server.stop()
                    return
                self.server = server
            self.client.base_url = base_url.rstrip("/")
            self.restarts += 1
            try:
                self.client.warm()
            except Exception as e:  # noqa: BLE001 - the next command loads it instead
                log.warning("Ollama started again but the model didn't load: %s", e)
            log.info("Ollama is back at %s, %.1f s after the restart began", base_url,
                     time.perf_counter() - began)
        except Exception:  # noqa: BLE001 - try again on the next stall
            log.exception("Couldn't start Ollama again")
        finally:
            with self._lock:
                self._busy = False

    def stop(self) -> None:
        with self._lock:
            self._stopped = True
            server, self.server = self.server, None
        if server is not None:
            server.stop()


def use_local_tag(client: "OllamaClient", tag: str, spec: ModelSpec) -> None:
    """Chat on a local Ollama tag (RED_LLM_TAG, e.g. a fine-tune) instead of the model's own.

    Screenshots still go to the model's own tag when it can see, so describe_screen keeps working; a
    tag Ollama doesn't list is never pulled (it lives only on this PC): Perch stays on the model's own.
    """
    before = client.model, client.vision_model
    client.model = tag if ":" in tag else f"{tag}:latest"     # as Ollama lists it (/api/tags)
    client.vision_model = spec.ollama_tag if spec.vision else None
    if not client.has_model():
        log.warning("Ollama doesn't list RED_LLM_TAG %s; chatting on %s", tag, before[0])
        client.model, client.vision_model = before


def keep_ollama_alive(settings: Settings, client, server):
    """Wrap Perch's own Ollama in an OllamaKeeper; anything else comes back as it was."""
    if server is None or not isinstance(client, OllamaClient):
        return server
    return OllamaKeeper(settings, client, server)


def start_llama_server(settings: Settings) -> tuple[str, str, ManagedServer]:
    """Returns (base_url, api_key, server)."""
    gpu = detect_gpu(settings.llm_gpu)
    exe = ensure_llama_server(settings, gpu)
    model = ensure_gguf(settings, settings.llm_model)
    port, api_key = free_port(), secrets.token_urlsafe(24)
    cmd = [str(exe), "-m", str(model), "--host", "127.0.0.1", "--port", str(port),
           "-ngl", "0" if gpu == "cpu" else "99", "-c", "4096", "--api-key", api_key]
    server = ManagedServer("llama-server", cmd, f"http://127.0.0.1:{port}/health",
                           settings.logs_dir / "llama-server.log")
    try:
        server.start(timeout=180)
    except ServerExited as e:
        if e.code == SAC_BLOCKED:
            raise LLMError(
                "Windows Smart App Control blocked llama-server because it isn't code-signed. "
                "Use the Ollama backend instead (RED_LLM_BACKEND=ollama).") from e
        raise LLMError(str(e)) from e
    return f"http://127.0.0.1:{port}/v1", api_key, server


# --- Entry point -------------------------------------------------------------

def connect(settings: Settings) -> tuple[LLM, ManagedServer | None]:
    """Return a ready client, downloading and starting a backend if needed.

    The caller owns the returned server (if any) and should stop it when done.
    """
    if settings.llm_url:
        return OpenAICompatClient(settings.llm_url, settings.llm_model), None

    errors = []
    if settings.llm_backend in ("auto", "ollama"):
        server = None
        try:
            base_url, server = start_ollama(settings)
            spec = _model_spec(settings.llm_model)
            client = OllamaClient(base_url, spec.ollama_tag, settings.llm_keep_alive,
                                  thinking=spec.thinking, vision=spec.vision,
                                  options=dict(OWN_OLLAMA_OPTIONS) if server is not None else None)
            if not client.has_model():
                client.pull()
            if server is not None and spec.vision:        # Perch's own Ollama: chat without the projector
                text = text_only_tag(settings.models_dir / "ollama", spec.ollama_tag)
                if text != spec.ollama_tag:
                    client.model, client.vision_model = text, spec.ollama_tag
                    if not client.has_model():
                        log.warning("Ollama doesn't list %s; chatting on %s", text, spec.ollama_tag)
                        client.model, client.vision_model = spec.ollama_tag, None
            if settings.llm_tag:
                use_local_tag(client, settings.llm_tag, spec)
            return client, server
        except (LLMError, ServerExited, TimeoutError, OSError) as e:
            if server:
                server.stop()
            if settings.llm_backend == "ollama":
                raise LLMError(f"Ollama backend failed: {e}") from e
            log.warning("Ollama backend failed, trying llama.cpp: %s", e)
            errors.append(f"Ollama: {e}")

    try:
        base_url, api_key, server = start_llama_server(settings)
    except (LLMError, TimeoutError, OSError) as e:
        errors.append(f"llama.cpp: {e}")
        raise LLMError("No LLM backend could start.\n  " + "\n  ".join(errors)) from e
    spec = MODELS.get(settings.llm_model)
    return (OpenAICompatClient(base_url, settings.llm_model, api_key,
                               thinking=bool(spec and spec.thinking)), server)