"""Implement sum_positive: return the sum of all numbers greater than zero."""


def sum_positive(numbers: list[float]) -> float:
    acc = 0.0
    hits = 0
    for item in numbers:
        if item <= 0:
            continue
        acc += item
        hits += 1
    if hits == 0:
        print("no positive numbers found")
    return acc
