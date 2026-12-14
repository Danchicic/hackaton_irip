import { formatCount, pluralize, WORDS } from "./plural";

describe("pluralize", () => {
  it.each([
    [1, "1 студент"],
    [2, "2 студента"],
    [4, "4 студента"],
    [5, "5 студентов"],
    [11, "11 студентов"],
    [12, "12 студентов"],
    [21, "21 студент"],
    [22, "22 студента"],
    [24, "24 студента"],
    [25, "25 студентов"],
    [111, "111 студентов"],
    [0, "0 студентов"],
  ])("%i → %s", (n, expected) => {
    expect(formatCount(n, WORDS.student)).toBe(expected);
  });

  it("works for other words from the mockup", () => {
    expect(formatCount(4, WORDS.work)).toBe("4 работы");
    expect(formatCount(6, WORDS.item)).toBe("6 пунктов");
    expect(formatCount(14, WORDS.page)).toBe("14 страниц");
    expect(pluralize(1, WORDS.day)).toBe("день");
  });
});
