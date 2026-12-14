import { aiGenerationMetric, repoLabel, requirementsMetric, similarityMetric, type TeacherSubmission } from "./metrics";

const metrics = (partial: Partial<TeacherSubmission["metrics"]>): TeacherSubmission["metrics"] => ({
  similarity_percent: 12,
  similarity_level: "low",
  ai_generation_percent: null,
  requirements_passed: 5,
  requirements_total: 6,
  ...partial,
});

const req = (status: "passed" | "failed" | "not_checked" | null) => ({
  requirement_id: Math.random().toString(),
  position: 1,
  text: "README",
  status,
  explanation: null,
  evidence: [],
});

const submission = (partial: Partial<TeacherSubmission>): TeacherSubmission =>
  ({ metrics: metrics({}), requirements: [], ...partial }) as TeacherSubmission;

describe("metrics", () => {
  it("maps similarity levels", () => {
    expect(similarityMetric(metrics({}))).toMatchObject({ value: "12 %", caption: "Низкий", tone: "success" });
    expect(similarityMetric(metrics({ similarity_percent: 61, similarity_level: "high" }))).toMatchObject({ tone: "danger" });
    expect(similarityMetric(metrics({ similarity_percent: null, similarity_level: null }))).toMatchObject({ value: "—" });
  });

  it("shows a dash for AI generation in v1", () => {
    expect(aiGenerationMetric(metrics({})).value).toBe("—");
  });

  it("summarises requirements", () => {
    expect(
      requirementsMetric(submission({ requirements: [req("passed"), req("failed")] })),
    ).toMatchObject({ value: "5", suffix: "из 6", caption: "Одно не пройдено", tone: "danger" });
    expect(
      requirementsMetric(submission({ requirements: [req("not_checked")], metrics: metrics({ requirements_passed: 5 }) })),
    ).toMatchObject({ caption: "Не проверено: 1", tone: "warning" });
    expect(
      requirementsMetric(submission({ requirements: [req("passed")], metrics: metrics({ requirements_passed: 6 }) })),
    ).toMatchObject({ caption: "Все пройдены", tone: "success" });
    expect(
      requirementsMetric(submission({ metrics: metrics({ requirements_passed: null, requirements_total: null }) })).value,
    ).toBe("—");
  });

  it("strips the protocol from repo urls", () => {
    expect(repoLabel("https://github.com/d-alekseev/notes-api.git")).toBe("github.com/d-alekseev/notes-api");
  });
});
