"""Pure helpers shared by both detectors: windows, padding, softmax, weighted mean."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np


def split_windows(ids: Sequence[int], width: int) -> list[list[int]]:
    """Non-overlapping windows of ``width`` content tokens; the last, partial window is kept."""
    if width <= 0:
        raise ValueError("window width must be positive")
    return [list(ids[i : i + width]) for i in range(0, len(ids), width)]


def wrap(window: Sequence[int], prefix: Sequence[int], suffix: Sequence[int]) -> list[int]:
    return [*prefix, *window, *suffix]


def pad_batch(rows: Sequence[Sequence[int]], pad_id: int) -> tuple[np.ndarray, np.ndarray]:
    """Right-pad rows to the longest one. Returns ``(input_ids, attention_mask)`` as int64."""
    if not rows:
        raise ValueError("empty batch")
    batch = np.full((len(rows), max(len(r) for r in rows)), pad_id, dtype=np.int64)
    mask = np.zeros_like(batch)
    for k, row in enumerate(rows):
        batch[k, : len(row)] = row
        mask[k, : len(row)] = 1
    return batch, mask


def softmax_rows(logits: np.ndarray) -> np.ndarray:
    logits = np.asarray(logits, dtype=np.float64)
    shifted = np.exp(logits - logits.max(axis=1, keepdims=True))
    return shifted / shifted.sum(axis=1, keepdims=True)


def weighted_mean(values: Sequence[float], weights: Sequence[int]) -> float:
    """``Σ v·w / Σ w``. Example: 100 tokens at 0.2 and 300 tokens at 0.8 give 0.65."""
    if len(values) != len(weights):
        raise ValueError("values and weights differ in length")
    total = sum(weights)
    if total <= 0:
        raise ValueError("total weight must be positive")
    return float(sum(v * w for v, w in zip(values, weights, strict=True)) / total)


def check_probability(value: float) -> float:
    if not np.isfinite(value) or not 0.0 <= value <= 1.0:
        raise ValueError("probability is not finite or out of [0, 1]")
    return float(value)
