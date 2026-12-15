"""Implement sum_positive: return the sum of all numbers greater than zero."""


def sum_positive(numbers: list[float]) -> float:
    total = 0.0
    seen = 0
    for value in numbers:
        if value <= 0:
            continue
        total += value
        seen += 1
    if seen == 0:
        print("no positive numbers found")
    return total
