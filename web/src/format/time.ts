// Instants arrive in UTC and are shown in Europe/Lisbon only in the UI (config.yaml, Values; NFR-DAT-03).
// Intl applies the zone's daylight-saving rules, so no offset is ever computed by hand here.

const LISBON = "Europe/Lisbon";

export function localeTag(locale: string): string {
  return locale === "pt" ? "pt-PT" : "en-GB";
}

/** Calendar date ("YYYY-MM-DD") of an instant in Lisbon. */
export function lisbonDate(instant: Date): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: LISBON,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(instant);
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** Whole days from one "YYYY-MM-DD" date to another. */
export function daysBetween(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);
}

export interface ClockTime {
  /** "HH:MM" on a 24-hour clock. */
  time: string;
  /** Days after the service day: 1 for a trip that runs past midnight. */
  dayOffset: number;
}

/** Lisbon wall-clock time of an instant, relative to the trip's service day. */
export function lisbonClockTime(iso: string, serviceDay: string): ClockTime {
  const instant = new Date(iso);
  const time = new Intl.DateTimeFormat("en-GB", {
    timeZone: LISBON,
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).format(instant);
  return { time, dayOffset: daysBetween(serviceDay, lisbonDate(instant)) };
}

/** Schedule local times may pass 24:00 ("24:35" is 00:35 on the next day). */
export function scheduleClockTime(localTime: string): ClockTime {
  const [hours, minutes] = localTime.split(":").map(Number);
  return {
    time: `${String(hours % 24).padStart(2, "0")}:${String(minutes).padStart(2, "0")}`,
    dayOffset: Math.floor(hours / 24),
  };
}

/** Date and time of an instant in Lisbon, for disruption windows. */
export function formatLisbonDateTime(iso: string, locale: string): string {
  return new Intl.DateTimeFormat(localeTag(locale), {
    timeZone: LISBON,
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(iso));
}

/** Lisbon wall-clock parts of an instant: "YYYY-MM-DDTHH:MM". */
function lisbonWallTime(ms: number): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: LISBON,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(ms));
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}

const wallAsUtc = (local: string) => Date.parse(`${local}:00Z`);

/**
 * The UTC instant of a Lisbon wall time ("YYYY-MM-DDTHH:MM", as a datetime-local input gives it), or
 * null when that time does not exist because the clocks moved forward. A time that happens twice, when
 * the clocks move back, is the first occurrence. Intl supplies the offset; none is written by hand.
 */
export function lisbonLocalToUtc(local: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(local)) {
    return null;
  }
  const target = wallAsUtc(local);
  if (Number.isNaN(target)) {
    return null;
  }
  // Lisbon is UTC+0 or UTC+1: try the larger offset first so an ambiguous time gives the earlier instant.
  for (const offsetHours of [1, 0]) {
    const candidate = target - offsetHours * 3_600_000;
    if (lisbonWallTime(candidate) === local) {
      return new Date(candidate).toISOString().replace(".000Z", "Z");
    }
  }
  return null;
}

/** The "YYYY-MM-DDTHH:MM" Lisbon wall time of an instant, for a datetime-local input. */
export function utcToLisbonLocal(iso: string): string {
  return lisbonWallTime(Date.parse(iso));
}

/** The day after a "YYYY-MM-DD" date. */
export function nextDay(date: string): string {
  return new Date(Date.parse(`${date}T00:00:00Z`) + 86_400_000).toISOString().slice(0, 10);
}

/**
 * A period of Lisbon dates, first and last day inclusive, as UTC instants [from, until): Lisbon
 * midnight of the first day and of the day after the last (TD-004 of add-web-staff-operations).
 */
export function lisbonDayRange(first: string, last: string): { from: string; until: string } | null {
  const from = lisbonLocalToUtc(`${first}T00:00`);
  const until = lisbonLocalToUtc(`${nextDay(last)}T00:00`);
  return from && until ? { from, until } : null;
}
