import threading

import numpy as np
import pytest

from skillproof_detector.code_detector import CodeFile
from skillproof_detector.errors import EmptyInputError, InferenceCancelledError
from tests.fakes import TableClassifier, code_detector


def py(path: str, content: str) -> CodeFile:
    return CodeFile(path=path, language="python", content=content)


def test_weighted_by_content_tokens_across_files():
    # word length 1 -> id 11 (p=0.2), word length 2 -> id 12 (p=0.8)
    clf = TableClassifier({11: 0.2, 12: 0.8})
    result = code_detector(clf).detect([py("a.py", "x " * 100), py("b.py", "ab " * 300)])
    assert result.probability == pytest.approx(0.65)
    assert result.tokens == 400
    assert result.windows == 2
    assert [(f.tokens, f.windows) for f in result.files] == [(100, 1), (300, 1)]
    assert [f.probability for f in result.files] == pytest.approx([0.2, 0.8])


def test_window_width_is_max_input_minus_specials_and_last_window_is_used():
    clf = TableClassifier({11: 0.1, 12: 0.9})
    detector = code_detector(clf, max_input_tokens=512, batch_size=8)
    assert detector.width == 510
    # 510 tokens of id 11, then 510 of id 12, then a 1-token tail of id 12.
    content = "x " * 510 + "ab " * 511
    result = detector.detect([CodeFile("Main.java", "java", content)])
    assert result.windows == 3
    assert result.tokens == 1021
    expected = (510 * 0.1 + 510 * 0.9 + 1 * 0.9) / 1021
    assert result.probability == pytest.approx(expected)

    ((ids, mask),) = clf.batches
    assert ids.shape == (3, 512)
    lengths = mask.sum(axis=1).tolist()
    assert sorted(lengths) == [3, 512, 512]
    for row, n in zip(ids, lengths, strict=True):
        assert row[0] == 0 and row[n - 1] == 2  # <s> ... </s>
        assert (row[n:] == 1).all()  # right padding with <pad>
        assert 0 not in row[1 : n - 1] and 2 not in row[1 : n - 1]


def test_specials_and_padding_do_not_count_as_tokens():
    clf = TableClassifier({11: 0.3, 13: 0.6})
    result = code_detector(clf, max_input_tokens=6).detect([py("a.py", "x x x x x"), py("b.py", "abc")])
    # width 4: a.py -> windows of 4 and 1 tokens (p 0.3), b.py -> 1 token (p 0.6)
    assert result.windows == 3
    assert result.tokens == 6
    assert result.probability == pytest.approx((5 * 0.3 + 1 * 0.6) / 6)


def test_batches_respect_batch_size():
    clf = TableClassifier({11: 0.5})
    code_detector(clf, max_input_tokens=4, batch_size=3).detect([py("a.py", "x " * 14)])  # 7 windows of 2
    assert [b[0].shape[0] for b in clf.batches] == [3, 3, 1]


def test_probability_not_label():
    # every window leans human (p=0.4): the argmax label would be 0 everywhere, the result must be 0.4
    result = code_detector(TableClassifier({11: 0.4})).detect([py("a.py", "x y z")])
    assert result.probability == pytest.approx(0.4)


def test_empty_files_have_no_probability_and_all_empty_is_rejected():
    clf = TableClassifier({11: 0.7})
    result = code_detector(clf).detect([py("empty.py", ""), py("a.py", "x")])
    assert result.files[0].probability is None and result.files[0].windows == 0
    assert result.probability == pytest.approx(0.7)
    with pytest.raises(EmptyInputError):
        code_detector(clf).detect([py("empty.py", "   ")])
    with pytest.raises(EmptyInputError):
        code_detector(clf).detect([])


def test_wrong_logit_shape_is_an_error():
    clf = TableClassifier({11: 0.5}, n_classes=3)
    with pytest.raises(ValueError):
        code_detector(clf).detect([py("a.py", "x")])


def test_cancel_stops_between_batches():
    cancel = threading.Event()
    cancel.set()
    clf = TableClassifier({11: 0.5})
    with pytest.raises(InferenceCancelledError):
        code_detector(clf).detect([py("a.py", "x")], cancel)
    assert clf.batches == []


def test_order_restored_after_length_sorting():
    clf = TableClassifier({11: 0.1, 12: 0.9})
    # short window from first file, long from second: sorting must not swap their probabilities
    result = code_detector(clf, max_input_tokens=12).detect([py("a.py", "x"), py("b.py", "ab " * 10)])
    assert [f.probability for f in result.files] == pytest.approx([0.1, 0.9])
    assert np.isclose(result.probability, (0.1 + 10 * 0.9) / 11)
