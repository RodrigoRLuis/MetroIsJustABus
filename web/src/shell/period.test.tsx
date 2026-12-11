import { describe, expect, it } from "vitest";
import { activityDays } from "../staff/rules";
import { EMPTY_PERIOD, periodBounds } from "./Period";

const period = (fromDay = "", toDay = "", fromTime = "", toTime = "") => ({ ...EMPTY_PERIOD, fromDay, toDay, fromTime, toTime });

describe("periodBounds", () => {
  it("test_nfr_dat_03_period_bounds_from_days_and_optional_times", () => {
    // Both ends open: no bounds at all.
    expect(periodBounds(EMPTY_PERIOD)).toEqual({ from: undefined, until: undefined });
    // From alone: Lisbon midnight of that day, end open. 11 December is winter time, UTC+0.
    expect(periodBounds(period("2026-12-11"))).toEqual({ from: "2026-12-11T00:00:00Z", until: undefined });
    // To alone: the whole of that day, so until is the next Lisbon midnight, exclusive.
    expect(periodBounds(period("", "2026-12-11"))).toEqual({ from: undefined, until: "2026-12-12T00:00:00Z" });
    // A To time includes its whole minute.
    expect(periodBounds(period("", "2026-12-11", "", "08:30"))).toEqual({
      from: undefined,
      until: "2026-12-11T08:31:00Z",
    });
    // Summer time: 1 August 09:15 in Lisbon is 08:15 UTC.
    expect(periodBounds(period("2026-08-01", "", "09:15"))).toEqual({ from: "2026-08-01T08:15:00Z", until: undefined });
  });

  it("test_nfr_dat_03_period_bounds_refuse_backwards_and_skipped_times", () => {
    expect(periodBounds(period("2026-12-11", "2026-12-10"))).toEqual({ rule: "staff.rule.periodOrder" });
    // The same day, To before From.
    expect(periodBounds(period("2026-12-11", "2026-12-11", "10:00", "09:00"))).toEqual({
      rule: "staff.rule.periodOrder",
    });
    // A day alone on both ends is that whole day.
    expect(periodBounds(period("2026-12-11", "2026-12-11"))).toEqual({
      from: "2026-12-11T00:00:00Z",
      until: "2026-12-12T00:00:00Z",
    });
    // 29 March 2026 01:30 does not exist in Lisbon: the clocks move from 01:00 to 02:00.
    expect(periodBounds(period("2026-03-29", "", "01:30"))).toEqual({ rule: "staff.rule.timeMissingInLisbon" });
  });
});

describe("activityDays", () => {
  it("test_fr_his_02_activity_days_from_one_end", () => {
    const today = "2026-12-11";
    // From alone runs to today, or is that day alone when it is later.
    expect(activityDays("2026-12-01", "", today)).toEqual({ first: "2026-12-01", last: today });
    expect(activityDays("2026-12-20", "", today)).toEqual({ first: "2026-12-20", last: "2026-12-20" });
    // To alone covers the 31 days ending on it.
    expect(activityDays("", "2026-12-31", today)).toEqual({ first: "2026-12-01", last: "2026-12-31" });
    // Both ends are kept; both empty stay empty for periodRule to refuse.
    expect(activityDays("2026-12-01", "2026-12-07", today)).toEqual({ first: "2026-12-01", last: "2026-12-07" });
    expect(activityDays("", "", today)).toEqual({ first: "", last: "" });
  });
});
