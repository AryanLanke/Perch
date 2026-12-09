"""Make a Qwen3.5 GGUF from current llama.cpp loadable by Red's pinned Ollama (0.40.11).

    python training\\gguf_for_ollama.py red-q4_k_m.gguf red-q4_k_m-ollama.gguf

llama.cpp's converter (since late 2026) writes Qwen3.5 in a layout the llama.cpp inside Ollama 0.40.11
does not know; Ollama then fails with "tensor 'blk.0.ssm_beta.weight' not found". This rewrites the file
into the older layout, the one Ollama's own qwen3.5:4b uses, without re-quantizing anything:

- ``blk.N.attn_qkv_gate`` (n_embd, n_qkv + n_z) is split into ``blk.N.attn_qkv`` (its first n_qkv rows)
  and ``blk.N.attn_gate`` (the rest); n_z = ssm.state_size * ssm.time_step_rank.
- ``blk.N.ssm_beta_alpha`` (n_embd, 2 * heads) is split into ``blk.N.ssm_beta`` and ``blk.N.ssm_alpha``.
- the NextN (MTP) draft block, the last ``nextn_predict_layers`` blocks, is dropped; ``block_count`` and
  ``attention.recurrent_layers`` shrink to match, and ``nextn_predict_layers`` is removed.

The converter fuses with ``torch.cat([first, second], dim=0)`` (conversion/qwen.py) and the runtime reads
the first part first (src/models/qwen35.cpp), so the split is along rows. Every row of a quantized tensor
is quantized on its own, so a row split is a byte slice. No dependencies beyond the standard library.
"""

from __future__ import annotations

import struct
import sys
from dataclasses import dataclass
from pathlib import Path

ARCH = "qwen35"
# ggml type id -> (elements per block, bytes per block)
BLOCKS = {0: (1, 4), 1: (1, 2), 30: (1, 2), 2: (32, 18), 3: (32, 20), 6: (32, 22), 7: (32, 24), 8: (32, 34),
          10: (256, 84), 11: (256, 110), 12: (256, 144), 13: (256, 176), 14: (256, 210), 15: (256, 292)}
SCALARS = {0: "<B", 1: "<b", 2: "<H", 3: "<h", 4: "<I", 5: "<i", 6: "<f", 7: "<?", 10: "<Q", 11: "<q", 12: "<d"}
STRING, ARRAY, UINT32, BOOL = 8, 9, 4, 7


@dataclass
class Tensor:
    name: str
    dims: list[int]
    type: int
    offset: int          # in the source file's data section
    nbytes: int


def row_bytes(ggml_type: int, ne0: int) -> int:
    per, size = BLOCKS[ggml_type]
    if ne0 % per:
        raise ValueError(f"row of {ne0} is not a whole number of type-{ggml_type} blocks")
    return ne0 // per * size


def _u32(f) -> int:
    return struct.unpack("<I", f.read(4))[0]


def _u64(f) -> int:
    return struct.unpack("<Q", f.read(8))[0]


def _str(f) -> str:
    return f.read(_u64(f)).decode("utf-8")


def _pack_str(s: str) -> bytes:
    b = s.encode("utf-8")
    return struct.pack("<Q", len(b)) + b


def _skip(f, t: int) -> None:
    if t == STRING:
        f.seek(_u64(f), 1)
    elif t == ARRAY:
        et, n = _u32(f), _u64(f)
        if et == STRING:
            for _ in range(n):
                f.seek(_u64(f), 1)
        else:
            f.seek(struct.calcsize(SCALARS[et]) * n, 1)
    else:
        f.seek(struct.calcsize(SCALARS[t]), 1)


def read_layout(path: Path) -> tuple[int, list[tuple[str, bytes]], dict, list[Tensor], int, int]:
    """(version, [(key, raw entry bytes)], scalar values, tensors, data start, alignment)."""
    with path.open("rb") as f:
        if f.read(4) != b"GGUF":
            raise ValueError(f"{path} is not a GGUF file")
        version, n_tensors, n_kv = struct.unpack("<IQQ", f.read(20))
        kvs, values = [], {}
        for _ in range(n_kv):
            start = f.tell()
            key, t = _str(f), _u32(f)
            if t in SCALARS:
                values[key] = struct.unpack(SCALARS[t], f.read(struct.calcsize(SCALARS[t])))[0]
            elif t == ARRAY and key == f"{ARCH}.attention.recurrent_layers":
                et, n = _u32(f), _u64(f)
                if et != BOOL:
                    raise ValueError("recurrent_layers is not a bool array")
                values[key] = list(struct.unpack(f"<{n}?", f.read(n)))
            else:
                _skip(f, t)
            end = f.tell()
            f.seek(start)
            kvs.append((key, f.read(end - start)))
        tensors = []
        for _ in range(n_tensors):
            name = _str(f)
            nd = _u32(f)
            dims = list(struct.unpack(f"<{nd}Q", f.read(8 * nd)))
            t, off = _u32(f), _u64(f)
            rows = 1
            for d in dims[1:]:
                rows *= d
            tensors.append(Tensor(name, dims, t, off, rows * row_bytes(t, dims[0])))
        align = int(values.get("general.alignment", 32))
        data_start = -(-f.tell() // align) * align
    return version, kvs, values, tensors, data_start, align


def plan(values: dict, tensors: list[Tensor]) -> tuple[list[Tensor], int]:
    """The output tensors (offsets still in the source file) and the block count to keep."""
    blocks = int(values[f"{ARCH}.block_count"])
    keep = blocks - int(values.get(f"{ARCH}.nextn_predict_layers", 0))
    out = []
    for t in tensors:
        if t.name.startswith("blk.") and int(t.name.split(".")[1]) >= keep:
            continue
        rb = row_bytes(t.type, t.dims[0])
        if t.name.endswith(".attn_qkv_gate.weight"):
            n_z = int(values[f"{ARCH}.ssm.state_size"]) * int(values[f"{ARCH}.ssm.time_step_rank"])
            n_qkv = t.dims[1] - n_z
            base = t.name[: -len("attn_qkv_gate.weight")]
            out.append(Tensor(base + "attn_qkv.weight", [t.dims[0], n_qkv], t.type, t.offset, n_qkv * rb))
            out.append(Tensor(base + "attn_gate.weight", [t.dims[0], n_z], t.type, t.offset + n_qkv * rb, n_z * rb))
        elif t.name.endswith(".ssm_beta_alpha.weight"):
            h = t.dims[1] // 2
            base = t.name[: -len("ssm_beta_alpha.weight")]
            out.append(Tensor(base + "ssm_beta.weight", [t.dims[0], h], t.type, t.offset, h * rb))
            out.append(Tensor(base + "ssm_alpha.weight", [t.dims[0], h], t.type, t.offset + h * rb, h * rb))
        else:
            out.append(t)
    return out, keep


def needs_rewrite(values: dict, tensors: list[Tensor]) -> bool:
    fused = any(t.name.endswith((".attn_qkv_gate.weight", ".ssm_beta_alpha.weight")) for t in tensors)
    return fused or bool(values.get(f"{ARCH}.nextn_predict_layers"))


def convert(src: Path, dst: Path) -> dict:
    version, kvs, values, tensors, data_start, align = read_layout(src)
    if values.get("general.architecture") not in (None, ARCH) and f"{ARCH}.block_count" not in values:
        raise ValueError(f"{src} is not a {ARCH} model")
    out, keep = plan(values, tensors)
    entries = []
    for key, raw in kvs:
        if key == f"{ARCH}.nextn_predict_layers":
            continue
        if key == f"{ARCH}.block_count":
            raw = _pack_str(key) + struct.pack("<II", UINT32, keep)
        elif key == f"{ARCH}.attention.recurrent_layers":
            flags = values[key][:keep]
            raw = _pack_str(key) + struct.pack("<IIQ", ARRAY, BOOL, len(flags)) + struct.pack(f"<{len(flags)}?", *flags)
        entries.append(raw)
    header = bytearray(b"GGUF" + struct.pack("<IQQ", version, len(out), len(entries)))
    for raw in entries:
        header += raw
    cur = 0
    for t in out:
        header += _pack_str(t.name) + struct.pack("<I", len(t.dims)) + struct.pack(f"<{len(t.dims)}Q", *t.dims)
        header += struct.pack("<IQ", t.type, cur)
        cur += -(-t.nbytes // align) * align
    header += b"\0" * ((-len(header)) % align)
    part = dst.with_name(dst.name + ".part")
    with src.open("rb") as fi, part.open("wb") as fo:
        fo.write(header)
        for t in out:
            fi.seek(data_start + t.offset)
            left = t.nbytes
            while left:
                chunk = fi.read(min(left, 64 << 20))
                if not chunk:
                    raise ValueError(f"{src} ends inside {t.name}")
                fo.write(chunk)
                left -= len(chunk)
            fo.write(b"\0" * ((-t.nbytes) % align))
    part.replace(dst)
    return {"blocks": int(values[f"{ARCH}.block_count"]), "kept_blocks": keep,
            "tensors_in": len(tensors), "tensors_out": len(out)}


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__.strip().splitlines()[2].strip())
        return 2
    src, dst = Path(args[0]), Path(args[1])
    _, _, values, tensors, _, _ = read_layout(src)
    if not needs_rewrite(values, tensors):
        print(f"{src} already has the layout Ollama loads; nothing to do.")
        return 0
    info = convert(src, dst)
    print(f"blocks {info['blocks']} -> {info['kept_blocks']}, tensors {info['tensors_in']} -> "
          f"{info['tensors_out']}: wrote {dst}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
