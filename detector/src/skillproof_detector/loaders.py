"""Build the real detectors from a verified snapshot directory and run the startup self-test.

torch/transformers are imported only by the code model and onnxruntime only by the text model, so each
process loads just the runtime it needs.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from skillproof_detector.code_detector import CodeDetector, CodeFile
from skillproof_detector.errors import ModelCheckError
from skillproof_detector.pinned import CODE_MODEL, CODE_NUM_LABELS, TEXT_MODEL
from skillproof_detector.text_detector import InferenceSpec, TextDetector

_GENERIC_LABEL = re.compile(r"LABEL_\d+")


@dataclass(frozen=True, slots=True)
class CodeLimits:
    max_input_tokens: int  # incl. the two special tokens
    cls_id: int
    sep_id: int
    pad_id: int


def check_code_config(config: Mapping[str, Any]) -> CodeLimits:
    """Validate the pinned RoBERTa config and derive the window limit from it.

    RoBERTa position ids start at ``pad_token_id + 1``, so with ``max_position_embeddings = 514`` and
    ``pad_token_id = 1`` the model accepts ``514 - 2 = 512`` tokens including ``<s>`` and ``</s>``.
    """
    if config.get("model_type") != "roberta" or config.get("architectures") != ["RobertaForSequenceClassification"]:
        raise ModelCheckError("code model is not RobertaForSequenceClassification")
    id2label = config.get("id2label")
    num_labels = len(id2label) if id2label else config.get("num_labels", CODE_NUM_LABELS)
    if num_labels != CODE_NUM_LABELS:
        raise ModelCheckError(f"code model must have {CODE_NUM_LABELS} labels, got {num_labels}")
    if id2label:
        # The card defines 0 = human, 1 = machine. Generic LABEL_i names carry no meaning; any other
        # naming must agree with the card.
        names = {int(k): str(v).lower() for k, v in id2label.items()}
        generic = all(_GENERIC_LABEL.fullmatch(id2label[k]) for k in id2label)
        if not generic and not (
            "human" in names.get(0, "") and ("machine" in names.get(1, "") or "ai" in names.get(1, ""))
        ):
            raise ModelCheckError("code model labels disagree with the model card (0 = human, 1 = machine)")
    try:
        pad_id = int(config["pad_token_id"])
        max_input = int(config["max_position_embeddings"]) - (pad_id + 1)
        cls_id, sep_id = int(config["bos_token_id"]), int(config["eos_token_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ModelCheckError("code model config lacks token ids or position limit") from exc
    if max_input <= 2:
        raise ModelCheckError("code model position limit is too small")
    return CodeLimits(max_input_tokens=max_input, cls_id=cls_id, sep_id=sep_id, pad_id=pad_id)


def check_code_tokenizer(limits: CodeLimits, *, model_max_length: int, cls_id: int, sep_id: int, pad_id: int) -> None:
    if model_max_length != limits.max_input_tokens:
        raise ModelCheckError(f"tokenizer model_max_length {model_max_length} != model limit {limits.max_input_tokens}")
    if (cls_id, sep_id, pad_id) != (limits.cls_id, limits.sep_id, limits.pad_id):
        raise ModelCheckError("tokenizer special token ids disagree with the model config")


CODE_SELF_TEST = [CodeFile(path="self_test.py", language="python", content="def add(a, b):\n    return a + b\n")]
TEXT_SELF_TEST = "Проверка запуска: модель оценивает короткий русский текст."


class TorchClassifier:
    def __init__(self, model: Any) -> None:
        self._model = model

    def __call__(self, input_ids: np.ndarray, attention_mask: np.ndarray) -> np.ndarray:
        import torch

        with torch.inference_mode():
            out = self._model(input_ids=torch.from_numpy(input_ids), attention_mask=torch.from_numpy(attention_mask))
        return out.logits.float().numpy()


def load_code_detector(directory: Path, *, num_threads: int, batch_size: int) -> CodeDetector:
    import torch
    from transformers import AutoTokenizer, RobertaForSequenceClassification
    from transformers.utils import logging as hf_logging

    hf_logging.set_verbosity_error()  # e.g. "sequence longer than 512": we window explicitly
    torch.set_num_threads(num_threads)

    config = json.loads((directory / "config.json").read_text(encoding="utf-8"))
    limits = check_code_config(config)

    tokenizer = AutoTokenizer.from_pretrained(directory, local_files_only=True)
    if not getattr(tokenizer, "is_fast", False):
        raise ModelCheckError("code tokenizer did not load from tokenizer.json")
    check_code_tokenizer(
        limits,
        model_max_length=int(tokenizer.model_max_length),
        cls_id=int(tokenizer.cls_token_id),
        sep_id=int(tokenizer.sep_token_id),
        pad_id=int(tokenizer.pad_token_id),
    )

    model = RobertaForSequenceClassification.from_pretrained(directory, local_files_only=True, dtype=torch.float32)
    model.eval()
    embeddings = model.roberta.embeddings
    if embeddings.position_embeddings.num_embeddings - (embeddings.padding_idx + 1) != limits.max_input_tokens:
        raise ModelCheckError("loaded position embeddings disagree with the config limit")
    if model.classifier.out_proj.out_features != CODE_NUM_LABELS:
        raise ModelCheckError("code classifier output is not 2-dimensional")

    def encode(content: str) -> list[int]:
        return tokenizer(content, add_special_tokens=False, truncation=False)["input_ids"]

    return CodeDetector(
        encode,
        TorchClassifier(model),
        cls_id=limits.cls_id,
        sep_id=limits.sep_id,
        pad_id=limits.pad_id,
        max_input_tokens=limits.max_input_tokens,
        batch_size=batch_size,
    )


class OnnxClassifier:
    def __init__(self, session: Any, output: str) -> None:
        self._session = session
        self._output = output
        self._run_options: Any = None

    def __call__(self, input_ids: np.ndarray, attention_mask: np.ndarray) -> np.ndarray:
        import onnxruntime as ort

        self._run_options = ort.RunOptions()
        try:
            return self._session.run(
                [self._output], {"input_ids": input_ids, "attention_mask": attention_mask}, self._run_options
            )[0]
        finally:
            self._run_options = None

    def interrupt(self) -> None:
        options = self._run_options
        if options is not None:
            options.terminate = True


def load_text_detector(directory: Path, *, num_threads: int) -> TextDetector:
    os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
    import onnxruntime as ort
    from tokenizers import Tokenizer

    spec = InferenceSpec.from_dict(json.loads((directory / "inference.json").read_text(encoding="utf-8")))
    for name in (spec.file, spec.tokenizer):
        if name not in TEXT_MODEL.files:
            raise ModelCheckError(f"inference.json references an unpinned file: {name}")

    options = ort.SessionOptions()
    options.intra_op_num_threads = num_threads
    options.inter_op_num_threads = 1
    # An 8190-token window needs ~0.9 GB of activations; without the arena it is returned after each request
    # instead of staying reserved for the life of the process.
    options.enable_cpu_mem_arena = False
    session = ort.InferenceSession(str(directory / spec.file), sess_options=options, providers=["CPUExecutionProvider"])
    if {i.name for i in session.get_inputs()} != set(spec.inputs):
        raise ModelCheckError("ONNX inputs differ from inference.json")
    outputs = {o.name: o for o in session.get_outputs()}
    if spec.output not in outputs or outputs[spec.output].shape[-1] != len(spec.labels):
        raise ModelCheckError("ONNX output differs from inference.json")

    tokenizer = Tokenizer.from_file(str(directory / spec.tokenizer))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    specials = {spec.cls_id: "[CLS]", spec.sep_id: "[SEP]", spec.pad_id: "[PAD]"}
    for token_id, token in specials.items():
        if tokenizer.id_to_token(token_id) != token:
            raise ModelCheckError("special token ids in inference.json disagree with the tokenizer")

    def encode(text: str) -> list[int]:
        return tokenizer.encode(text, add_special_tokens=False).ids

    return TextDetector(spec, encode, OnnxClassifier(session, spec.output))


def self_test(detector: CodeDetector | TextDetector) -> float:
    if isinstance(detector, CodeDetector):
        return detector.detect(CODE_SELF_TEST).probability
    return detector.detect(TEXT_SELF_TEST).probability


def load_detector(kind: str, *, hf_token: str | None, num_threads: int, batch_size: int) -> CodeDetector | TextDetector:
    from skillproof_detector.weights import ensure_weights

    if kind == "code":
        return load_code_detector(ensure_weights(CODE_MODEL, hf_token), num_threads=num_threads, batch_size=batch_size)
    return load_text_detector(ensure_weights(TEXT_MODEL, hf_token), num_threads=num_threads)
