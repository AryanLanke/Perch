"""Perch: a local voice and action assistant."""

import os

# Before anything imports numpy: OpenBLAS commits a 32 MiB buffer per thread on import, 0.49 GB on a
# 16-thread Ryzen, in Perch and in the hotkey helper alike (docs/archive/plan-v1.md A2c). Perch's numpy work is a mel bank
# and a few vectors, and the models have their own threads, so one is plenty. The user's value wins.
os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")

__version__ = "0.1.0.dev0"
