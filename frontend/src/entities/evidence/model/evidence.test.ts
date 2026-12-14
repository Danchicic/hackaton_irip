import { formatEvidenceRef, toEvidence, toEvidenceList } from "./evidence";

describe("evidence", () => {
  it("formats string and object refs", () => {
    expect(formatEvidenceRef("services/notes.py:12-40")).toBe("services/notes.py:12-40");
    expect(formatEvidenceRef({ path: "routes/notes.py", lines: "10-24" })).toBe("routes/notes.py · строки 10-24");
    expect(formatEvidenceRef({ page: 9 })).toBe("стр. 9");
    expect(formatEvidenceRef({ method: "POST", url: "/users", status: 409 })).toBe("POST · /users · 409");
    expect(formatEvidenceRef(null)).toBe("");
  });

  it("drops unknown shapes", () => {
    expect(toEvidence({ kind: "screenshot", ref: "x" })).toBeNull();
    expect(toEvidence("text")).toBeNull();
    expect(toEvidenceList([{ id: "e1", kind: "test", ref: "test_notes", excerpt: "14 passed" }, null])).toEqual([
      { id: "e1", kind: "test", ref: "test_notes", excerpt: "14 passed", run_id: null },
    ]);
  });
});
