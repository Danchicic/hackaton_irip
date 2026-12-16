"""text-v1: the «Как пользоваться» snippet from the russian-ai-text-detector-modernbert model card.

Steps, all parameters from the pinned ``inference.json``:

1. ``text = text[:max_chars]``.
2. Every ``normalize`` rule in order: ``re.sub(pattern, replacement, text, flags=re.MULTILINE)``.
3. ``ids = tokenizer.encode(text.strip(), add_special_tokens=False).ids`` (no truncation, no padding).
4. ``width = read_length - 2``; windows ``ids[i:i+width]`` limited to ``max_windows`` (currently 1: long
   texts are judged by their head), each wrapped in ``cls_id`` ... ``sep_id``.
5. One batch padded with ``pad_id`` plus attention mask, softmax over logits, probability of
   ``labels.index("ai")``, arithmetic mean over windows.

The only intended difference from the snippet: an input with no tokens after normalisation is rejected
(``empty_input``) instead of being scored as an empty ``[cls, sep]`` window.
"""

from __future__ import annotations

import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

import numpy as np

from skillproof_detector.errors import EmptyInputError, InferenceCancelledError, ModelCheckError
from skillproof_detector.windowing import check_probability, pad_batch, softmax_rows, split_windows, wrap

TruncationReason = Literal["max_chars", "max_windows"]


class Classifier(Protocol):
    def __call__(self, input_ids: np.ndarray, attention_mask: np.ndarray) -> np.ndarray: ...

    def interrupt(self) -> None: ...


@dataclass(frozen=True, slots=True)
class NormalizeRule:
    pattern: re.Pattern[str]
    replacement: str


@dataclass(frozen=True, slots=True)
class InferenceSpec:
    file: str
    tokenizer: str
    inputs: list[str]
    output: str
    labels: list[str]
    read_length: int
    max_chars: int
    cls_id: int
    sep_id: int
    pad_id: int
    max_windows: int
    normalize: list[NormalizeRule]

    @property
    def ai_index(self) -> int:
        return self.labels.index("ai")

    @property
    def width(self) -> int:
        return self.read_length - 2

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> InferenceSpec:
        try:
            if raw.get("format") != "onnx" or raw.get("weights") != "fp32":
                raise ModelCheckError("inference.json does not describe the FP32 ONNX model")
            labels = list(raw["labels"])
            if "ai" not in labels or len(labels) != 2:
                raise ModelCheckError("inference.json labels must be two classes including 'ai'")
            inputs = list(raw["inputs"])
            if inputs != ["input_ids", "attention_mask"]:
                raise ModelCheckError("inference.json inputs are not input_ids and attention_mask")
            read_length = int(raw.get("read_length", raw["max_length"]))
            max_windows = int(raw["max_windows"])
            if read_length <= 2 or max_windows < 1 or int(raw["max_chars"]) < 1:
                raise ModelCheckError("inference.json limits are invalid")
            rules = [
                NormalizeRule(re.compile(rule["pattern"], flags=re.MULTILINE), str(rule["replacement"]))
                for rule in raw["normalize"]
            ]
            return cls(
                file=str(raw["file"]),
                tokenizer=str(raw["tokenizer"]),
                inputs=inputs,
                output=str(raw["output"]),
                labels=labels,
                read_length=read_length,
                max_chars=int(raw["max_chars"]),
                cls_id=int(raw["cls_id"]),
                sep_id=int(raw["sep_id"]),
                pad_id=int(raw["pad_id"]),
                max_windows=max_windows,
                normalize=rules,
            )
        except (KeyError, TypeError, ValueError, re.error) as exc:
            raise ModelCheckError(f"inference.json is malformed: {type(exc).__name__}") from exc


@dataclass(frozen=True, slots=True)
class PreparedText:
    chars_in: int
    chars_used: int
    tokens_total: int
    windows: list[list[int]]
    truncation_reason: TruncationReason | None

    @property
    def tokens_used(self) -> int:
        return sum(len(w) for w in self.windows)


@dataclass(frozen=True, slots=True)
class TextResult:
    probability: float
    chars_in: int
    chars_used: int
    tokens_total: int
    tokens_used: int
    windows: int
    truncated: bool
    truncation_reason: TruncationReason | None


def normalize(text: str, rules: Sequence[NormalizeRule]) -> str:
    for rule in rules:
        text = rule.pattern.sub(rule.replacement, text)
    return text


class TextDetector:
    def __init__(self, spec: InferenceSpec, encode: Callable[[str], Sequence[int]], classify: Classifier) -> None:
        self.spec = spec
        self._encode = encode
        self._classify = classify

    def interrupt(self) -> None:
        self._classify.interrupt()

    def prepare(self, text: str) -> PreparedText:
        spec = self.spec
        cut = text[: spec.max_chars]
        ids = list(self._encode(normalize(cut, spec.normalize).strip()))
        chunks = split_windows(ids, spec.width)
        reason: TruncationReason | None = None
        if len(text) > spec.max_chars:
            reason = "max_chars"
        elif len(chunks) > spec.max_windows:
            reason = "max_windows"
        windows = chunks[: spec.max_windows]
        used = sum(len(w) for w in windows)
        # Characters the model actually read: all of the cut text, or (when windows were dropped) the share of
        # it that the used tokens cover. Tokens are the model's unit, so the share is exact in tokens and the
        # character count is its proportional estimate.
        chars_used = len(cut) if used >= len(ids) else len(cut) * used // len(ids)
        return PreparedText(
            chars_in=len(text),
            chars_used=chars_used,
            tokens_total=len(ids),
            windows=windows,
            truncation_reason=reason,
        )

    def detect(self, text: str, cancel: threading.Event | None = None) -> TextResult:
        prepared = self.prepare(text)
        if not prepared.windows:
            raise EmptyInputError("no text tokens left after normalisation")
        if cancel is not None and cancel.is_set():
            raise InferenceCancelledError
        rows = [wrap(w, [self.spec.cls_id], [self.spec.sep_id]) for w in prepared.windows]
        input_ids, attention_mask = pad_batch(rows, self.spec.pad_id)
        logits = np.asarray(self._classify(input_ids, attention_mask))
        if logits.shape != (len(rows), len(self.spec.labels)):
            raise ValueError(f"classifier returned logits of shape {logits.shape}")
        probability = float(softmax_rows(logits)[:, self.spec.ai_index].mean())
        return TextResult(
            probability=check_probability(probability),
            chars_in=prepared.chars_in,
            chars_used=prepared.chars_used,
            tokens_total=prepared.tokens_total,
            tokens_used=prepared.tokens_used,
            windows=len(prepared.windows),
            truncated=prepared.truncation_reason is not None,
            truncation_reason=prepared.truncation_reason,
        )
