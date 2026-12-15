"""Lab 1 starter: read numbers from the command line and print the result.

Do not change this file. Implement the function in solution.py.
"""

import sys

from solution import sum_positive


def parse_numbers(args: list[str]) -> list[float]:
    numbers = []
    for raw in args:
        try:
            numbers.append(float(raw))
        except ValueError:
            print(f"skip invalid value: {raw}", file=sys.stderr)
    return numbers


def main() -> None:
    numbers = parse_numbers(sys.argv[1:])
    result = sum_positive(numbers)
    print(f"sum of positive numbers: {result}")


if __name__ == "__main__":
    main()
