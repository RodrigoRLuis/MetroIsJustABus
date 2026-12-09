import { describe, expect, it } from "vitest";
import {
  lisbonClockTime,
  lisbonDate,
  lisbonDayRange,
  lisbonLocalToUtc,
  scheduleClockTime,
  utcToLisbonLocal,
} from "./time";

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

  it("test_nfr_dat_03_lisbon_local_time_to_utc", () => {
    // Winter (WET, UTC+0) and summer (WEST, UTC+1).
    expect(lisbonLocalToUtc("2026-12-07T09:15")).toBe("2026-12-07T09:15:00Z");
    expect(lisbonLocalToUtc("2026-07-01T09:15")).toBe("2026-07-01T08:15:00Z");
    // 2027-03-28: clocks move from 01:00 to 02:00, so 01:30 never happens.
    expect(lisbonLocalToUtc("2027-03-28T00:30")).toBe("2027-03-28T00:30:00Z");
    expect(lisbonLocalToUtc("2027-03-28T01:30")).toBeNull();
    expect(lisbonLocalToUtc("2027-03-28T03:00")).toBe("2027-03-28T02:00:00Z");
    // 2026-10-25: clocks move from 02:00 back to 01:00, so 01:30 happens twice; the first is taken.
    expect(lisbonLocalToUtc("2026-10-25T01:30")).toBe("2026-10-25T00:30:00Z");
    expect(lisbonLocalToUtc("2026-10-25T02:30")).toBe("2026-10-25T02:30:00Z");
    expect(lisbonLocalToUtc("not a time")).toBeNull();
    expect(utcToLisbonLocal("2026-07-01T08:15:00Z")).toBe("2026-07-01T09:15");
    // A period of whole Lisbon days, across the autumn change: 25 hours on 2026-10-25.
    expect(lisbonDayRange("2026-10-25", "2026-10-25")).toEqual({
      from: "2026-10-24T23:00:00Z",
      until: "2026-10-26T00:00:00Z",
    });
    expect(lisbonDayRange("2026-12-01", "2026-12-07")).toEqual({
      from: "2026-12-01T00:00:00Z",
      until: "2026-12-08T00:00:00Z",
    });
  });
});
