"""training/gguf_for_ollama.py: a tiny fused Qwen3.5 GGUF made in tmp_path, rewritten, read back."""

import importlib.util
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location("gguf_for_ollama", ROOT / "training" / "gguf_for_ollama.py")
g = importlib.util.module_from_spec(_spec)
sys.modules["gguf_for_ollama"] = g          # its dataclass looks itself up there
_spec.loader.exec_module(g)

F32, Q4_K = 0, 12
ALIGN = 32


def _s(text: str) -> bytes:
    b = text.encode()
    return struct.pack("<Q", len(b)) + b


def write_gguf(path: Path, kv: list[bytes], tensors: list[tuple[str, list[int], int, bytes]]) -> None:
    head = bytearray(b"GGUF" + struct.pack("<IQQ", 3, len(tensors), len(kv)))
    for entry in kv:
        head += entry
    cur, blobs = 0, []
    for name, dims, t, data in tensors:
        head += _s(name) + struct.pack("<I", len(dims)) + struct.pack(f"<{len(dims)}Q", *dims) + struct.pack("<IQ", t, cur)
        blobs.append(data + b"\0" * ((-len(data)) % ALIGN))
        cur += len(blobs[-1])
    head += b"\0" * ((-len(head)) % ALIGN)
    path.write_bytes(bytes(head) + b"".join(blobs))


def u32(key, v):
    return _s(key) + struct.pack("<II", 4, v)


def f32_rows(first: float, rows: int, ne0: int) -> bytes:
    return struct.pack(f"<{rows * ne0}f", *[first + r for r in range(rows) for _ in range(ne0)])


def read_tensor(path: Path, name: str) -> tuple[list[int], list[float]]:
    _, _, _, tensors, start, _ = g.read_layout(path)
    t = next(t for t in tensors if t.name == name)
    with path.open("rb") as f:
        f.seek(start + t.offset)
        data = f.read(t.nbytes)
    return t.dims, list(struct.unpack(f"<{len(data) // 4}f", data))


@pytest.fixture
def fused(tmp_path):
    # 2 real blocks + 1 NextN block; n_z = state_size 1 * time_step_rank 2 = 2 rows of gate
    ne0 = 4
    kv = [_s("general.architecture") + struct.pack("<I", 8) + _s("qwen35"),
          u32("qwen35.block_count", 3), u32("qwen35.nextn_predict_layers", 1),
          u32("qwen35.ssm.state_size", 1), u32("qwen35.ssm.time_step_rank", 2),
          _s("qwen35.attention.recurrent_layers") + struct.pack("<IIQ", 9, 7, 3) + struct.pack("<3?", True, False, False)]
    tensors = [("token_embd.weight", [ne0, 3], F32, f32_rows(100, 3, ne0)),
               ("blk.0.attn_qkv_gate.weight", [ne0, 6], F32, f32_rows(0, 6, ne0)),      # rows 0-3 qkv, 4-5 gate
               ("blk.0.ssm_beta_alpha.weight", [ne0, 4], F32, f32_rows(10, 4, ne0)),    # rows 10,11 beta; 12,13 alpha
               ("blk.1.attn_q.weight", [ne0, 2], F32, f32_rows(20, 2, ne0)),
               ("blk.2.nextn.eh_proj.weight", [ne0, 2], F32, f32_rows(30, 2, ne0)),
               ("blk.2.attn_q.weight", [ne0, 2], F32, f32_rows(40, 2, ne0))]
    path = tmp_path / "fused.gguf"
    write_gguf(path, kv, tensors)
    return path


def test_splits_fused_tensors_by_rows_and_drops_the_nextn_block(fused, tmp_path):
    out = tmp_path / "ollama.gguf"
    info = g.convert(fused, out)
    assert info == {"blocks": 3, "kept_blocks": 2, "tensors_in": 6, "tensors_out": 6}
    _, kvs, values, tensors, _, _ = g.read_layout(out)
    assert [t.name for t in tensors] == ["token_embd.weight", "blk.0.attn_qkv.weight", "blk.0.attn_gate.weight",
                                         "blk.0.ssm_beta.weight", "blk.0.ssm_alpha.weight", "blk.1.attn_q.weight"]
    assert values["qwen35.block_count"] == 2 and "qwen35.nextn_predict_layers" not in values
    assert values["qwen35.attention.recurrent_layers"] == [True, False]
    dims, data = read_tensor(out, "blk.0.attn_qkv.weight")
    assert dims == [4, 4] and data[::4] == [0, 1, 2, 3]
    dims, data = read_tensor(out, "blk.0.attn_gate.weight")
    assert dims == [4, 2] and data[::4] == [4, 5]
    assert read_tensor(out, "blk.0.ssm_beta.weight")[1][::4] == [10, 11]
    assert read_tensor(out, "blk.0.ssm_alpha.weight")[1][::4] == [12, 13]
    assert read_tensor(out, "token_embd.weight")[1][::4] == [100, 101, 102]
    assert read_tensor(out, "blk.1.attn_q.weight")[1][::4] == [20, 21]


def test_a_file_already_in_ollamas_layout_is_left_alone(fused, tmp_path, capsys):
    out = tmp_path / "ollama.gguf"
    g.convert(fused, out)
    again = tmp_path / "again.gguf"
    assert g.main([str(out), str(again)]) == 0
    assert not again.exists() and "nothing to do" in capsys.readouterr().out


def test_quantized_rows_are_whole_blocks():
    assert g.row_bytes(Q4_K, 2560) == 10 * 144
    with pytest.raises(ValueError):
        g.row_bytes(Q4_K, 100)


def test_not_a_gguf(tmp_path):
    bad = tmp_path / "x.gguf"
    bad.write_bytes(b"nope")
    with pytest.raises(ValueError):
        g.read_layout(bad)
