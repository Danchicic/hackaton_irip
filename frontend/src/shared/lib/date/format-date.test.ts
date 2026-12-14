import {
  formatDateTime,
  formatDayMonth,
  formatDeadline,
  formatFullDate,
  formatTimeLeft,
  inputToIsoDate,
  isoDateToInput,
  toZonedIsoDate,
} from "./format-date";

const MSK = "Europe/Moscow";
// 23:59:59 18 декабря по Москве = 20:59:59 UTC
const deadlineAt = "2026-12-18T20:59:59Z";

describe("date formatting in the user time zone", () => {
  it("formats day and month like the mockup", () => {
    expect(formatDayMonth(deadlineAt, MSK)).toBe("18 декабря");
    expect(formatFullDate(deadlineAt, MSK)).toBe("18 декабря 2026");
    expect(formatDeadline(deadlineAt, MSK)).toBe("18 декабря, 23:59");
    expect(formatDateTime("2026-12-09T18:14:00Z", MSK)).toBe("9 декабря в 21:14");
  });

  it("respects the time zone near midnight", () => {
    expect(formatDayMonth("2026-12-18T22:30:00Z", MSK)).toBe("19 декабря");
    expect(formatDayMonth("2026-12-18T22:30:00Z", "UTC")).toBe("18 декабря");
    expect(toZonedIsoDate("2026-12-18T22:30:00Z", MSK)).toBe("2026-12-19");
  });

  it("converts the deadline field value both ways", () => {
    expect(isoDateToInput("2026-12-18")).toBe("18.12.2026");
    expect(inputToIsoDate("18.12.2026")).toBe("2026-12-18");
    expect(inputToIsoDate("31.02.2026")).toBeNull();
    expect(inputToIsoDate("2026-12-18")).toBeNull();
  });

  it("formats the time left before a deadline", () => {
    const now = "2026-12-12T12:00:00Z";
    expect(formatTimeLeft(deadlineAt, now)).toBe("6 дней");
    expect(formatTimeLeft("2026-12-12T17:00:00Z", now)).toBe("5 часов");
    expect(formatTimeLeft("2026-12-12T12:01:30Z", now)).toBe("1 минута");
    expect(formatTimeLeft("2026-12-11T12:00:00Z", now)).toBeNull();
  });
});
