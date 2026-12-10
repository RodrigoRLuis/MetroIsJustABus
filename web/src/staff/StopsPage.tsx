import { useCallback, useState, type FormEvent } from "react";
import type { AdminStop, StopInput } from "../api/coreAdmin";
import { Loading } from "../consultation/shared";
import { useI18n } from "../i18n";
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

/** Every stop with its status; create, edit an active stop, deactivate for good (FR-NET-01). */
export function StopsPage() {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const stops = useStaffResource(useCallback((tk: string) => admin.listStops(tk), [admin]));
  const { busy, feedback, run } = useStaffWrite();
  const [editing, setEditing] = useState<string | null>(null);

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
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("staff.stops.title")}</h2>
        <WriteFeedback feedback={feedback} />
        <h3>{t("staff.stops.create")}</h3>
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
        <h2 id="stop-list-heading">{t("staff.stops.listTitle")}</h2>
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
            <ul ref={shownStopsRef} className="item-list staff-list">
              {shownStops.map((stop) => (
                <li key={stop.stop_id} data-testid="staff-stop">
                  <h3>
                    {stop.name} <StatusLabel status={stop.status} />
                  </h3>
                  <p className="form-hint">
                    {stop.latitude}, {stop.longitude}
                  </p>
                  {stop.status === "active" &&
                    (editing === stop.stop_id ? (
                      <StopForm
                        initial={stop}
                        submitLabel={t("staff.save")}
                        busy={busy}
                        onCancel={() => setEditing(null)}
                        onSubmit={async (input) => {
                          const update = changed(stop, input);
                          if (Object.keys(update).length === 0) {
                            setEditing(null);
                            return true;
                          }
                          const ok = await run(() => admin.updateStop(token, stop.stop_id, update), {
                            write: "change",
                            done: "staff.stops.updated",
                            reload: stops.reload,
                          });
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
                          disabled={busy}
                          aria-label={`${t("staff.edit")} ${stop.name}`}
                          onClick={() => setEditing(stop.stop_id)}
                        >
                          {t("staff.edit")}
                        </button>
                        <ConfirmAction
                          label={`${t("staff.deactivate")} ${stop.name}`}
                          question={t("staff.stops.deactivateQuestion")}
                          confirmLabel={t("staff.deactivate")}
                          danger
                          busy={busy}
                          onConfirm={() =>
                            void run(() => admin.deactivateStop(token, stop.stop_id), {
                              write: "change",
                              done: "staff.stops.deactivated",
                              reload: stops.reload,
                            })
                          }
                        />
                      </div>
                    ))}
                </li>
              ))}
            </ul>
            {shownStopsMore}
          </>
        )}
      </section>
    </>
  );
}
