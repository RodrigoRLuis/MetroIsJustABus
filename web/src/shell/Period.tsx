import { lisbonLocalToUtc, nextDay } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";

/** A period as the form holds it: Lisbon days and optional times, each end optional (redesign-web-shell TD-016). */
export interface PeriodDraft {
  fromDay: string;
  fromTime: string;
  toDay: string;
  toTime: string;
}

export const EMPTY_PERIOD: PeriodDraft = { fromDay: "", fromTime: "", toDay: "", toTime: "" };

const instant = (iso: string) => Date.parse(iso);

/**
 * The period's ends as UTC instants, from Lisbon days and optional times (TD-016). A day alone is enough: From
 * starts at its 00:00 and To ends with its last moment, so "To 11 December" includes all of the 11th. An empty
 * day leaves that end open; a time without its day is ignored.
 */
export function periodInstants(
  fromDay: string,
  fromTime: string,
  toDay: string,
  toTime: string
): { fromAt: string | null; toAt: string | null } {
  const fromAt = fromDay ? lisbonLocalToUtc(`${fromDay}T${fromTime || "00:00"}`) : null;
  let toAt: string | null = null;
  if (toDay && toTime) {
    toAt = lisbonLocalToUtc(`${toDay}T${toTime}`);
  } else if (toDay) {
    const nextMidnight = lisbonLocalToUtc(`${nextDay(toDay)}T00:00`);
    toAt = nextMidnight ? new Date(instant(nextMidnight) - 1).toISOString() : null;
  }
  return { fromAt, toAt };
}

/**
 * The period as the bounds a server takes: `from` inclusive and `until` exclusive, each left out when its end is
 * open (TD-016). To with a time includes that whole minute; To alone, all of its day. A time the clocks skip, or an
 * end before the start, is a rule broken instead.
 */
export function periodBounds(period: PeriodDraft): { from?: string; until?: string } | { rule: TranslationKey } {
  const from = period.fromDay ? lisbonLocalToUtc(`${period.fromDay}T${period.fromTime || "00:00"}`) : undefined;
  let until: string | null | undefined;
  if (period.toDay && period.toTime) {
    const end = lisbonLocalToUtc(`${period.toDay}T${period.toTime}`);
    until = end ? new Date(instant(end) + 60_000).toISOString().replace(".000Z", "Z") : null;
  } else if (period.toDay) {
    until = lisbonLocalToUtc(`${nextDay(period.toDay)}T00:00`);
  }
  if (from === null || until === null) {
    return { rule: "staff.rule.timeMissingInLisbon" };
  }
  if (from && until && instant(until) <= instant(from)) {
    return { rule: "staff.rule.periodOrder" };
  }
  return { from, until };
}

/**
 * From and To, each a day with an optional time, as the disruptions search has them (TD-016). A time field is
 * disabled until its day is chosen; `withTimes={false}` keeps the days alone, for reads counted by day.
 */
export function PeriodFields({
  value,
  onChange,
  withTimes = true,
  hint,
  fromLabel = "staff.validations.from",
  toLabel = "staff.validations.to",
}: {
  value: PeriodDraft;
  onChange: (next: PeriodDraft) => void;
  withTimes?: boolean;
  hint?: TranslationKey;
  fromLabel?: TranslationKey;
  toLabel?: TranslationKey;
}) {
  const { t } = useI18n();
  const field = (key: keyof PeriodDraft) => ({
    value: value[key],
    onChange: (e: { target: { value: string } }) => {
      const next = { ...value, [key]: e.target.value };
      // A time belongs to its day: clearing the day clears it.
      if (key === "fromDay" && !next.fromDay) next.fromTime = "";
      if (key === "toDay" && !next.toDay) next.toTime = "";
      onChange(next);
    },
  });
  return (
    <div className={withTimes ? "period-fields" : "period-fields period-fields--days"}>
      <label className="form-field period-fields__day">
        <span>{t(fromLabel)}</span>
        <input className="form-input" type="date" {...field("fromDay")} />
      </label>
      {withTimes && (
        <label className="form-field period-fields__time">
          <span>{t("consult.filterFromTime")}</span>
          <input className="form-input" type="time" disabled={!value.fromDay} {...field("fromTime")} />
        </label>
      )}
      <label className="form-field period-fields__day">
        <span>{t(toLabel)}</span>
        <input className="form-input" type="date" {...field("toDay")} />
      </label>
      {withTimes && (
        <label className="form-field period-fields__time">
          <span>{t("consult.filterToTime")}</span>
          <input className="form-input" type="time" disabled={!value.toDay} {...field("toTime")} />
        </label>
      )}
      <p className="form-hint period-fields__hint">{t(hint ?? "period.hint")}</p>
    </div>
  );
}
