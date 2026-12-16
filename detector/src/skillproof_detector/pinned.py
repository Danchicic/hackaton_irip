"""Pinned models: repository, full commit revision and sha256 of every file the service reads.

LFS sha256 values come from
``https://huggingface.co/api/models/<id>/revision/<rev>?blobs=true`` (``siblings[].lfs.sha256``).
Small non-LFS files have no sha256 in that API; their sha256 was computed from the files at the same
revision after checking that their git blob ids match ``siblings[].blobId``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ModelKind = Literal["code", "text"]


@dataclass(frozen=True, slots=True)
class PinnedModel:
    kind: ModelKind
    model_id: str
    revision: str
    algorithm_version: str
    files: dict[str, str]  # file name -> sha256

    @property
    def allow_patterns(self) -> list[str]:
        return sorted(self.files)


CODE_MODEL = PinnedModel(
    kind="code",
    model_id="azherali/CodeGenDetect-CodeBert",
    revision="39c26a681546318f8c6b035ab7442f3aa4dfb363",
    algorithm_version="code-v1",
    files={
        "config.json": "87b6e61e149e4f81fe2a1bb0c09144c909ad721a5a63ca9d2b9944acc1f8200b",
        "model.safetensors": "ed15077e9a526337ed873523a4f86b23d8538a90b76412d94a6e45cb7fca887c",
        "tokenizer.json": "1f33749d010b4d63908e5c174c341622cb45039dd73a139dcd95bd74cc7e304b",
        "tokenizer_config.json": "288b4077af1ffb3beead6d96fccfc93beb2df9b689cbb038c4eb329165efc43a",
        "special_tokens_map.json": "f23c8e6099631c233c16d9bf8dab198f610826cdd1b358f270f6d55c1863e857",
        "vocab.json": "ed19656ea1707df69134c4af35c8ceda2cc9860bf2c3495026153a133670ab5e",
        "merges.txt": "1ce1664773c50f3e0cc8842619a93edc4624525b728b188a9e0be33b7726adc5",
    },
)

TEXT_MODEL = PinnedModel(
    kind="text",
    model_id="toiletsandpaper/russian-ai-text-detector-modernbert",
    revision="00141fe7ab18291ef0c4ab75bc00c0797e590a8b",
    algorithm_version="text-v1",
    files={
        "inference.json": "2322f77b0ba98dc5b637be8dfd3f9f8fe88fc5739b22b4014f002502553bda61",
        "model.onnx": "7cdbb41854bba7b29bf6912c8059ca2fd9da707968a306fa3fea3496b3999be3",
        "tokenizer.json": "c166ae391d765915521dce27bf940cc9c7bff5050260f652f9327a7df1b9cd56",
    },
)

# Model card: label 0 = human-written code, label 1 = machine-generated code.
CODE_MACHINE_CLASS = 1
CODE_NUM_LABELS = 2

PINNED: dict[ModelKind, PinnedModel] = {"code": CODE_MODEL, "text": TEXT_MODEL}
