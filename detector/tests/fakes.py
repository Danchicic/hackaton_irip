"""Tiny fake tokenizers and classifiers: deterministic, no weights, no network."""

from __future__ import annotations

import json
import math
import threading
from pathlib import Path

import numpy as np

from skillproof_detector.code_detector import CodeDetector
from skillproof_detector.text_detector import InferenceSpec, TextDetector

FIXTURES = Path(__file__).parent / "fixtures"


def word_encode(text: str) -> list[int]:
    """One token per whitespace-separated word; id = 10 + word length (keeps ids clear of specials)."""
    return [10 + len(word) for word in text.split()]


def logit_for(p: float) -> float:
    return math.log(p / (1 - p))


class TableClassifier:
    """Class-1 probability of a row = table[first content token id]; records every batch it receives."""

    def __init__(self, table: dict[int, float], *, positive_index: int = 1, n_classes: int = 2) -> None:
        self.table = table
        self.positive_index = positive_index
        self.n_classes = n_classes
        self.batches: list[tuple[np.ndarray, np.ndarray]] = []
        self.interrupted = False

    def __call__(self, input_ids: np.ndarray, attention_mask: np.ndarray) -> np.ndarray:
        self.batches.append((input_ids.copy(), attention_mask.copy()))
        logits = np.zeros((input_ids.shape[0], self.n_classes), dtype=np.float32)
        for row, ids in enumerate(input_ids):
            p = self.table[int(ids[1])]
            logits[row, self.positive_index] = logit_for(p)
        return logits

    def interrupt(self) -> None:
        self.interrupted = True


class SlowClassifier(TableClassifier):
    def __init__(self, table: dict[int, float], release: threading.Event) -> None:
        super().__init__(table)
        self.release = release

    def __call__(self, input_ids: np.ndarray, attention_mask: np.ndarray) -> np.ndarray:
        self.release.wait(5)
        return super().__call__(input_ids, attention_mask)


def code_detector(classifier, *, max_input_tokens: int = 512, batch_size: int = 4, encode=word_encode) -> CodeDetector:
    return CodeDetector(
        encode, classifier, cls_id=0, sep_id=2, pad_id=1, max_input_tokens=max_input_tokens, batch_size=batch_size
    )


def real_inference_spec(**overrides) -> InferenceSpec:
    raw = json.loads((FIXTURES / "text_inference.json").read_text(encoding="utf-8"))
    raw.update(overrides)
    return InferenceSpec.from_dict(raw)


def text_detector(classifier, **overrides) -> TextDetector:
    return TextDetector(real_inference_spec(**overrides), word_encode, classifier)
