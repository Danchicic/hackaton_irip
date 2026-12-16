import { percentLabel, requirementsCell, type SubmissionRow } from "./row-view";

const row = (partial: Partial<SubmissionRow>): SubmissionRow => ({
  student: { id: "s1", full_name: "Алексеев Дмитрий" },
  submission_id: "sub1",
  submitted_at: "2026-12-09T18:14:00Z",
  attempt_status: "reviewed",
  review_status: "completed",
  similarity_percent: 12,
  similarity_level: "low",
  ai_generation_percent: null,
  ai_generation_status: "not_checked",
  requirements_passed: 5,
  requirements_total: 6,
  grade: null,
  ...partial,
});

describe("requirementsCell", () => {
  it("colors partial and full results", () => {
    expect(requirementsCell(row({}))).toEqual({ kind: "badge", variant: "warning", label: "5 из 6" });
    expect(requirementsCell(row({ requirements_passed: 6 }))).toEqual({ kind: "badge", variant: "success", label: "6 из 6" });
  });

  it("shows progress and failures without numbers", () => {
    const pending = { requirements_passed: null, requirements_total: null };
    expect(requirementsCell(row({ ...pending, review_status: "running" })).label).toBe("Проверяется");
    expect(requirementsCell(row({ ...pending, attempt_status: "deploy_failed", review_status: null })).label).toBe("Не развёрнуто");
    expect(requirementsCell(row({ ...pending, review_status: "failed" })).label).toBe("—");
  });

  it("formats percents", () => {
    expect(percentLabel(12)).toBe("12 %");
    expect(percentLabel(null)).toBe("—");
  });
});
