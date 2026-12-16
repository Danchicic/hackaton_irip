import json
import re

import pytest

from skillproof_detector.errors import EmptyInputError, ModelCheckError
from skillproof_detector.text_detector import InferenceSpec, normalize
from tests.fakes import FIXTURES, TableClassifier, real_inference_spec, text_detector

RAW_SPEC = json.loads((FIXTURES / "text_inference.json").read_text(encoding="utf-8"))


def card_normalize(text: str) -> str:
    """Verbatim from the model card snippet."""
    for rule in RAW_SPEC["normalize"]:
        text = re.sub(rule["pattern"], rule["replacement"], text, flags=re.MULTILINE)
    return text


MARKDOWN = (
    "# Отчёт по лабораторной\n\n"
    "> Цитата «в ёлочках» — с тире…\n"
    "- пункт **жирный** и _курсив_\n"
    "1) [ссылка](https://example.com) и ![рисунок](img.png)\n"
    "```python\nprint('x')\n```\n"
    "| a | b |\n|---|:-:|\n| 1 | 2 |\n"
    "<b>тег</b>​невидимый­перенос\n"
    "-----\n"
    "Ёж snake_case __init__\t\r\n"
)


def test_normalize_matches_card_snippet():
    spec = real_inference_spec()
    assert normalize(MARKDOWN, spec.normalize) == card_normalize(MARKDOWN)
    out = normalize(MARKDOWN, spec.normalize).strip()
    assert "#" not in out and "**" not in out and "```" not in out and "|" not in out
    assert "Отчет по лабораторной" in out
    assert '"в елочках" - с тире...' in out
    assert "ссылка и рисунок" in out
    assert "Еж snake_case init" in out
    assert "  " not in out


def test_spec_values_from_pinned_inference_json():
    spec = real_inference_spec()
    assert spec.width == 8190
    assert spec.ai_index == 1
    assert (spec.cls_id, spec.sep_id, spec.pad_id) == (50281, 50282, 50283)
    assert spec.max_windows == 1
    assert spec.max_chars == 1572864


def test_short_text_single_window_wrapped():
    clf = TableClassifier({12: 0.3, 13: 0.9})
    result = text_detector(clf).detect("ab abc ab")
    assert result.probability == pytest.approx(0.3)  # first content token decides in the fake
    assert (result.tokens_total, result.tokens_used, result.windows) == (3, 3, 1)
    assert result.truncated is False and result.truncation_reason is None
    ((ids, mask),) = clf.batches
    assert ids.tolist() == [[50281, 12, 13, 12, 50282]]
    assert mask.tolist() == [[1, 1, 1, 1, 1]]


def test_long_text_uses_head_window_and_reports_max_windows():
    clf = TableClassifier({11: 0.25})
    result = text_detector(clf, read_length=10).detect("x " * 20)  # width 8 -> 3 chunks, 1 used
    assert (result.tokens_total, result.tokens_used, result.windows) == (20, 8, 1)
    assert result.truncated and result.truncation_reason == "max_windows"
    # 8 of 20 tokens were read: the model processed 40 % of the text, not all of it.
    assert (result.chars_in, result.chars_used) == (40, 16)


def test_multiple_windows_are_padded_and_averaged():
    clf = TableClassifier({11: 0.2, 12: 0.6})
    result = text_detector(clf, read_length=6, max_windows=3).detect("x x x x ab ab")  # width 4: [x x x x] [ab ab]
    assert result.windows == 2
    assert result.probability == pytest.approx((0.2 + 0.6) / 2)  # arithmetic mean, not token-weighted
    ((ids, mask),) = clf.batches
    assert ids.tolist()[1] == [50281, 12, 12, 50282, 50283, 50283]
    assert mask.tolist()[1] == [1, 1, 1, 1, 0, 0]


def test_max_chars_cut_before_normalisation():
    clf = TableClassifier({11: 0.5})
    result = text_detector(clf, max_chars=5).detect("x x x x x x")
    assert result.chars_in == 11 and result.chars_used == 5
    assert result.tokens_total == 3
    assert result.truncation_reason == "max_chars"


def test_empty_after_normalisation_is_rejected():
    clf = TableClassifier({})
    with pytest.raises(EmptyInputError):
        text_detector(clf).detect("```\n---\n​  \n> ")
    assert clf.batches == []


def test_ai_label_index_comes_from_labels():
    clf = TableClassifier({11: 0.8}, positive_index=0)
    result = text_detector(clf, labels=["ai", "human"]).detect("x")
    assert result.probability == pytest.approx(0.8)


@pytest.mark.parametrize(
    "override",
    [
        {"labels": ["human", "machine"]},
        {"weights": "int8"},
        {"format": "torch"},
        {"inputs": ["input_ids"]},
        {"read_length": 2},
        {"max_windows": 0},
        {"normalize": [{"pattern": "("}]},
    ],
)
def test_bad_inference_json_rejected(override):
    raw = dict(RAW_SPEC, **override)
    with pytest.raises(ModelCheckError):
        InferenceSpec.from_dict(raw)
