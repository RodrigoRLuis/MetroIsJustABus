import type { ApiError } from "../api/client";
import { instant, type Trip } from "../api/coreNetwork";
import type { ValidationInput } from "../api/ticketing";
import { isUnavailable } from "../consultation/shared";
import { lisbonDate } from "../format/time";

// Boarding with a ticket at the simulated validator (FR-VAL-01, issue #152). Ticketing decides; these helpers
// only offer the choices it can accept and keep a retry identical to the first attempt.

/**
 * One boarding attempt: the same input and key until Ticketing gives a definitive answer, so a retry after a
 * lost response is recognised and never consumes a second journey (FR-VAL-06, TD-002).
 */
export interface BoardingIntent {
  accountId: string;
  key: string;
  input: ValidationInput;
}

export function pendingBoardingKey(accountId: string): string {
  return `metro_pending_boarding:${accountId}`;
}

/** Saved before the call and cleared once Ticketing answers definitively, like a purchase intent. */
export function saveBoarding(intent: BoardingIntent): void {
  try {
    window.sessionStorage.setItem(pendingBoardingKey(intent.accountId), JSON.stringify(intent));
  } catch {
    // Storage can be unavailable; the intent then only survives in the page.
  }
}

export function clearBoarding(accountId: string): void {
  try {
    window.sessionStorage.removeItem(pendingBoardingKey(accountId));
  } catch {
    // Nothing to clear.
  }
}

const isText = (value: unknown): value is string => typeof value === "string" && value !== "";

/** The saved boarding of this account, if any. Another account's boarding is never offered. */
export function loadBoarding(accountId: string): BoardingIntent | null {
  try {
    const stored = window.sessionStorage.getItem(pendingBoardingKey(accountId));
    const intent = stored ? (JSON.parse(stored) as Partial<BoardingIntent>) : null;
    const input = intent?.input;
    if (
      intent?.accountId === accountId &&
      isText(intent.key) &&
      input &&
      isText(input.ticket_id) &&
      isText(input.trip_id) &&
      isText(input.stop_id) &&
      isText(input.validated_at)
    ) {
      return intent as BoardingIntent;
    }
  } catch {
    // Unreadable entry: treat as none.
  }
  return null;
}

export type BoardingFailure = "unconfirmed" | "expired" | "stopOutsideTrip" | "notFound" | "failed";

/** What the screen does after a failed boarding request. Branches on status and code, never the message. */
export function boardingFailure(error: ApiError): BoardingFailure {
  if (error.status === 401) {
    return "expired";
  }
  if (error.code === "STOP_OUTSIDE_TRIP") {
    return "stopOutsideTrip";
  }
  if (error.status === 404) {
    return "notFound";
  }
  // No answer, or Ticketing down: the boarding may have been recorded, so only the same key can tell.
  if (error.status === 0 || error.status === 503 || isUnavailable(error)) {
    return "unconfirmed";
  }
  return "failed";
}

/** The stops where a passenger can be picked up: served directly or as a diversion's alternative. */
function servedStops(trip: Trip) {
  return [...trip.stops]
    .sort((a, b) => a.sequence - b.sequence)
    .flatMap((stop) =>
      !stop.not_served
        ? [{ stopId: stop.stop_id, expectedAt: stop.expected_at }]
        : stop.alternative_stop_id
          ? [{ stopId: stop.alternative_stop_id, expectedAt: stop.expected_at }]
          : []
    );
}

/**
 * Trips of the line running at `nowMs`: scheduled, from the first served stop's expected instant (inclusive) to
 * the last one's (exclusive), as Ticketing's boarding window (ticketing-v1.yaml). Ordered by departure.
 */
export function runningTrips(trips: Trip[], nowMs: number): Trip[] {
  return trips
    .filter((trip) => {
      const stops = servedStops(trip);
      if (trip.status !== "scheduled" || stops.length < 2) {
        return false;
      }
      return instant(stops[0].expectedAt) <= nowMs && nowMs < instant(stops[stops.length - 1].expectedAt);
    })
    .sort((a, b) => instant(servedStops(a)[0].expectedAt) - instant(servedStops(b)[0].expectedAt));
}

/**
 * The stops a passenger can board at on this trip: every served stop with another served stop after it. The
 * terminal is arrival only. A stop served twice is offered once.
 */
export function boardingStops(trip: Trip): Array<{ stopId: string; expectedAt: string }> {
  const stops = servedStops(trip).slice(0, -1);
  return stops.filter((stop, index) => stops.findIndex((s) => s.stopId === stop.stopId) === index);
}

/** The stop the bus reaches next: the first boarding stop expected at or after now, else the last one. */
export function nextStop(stops: Array<{ stopId: string; expectedAt: string }>, nowMs: number): string {
  return (stops.find((stop) => instant(stop.expectedAt) >= nowMs) ?? stops[stops.length - 1])?.stopId ?? "";
}

const DAY_MS = 86_400_000;

/**
 * The Lisbon service days whose trips may be running at `nowMs`: yesterday's, for a trip past midnight, and
 * today's (NFR-DAT-03). Yesterday is counted back from noon UTC of today, so a 23- or 25-hour day of a clock
 * change never skips or repeats a date.
 */
export function boardingServiceDays(nowMs: number): { from: string; to: string } {
  const today = lisbonDate(new Date(nowMs));
  return { from: lisbonDate(new Date(Date.parse(`${today}T12:00:00Z`) - DAY_MS)), to: today };
}
