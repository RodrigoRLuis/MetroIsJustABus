import { useEffect, useMemo, useRef, useState } from "react";
import { type ApiError, toApiError } from "../api/client";
import { type Day, DAYS, MAX_TIME_WINDOWS, type TimeWindow } from "../api/notification";
import { useResource } from "../api/useResource";
import { Loading } from "../consultation/shared";
import { fill, useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { NotificationError, useSubscriptions } from "./SubscriptionsContext";

const DAY_KEY: Record<Day, TranslationKey> = {
  mon: "windows.day.mon",
  tue: "windows.day.tue",
  wed: "windows.day.wed",
  thu: "windows.day.thu",
  fri: "windows.day.fri",
  sat: "windows.day.sat",
  sun: "windows.day.sun",
};

/** What `<input type="time">` gives for a complete time; an empty value means the field was cleared. */
const LOCAL_TIME = /^([01][0-9]|2[0-3]):[0-5][0-9]$/;

/** A window being edited; `key` keeps React's identity when an earlier window is removed. */
interface Draft extends TimeWindow {
  key: number;
}

/** The body sent for a draft: days in the contract's order, so the same choice sends the same body (TD-002). */
const toWindows = (drafts: Draft[]): TimeWindow[] =>
  drafts.map(({ days, start, end }) => ({ days: DAYS.filter((day) => days.includes(day)), start, end }));

/**
 * Compared by value: Notification is Flask, which sorts JSON keys, so a stored window arrives as
 * `{days, end, start}` and a text comparison with the draft would never match.
 */
const sameWindows = (a: TimeWindow[], b: TimeWindow[]) =>
  a.length === b.length &&
  a.every(
    (window, index) =>
      window.start === b[index].start &&
      window.end === b[index].end &&
      DAYS.every((day) => window.days.includes(day) === b[index].days.includes(day))
  );

/** The first broken rule, named with the window's number, or null when the list can be sent (TD-003). */
function brokenRule(drafts: Draft[], t: (key: TranslationKey) => string): string | null {
  for (const [index, draft] of drafts.entries()) {
    if (draft.days.length === 0) {
      return fill(t("windows.rule.noDays"), { n: index + 1 });
    }
    if (!LOCAL_TIME.test(draft.start) || !LOCAL_TIME.test(draft.end)) {
      return fill(t("windows.rule.noTime"), { n: index + 1 });
    }
  }
  return null;
}

/** When the window applies, in words: past midnight or the whole day (TD-004). */
function WindowSpan({ start, end }: { start: string; end: string }) {
  const { t } = useI18n();
  if (!LOCAL_TIME.test(start) || !LOCAL_TIME.test(end)) {
    return null;
  }
  const text =
    start === end
      ? t("windows.allDay")
      : end < start
        ? fill(t("windows.spanNextDay"), { start, end })
        : fill(t("windows.span"), { start, end });
  return (
    <p className="time-window__span" data-testid="window-span">
      {text}
    </p>
  );
}

/**
 * The passenger's notification time windows, edited as a draft and replaced as a whole on save
 * (FR-SUB-04, TD-001, TD-002). Times are sent as typed: the contract reads them on the Lisbon wall clock.
 */
export function TimeWindowsSection() {
  const { t } = useI18n();
  const { client, token, expire } = useSubscriptions();
  const stored = useResource(
    useMemo(() => (token ? () => client.getTimeWindows(token) : null), [client, token])
  );
  const nextKey = useRef(0);
  const [drafts, setDrafts] = useState<Draft[] | null>(null);
  const [saved, setSaved] = useState<TimeWindow[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);
  const [rule, setRule] = useState<string | null>(null);
  const [saveError, setSaveError] = useState<ApiError | null>(null);

  const load = (windows: TimeWindow[]) => {
    setSaved(windows);
    // Notification answers in the order sent, so a window keeps its key, and with it the focus of a
    // keyboard user, across a save.
    setDrafts((current) =>
      windows.map((window, index) => ({
        ...window,
        days: [...window.days],
        key: current?.[index]?.key ?? nextKey.current++,
      }))
    );
  };

  useEffect(() => {
    if (stored.data) {
      load(stored.data);
    }
  }, [stored.data]);

  // Any edit makes the earlier outcome stale, including a refusal of the list as it was.
  const edit = (change: (current: Draft[]) => Draft[]) => {
    setDone(false);
    setRule(null);
    setSaveError(null);
    setDrafts((current) => change(current ?? []));
  };
  const update = (key: number, change: Partial<TimeWindow>) =>
    edit((current) => current.map((draft) => (draft.key === key ? { ...draft, ...change } : draft)));
  const toggleDay = (draft: Draft, day: Day) =>
    update(draft.key, {
      days: draft.days.includes(day) ? draft.days.filter((d) => d !== day) : [...draft.days, day],
    });

  const save = async () => {
    if (!token || !drafts) {
      return;
    }
    const broken = brokenRule(drafts, t);
    setRule(broken);
    if (broken) {
      return;
    }
    setSaving(true);
    setSaveError(null);
    setDone(false);
    try {
      load(await client.replaceTimeWindows(token, toWindows(drafts)));
      setDone(true);
    } catch (reason) {
      const error = toApiError(reason);
      if (error.status === 401) {
        expire();
      } else {
        setSaveError(error);
      }
    } finally {
      setSaving(false);
    }
  };

  const unsaved = drafts !== null && saved !== null && !sameWindows(toWindows(drafts), saved);
  const full = (drafts?.length ?? 0) >= MAX_TIME_WINDOWS;

  return (
    <section className="card" aria-labelledby="windows-heading">
      <h2 id="windows-heading">{t("windows.title")}</h2>
      <p>{t("windows.description")}</p>
      {stored.error ? (
        <NotificationError error={stored.error} onRetry={stored.reload} />
      ) : !drafts ? (
        <Loading />
      ) : (
        <form
          noValidate
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          {drafts.length === 0 ? (
            <p role="note">{t("windows.anyTime")}</p>
          ) : (
            <ol className="time-window-list">
              {drafts.map((draft, index) => (
                <li key={draft.key} data-testid="time-window">
                  <fieldset className="time-window" disabled={saving}>
                    <legend>{fill(t("windows.window"), { n: index + 1 })}</legend>
                    <fieldset className="time-window__days">
                      <legend>{t("windows.days")}</legend>
                      {DAYS.map((day) => (
                        <label key={day} className="time-window__day">
                          <input
                            type="checkbox"
                            checked={draft.days.includes(day)}
                            onChange={() => toggleDay(draft, day)}
                          />{" "}
                          {t(DAY_KEY[day])}
                        </label>
                      ))}
                    </fieldset>
                    <div className="filter-row">
                      <label className="form-field">
                        <span>{t("windows.start")}</span>
                        <input
                          className="form-input"
                          type="time"
                          value={draft.start}
                          onChange={(event) => update(draft.key, { start: event.target.value })}
                        />
                      </label>
                      <label className="form-field">
                        <span>{t("windows.end")}</span>
                        <input
                          className="form-input"
                          type="time"
                          value={draft.end}
                          onChange={(event) => update(draft.key, { end: event.target.value })}
                        />
                      </label>
                    </div>
                    <WindowSpan start={draft.start} end={draft.end} />
                    <button
                      type="button"
                      className="btn-secondary"
                      onClick={() => edit((current) => current.filter((d) => d.key !== draft.key))}
                    >
                      {fill(t("windows.remove"), { n: index + 1 })}
                    </button>
                  </fieldset>
                </li>
              ))}
            </ol>
          )}
          <p className="form-hint">{t("windows.midnightHint")}</p>
          {/* Add window under the list, in the middle; Save windows on the right (redesign-web-shell TD-015). */}
          <div className="btn-row btn-row--center">
            <button
              type="button"
              className="btn-secondary"
              disabled={saving || full}
              onClick={() =>
                edit((current) => [...current, { days: [], start: "", end: "", key: nextKey.current++ }])
              }
            >
              {t("windows.add")}
            </button>
          </div>
          <div className="btn-row btn-row--end">
            <button type="submit" className="btn-primary" disabled={saving}>
              {t("windows.save")}
            </button>
          </div>
          {full && <p role="note">{t("windows.max")}</p>}
          {unsaved && !saving && <p role="note">{t("windows.unsaved")}</p>}
          {rule && (
            <p className="feedback-error" role="alert">
              {rule}
            </p>
          )}
          {done && (
            <p className="feedback-ok" role="status">
              {t("windows.saved")}
            </p>
          )}
          {saveError &&
            (saveError.status === 400 && saveError.code === "VALIDATION_ERROR" ? (
              // The same body would be refused again, so there is no retry (TD-003).
              <div className="feedback-error" role="alert">
                <p>
                  {t("windows.refused")} {saveError.message}
                </p>
              </div>
            ) : (
              <NotificationError error={saveError} onRetry={() => void save()} />
            ))}
        </form>
      )}
    </section>
  );
}
