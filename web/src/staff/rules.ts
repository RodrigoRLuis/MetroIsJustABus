import type { RegisterAccountInput } from "../api/coreAccounts";
import type {
  DisruptionInput,
  LineStopInput,
  ScheduleInput,
} from "../api/coreAdmin";
import type { TicketTypeInput } from "../api/ticketingAdmin";
import { daysBetween } from "../format/time";
import type { TranslationKey } from "../i18n/en";

// The contract's rules, checked before sending so staff keep their input (TD-004). Core still
// validates and its error code is shown.

/** The contract's `format: uuid`, checked on ids staff type in before a read is sent. */
export const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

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
  if (
    stops.some(
      (s) => !Number.isInteger(s.travel_minutes) || s.travel_minutes < 0,
    )
  ) {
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

/**
 * The window holds at most 366 service days, a year with a leap day (TD-009 of
 * add-rolling-trip-generation; core's migration 013).
 */
export const MAX_WINDOW_DAYS = 366;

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
  if (
    input.trips.some(
      (trip) => !Number.isInteger(trip.capacity) || trip.capacity < 1,
    )
  ) {
    return "staff.rule.capacity";
  }
  return null;
}

// ---- add-web-staff-operations ----

/** What the disruption form holds: times as typed, in Lisbon (TD-004, TD-005). */
export interface DisruptionDraft {
  type: "delay" | "cancellation" | "diversion";
  description: string;
  startsLocal: string;
  endsLocal: string;
  /** Cancellation by lines or by trips: never both. */
  cancelBy: "lines" | "trips";
  lineIds: string[];
  tripIds: string[];
  stops: Array<{ stop_id: string; alternative_stop_id: string | null }>;
  delayMinutes: string;
  delayFromSequence: string;
}

/** `description` in `DisruptionInput`. */
export const MAX_DESCRIPTION = 2000;

const wholeAtLeastOne = (text: string) =>
  /^\d+$/.test(text.trim()) && Number(text) >= 1;

/**
 * The `DisruptionInput` body for a draft, or every broken rule. Only the scope the type allows is
 * sent (TD-005); the window is converted from Lisbon time to UTC (TD-004).
 */
export function disruptionBody(
  draft: DisruptionDraft,
  toUtc: (local: string) => string | null,
): { body: DisruptionInput } | { rules: TranslationKey[] } {
  // Every broken rule at once, in the form's order, so one send lists all that is missing (TD-021).
  const rules: TranslationKey[] = [];
  const description = draft.description.trim();
  if (!description || description.length > MAX_DESCRIPTION) {
    rules.push("staff.rule.description");
  }
  const startsAt = draft.startsLocal ? toUtc(draft.startsLocal) : null;
  const endsAt = draft.endsLocal ? toUtc(draft.endsLocal) : null;
  if (!draft.startsLocal) {
    rules.push("staff.rule.start");
  } else if (!startsAt || (draft.endsLocal && !endsAt)) {
    rules.push("staff.rule.timeMissingInLisbon");
  } else if (endsAt && Date.parse(endsAt) <= Date.parse(startsAt)) {
    rules.push("staff.rule.endAfterStart");
  }
  switch (draft.type) {
    case "delay":
      if (draft.tripIds.length !== 1) {
        rules.push("staff.rule.delayTrip");
      }
      if (!wholeAtLeastOne(draft.delayFromSequence)) {
        rules.push("staff.rule.delayFrom");
      }
      if (!wholeAtLeastOne(draft.delayMinutes)) {
        rules.push("staff.rule.delayMinutes");
      }
      break;
    case "cancellation":
      if (
        draft.cancelBy === "lines"
          ? !draft.lineIds.length
          : !draft.tripIds.length
      ) {
        rules.push(
          draft.cancelBy === "lines"
            ? "staff.rule.oneLine"
            : "staff.rule.someTrips",
        );
      }
      break;
    case "diversion":
      if (!draft.lineIds.length) {
        rules.push("staff.rule.oneLine");
      }
      if (!draft.stops.length) {
        rules.push("staff.rule.someStops");
      } else if (draft.stops.some((s) => s.alternative_stop_id === s.stop_id)) {
        rules.push("staff.rule.alternativeDiffers");
      }
      break;
  }
  if (rules.length > 0 || !startsAt) {
    return { rules };
  }
  const base = {
    type: draft.type,
    description,
    starts_at: startsAt,
    ends_at: endsAt,
  };
  switch (draft.type) {
    case "delay":
      return {
        body: {
          ...base,
          trip_ids: draft.tripIds,
          delay_minutes: Number(draft.delayMinutes),
          delay_from_sequence: Number(draft.delayFromSequence),
        },
      };
    case "cancellation":
      return {
        body:
          draft.cancelBy === "lines"
            ? { ...base, line_ids: draft.lineIds }
            : { ...base, trip_ids: draft.tripIds },
      };
    case "diversion":
      return { body: { ...base, line_ids: draft.lineIds, stops: draft.stops } };
  }
}

/** Euros as typed ("1.60", "1,6" or "2") to integer cents, or null when it is not a valid amount. */
export function eurosToCents(text: string): number | null {
  const match = /^(\d+)(?:[.,](\d{1,2}))?$/.exec(text.trim());
  if (!match) {
    return null;
  }
  const cents =
    Number(match[1]) * 100 + Number((match[2] ?? "0").padEnd(2, "0"));
  return cents <= MAX_INT ? cents : null;
}

/** `TypeInput` limits integers to a signed 32-bit value. */
export const MAX_INT = 2_147_483_647;

export interface TicketTypeDraft {
  name: string;
  price: string;
  validityMinutes: string;
  permittedJourneys: string;
  conditions: string;
  active: boolean;
}

const wholeInRange = (text: string) =>
  wholeAtLeastOne(text) && Number(text) <= MAX_INT;

/** The `TypeInput` body for a draft, or the first broken rule. Prices are euros, sent as cents. */
export function ticketTypeBody(
  draft: TicketTypeDraft,
): { body: TicketTypeInput } | { rule: TranslationKey } {
  const name = draft.name.trim();
  const conditions = draft.conditions.trim();
  if (!name) {
    return { rule: "staff.rule.typeName" };
  }
  const cents = eurosToCents(draft.price);
  if (cents === null) {
    return { rule: "staff.rule.price" };
  }
  if (!wholeInRange(draft.validityMinutes)) {
    return { rule: "staff.rule.validity" };
  }
  if (!wholeInRange(draft.permittedJourneys)) {
    return { rule: "staff.rule.journeys" };
  }
  if (!conditions) {
    return { rule: "staff.rule.conditions" };
  }
  return {
    body: {
      name,
      price: { amount: cents, currency: "EUR" },
      validity_minutes: Number(draft.validityMinutes),
      permitted_journeys: Number(draft.permittedJourneys),
      conditions,
      active: draft.active,
    },
  };
}

/** Past activity reads at most this many days (TD-006). */
export const MAX_ACTIVITY_DAYS = 31;

/** The first broken rule of a period of Lisbon dates, both inclusive, or null. */
/**
 * Past activity's days from optional ends (redesign-web-shell TD-016): From alone runs to today, or is that day
 * alone if it is later; To alone covers the MAX_ACTIVITY_DAYS days ending on it. Both empty stay empty, which
 * periodRule refuses.
 */
export function activityDays(
  fromDay: string,
  toDay: string,
  today: string,
): { first: string; last: string } {
  if (fromDay && !toDay) {
    return { first: fromDay, last: fromDay > today ? fromDay : today };
  }
  if (toDay && !fromDay) {
    const start = new Date(
      Date.parse(`${toDay}T00:00:00Z`) - (MAX_ACTIVITY_DAYS - 1) * 86_400_000,
    );
    return { first: start.toISOString().slice(0, 10), last: toDay };
  }
  return { first: fromDay, last: toDay };
}

export function periodRule(
  first: string,
  last: string,
  maxDays?: number,
): TranslationKey | null {
  if (!first || !last) {
    return "staff.rule.periodDates";
  }
  const span = daysBetween(first, last);
  if (span < 0) {
    return "staff.rule.periodOrder";
  }
  if (maxDays !== undefined && span + 1 > maxDays) {
    return "staff.rule.periodLength";
  }
  return null;
}

// ---- Staff accounts (TD-002 of add-web-staff-accounts) ----

/** Core's email check: one @, no whitespace, a dot in the domain (core/accounts/api.py). */
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
export const EMAIL_MAX = 320;
export const DISPLAY_NAME_MAX = 100;
export const PASSWORD_MIN = 12;
export const PASSWORD_MAX = 200;

/** Core counts characters as Python does, by code point, not by UTF-16 unit. */
const codePoints = (value: string) => [...value].length;

export interface StaffAccountDraft {
  email: string;
  displayName: string;
  password: string;
  repeatPassword: string;
}

/** The body of a staff account creation, or the first broken rule. The password is sent as typed. */
export function staffAccountBody(
  draft: StaffAccountDraft,
): { body: RegisterAccountInput } | { rule: TranslationKey } {
  const email = draft.email.trim();
  const displayName = draft.displayName.trim();
  if (!EMAIL.test(email) || codePoints(email) > EMAIL_MAX) {
    return { rule: "staff.rule.email" };
  }
  if (!displayName || codePoints(displayName) > DISPLAY_NAME_MAX) {
    return { rule: "staff.rule.displayName" };
  }
  const length = codePoints(draft.password);
  if (length < PASSWORD_MIN || length > PASSWORD_MAX) {
    return { rule: "staff.rule.password" };
  }
  if (draft.password !== draft.repeatPassword) {
    return { rule: "staff.rule.passwordsDiffer" };
  }
  return {
    body: { email, password: draft.password, display_name: displayName },
  };
}
