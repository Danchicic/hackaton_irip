"""code-v1: CodeGenDetect-CodeBert over every file, in non-overlapping windows, token-weighted mean.

1. Each file is tokenized without special tokens.
2. Content tokens are split into non-overlapping windows of ``W = max_input_tokens - 2`` (one cls/bos and one
   eos/sep token are added around every window); the last partial window is kept.
3. Windows are run in batches, right-padded with ``pad_id`` and an attention mask, in eval mode without grad.
4. ``p_w`` = softmax over the two logits, probability of class 1 (machine-generated). The argmax label is not used.
5. The result is ``Σ p_w·n_w / Σ n_w`` over all windows of all files, ``n_w`` = content tokens of the window
   (no special tokens, no padding). Per-file probabilities use the same rule within the file.
"""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from skillproof_detector.errors import EmptyInputError, InferenceCancelledError
from skillproof_detector.pinned import CODE_MACHINE_CLASS, CODE_NUM_LABELS
from skillproof_detector.windowing import check_probability, pad_batch, softmax_rows, split_windows, weighted_mean, wrap


class Classifier(Protocol):
    def __call__(self, input_ids: np.ndarray, attention_mask: np.ndarray) -> np.ndarray:
        """Return logits of shape ``(batch, 2)``."""
        ...


@dataclass(frozen=True, slots=True)
class CodeFile:
    path: str
    language: str
    content: str


@dataclass(frozen=True, slots=True)
class CodeFileResult:
    path: str
    language: str
    tokens: int
    windows: int
    probability: float | None


@dataclass(frozen=True, slots=True)
class CodeResult:
    probability: float
    tokens: int
    windows: int
    files: list[CodeFileResult]


@dataclass(frozen=True, slots=True)
class _Window:
    file_index: int
    content: list[int]


class CodeDetector:
    def __init__(
        self,
        encode: Callable[[str], Sequence[int]],
        classify: Classifier,
        *,
        cls_id: int,
        sep_id: int,
        pad_id: int,
        max_input_tokens: int,
        batch_size: int = 8,
    ) -> None:
        if max_input_tokens <= 2:
            raise ValueError("max_input_tokens must leave room for content")
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        self._encode = encode
        self._classify = classify
        self.cls_id = cls_id
        self.sep_id = sep_id
        self.pad_id = pad_id
        self.max_input_tokens = max_input_tokens
        self.width = max_input_tokens - 2
        self.batch_size = batch_size

    def interrupt(self) -> None:
        """Nothing to interrupt mid-batch in torch; the deadline is checked between batches."""

    def detect(self, files: Sequence[CodeFile], cancel: threading.Event | None = None) -> CodeResult:
        windows: list[_Window] = []
        token_counts: list[int] = []
        for index, file in enumerate(files):
            ids = list(self._encode(file.content))
            token_counts.append(len(ids))
            windows.extend(_Window(index, chunk) for chunk in split_windows(ids, self.width))
        if not windows:
            raise EmptyInputError("no code tokens in the submitted files")

        probabilities = self._run(windows, cancel)

        per_file: list[tuple[list[float], list[int]]] = [([], []) for _ in files]
        for window, p in zip(windows, probabilities, strict=True):
            per_file[window.file_index][0].append(p)
            per_file[window.file_index][1].append(len(window.content))

        file_results = [
            CodeFileResult(
                path=file.path,
                language=file.language,
                tokens=token_counts[i],
                windows=len(per_file[i][0]),
                probability=check_probability(weighted_mean(*per_file[i])) if per_file[i][0] else None,
            )
            for i, file in enumerate(files)
        ]
        overall = weighted_mean(probabilities, [len(w.content) for w in windows])
        return CodeResult(
            probability=check_probability(overall),
            tokens=sum(token_counts),
            windows=len(windows),
            files=file_results,
        )

    def _run(self, windows: Sequence[_Window], cancel: threading.Event | None) -> list[float]:
        # Longest first so each batch pads to similar lengths; results go back to the original order.
        order = sorted(range(len(windows)), key=lambda i: len(windows[i].content), reverse=True)
        result: list[float] = [0.0] * len(windows)
        for start in range(0, len(order), self.batch_size):
            if cancel is not None and cancel.is_set():
                raise InferenceCancelledError
            chunk = order[start : start + self.batch_size]
            rows = [wrap(windows[i].content, [self.cls_id], [self.sep_id]) for i in chunk]
            input_ids, attention_mask = pad_batch(rows, self.pad_id)
            logits = np.asarray(self._classify(input_ids, attention_mask))
            if logits.shape != (len(chunk), CODE_NUM_LABELS):
                raise ValueError(f"classifier returned logits of shape {logits.shape}")
            probs = softmax_rows(logits)[:, CODE_MACHINE_CLASS]
            for i, p in zip(chunk, probs, strict=True):
                result[i] = check_probability(float(p))
        return result
