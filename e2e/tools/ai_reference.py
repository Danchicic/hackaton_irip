# /// script
# requires-python = ">=3.12,<3.13"
# dependencies = [
#   "numpy<3",
#   "onnxruntime==1.22.1",
#   "tokenizers>=0.21,<1",
#   "transformers>=4.57,<5",
#   "torch>=2.6,<3",
#   "huggingface_hub>=0.34,<1",
# ]
# ///
"""Independent reference calculation of the AI-generation probability (spec 04, check Д3).

Does not import any SkillProof code. Reads the prepared input the application stored for an attempt
(the body of GET /api/teacher/submissions/{id}/ai-detection/input, or its bare `payload`:
{"kind": "code", "files": [{"path", "language", "content"}]} or {"kind": "text", "text": "..."})
and computes the probability from the pinned weights exactly as the model cards describe:

- code: azherali/CodeGenDetect-CodeBert. Each file → tokens without special tokens → non-overlapping windows of
  510 tokens (512 positions minus <s> and </s>), last partial window included → each window alone (no batching,
  no padding) through RobertaForSequenceClassification in eval mode → softmax → P(class 1). The total is the
  token-weighted mean over all windows of all files (SkillProof aggregation rule).
- text: toiletsandpaper/russian-ai-text-detector-modernbert, FP32 ONNX, the «Как пользоваться» snippet verbatim.

Usage:  uv run e2e/tools/ai_reference.py input.json [more.json ...]   → one JSON line per input
"""

import json
import os
import re
import sys

os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")

import numpy as np  # noqa: E402

CODE_MODEL = "azherali/CodeGenDetect-CodeBert"
CODE_REVISION = "39c26a681546318f8c6b035ab7442f3aa4dfb363"
TEXT_MODEL = "toiletsandpaper/russian-ai-text-detector-modernbert"
TEXT_REVISION = "00141fe7ab18291ef0c4ab75bc00c0797e590a8b"


def round_half_up(probability: float) -> int:
    return int(np.floor(probability * 100 + 0.5))


class CodeReference:
    def __init__(self) -> None:
        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(CODE_MODEL, revision=CODE_REVISION)
        self.model = AutoModelForSequenceClassification.from_pretrained(CODE_MODEL, revision=CODE_REVISION)
        self.model.eval()
        assert self.model.config.num_labels == 2
        self.width = self.model.config.max_position_embeddings - 2 - 2  # roberta offset 2, then <s> and </s>
        assert self.width == 510, self.width

    def window_probability(self, ids: list[int]) -> float:
        tokens = [self.tokenizer.cls_token_id, *ids, self.tokenizer.sep_token_id]
        with self.torch.no_grad():
            logits = self.model(input_ids=self.torch.tensor([tokens])).logits[0].double().numpy()
        exp = np.exp(logits - logits.max())
        return float(exp[1] / exp.sum())

    def run(self, files: list[dict]) -> dict:
        weighted, total, windows, per_file = 0.0, 0, 0, []
        for item in files:
            ids = self.tokenizer(item["content"], add_special_tokens=False)["input_ids"]
            file_weighted, file_total = 0.0, 0
            for start in range(0, len(ids), self.width):
                chunk = ids[start : start + self.width]
                p = self.window_probability(chunk)
                file_weighted += p * len(chunk)
                file_total += len(chunk)
                windows += 1
            weighted += file_weighted
            total += file_total
            per_file.append({"path": item["path"], "tokens": file_total,
                             "probability": file_weighted / file_total if file_total else None})
        probability = weighted / total if total else None
        return {"kind": "code", "probability": probability, "tokens": total, "windows": windows, "files": per_file,
                "percent": round_half_up(probability) if probability is not None else None}


class TextReference:
    def __init__(self) -> None:
        import onnxruntime as ort
        from huggingface_hub import snapshot_download
        from tokenizers import Tokenizer

        files = ["inference.json", "model.onnx*", "tokenizer.json"]
        path = snapshot_download(TEXT_MODEL, revision=TEXT_REVISION, allow_patterns=files)
        with open(f"{path}/inference.json", encoding="utf-8") as fh:
            self.spec = json.load(fh)
        self.session = ort.InferenceSession(f"{path}/{self.spec['file']}", providers=["CPUExecutionProvider"])
        self.tokenizer = Tokenizer.from_file(f"{path}/{self.spec['tokenizer']}")
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()

    def run(self, text: str) -> dict:
        spec = self.spec
        text = text[: spec["max_chars"]]
        for rule in spec["normalize"]:
            text = re.sub(rule["pattern"], rule["replacement"], text, flags=re.MULTILINE)
        ids = self.tokenizer.encode(text.strip(), add_special_tokens=False).ids
        prefix, suffix = [spec["cls_id"]], [spec["sep_id"]]
        width = spec.get("read_length", spec["max_length"]) - len(prefix) - len(suffix)
        all_windows = [ids[i : i + width] for i in range(0, max(len(ids), 1), width)]
        windows = [[*prefix, *w, *suffix] for w in all_windows[: spec["max_windows"]]]
        batch = np.full((len(windows), max(map(len, windows))), spec["pad_id"], dtype=np.int64)
        mask = np.zeros_like(batch)
        for k, w in enumerate(windows):
            batch[k, : len(w)] = w
            mask[k, : len(w)] = 1
        logits = self.session.run([spec["output"]], {"input_ids": batch, "attention_mask": mask})[0]
        p = np.exp(logits - logits.max(axis=1, keepdims=True))
        probability = float((p[:, spec["labels"].index("ai")] / p.sum(axis=1)).mean())
        return {"kind": "text", "probability": probability, "percent": round_half_up(probability),
                "tokens_total": len(ids), "tokens_used": sum(len(w) - 2 for w in windows), "windows": len(windows),
                "truncated": len(all_windows) > spec["max_windows"]}


def main() -> None:
    code: CodeReference | None = None
    text: TextReference | None = None
    for name in sys.argv[1:]:
        with open(name, encoding="utf-8") as fh:
            data = json.load(fh)
        # Accept the body of GET /api/teacher/submissions/{id}/ai-detection/input as well as a bare payload.
        fingerprint = data.get("fingerprint")
        data = data.get("payload", data)
        if data["kind"] == "code":
            code = code or CodeReference()
            result = code.run(data["files"])
        else:
            text = text or TextReference()
            result = text.run(data["text"])
        print(json.dumps({"input": name, "fingerprint": fingerprint, **result}, ensure_ascii=False))  # noqa: T201


if __name__ == "__main__":
    main()
