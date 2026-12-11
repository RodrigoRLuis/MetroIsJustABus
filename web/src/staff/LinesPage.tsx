import { Fragment, useCallback, useState, type FormEvent } from "react";
import type { AdminLine, AdminStop, LineInput, LineStopInput } from "../api/coreAdmin";
import { Loading } from "../consultation/shared";
import { fill, useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { lineStopsRule, MAX_TRAVEL_MINUTES, revisitedStops } from "./rules";
import {
  ConfirmBox,
  PanelToggle,
  RowPanel,
  RowFeedback,
  StaffReadError,
  StaffTitle,
  StatusLabel,
  TableScroll,
  useRowPanel,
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
          <div className="btn-row btn-row--end">
            <button type="button" className="btn-secondary" onClick={() => setRevisits([])}>
              {t("staff.cancel")}
            </button>
            <button type="button" className="btn-primary" disabled={busy} onClick={() => void send(true)}>
              {t("staff.lines.revisitConfirm")}
            </button>
          </div>
        </div>
      )}

      <div className="btn-row btn-row--end">
        {onCancel && (
          <button type="button" className="btn-secondary" onClick={onCancel}>
            {t("staff.cancel")}
          </button>
        )}
        <button type="submit" className="btn-primary" disabled={busy}>
          {submitLabel}
        </button>
      </div>
    </form>
  );
}

const LINE_COLUMNS = 5;

/** Every line with its status; create, edit an active line, deactivate for good (FR-NET-02). */
export function LinesPage() {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const stops = useStaffResource(useCallback((tk: string) => admin.listStops(tk), [admin]));
  const { busy, feedback, run } = useStaffWrite();
  const panel = useRowPanel<"edit" | "deactivate">();

  const stopName = (stopId: string) =>
    stops.data?.find((s) => s.stop_id === stopId)?.name ?? t("consult.stopNameUnavailable");
  /** The ends of the line and how many stops it has; the whole sequence is in its edit form. */
  const route = (line: AdminLine) => {
    const ordered = [...line.stops].sort((a, b) => a.sequence - b.sequence);
    const ends =
      ordered.length > 0 ? `${stopName(ordered[0].stop_id)} → ${stopName(ordered[ordered.length - 1].stop_id)}` : "";
    return `${ends} (${fill(t("staff.lines.stopCount"), { count: String(ordered.length) })})`;
  };

  // Searched in the browser; the form stays under the top bar (redesign-web-shell TD-014).
  const lineSearch = useListSearch(lines.data, (line) => `${line.code} ${line.name}`, t("staff.lines.search"));
  const { visible: shownLines, more: shownLinesMore, listRef: shownLinesRef } = useShowMore(
    lineSearch.results,
    lineSearch.query
  );

  return (
    <>
      <StaffTitle>{t("staff.lines.title")}</StaffTitle>
      <section className="card" aria-labelledby="line-create-heading">
        <h3 id="line-create-heading">{t("staff.lines.create")}</h3>
        <WriteFeedback feedback={feedback} />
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
        <h3 id="line-list-heading">{t("staff.lines.listTitle")}</h3>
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
            <TableScroll>
              <table className="data-table staff-table">
                <thead>
                  <tr>
                    <th scope="col">{t("consult.col.code")}</th>
                    <th scope="col">{t("consult.col.line")}</th>
                    <th scope="col">{t("staff.col.stops")}</th>
                    <th scope="col">{t("staff.col.status")}</th>
                    <th scope="col" className="staff-table__actions">
                      <span className="visually-hidden">{t("staff.col.actions")}</span>
                    </th>
                  </tr>
                </thead>
                <tbody ref={shownLinesRef}>
                  {shownLines.map((line) => {
                    const label = `${line.code} ${line.name}`;
                    const panelId = `line-panel-${line.line_id}`;
                    const summary = route(line);
                    return (
                      <Fragment key={line.line_id}>
                        <tr data-testid="staff-line">
                          <th scope="row" className="staff-table__fit">
                            <span className="line-code">{line.code}</span>
                          </th>
                          <td>
                            <span className="staff-table__text">
                              {line.name}
                            </span>
                          </td>
                          <td>
                            <span className="staff-table__text staff-table__muted">
                              {summary}
                            </span>
                          </td>
                          <td className="staff-table__status">
                            <StatusLabel status={line.status} />
                          </td>
                          <td className="staff-table__actions">
                            {line.status === "active" && (
                              <div className="btn-row">
                                <PanelToggle
                                  text={t("staff.edit")}
                                  item={label}
                                  panelId={panelId}
                                  open={panel.isOpen(line.line_id, "edit")}
                                  disabled={busy || !stops.data}
                                  onToggle={() => panel.toggle(line.line_id, "edit")}
                                />
                                <PanelToggle
                                  text={t("staff.deactivate")}
                                  item={label}
                                  panelId={panelId}
                                  open={panel.isOpen(line.line_id, "deactivate")}
                                  disabled={busy}
                                  onToggle={() => panel.toggle(line.line_id, "deactivate")}
                                />
                              </div>
                            )}
                          </td>
                        </tr>
                        {line.status === "active" && panel.isOpen(line.line_id, "edit") && stops.data && (
                          <RowPanel id={panelId} columns={LINE_COLUMNS}>
                            <LineForm
                              initial={line}
                              stops={stops.data}
                              submitLabel={t("staff.save")}
                              busy={busy}
                              onCancel={panel.close}
                              onSubmit={async (input) => {
                                const ok = await run(
                                  () =>
                                    admin.updateLine(token, line.line_id, {
                                      name: input.name,
                                      stops: input.stops,
                                    }),
                                  { write: "change", done: "staff.lines.updated", reload: lines.reload, at: line.line_id }
                                );
                                if (ok) {
                                  panel.close();
                                }
                                return ok;
                              }}
                            />
                          </RowPanel>
                        )}
                        {line.status === "active" && panel.isOpen(line.line_id, "deactivate") && (
                          <RowPanel id={panelId} columns={LINE_COLUMNS}>
                            <ConfirmBox
                              label={`${t("staff.deactivate")} ${label}`}
                              question={t("staff.lines.deactivateQuestion")}
                              confirmLabel={t("staff.deactivate")}
                              danger
                              busy={busy}
                              onCancel={panel.close}
                              onConfirm={() => {
                                panel.close();
                                void run(() => admin.deactivateLine(token, line.line_id), {
                                  write: "change",
                                  done: "staff.lines.deactivated",
                                  reload: lines.reload,
                                  at: line.line_id,
                                });
                              }}
                            />
                          </RowPanel>
                        )}
                        <RowFeedback feedback={feedback} at={line.line_id} columns={LINE_COLUMNS} />
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </TableScroll>
            {shownLinesMore}
          </>
        )}
      </section>
    </>
  );
}
