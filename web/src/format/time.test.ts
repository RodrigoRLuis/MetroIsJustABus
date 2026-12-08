import { describe, expect, it } from "vitest";
import { lisbonClockTime, lisbonDate, scheduleClockTime } from "./time";

describe("Lisbon times (NFR-DAT-03)", () => {
  it("test_nfr_dat_03_trip_past_midnight_shows_next_day", () => {
    // contracts/schemas/trip-v1.schema.json example: service day 2026-10-24, local time 24:35.
    expect(lisbonClockTime("2026-10-24T22:50:00Z", "2026-10-24")).toEqual({
      time: "23:50",
      dayOffset: 0,
    });
    expect(lisbonClockTime("2026-10-24T23:35:00Z", "2026-10-24")).toEqual({
      time: "00:35",
      dayOffset: 1,
    });
    expect(scheduleClockTime("24:35")).toEqual({ time: "00:35", dayOffset: 1 });
    expect(scheduleClockTime("07:05")).toEqual({ time: "07:05", dayOffset: 0 });
  });

  it("test_nfr_dat_03_lisbon_times_across_dst_change", () => {
    // Clocks go back at 01:00 UTC on 2026-10-25: 00:30Z is 01:30 WEST, 02:10Z is 02:10 WET.
    expect(lisbonClockTime("2026-10-25T00:30:00Z", "2026-10-25").time).toBe("01:30");
    expect(lisbonClockTime("2026-10-25T02:10:00Z", "2026-10-25").time).toBe("02:10");
    // Clocks go forward at 01:00 UTC on 2026-03-29: 00:30Z is 00:30 WET, 01:30Z is 02:30 WEST.
    expect(lisbonClockTime("2026-03-29T00:30:00Z", "2026-03-29").time).toBe("00:30");
    expect(lisbonClockTime("2026-03-29T01:30:00Z", "2026-03-29").time).toBe("02:30");
    // In summer, 23:30 UTC is already the next Lisbon day.
    expect(lisbonDate(new Date("2026-06-30T23:30:00Z"))).toBe("2026-07-01");
    expect(lisbonDate(new Date("2026-12-31T23:30:00Z"))).toBe("2026-12-31");
  });
});
