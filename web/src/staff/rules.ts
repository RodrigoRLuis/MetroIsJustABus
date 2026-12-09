import type { LineStopInput, ScheduleInput } from "../api/coreAdmin";
import { daysBetween } from "../format/time";
import type { TranslationKey } from "../i18n/en";

// The contract's rules, checked before sending so staff keep their input (TD-004). Core still
// validates and its error code is shown.

/** `LineStops` in core-v1.yaml (TD-008 of add-network-management). */
export const MAX_TRAVEL_MINUTES = 1440;

/** The first broken rule of a stop sequence, or null. */
export function lineStopsRule(stops: LineStopInput[]): TranslationKey | null {
  if (stops.length < 2) {
    return "staff.rule.twoStops";
  }
  if (stops.some((s) => !s.stop_id)) {
    return "staff.rule.chooseStop";
  }
  if (stops.some((s) => !Number.isInteger(s.travel_minutes) || s.travel_minutes < 0)) {
    return "staff.rule.wholeMinutes";
  }
  if (stops[0].travel_minutes !== 0) {
    return "staff.rule.firstAtZero";
  }
  if (stops.some((s) => s.travel_minutes > MAX_TRAVEL_MINUTES)) {
    return "staff.rule.maxMinutes";
  }
  for (let i = 1; i < stops.length; i += 1) {
    if (stops[i].travel_minutes < stops[i - 1].travel_minutes) {
      return "staff.rule.neverDecreasing";
    }
    if (stops[i].stop_id === stops[i - 1].stop_id) {
      return "staff.rule.noStopTwiceInARow";
    }
  }
  return null;
}

/** Stops visited again later in the sequence: valid, but staff confirm it (#61). */
export function revisitedStops(stops: LineStopInput[]): string[] {
  const seen = new Set<string>();
  const again = new Set<string>();
  for (const { stop_id } of stops) {
    if (seen.has(stop_id)) {
      again.add(stop_id);
    }
    seen.add(stop_id);
  }
  return [...again];
}

/** The window holds at most 90 service days (TD-003 of add-core-schema-and-contracts). */
export const MAX_WINDOW_DAYS = 90;

const DEPARTURE = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;

/** The first broken rule of a schedule, or null. */
export function scheduleRule(input: ScheduleInput): TranslationKey | null {
  if (!input.line_id) {
    return "staff.rule.chooseLine";
  }
  if (input.days_of_week.length === 0) {
    return "staff.rule.oneWeekday";
  }
  if (!input.valid_from || !input.valid_to) {
    return "staff.rule.windowDates";
  }
  const days = daysBetween(input.valid_from, input.valid_to);
  if (days < 0) {
    return "staff.rule.windowOrder";
  }
  if (days >= MAX_WINDOW_DAYS) {
    return "staff.rule.windowLength";
  }
  if (!Number.isInteger(input.priority) || input.priority < 0) {
    return "staff.rule.priority";
  }
  if (input.trips.length === 0) {
    return "staff.rule.oneTrip";
  }
  if (input.trips.some((trip) => !DEPARTURE.test(trip.departure))) {
    return "staff.rule.departure";
  }
  if (input.trips.some((trip) => !Number.isInteger(trip.capacity) || trip.capacity < 1)) {
    return "staff.rule.capacity";
  }
  return null;
}
