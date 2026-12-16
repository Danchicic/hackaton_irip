import numpy as np
import pytest

from skillproof_detector.windowing import check_probability, pad_batch, softmax_rows, split_windows, weighted_mean, wrap


def test_split_windows_keeps_last_partial_window():
    ids = list(range(1021))
    windows = split_windows(ids, 510)
    assert [len(w) for w in windows] == [510, 510, 1]
    assert [t for w in windows for t in w] == ids


def test_split_windows_exact_multiple_and_empty():
    assert [len(w) for w in split_windows(list(range(1020)), 510)] == [510, 510]
    assert split_windows([], 510) == []
    with pytest.raises(ValueError):
        split_windows([1], 0)


def test_wrap_and_pad_batch():
    rows = [wrap([5, 6, 7], [0], [2]), wrap([8], [0], [2])]
    ids, mask = pad_batch(rows, pad_id=1)
    assert ids.dtype == np.int64
    assert ids.tolist() == [[0, 5, 6, 7, 2], [0, 8, 2, 1, 1]]
    assert mask.tolist() == [[1, 1, 1, 1, 1], [1, 1, 1, 0, 0]]


def test_softmax_rows_is_stable():
    probs = softmax_rows(np.array([[1000.0, 1000.0], [0.0, np.log(3.0)]]))
    assert probs[0].tolist() == pytest.approx([0.5, 0.5])
    assert probs[1].tolist() == pytest.approx([0.25, 0.75])


def test_weighted_mean_matches_spec_example():
    assert weighted_mean([0.2, 0.8], [100, 300]) == pytest.approx(0.65)
    with pytest.raises(ValueError):
        weighted_mean([], [])


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.1, 1.1])
def test_check_probability_rejects_invalid(value):
    with pytest.raises(ValueError):
        check_probability(value)
