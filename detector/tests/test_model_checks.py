import hashlib
import json

import pytest

from skillproof_detector.errors import ModelCheckError
from skillproof_detector.loaders import check_code_config, check_code_tokenizer
from skillproof_detector.pinned import CODE_MODEL, TEXT_MODEL
from skillproof_detector.weights import mismatched_files
from tests.fakes import FIXTURES

CONFIG = json.loads((FIXTURES / "code_config.json").read_text(encoding="utf-8"))


def test_pinned_config_gives_512_inputs_and_510_token_windows():
    limits = check_code_config(CONFIG)
    assert limits.max_input_tokens == 512  # 514 positions - (pad_token_id 1 + 1)
    assert limits.max_input_tokens - 2 == 510
    assert (limits.cls_id, limits.sep_id, limits.pad_id) == (0, 2, 1)


def test_fixtures_are_the_pinned_files():
    assert hashlib.sha256((FIXTURES / "code_config.json").read_bytes()).hexdigest() == CODE_MODEL.files["config.json"]
    inference = (FIXTURES / "text_inference.json").read_bytes()
    assert hashlib.sha256(inference).hexdigest() == TEXT_MODEL.files["inference.json"]


@pytest.mark.parametrize(
    "override",
    [
        {"num_labels": 3},
        {"id2label": {"0": "A", "1": "B", "2": "C"}},
        {"id2label": {"0": "machine", "1": "human"}},
        {"architectures": ["RobertaForMaskedLM"]},
        {"model_type": "bert"},
        {"max_position_embeddings": 3},
    ],
)
def test_bad_code_config_rejected(override):
    with pytest.raises(ModelCheckError):
        check_code_config({**CONFIG, **override})


@pytest.mark.parametrize(
    "id2label", [{"0": "LABEL_0", "1": "LABEL_1"}, {"0": "human", "1": "machine"}, {"0": "Human", "1": "AI"}]
)
def test_label_names_consistent_with_card_accepted(id2label):
    assert check_code_config({**CONFIG, "id2label": id2label}).max_input_tokens == 512


def test_tokenizer_must_agree_with_config():
    limits = check_code_config(CONFIG)
    check_code_tokenizer(limits, model_max_length=512, cls_id=0, sep_id=2, pad_id=1)
    with pytest.raises(ModelCheckError):
        check_code_tokenizer(limits, model_max_length=1024, cls_id=0, sep_id=2, pad_id=1)
    with pytest.raises(ModelCheckError):
        check_code_tokenizer(limits, model_max_length=512, cls_id=0, sep_id=2, pad_id=0)


def test_checksum_verification(tmp_path):
    for name in TEXT_MODEL.files:
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "inference.json").write_bytes((FIXTURES / "text_inference.json").read_bytes())
    assert sorted(mismatched_files(tmp_path, TEXT_MODEL)) == ["model.onnx", "tokenizer.json"]
    (tmp_path / "model.onnx").unlink()
    assert "model.onnx" in mismatched_files(tmp_path, TEXT_MODEL)
