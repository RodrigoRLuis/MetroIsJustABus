import { Fragment, useCallback, useState, type FormEvent } from "react";
import type { AdminStop, StopInput } from "../api/coreAdmin";
import { Loading } from "../consultation/shared";
import { useI18n } from "../i18n";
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

interface StopFields {
  name: string;
  latitude: string;
  longitude: string;
}

const fieldsOf = (stop?: AdminStop): StopFields => ({
  name: stop?.name ?? "",
  latitude: stop ? String(stop.latitude) : "",
  longitude: stop ? String(stop.longitude) : "",
});

const inputOf = (fields: StopFields): StopInput => ({
  name: fields.name.trim(),
  latitude: Number(fields.latitude),
  longitude: Number(fields.longitude),
});

/** Name and position; the browser checks the contract's ranges, core still validates (TD-004). */
function StopForm({
  initial,
  submitLabel,
  busy,
  onSubmit,
  onCancel,
}: {
  initial?: AdminStop;
  submitLabel: string;
  busy: boolean;
  onSubmit: (input: StopInput) => Promise<boolean>;
  onCancel?: () => void;
}) {
  const { t } = useI18n();
  const [fields, setFields] = useState<StopFields>(() => fieldsOf(initial));
  const set = (name: keyof StopFields) => (value: string) =>
    setFields((current) => ({ ...current, [name]: value }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (await onSubmit(inputOf(fields))) {
      if (!initial) {
        setFields(fieldsOf());
      }
    }
  };

  return (
    <form className="form-stack" onSubmit={(e) => void submit(e)}>
      <label className="form-field">
        <span>{t("staff.stops.name")}</span>
        <input
          className="form-input"
          required
          maxLength={200}
          pattern=".*\S.*"
          value={fields.name}
          onChange={(e) => set("name")(e.target.value)}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.stops.latitude")}</span>
        <input
          className="form-input"
          type="number"
          required
          step="any"
          min={-90}
          max={90}
          value={fields.latitude}
          onChange={(e) => set("latitude")(e.target.value)}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.stops.longitude")}</span>
        <input
          className="form-input"
          type="number"
          required
          step="any"
          min={-180}
          max={180}
          value={fields.longitude}
          onChange={(e) => set("longitude")(e.target.value)}
        />
      </label>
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

const STOP_COLUMNS = 4;

/** Every stop with its status; create, edit an active stop, deactivate for good (FR-NET-01). */
export function StopsPage() {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const stops = useStaffResource(useCallback((tk: string) => admin.listStops(tk), [admin]));
  const { busy, feedback, run } = useStaffWrite();
  const panel = useRowPanel<"edit" | "deactivate">();

  const changed = (stop: AdminStop, input: StopInput): Partial<StopInput> =>
    Object.fromEntries(
      (Object.keys(input) as Array<keyof StopInput>)
        .filter((key) => input[key] !== stop[key])
        .map((key) => [key, input[key]])
    );

  // Searched in the browser; the form stays under the top bar (redesign-web-shell TD-014).
  const stopSearch = useListSearch(stops.data, (stop) => stop.name, t("staff.stops.search"));
  const { visible: shownStops, more: shownStopsMore, listRef: shownStopsRef } = useShowMore(
    stopSearch.results,
    stopSearch.query
  );

  return (
    <>
      <StaffTitle>{t("staff.stops.title")}</StaffTitle>
      <section className="card" aria-labelledby="stop-create-heading">
        <h3 id="stop-create-heading">{t("staff.stops.create")}</h3>
        <WriteFeedback feedback={feedback} />
        <StopForm
          submitLabel={t("staff.stops.createSubmit")}
          busy={busy}
          onSubmit={(input) =>
            run(() => admin.createStop(token, input), {
              write: "create",
              done: "staff.stops.created",
              reload: stops.reload,
            })
          }
        />
      </section>

      <section className="card" aria-labelledby="stop-list-heading">
        <h3 id="stop-list-heading">{t("staff.stops.listTitle")}</h3>
        {stopSearch.form}
        {stops.error ? (
          <StaffReadError error={stops.error} onRetry={stops.reload} />
        ) : stops.loading || !stops.data ? (
          <Loading />
        ) : stops.data.length === 0 ? (
          <p>{t("staff.stops.none")}</p>
        ) : shownStops.length === 0 ? (
          stopSearch.noMatch
        ) : (
          <>
            <TableScroll>
              <table className="data-table staff-table">
                <thead>
                  <tr>
                    <th scope="col">{t("staff.stops.name")}</th>
                    <th scope="col">{t("staff.col.position")}</th>
                    <th scope="col">{t("staff.col.status")}</th>
                    <th scope="col" className="staff-table__actions">
                      <span className="visually-hidden">{t("staff.col.actions")}</span>
                    </th>
                  </tr>
                </thead>
                <tbody ref={shownStopsRef}>
                  {shownStops.map((stop) => {
                    const panelId = `stop-panel-${stop.stop_id}`;
                    return (
                      <Fragment key={stop.stop_id}>
                        <tr data-testid="staff-stop">
                          <th scope="row">
                            <span className="staff-table__text">
                              {stop.name}
                            </span>
                          </th>
                          <td className="staff-table__nowrap">
                            {stop.latitude}, {stop.longitude}
                          </td>
                          <td className="staff-table__status">
                            <StatusLabel status={stop.status} />
                          </td>
                          <td className="staff-table__actions">
                            {stop.status === "active" && (
                              <div className="btn-row">
                                <PanelToggle
                                  text={t("staff.edit")}
                                  item={stop.name}
                                  panelId={panelId}
                                  open={panel.isOpen(stop.stop_id, "edit")}
                                  disabled={busy}
                                  onToggle={() => panel.toggle(stop.stop_id, "edit")}
                                />
                                <PanelToggle
                                  text={t("staff.deactivate")}
                                  item={stop.name}
                                  panelId={panelId}
                                  open={panel.isOpen(stop.stop_id, "deactivate")}
                                  disabled={busy}
                                  onToggle={() => panel.toggle(stop.stop_id, "deactivate")}
                                />
                              </div>
                            )}
                          </td>
                        </tr>
                        {stop.status === "active" && panel.isOpen(stop.stop_id, "edit") && (
                          <RowPanel id={panelId} columns={STOP_COLUMNS}>
                            <StopForm
                              initial={stop}
                              submitLabel={t("staff.save")}
                              busy={busy}
                              onCancel={panel.close}
                              onSubmit={async (input) => {
                                const update = changed(stop, input);
                                if (Object.keys(update).length === 0) {
                                  panel.close();
                                  return true;
                                }
                                const ok = await run(() => admin.updateStop(token, stop.stop_id, update), {
                                  write: "change",
                                  done: "staff.stops.updated",
                                  reload: stops.reload,
                                  at: stop.stop_id,
                                });
                                if (ok) {
                                  panel.close();
                                }
                                return ok;
                              }}
                            />
                          </RowPanel>
                        )}
                        {stop.status === "active" && panel.isOpen(stop.stop_id, "deactivate") && (
                          <RowPanel id={panelId} columns={STOP_COLUMNS}>
                            <ConfirmBox
                              label={`${t("staff.deactivate")} ${stop.name}`}
                              question={t("staff.stops.deactivateQuestion")}
                              confirmLabel={t("staff.deactivate")}
                              danger
                              busy={busy}
                              onCancel={panel.close}
                              onConfirm={() => {
                                panel.close();
                                void run(() => admin.deactivateStop(token, stop.stop_id), {
                                  write: "change",
                                  done: "staff.stops.deactivated",
                                  reload: stops.reload,
                                  at: stop.stop_id,
                                });
                              }}
                            />
                          </RowPanel>
                        )}
                        <RowFeedback feedback={feedback} at={stop.stop_id} columns={STOP_COLUMNS} />
                      </Fragment>
                    );
                  })}
                </tbody>
              </table>
            </TableScroll>
            {shownStopsMore}
          </>
        )}
      </section>
    </>
  );
}
