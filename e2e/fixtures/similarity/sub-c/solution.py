"""Implement sum_positive: return the sum of all numbers greater than zero."""


def sum_positive(numbers: list[float]) -> float:
    positives = [x for x in numbers if x > 0]
    return sum(positives, start=0.0)
