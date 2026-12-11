import { useCallback, useState, type FormEvent } from "react";
import {
  AUDIT_ENTITY_TYPES,
  type AuditAction,
  type AuditEntityType,
  type AuditEntry,
  type AuditFilter,
} from "../api/coreAdmin";
import type { DisruptionType } from "../api/coreNetwork";
import { useAuth } from "../auth/AuthContext";
import { disruptionTypeLabel, Link, Loading, useConsultation } from "../consultation/shared";
import { formatLisbonDateTime, lisbonDate, lisbonDayRange } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { periodRule, UUID } from "./rules";
import { LoadMore, StaffReadError, StaffTitle, useStaff, useStaffPages } from "./shared";

/** Entries per page; the contract allows 1 to 500. */
export const AUDIT_PAGE_SIZE = 50;

/** One whole phrase per item and action the contract allows, so each language can agree in gender. */
const CHANGE_KEY: Partial<Record<`${AuditEntityType}.${AuditAction}`, TranslationKey>> = {
  "stop.created": "staff.audit.change.stop.created",
  "stop.updated": "staff.audit.change.stop.updated",
  "stop.deactivated": "staff.audit.change.stop.deactivated",
  "line.created": "staff.audit.change.line.created",
  "line.updated": "staff.audit.change.line.updated",
  "line.deactivated": "staff.audit.change.line.deactivated",
  "schedule.created": "staff.audit.change.schedule.created",
  "schedule.published": "staff.audit.change.schedule.published",
  "schedule.withdrawn": "staff.audit.change.schedule.withdrawn",
  "trip.capacity_overridden": "staff.audit.change.trip.capacityOverridden",
  "disruption.registered": "staff.audit.change.disruption.registered",
  "disruption.updated": "staff.audit.change.disruption.updated",
  "disruption.resolved": "staff.audit.change.disruption.resolved",
  "disruption.withdrawn": "staff.audit.change.disruption.withdrawn",
};

const ENTITY_KEY: Record<AuditEntityType, TranslationKey> = {
  stop: "staff.audit.entity.stop",
  line: "staff.audit.entity.line",
  schedule: "staff.audit.entity.schedule",
  trip: "staff.audit.entity.trip",
  disruption: "staff.audit.entity.disruption",
};

const text = (value: unknown) => (typeof value === "string" || typeof value === "number" ? String(value) : "");

/** A short name for the changed item, read from the snapshot; empty when the snapshot lacks it. */
function useEntitySummary() {
  const { t } = useI18n();
  return (entry: AuditEntry): string => {
    const s = entry.snapshot;
    switch (entry.entity_type) {
      case "stop":
      case "schedule":
        return text(s.name);
      case "line":
        return [text(s.code), text(s.name)].filter(Boolean).join(" ");
      case "trip":
        return text(s.service_day) && `${t("staff.audit.serviceDay")} ${text(s.service_day)}`;
      case "disruption":
        return [
          typeof s.type === "string" ? disruptionTypeLabel(s.type as DisruptionType, t) : "",
          text(s.description),
        ]
          .filter(Boolean)
          .join(": ");
      default:
        // A type outside this contract version: the item id is shown instead.
        return "";
    }
  };
}

/** Disruptions and schedules have their own staff page; the other items are found in their lists. */
function entityPath(entry: AuditEntry): string | null {
  if (entry.entity_type === "disruption") return `/staff/disruptions/${entry.entity_id}`;
  if (entry.entity_type === "schedule") return `/staff/schedules/${entry.entity_id}`;
  return null;
}

function AuditItem({ entry }: { entry: AuditEntry }) {
  const { t, locale } = useI18n();
  const { claims } = useAuth();
  const summary = useEntitySummary()(entry);
  const path = entityPath(entry);
  // A type or pair outside this contract version still shows the raw type and action rather than nothing.
  const entityKey: TranslationKey | undefined = (ENTITY_KEY as Partial<Record<string, TranslationKey>>)[
    entry.entity_type
  ];
  const entity = entityKey ? t(entityKey) : entry.entity_type;
  const change = CHANGE_KEY[`${entry.entity_type}.${entry.action}`];
  return (
    <li data-testid="audit-entry">
      <h3>
        {formatLisbonDateTime(entry.occurred_at, locale)} · {change ? t(change) : `${entity} (${entry.action})`}
      </h3>
      <p>
        {path ? <Link to={path}>{summary || entry.entity_id}</Link> : summary || entry.entity_id}
      </p>
      <p className="form-hint">
        {t("staff.audit.by")}:{" "}
        {entry.actor_account_id === null
          ? t("staff.audit.anonymised")
          : `${entry.actor_account_id}${entry.actor_account_id === claims?.sub ? ` (${t("staff.audit.you")})` : ""}`}
      </p>
      <p className="form-hint">
        {t("staff.audit.entityId")}: {entry.entity_id} · {t("status.correlationId")}: {entry.correlation_id}
      </p>
      <details>
        <summary>{t("staff.audit.snapshot")}</summary>
        <pre className="snapshot" tabIndex={0} aria-label={t("staff.audit.snapshot")}>
          {JSON.stringify(entry.snapshot, null, 2)}
        </pre>
      </details>
    </li>
  );
}

/**
 * The audit trail of staff changes in core, newest first, in pages (FR-HIS-03). The period is a range of
 * Lisbon dates sent as UTC bounds; leaving both dates empty reads the whole trail.
 */
export function AuditPage() {
  const { t } = useI18n();
  const { admin } = useStaff();
  const { claims } = useAuth();
  const { nowSeconds } = useConsultation();
  const today = lisbonDate(new Date(nowSeconds() * 1000));
  const weekAgo = new Date(Date.parse(`${today}T00:00:00Z`) - 6 * 86_400_000).toISOString().slice(0, 10);
  const [form, setForm] = useState({ first: weekAgo, last: today, entityType: "", entityId: "", actor: "" });
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const [filter, setFilter] = useState<AuditFilter>(() => ({
    ...lisbonDayRange(weekAgo, today),
    limit: AUDIT_PAGE_SIZE,
  }));
  const trail = useStaffPages<AuditEntry>(
    useCallback(
      async (tk: string, cursor?: string) => {
        const page = await admin.listAuditEntries(tk, filter, cursor);
        return { items: page.items, next: page.next_cursor };
      },
      [admin, filter]
    )
  );
  const set = (name: keyof typeof form) => (e: { target: { value: string } }) => {
    const value = e.target.value;
    setForm((current) => ({ ...current, [name]: value }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const entityId = form.entityId.trim();
    const actor = form.actor.trim();
    if ((entityId && !UUID.test(entityId)) || (actor && !UUID.test(actor))) {
      setRule("staff.audit.rule.ids");
      return;
    }
    const whole = !form.first && !form.last;
    const broken = whole ? null : periodRule(form.first, form.last);
    const range = whole || broken ? null : lisbonDayRange(form.first, form.last);
    setRule(broken);
    if (!whole && !range) {
      return;
    }
    setFilter({
      ...range,
      entityType: (form.entityType || undefined) as AuditEntityType | undefined,
      entityId: entityId ? entityId.toLowerCase() : undefined,
      actorAccountId: actor ? actor.toLowerCase() : undefined,
      limit: AUDIT_PAGE_SIZE,
    });
  };

  return (
    <>
      <StaffTitle>{t("staff.audit.title")}</StaffTitle>
      <section className="card" aria-labelledby="page-heading">
        <p>{t("staff.audit.description")}</p>
        <form className="form-stack form-stack--wide" onSubmit={submit}>
          <div className="filter-row">
            <label className="form-field">
              <span>{t("staff.validations.from")}</span>
              <input className="form-input" type="date" value={form.first} onChange={set("first")} />
            </label>
            <label className="form-field">
              <span>{t("staff.validations.to")}</span>
              <input className="form-input" type="date" value={form.last} onChange={set("last")} />
            </label>
          </div>
          <p className="form-hint">{t("staff.audit.periodHint")}</p>
          <div className="filter-row">
            <label className="form-field">
              <span>{t("staff.audit.entityType")}</span>
              <select className="form-input" value={form.entityType} onChange={set("entityType")}>
                <option value="">{t("staff.audit.anyEntity")}</option>
                {AUDIT_ENTITY_TYPES.map((type) => (
                  <option key={type} value={type}>
                    {t(ENTITY_KEY[type])}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-field">
              <span>{t("staff.audit.entityId")}</span>
              <input className="form-input" value={form.entityId} onChange={set("entityId")} />
            </label>
            <label className="form-field">
              <span>{t("staff.audit.actor")}</span>
              <input className="form-input" value={form.actor} onChange={set("actor")} />
            </label>
          </div>
          {rule && (
            <p className="feedback-error" role="alert">
              {t(rule)}
            </p>
          )}
          {/* "My changes" fills the actor; Apply sends the form, on the right as every staff form's submit. */}
          <div className="btn-row btn-row--end">
            {claims?.sub && (
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setForm((current) => ({ ...current, actor: claims.sub }))}
              >
                {t("staff.audit.mine")}
              </button>
            )}
            <button type="submit" className="btn-primary">
              {t("staff.audit.apply")}
            </button>
          </div>
        </form>

        {trail.first.error ? (
          <StaffReadError error={trail.first.error} onRetry={trail.first.reload} />
        ) : trail.first.loading || !trail.first.data ? (
          <Loading />
        ) : trail.items.length === 0 ? (
          <p>{t("staff.audit.none")}</p>
        ) : (
          <ul className="item-list staff-list">
            {trail.items.map((entry) => (
              <AuditItem key={entry.audit_entry_id} entry={entry} />
            ))}
          </ul>
        )}
        <LoadMore
          next={trail.next}
          loading={trail.loadingMore}
          error={trail.moreError}
          onLoad={() => void trail.loadMore()}
        />
      </section>
    </>
  );
}
