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
