import { formatDuration } from "./format-duration";

describe("formatDuration", () => {
  it.each([
    [300, "< 1 с"],
    [4_000, "4 с"],
    [72_000, "1 мин 12 с"],
    [94_000, "1 мин 34 с"],
    [120_000, "2 мин"],
    [3_780_000, "1 ч 3 мин"],
  ])("%d ms → %s", (ms, expected) => {
    expect(formatDuration(ms)).toBe(expected);
  });
});
