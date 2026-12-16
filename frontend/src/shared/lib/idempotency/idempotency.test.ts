import { createIdempotencyKeys } from "./idempotency";

describe("createIdempotencyKeys", () => {
  it("reuses the key for a repeat of the same operation", () => {
    const keys = createIdempotencyKeys();
    const first = keys.keyFor({ file_id: "f1", comment: null });
    expect(keys.keyFor({ file_id: "f1", comment: null })).toBe(first);
  });

  it("issues a new key for other data or after the operation completed", () => {
    const keys = createIdempotencyKeys();
    const first = keys.keyFor({ file_id: "f1" });
    const other = keys.keyFor({ file_id: "f2" });
    expect(other).not.toBe(first);
    keys.reset();
    expect(keys.keyFor({ file_id: "f2" })).not.toBe(other);
  });
});
