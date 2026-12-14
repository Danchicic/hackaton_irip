import { formatFileSize } from "./file-size";

describe("formatFileSize", () => {
  it.each([
    [0, "0 Б"],
    [512, "512 Б"],
    [1024, "1 КБ"],
    [640 * 1024, "640 КБ"],
    [1.2 * 1024 * 1024, "1,2 МБ"],
    [2.4 * 1024 * 1024, "2,4 МБ"],
    [20 * 1024 * 1024, "20 МБ"],
    [1024 * 1024 - 1, "1 МБ"],
  ])("%d bytes → %s", (bytes, expected) => {
    expect(formatFileSize(bytes).replace(/ /g, " ")).toBe(expected);
  });
});
