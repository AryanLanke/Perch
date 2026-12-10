"""The Whisper models Red can use and the settings that go with each."""

from __future__ import annotations

from red.audio import PinnedFiles
from red.audio import hf_url
from red.llm import Asset


DEVICE_CHOICES = ("auto", "cuda", "cpu")


WHISPER_MODELS: dict[str, PinnedFiles] = {
    "small": PinnedFiles(
        hf_url("Systran/faster-whisper-small", "536b0662742c02347bc0e980a01041f333bce120"),
        (
            Asset("config.json", "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828"),
            Asset("model.bin", "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671"),
            Asset("tokenizer.json", "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab"),
            Asset("vocabulary.txt", "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913"),
        ),
    ),
    # Small English-only models, used by the "Hey Red" wake word detector.
    "tiny.en": PinnedFiles(
        hf_url("Systran/faster-whisper-tiny.en", "0d3d19a32d3338f10357c0889762bd8d64bbdeba"),
        (
            Asset("config.json", "14b1b421a90349bc551b881461426b561a874049cb9e4c4864f2ca384f6a7cc5"),
            Asset("model.bin", "1a5afae06a4db91c975c9a9d78be5cc110ee4ea022ad57d55492e4550e936b2a"),
            Asset("tokenizer.json", "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
            Asset("vocabulary.txt", "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
        ),
    ),
    # For PCs with an 8 GB+ GPU, where it runs on the GPU next to the model.
    "small.en": PinnedFiles(
        hf_url("Systran/faster-whisper-small.en", "d1d751a5f8271d482d14ca55d9e2deeebbae577f"),
        (
            Asset("config.json", "666a9605530ac1f61fa8177f3702b4dacec9966749e42610839fcc32661d5fae"),
            Asset("model.bin", "62b2a45b05ee59acb4a5341b33ee35e041395d378d418a18acfe4c9e768ee37a"),
            Asset("tokenizer.json", "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
            Asset("vocabulary.txt", "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
        ),
    ),
    "base.en": PinnedFiles(
        hf_url("Systran/faster-whisper-base.en", "3d3d5dee26484f91867d81cb899cfcf72b96be6c"),
        (
            Asset("config.json", "f3bc3821e9fc76a27bae538e11ae5b677dcdd352b4600429ce7951d398569aeb"),
            Asset("model.bin", "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef"),
            Asset("tokenizer.json", "929c5252409436dce1b38a75d1abbcb5e132d170d8e324e4e04ed915fa2d22df"),
            Asset("vocabulary.txt", "ff77588746d3a2595d32ab5b69ffd7b95ce2441ac57533cb66fc3eb575a115cf"),
        ),
    ),
    # The accurate ones (A2e: base.en misheard the user most of the time). MIT, CTranslate2 float16
    # weights, run as int8 on the GPU (GPU_COMPUTE_TYPE): about half the VRAM. Both read
    # preprocessor_config.json for their 128 mel bins.
    "large-v3-turbo": PinnedFiles(
        hf_url("deepdml/faster-whisper-large-v3-turbo-ct2", "4df90f75321148c3a29a9e2351b7ddf8f5b115a8"),
        (
            Asset("config.json", "b0253ea6c0d3bea6b1e19e91a02acfd3b53f4467362efcb5a3e6b16c9b3a9b7e"),
            Asset("model.bin", "e76620f83d5f5b69efd3d87e3dc180c1bd21df9fbebacfd4335e5e1efcc018da"),
            Asset("preprocessor_config.json", "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
            Asset("tokenizer.json", "297b13372ac43916285644fb9687add3cc62ee2a1adb60da3dc25cc94c1871fd"),
            Asset("vocabulary.json", "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
        ),
    ),
    "distil-large-v3": PinnedFiles(
        hf_url("Systran/faster-distil-whisper-large-v3", "c3058b475261292e64a0412df1d2681c06260fab"),
        (
            Asset("config.json", "90c55f775cc4e0bb17293d0bf12f96557a486f20dea886fabd8e6075a3588b21"),
            Asset("model.bin", "b79368e19b6623813609431a6e5ee309a71506701ebc49fd7820e692dec7c5f5"),
            Asset("preprocessor_config.json", "7ccc62c6f2765af1f3b46c00c9b5894426835a05021c8b9c01eecb6dfb542711"),
            Asset("tokenizer.json", "6d8cbd7cd0d8d5815e478dac67b85a26bbe77c1f5e0c6d76d1ce2abc0e5f21ca"),
            Asset("vocabulary.json", "c69260f2ab26d659b7c398f9a2b2b48ed0df16c3b47d7326782fd9cba71690c1"),
        ),
    ),
}


COMPUTE_TYPE = {"cuda": "float16", "cpu": "int8"}


# Per model on the GPU, where float16 would hold twice the VRAM for the same words.
GPU_COMPUTE_TYPE = {"large-v3-turbo": "int8_float16", "distil-large-v3": "int8_float16"}


# Measured on the user's own voice (A2e, scripts/voice_bench.py, D:\Perch\cache\voice-bench\a2e-*.jsonl):
# - the large-v3 family loops with the short encoder window ("Herod. Herod. Herod.", 343% word errors
#   on "Hey Red"), so it always reads the full 30 s (0.26 s a sentence on the RTX 4050 all the same);
# - beam 5 costs nothing there and heard the most; base.en and tiny.en stay greedy (beam 5 was worse on
#   the user's talk);
# - on the CPU it takes 1.9 s a sentence, so when the GPU can't run it Red hears with small.en instead.
FULL_WINDOW_MODELS = frozenset({"large-v3-turbo", "distil-large-v3"})


DEFAULT_BEAM = {"large-v3-turbo": 5, "distil-large-v3": 5, "small.en": 5, "small": 5}


CPU_FALLBACK = {"large-v3-turbo": "small.en", "distil-large-v3": "small.en"}


WORDS_MAX_SECONDS = 30.0      # Transcriber.hear gives hypotheses and word probabilities up to one window


WORD_PROBABILITIES = False    # hear() measures each word too: no better than the scores alone (A2e), +115 ms on a CPU
