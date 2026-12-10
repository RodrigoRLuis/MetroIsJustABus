import { useCallback, useState, type FormEvent } from "react";
import type { AdminLine, AdminStop, LineInput, LineStopInput } from "../api/coreAdmin";
import { Loading } from "../consultation/shared";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { lineStopsRule, MAX_TRAVEL_MINUTES, revisitedStops } from "./rules";
import {
  ConfirmAction,
  StaffReadError,
  StatusLabel,
  useStaff,
  useStaffResource,
  useStaffWrite,
  WriteFeedback,
} from "./shared";
import { useListSearch } from "../shell/ListSearch";
import { useShowMore } from "../shell/ShowMore";

interface StopRow {
  /** Keeps React's identity of a row while rows move. */
  key: number;
  stop_id: string;
  travel: string;
}

let nextRowKey = 1;
const row = (stop_id = "", travel = ""): StopRow => ({ key: nextRowKey++, stop_id, travel });

const inputOf = (rows: StopRow[]): LineStopInput[] =>
  rows.map((r) => ({
    stop_id: r.stop_id,
    travel_minutes: r.travel.trim() === "" ? Number.NaN : Number(r.travel),
  }));

/** Code, name and the ordered stops with their travel minutes (FR-NET-02, TD-004). */
function LineForm({
  initial,
  stops,
  submitLabel,
  busy,
  onSubmit,
  onCancel,
}: {
  initial?: AdminLine;
  stops: AdminStop[];
  submitLabel: string;
  busy: boolean;
  onSubmit: (input: LineInput) => Promise<boolean>;
  onCancel?: () => void;
}) {
  const { t } = useI18n();
  const [code, setCode] = useState(initial?.code ?? "");
  const [name, setName] = useState(initial?.name ?? "");
  const [rows, setRows] = useState<StopRow[]>(() =>
    initial
      ? [...initial.stops]
          .sort((a, b) => a.sequence - b.sequence)
          .map((s) => row(s.stop_id, String(s.travel_minutes)))
      : [row("", "0"), row()]
  );
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const [revisits, setRevisits] = useState<string[]>([]);

  const stopName = (stopId: string) => stops.find((s) => s.stop_id === stopId)?.name ?? stopId;
  // A deactivated stop already on the line stays listed so the row shows what it holds; core
  // rejects it with STOP_NOT_ACTIVE (TD-003).
  const choices = stops.filter(
    (s) => s.status === "active" || rows.some((r) => r.stop_id === s.stop_id)
  );

  const update = (key: number, change: Partial<StopRow>) =>
    setRows((current) => current.map((r) => (r.key === key ? { ...r, ...change } : r)));
  const move = (index: number, by: number) =>
    setRows((current) => {
      const next = [...current];
      [next[index], next[index + by]] = [next[index + by], next[index]];
      return next;
    });

  const send = async (confirmedRevisits: boolean) => {
    const sequence = inputOf(rows);
    const broken = lineStopsRule(sequence);
    setRule(broken);
    if (broken) {
      return;
    }
    const again = revisitedStops(sequence);
    if (again.length > 0 && !confirmedRevisits) {
      setRevisits(again);
      return;
    }
    setRevisits([]);
    const ok = await onSubmit({ code: code.trim(), name: name.trim(), stops: sequence });
    if (ok && !initial) {
      setCode("");
      setName("");
      setRows([row("", "0"), row()]);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    void send(false);
  };

  return (
    <form className="form-stack form-stack--wide" onSubmit={submit}>
      {initial ? (
        <p>
          <strong>{t("staff.lines.code")}:</strong> {initial.code}{" "}
          <span className="form-hint">{t("staff.lines.codeFixed")}</span>
        </p>
      ) : (
        <label className="form-field">
          <span>{t("staff.lines.code")}</span>
          <input
            className="form-input"
            required
            maxLength={20}
            pattern=".*\S.*"
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </label>
      )}
      <label className="form-field">
        <span>{t("staff.lines.name")}</span>
        <input
          className="form-input"
          required
          maxLength={200}
          pattern=".*\S.*"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </label>

      <fieldset className="stop-sequence">
        <legend>{t("staff.lines.stops")}</legend>
        <p className="form-hint">{t("staff.lines.stopsHint")}</p>
        <ol className="stop-sequence__list">
          {rows.map((r, index) => {
            const position = `${t("staff.lines.position")} ${index + 1}`;
            return (
              <li key={r.key} className="stop-sequence__row">
                <label className="form-field">
                  <span>
                    {position}: {t("staff.lines.stop")}
                  </span>
                  <select
                    className="form-input"
                    value={r.stop_id}
                    onChange={(e) => update(r.key, { stop_id: e.target.value })}
                  >
                    <option value="">{t("staff.lines.chooseStop")}</option>
                    {choices.map((s) => (
                      <option key={s.stop_id} value={s.stop_id}>
                        {s.name}
                      </option>
                    ))}
                  </select>
                </label>
                <label className="form-field">
                  <span>
                    {position}: {t("staff.lines.travelMinutes")}
                  </span>
                  <input
                    className="form-input"
                    type="number"
                    min={0}
                    max={MAX_TRAVEL_MINUTES}
                    step={1}
                    value={r.travel}
                    onChange={(e) => update(r.key, { travel: e.target.value })}
                  />
                </label>
                <div className="btn-row">
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={index === 0}
                    aria-label={`${t("staff.lines.moveUp")}: ${position}`}
                    onClick={() => move(index, -1)}
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    disabled={index === rows.length - 1}
                    aria-label={`${t("staff.lines.moveDown")}: ${position}`}
                    onClick={() => move(index, 1)}
                  >
                    ↓
                  </button>
                  <button
                    type="button"
                    className="btn-secondary"
                    aria-label={`${t("staff.lines.removeStop")}: ${position}`}
                    onClick={() => setRows((current) => current.filter((x) => x.key !== r.key))}
                  >
                    ✕
                  </button>
                </div>
              </li>
            );
          })}
        </ol>
        <button
          type="button"
          className="btn-secondary"
          onClick={() => setRows((current) => [...current, row()])}
        >
          {t("staff.lines.addStop")}
        </button>
      </fieldset>

      {rule && (
        <p className="feedback-error" role="alert">
          {t(rule)}
        </p>
      )}
      {revisits.length > 0 && (
        <div className="confirm-box" role="group" aria-label={t("staff.lines.revisitTitle")}>
          <p>
            {t("staff.lines.revisitQuestion")} {revisits.map(stopName).join(", ")}
          </p>
          <div className="btn-row">
            <button type="button" className="btn-primary" disabled={busy} onClick={() => void send(true)}>
              {t("staff.lines.revisitConfirm")}
            </button>
            <button type="button" className="btn-secondary" onClick={() => setRevisits([])}>
              {t("staff.cancel")}
            </button>
          </div>
        </div>
      )}

      <div className="btn-row">
        <button type="submit" className="btn-primary" disabled={busy}>
          {submitLabel}
        </button>
        {onCancel && (
          <button type="button" className="btn-secondary" onClick={onCancel}>
            {t("staff.cancel")}
          </button>
        )}
      </div>
    </form>
  );
}

/** Every line with its status; create, edit an active line, deactivate for good (FR-NET-02). */
export function LinesPage() {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const stops = useStaffResource(useCallback((tk: string) => admin.listStops(tk), [admin]));
  const { busy, feedback, run } = useStaffWrite();
  const [editing, setEditing] = useState<string | null>(null);

  const stopName = (stopId: string) =>
    stops.data?.find((s) => s.stop_id === stopId)?.name ?? t("consult.stopNameUnavailable");

  // Searched in the browser; the form stays under the top bar (redesign-web-shell TD-014).
  const lineSearch = useListSearch(lines.data, (line) => `${line.code} ${line.name}`, t("staff.lines.search"));
  const { visible: shownLines, more: shownLinesMore, listRef: shownLinesRef } = useShowMore(
    lineSearch.results,
    lineSearch.query
  );

  return (
    <>
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("staff.lines.title")}</h2>
        <WriteFeedback feedback={feedback} />
        <h3>{t("staff.lines.create")}</h3>
        {stops.error ? (
          <StaffReadError error={stops.error} onRetry={stops.reload} />
        ) : !stops.data ? (
          <Loading />
        ) : (
          <LineForm
            stops={stops.data}
            submitLabel={t("staff.lines.createSubmit")}
            busy={busy}
            onSubmit={(input) =>
              run(() => admin.createLine(token, input), {
                write: "create",
                done: "staff.lines.created",
                reload: lines.reload,
              })
            }
          />
        )}
      </section>

      <section className="card" aria-labelledby="line-list-heading">
        <h2 id="line-list-heading">{t("staff.lines.listTitle")}</h2>
        {lineSearch.form}
        {lines.error ? (
          <StaffReadError error={lines.error} onRetry={lines.reload} />
        ) : lines.loading || !lines.data ? (
          <Loading />
        ) : lines.data.length === 0 ? (
          <p>{t("staff.lines.none")}</p>
        ) : shownLines.length === 0 ? (
          lineSearch.noMatch
        ) : (
          <>
            <ul ref={shownLinesRef} className="item-list staff-list">
              {shownLines.map((line) => {
                const label = `${line.code} ${line.name}`;
                return (
                  <li key={line.line_id} data-testid="staff-line">
                    <h3>
                      <span className="line-code">{line.code}</span> {line.name}{" "}
                      <StatusLabel status={line.status} />
                    </h3>
                    <ol className="stop-summary">
                      {[...line.stops]
                        .sort((a, b) => a.sequence - b.sequence)
                        .map((s) => (
                          <li key={s.sequence}>
                            {stopName(s.stop_id)} (+{s.travel_minutes} {t("staff.lines.minutes")})
                          </li>
                        ))}
                    </ol>
                    {line.status === "active" &&
                      (editing === line.line_id && stops.data ? (
                        <LineForm
                          initial={line}
                          stops={stops.data}
                          submitLabel={t("staff.save")}
                          busy={busy}
                          onCancel={() => setEditing(null)}
                          onSubmit={async (input) => {
                            const ok = await run(
                              () =>
                                admin.updateLine(token, line.line_id, {
                                  name: input.name,
                                  stops: input.stops,
                                }),
                              { write: "change", done: "staff.lines.updated", reload: lines.reload }
                            );
                            if (ok) {
                              setEditing(null);
                            }
                            return ok;
                          }}
                        />
                      ) : (
                        <div className="btn-row">
                          <button
                            type="button"
                            className="btn-secondary"
                            disabled={busy || !stops.data}
                            aria-label={`${t("staff.edit")} ${label}`}
                            onClick={() => setEditing(line.line_id)}
                          >
                            {t("staff.edit")}
                          </button>
                          <ConfirmAction
                            label={`${t("staff.deactivate")} ${label}`}
                            question={t("staff.lines.deactivateQuestion")}
                            confirmLabel={t("staff.deactivate")}
                            danger
                            busy={busy}
                            onConfirm={() =>
                              void run(() => admin.deactivateLine(token, line.line_id), {
                                write: "change",
                                done: "staff.lines.deactivated",
                                reload: lines.reload,
                              })
                            }
                          />
                        </div>
                      ))}
                  </li>
                );
              })}
            </ul>
            {shownLinesMore}
          </>
        )}
      </section>
    </>
  );
}
