"""Opt-in: ``uv run pytest -m real_weights -s``. Downloads the pinned weights into ``HF_HOME`` (≈640 MB).

The service (HTTP API in-process, real loader) is compared with an independent straightforward computation:
- code: transformers tokenizer + model loaded separately, each window run on its own (no batching, no padding),
  <s>/</s> ids looked up by token string, plain-Python weighted mean;
- text: the model card «Как пользоваться» snippet, copied verbatim.
"""

from __future__ import annotations

import json
import math
import os
import re
import time

import pytest
from fastapi.testclient import TestClient

from skillproof_detector.main import create_app
from skillproof_detector.pinned import CODE_MODEL, TEXT_MODEL
from skillproof_detector.settings import Settings
from skillproof_detector.weights import ensure_weights
from tests.samples import CODE_FILES, TEXT_MARKDOWN, text_long

pytestmark = pytest.mark.real_weights

TOKEN = "real-weights-test-token"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
TOLERANCE = 1e-4  # batched+padded vs single-window float32 inference


def _client(model: str) -> TestClient:
    settings = Settings(model=model, service_token=TOKEN, hf_token=os.environ.get("HF_TOKEN"), timeout_s=900)
    return TestClient(create_app(settings))


def _wait_ready(client: TestClient, timeout: float = 1800) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        body = client.get("/health").json()
        if body["status"] == "ready":
            return
        assert body["status"] in ("loading", "error"), body
        time.sleep(1)
    pytest.fail(f"model did not become ready: {client.get('/health').json()}")


# --- code ---------------------------------------------------------------------------------------------------------


def reference_code(directory, files):
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(directory)
    model = AutoModelForSequenceClassification.from_pretrained(directory).eval()
    width = 512 - 2
    bos, eos = tokenizer.convert_tokens_to_ids("<s>"), tokenizer.convert_tokens_to_ids("</s>")
    per_file, all_p, all_n = [], [], []
    for file in files:
        ids = tokenizer(file["content"], add_special_tokens=False)["input_ids"]
        ps, ns = [], []
        for start in range(0, len(ids), width):
            window = ids[start : start + width]
            full = [bos, *window, eos]
            with torch.no_grad():
                logits = model(input_ids=torch.tensor([full])).logits[0]
            ps.append(torch.softmax(logits.double(), dim=-1)[1].item())
            ns.append(len(window))
        per_file.append((len(ids), len(ps), sum(p * n for p, n in zip(ps, ns, strict=True)) / sum(ns)))
        all_p += ps
        all_n += ns
    return sum(p * n for p, n in zip(all_p, all_n, strict=True)) / sum(all_n), per_file


def test_code_service_matches_reference():
    with _client("code") as client:
        _wait_ready(client)
        responses = [client.post("/v1/detect", json={"kind": "code", "files": [f]}, headers=AUTH) for f in CODE_FILES]
        combined = client.post("/v1/detect", json={"kind": "code", "files": CODE_FILES}, headers=AUTH)

    directory = ensure_weights(CODE_MODEL, os.environ.get("HF_TOKEN"))
    overall, per_file = reference_code(directory, CODE_FILES)
    for file, response, (tokens, windows, p) in zip(CODE_FILES, responses, per_file, strict=True):
        assert response.status_code == 200, response.text
        data = response.json()
        print(
            f"\ncode {file['language']:6} tokens={tokens:5} windows={windows} service={data['probability']:.6f} "
            f"reference={p:.6f}"
        )
        assert (data["tokens"], data["windows"]) == (tokens, windows)
        assert math.isclose(data["probability"], p, abs_tol=TOLERANCE)

    assert per_file[2][1] >= 2, "the C++ sample must span more than one window"
    assert per_file[2][0] % 510 != 0, "the C++ sample must end with a partial window"

    data = combined.json()
    print(
        f"code combined tokens={data['tokens']} windows={data['windows']} service={data['probability']:.6f} "
        f"reference={overall:.6f}"
    )
    assert math.isclose(data["probability"], overall, abs_tol=TOLERANCE)
    assert data["revision"] == CODE_MODEL.revision and data["algorithm_version"] == "code-v1"
    assert [f["windows"] for f in data["files"]] == [w for _, w, _ in per_file]


# --- text ---------------------------------------------------------------------------------------------------------


def card_probability(path: str, text: str) -> float:
    """Verbatim model card snippet (only the snapshot path is passed in instead of downloading again)."""
    os.environ.setdefault("ORT_DISABLE_TELEMETRY", "1")
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    spec = json.load(open(f"{path}/inference.json", encoding="utf-8"))  # noqa: SIM115
    session = ort.InferenceSession(f"{path}/{spec['file']}", providers=["CPUExecutionProvider"])
    tokenizer = Tokenizer.from_file(f"{path}/{spec['tokenizer']}")
    tokenizer.no_truncation()
    tokenizer.no_padding()

    def probability(text: str) -> float:
        text = text[: spec["max_chars"]]
        for rule in spec["normalize"]:
            text = re.sub(rule["pattern"], rule["replacement"], text, flags=re.MULTILINE)
        ids = tokenizer.encode(text.strip(), add_special_tokens=False).ids
        prefix, suffix = [spec["cls_id"]], [spec["sep_id"]]
        width = spec.get("read_length", spec["max_length"]) - len(prefix) - len(suffix)
        windows = [ids[i : i + width] for i in range(0, max(len(ids), 1), width)][: spec["max_windows"]]
        windows = [[*prefix, *w, *suffix] for w in windows]
        batch = np.full((len(windows), max(map(len, windows))), spec["pad_id"], dtype=np.int64)
        mask = np.zeros_like(batch)
        for k, w in enumerate(windows):
            batch[k, : len(w)] = w
            mask[k, : len(w)] = 1
        logits = session.run([spec["output"]], {"input_ids": batch, "attention_mask": mask})[0]
        p = np.exp(logits - logits.max(axis=1, keepdims=True))
        return float((p[:, spec["labels"].index("ai")] / p.sum(axis=1)).mean())

    return probability(text)


def test_text_service_matches_model_card():
    long_text = text_long()
    with _client("text") as client:
        _wait_ready(client)
        short = client.post("/v1/detect", json={"kind": "text", "text": TEXT_MARKDOWN}, headers=AUTH).json()
        long = client.post("/v1/detect", json={"kind": "text", "text": long_text}, headers=AUTH).json()

    path = str(ensure_weights(TEXT_MODEL, os.environ.get("HF_TOKEN")))
    for name, data, text in (("markdown", short, TEXT_MARKDOWN), ("long", long, long_text)):
        expected = card_probability(path, text)
        print(
            f"\ntext {name:8} chars={data['chars_in']} tokens_total={data['tokens_total']} "
            f"tokens_used={data['tokens_used']} truncation={data['truncation_reason']} "
            f"service={data['probability']:.6f} card={expected:.6f}"
        )
        assert math.isclose(data["probability"], expected, abs_tol=1e-6)

    assert short["truncated"] is False and short["tokens_used"] == short["tokens_total"]
    assert long["tokens_total"] > 8192
    assert long["tokens_used"] == 8190 and long["windows"] == 1
    assert long["truncated"] is True and long["truncation_reason"] == "max_windows"
