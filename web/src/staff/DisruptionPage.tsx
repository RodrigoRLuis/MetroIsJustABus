import { useCallback, useId, useState, type FormEvent } from "react";
import type { DisruptionUpdate } from "../api/coreAdmin";
import type { Disruption } from "../api/coreNetwork";
import { disruptionTypeLabel, Link, Loading } from "../consultation/shared";
import { lisbonLocalToUtc, utcToLisbonLocal } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { DisruptionStatusLabel, DisruptionWindow } from "./DisruptionsPage";
import { MAX_DESCRIPTION } from "./rules";
import {
  ConfirmAction,
  StaffReadError,
  useStaff,
  useStaffResource,
  useStaffWrite,
  WriteFeedback,
} from "./shared";

const isOpen = (d: Disruption) => d.status === "planned" || d.status === "active";

/** Only the fields staff changed, or the first broken rule (FR-DIS-02, TD-004). */
export function disruptionChanges(
  disruption: Disruption,
  form: { description: string; endsLocal: string; delayMinutes: string }
): { body: DisruptionUpdate } | { rule: TranslationKey } {
  const body: DisruptionUpdate = {};
  const description = form.description.trim();
  if (!description || description.length > MAX_DESCRIPTION) {
    return { rule: "staff.rule.description" };
  }
  if (description !== disruption.description) {
    body.description = description;
  }
  const endsAt = form.endsLocal ? lisbonLocalToUtc(form.endsLocal) : null;
  if (form.endsLocal && !endsAt) {
    return { rule: "staff.rule.timeMissingInLisbon" };
  }
  if (endsAt && Date.parse(endsAt) <= Date.parse(disruption.starts_at)) {
    return { rule: "staff.rule.endAfterStart" };
  }
  const currentEnd = disruption.ends_at ? Date.parse(disruption.ends_at) : null;
  if ((endsAt ? Date.parse(endsAt) : null) !== currentEnd) {
    body.ends_at = endsAt;
  }
  if (disruption.type === "delay") {
    if (!/^\d+$/.test(form.delayMinutes.trim()) || Number(form.delayMinutes) < 1) {
      return { rule: "staff.rule.delayMinutes" };
    }
    if (Number(form.delayMinutes) !== disruption.delay_minutes) {
      body.delay_minutes = Number(form.delayMinutes);
    }
  }
  return Object.keys(body).length ? { body } : { rule: "staff.rule.nothingChanged" };
}

function UpdateForm({
  disruption,
  busy,
  onSubmit,
}: {
  disruption: Disruption;
  busy: boolean;
  onSubmit: (body: DisruptionUpdate) => void;
}) {
  const { t } = useI18n();
  const [description, setDescription] = useState(disruption.description);
  const [endsLocal, setEndsLocal] = useState(
    disruption.ends_at ? utcToLisbonLocal(disruption.ends_at) : ""
  );
  const [delayMinutes, setDelayMinutes] = useState(String(disruption.delay_minutes ?? ""));
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const endHint = useId();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const result = disruptionChanges(disruption, { description, endsLocal, delayMinutes });
    setRule("rule" in result ? result.rule : null);
    if ("body" in result) {
      onSubmit(result.body);
    }
  };

  return (
    <form className="form-stack form-stack--wide" onSubmit={submit}>
      <label className="form-field">
        <span>{t("staff.disruptions.description")}</span>
        <textarea
          className="form-input"
          maxLength={MAX_DESCRIPTION}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.disruptions.endsAt")}</span>
        <input
          className="form-input"
          type="datetime-local"
          value={endsLocal}
          aria-describedby={endHint}
          onChange={(e) => setEndsLocal(e.target.value)}
        />
      </label>
      <p id={endHint} className="form-hint">
        {t("staff.disruptions.windowHint")}
      </p>
      {disruption.type === "delay" && (
        <label className="form-field">
          <span>{t("staff.disruptions.delayMinutes")}</span>
          <input
            className="form-input"
            type="number"
            min={1}
            step={1}
            value={delayMinutes}
            onChange={(e) => setDelayMinutes(e.target.value)}
          />
        </label>
      )}
      {rule && (
        <p className="feedback-error" role="alert">
          {t(rule)}
        </p>
      )}
      <button type="submit" className="btn-primary" disabled={busy}>
        {t("staff.save")}
      </button>
    </form>
  );
}

/** One disruption: its scope and trips, and its update, resolution or withdrawal (FR-DIS-02). */
export function DisruptionPage({ disruptionId }: { disruptionId: string }) {
  const { t } = useI18n();
  const { admin, token } = useStaff();
  const disruption = useStaffResource(
    useCallback((tk: string) => admin.getDisruption(tk, disruptionId), [admin, disruptionId])
  );
  const lines = useStaffResource(useCallback((tk: string) => admin.listLines(tk), [admin]));
  const stops = useStaffResource(useCallback((tk: string) => admin.listStops(tk), [admin]));
  const { busy, feedback, run } = useStaffWrite();
  const lineLabel = (id: string) => {
    const line = lines.data?.find((l) => l.line_id === id);
    return line ? `${line.code} ${line.name}` : id;
  };
  const stopName = (id: string) => stops.data?.find((s) => s.stop_id === id)?.name ?? id;

  const close = (action: "resolve" | "withdraw") =>
    void run(
      () =>
        action === "resolve"
          ? admin.resolveDisruption(token, disruptionId)
          : admin.withdrawDisruption(token, disruptionId),
      {
        write: "change",
        done: action === "resolve" ? "staff.disruptions.resolved" : "staff.disruptions.withdrawn",
        reload: disruption.reload,
        // DISRUPTION_CLOSED: someone closed it meanwhile, or an earlier unconfirmed attempt went through.
        reloadWhenRejected: true,
      }
    );

  const d = disruption.data;
  return (
    <section className="card" aria-labelledby="page-heading">
      <p>
        <Link to="/staff/disruptions">{t("staff.disruptions.back")}</Link>
      </p>
      {disruption.error ? (
        <>
          <h2 id="page-heading">{t("staff.disruptions.title")}</h2>
          <StaffReadError error={disruption.error} onRetry={disruption.reload} />
        </>
      ) : disruption.loading || !d ? (
        <Loading />
      ) : (
        <>
          <h2 id="page-heading">
            {disruptionTypeLabel(d.type, t)} <DisruptionStatusLabel status={d.status} />
          </h2>
          <p>{d.description}</p>
          <dl className="detail-list">
            <dt>{t("staff.disruptions.window")}</dt>
            <dd>
              <DisruptionWindow disruption={d} />
            </dd>
            {d.type === "delay" && (
              <>
                <dt>{t("staff.disruptions.delayMinutes")}</dt>
                <dd>{d.delay_minutes}</dd>
              </>
            )}
            <dt>{t("staff.disruptions.lines")}</dt>
            <dd>{d.line_ids.map(lineLabel).join(", ") || "—"}</dd>
            <dt>{t("staff.disruptions.stopsNotServed")}</dt>
            <dd>{d.stop_ids.map(stopName).join(", ") || "—"}</dd>
            <dt>{t("staff.disruptions.affectedTrips")}</dt>
            <dd>{d.trip_ids.length}</dd>
          </dl>
          <WriteFeedback feedback={feedback} />
          {isOpen(d) ? (
            <>
              <h3>{t("staff.disruptions.change")}</h3>
              <UpdateForm
                key={d.updated_at}
                disruption={d}
                busy={busy}
                onSubmit={(body) =>
                  void run(() => admin.updateDisruption(token, disruptionId, body), {
                    write: "change",
                    done: "staff.disruptions.updated",
                    reload: disruption.reload,
                    reloadWhenRejected: true,
                  })
                }
              />
              <div className="btn-row">
                <ConfirmAction
                  label={t("staff.disruptions.resolve")}
                  question={t("staff.disruptions.resolveQuestion")}
                  confirmLabel={t("staff.disruptions.resolve")}
                  busy={busy}
                  onConfirm={() => close("resolve")}
                />
                <ConfirmAction
                  label={t("staff.disruptions.withdraw")}
                  question={t("staff.disruptions.withdrawQuestion")}
                  confirmLabel={t("staff.disruptions.withdraw")}
                  busy={busy}
                  danger
                  onConfirm={() => close("withdraw")}
                />
              </div>
            </>
          ) : (
            <p className="form-hint">{t("staff.disruptions.closedReadOnly")}</p>
          )}
        </>
      )}
    </section>
  );
}
