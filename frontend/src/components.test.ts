import { describe, it, expect } from "vitest";
import { time, fmtDate } from "./components";
describe("meeting display", () => {
  it("formats timestamps for playback", () => {
    expect(time(75.2)).toBe("00:01:15");
    expect(time(3601)).toBe("01:00:01");
    expect(time(-2)).toBe("00:00:00");
  });
  it("does not invent absent deadlines", () => {
    expect(fmtDate(null)).toBe("Не указан");
  });
});
