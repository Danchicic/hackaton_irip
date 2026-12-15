import { parseSourceRef } from "./source-ref";

describe("parseSourceRef", () => {
  it("reads path and line range from an evidence ref", () => {
    expect(parseSourceRef("app/server.py:40-52")).toEqual({ path: "app/server.py", start: 40, end: 52 });
    expect(parseSourceRef("./app/server.py:12")).toEqual({ path: "app/server.py", start: 12, end: 12 });
    expect(parseSourceRef("README.md")).toEqual({ path: "README.md", start: null, end: null });
    expect(parseSourceRef("  ")).toBeNull();
  });
});
