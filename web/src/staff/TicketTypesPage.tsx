import { useCallback, useId, useMemo, useState, type FormEvent } from "react";
import type { Money, TicketType } from "../api/ticketing";
import { isNotServedYet, isPublished, type StaffTicketType, type TicketTypeInput } from "../api/ticketingAdmin";
import { Loading } from "../consultation/shared";
import { localeTag } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { ticketTypeBody, type TicketTypeDraft } from "./rules";
import {
  ConfirmBox,
  PanelToggle,
  RowPanel,
  type RowPanelState,
  type Feedback,
  RowFeedback,
  StaffReadError,
  StaffTitle,
  TableScroll,
  useDraftKey,
  useRowPanel,
  useStaff,
  useStaffResource,
  useStaffWrite,
  WriteFeedback,
} from "./shared";
import { useListSearch } from "../shell/ListSearch";
import { useShowMore } from "../shell/ShowMore";

export function formatMoney(price: Money, locale: string): string {
  return new Intl.NumberFormat(localeTag(locale), { style: "currency", currency: price.currency }).format(
    price.amount / 100
  );
}

const draftOf = (type?: TicketType): TicketTypeDraft => ({
  name: type?.name ?? "",
  price: type ? (type.price.amount / 100).toFixed(2) : "",
  validityMinutes: type ? String(type.validity_minutes) : "",
  permittedJourneys: type ? String(type.permitted_journeys) : "",
  conditions: type?.conditions ?? "",
  active: type?.active ?? true,
});

/** Ticket type terms (FR-TKT-01); the price is typed in euros and sent in cents. */
function TicketTypeForm({
  initial,
  submitLabel,
  busy,
  showActive,
  onSubmit,
  onCancel,
}: {
  initial: TicketTypeDraft;
  submitLabel: string;
  busy: boolean;
  showActive: boolean;
  onSubmit: (body: TicketTypeInput) => void;
  onCancel?: () => void;
}) {
  const { t } = useI18n();
  const [draft, setDraft] = useState(initial);
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const priceHint = useId();
  const field = (name: keyof TicketTypeDraft) => (e: { target: { value: string } }) => {
    const value = e.target.value;
    setDraft((current) => ({ ...current, [name]: value }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const result = ticketTypeBody(draft);
    setRule("rule" in result ? result.rule : null);
    if ("body" in result) {
      onSubmit(result.body);
    }
  };

  return (
    <form className="form-stack" onSubmit={submit}>
      <label className="form-field">
        <span>{t("staff.ticketTypes.name")}</span>
        <input className="form-input" value={draft.name} onChange={field("name")} />
      </label>
      <label className="form-field">
        <span>{t("staff.ticketTypes.price")}</span>
        <input
          className="form-input"
          inputMode="decimal"
          value={draft.price}
          aria-describedby={priceHint}
          onChange={field("price")}
        />
      </label>
      <p id={priceHint} className="form-hint">
        {t("staff.ticketTypes.priceHint")}
      </p>
      <label className="form-field">
        <span>{t("staff.ticketTypes.validity")}</span>
        <input
          className="form-input"
          type="number"
          min={1}
          step={1}
          value={draft.validityMinutes}
          onChange={field("validityMinutes")}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.ticketTypes.journeys")}</span>
        <input
          className="form-input"
          type="number"
          min={1}
          step={1}
          value={draft.permittedJourneys}
          onChange={field("permittedJourneys")}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.ticketTypes.conditions")}</span>
        <textarea className="form-input" value={draft.conditions} onChange={field("conditions")} />
      </label>
      {showActive && (
        <label className="form-field--inline">
          <input
            type="checkbox"
            checked={draft.active}
            onChange={(e) => {
              const active = e.target.checked;
              setDraft((current) => ({ ...current, active }));
            }}
          />{" "}
          {t("staff.ticketTypes.availableForPurchase")}
        </label>
      )}
      {rule && (
        <p className="feedback-error" role="alert">
          {t(rule)}
        </p>
      )}
      <div className="btn-row btn-row--end">
        {onCancel && (
          <button type="button" className="btn-secondary" onClick={onCancel}>
            {t("staff.cancel")}
          </button>
        )}
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? t("staff.sending") : submitLabel}
        </button>
      </div>
    </form>
  );
}

const TYPE_COLUMNS = 7;

/** One type's row, and under it its new terms or the deactivation question when open (TD-017). */
function TypeRow({
  type,
  busy,
  feedback,
  panel,
  onReplace,
}: {
  type: StaffTicketType;
  busy: boolean;
  feedback: Feedback | null;
  panel: RowPanelState<"edit" | "deactivate">;
  onReplace: (input: TicketTypeInput, done: TranslationKey) => void;
}) {
  const { t, locale } = useI18n();
  const status = (
    <span className={`status-tag status-tag--${type.active ? "active" : "deactivated"}`}>
      {t(type.active ? "staff.ticketTypes.active" : "staff.ticketTypes.inactive")}
    </span>
  );
  if (!isPublished(type)) {
    return (
      <tr data-testid="staff-ticket-type">
        <th scope="row">
          <span className="staff-table__text">
            {type.ticket_type_id}
          </span>
          <span className="staff-table__note">{t("staff.ticketTypes.noRevision")}</span>
        </th>
        <td className="staff-table__blank">—</td>
        <td className="staff-table__blank">—</td>
        <td className="staff-table__blank">—</td>
        <td className="staff-table__blank">—</td>
        <td className="staff-table__status">{status}</td>
        <td className="staff-table__actions staff-table__blank" />
      </tr>
    );
  }
  const terms = (active: boolean): TicketTypeInput => ({
    name: type.name,
    price: type.price,
    validity_minutes: type.validity_minutes,
    permitted_journeys: type.permitted_journeys,
    conditions: type.conditions,
    active,
  });
  const id = type.ticket_type_id;
  const panelId = `type-panel-${id}`;
  return (
    <>
      <tr data-testid="staff-ticket-type">
        <th scope="row">
          <span className="staff-table__text">
            {type.name}
          </span>
          {type.conditions && (
            <span className="staff-table__note" title={type.conditions}>
              {type.conditions}
            </span>
          )}
        </th>
        <td className="staff-table__nowrap">{formatMoney(type.price, locale)}</td>
        <td className="staff-table__nowrap">
          {type.validity_minutes} {t("staff.ticketTypes.minutes")}
        </td>
        <td data-label={t("staff.col.journeys")}>{type.permitted_journeys}</td>
        <td data-label={t("staff.col.revision")}>{type.revision}</td>
        <td className="staff-table__status">{status}</td>
        <td className="staff-table__actions">
          <div className="btn-row">
            <PanelToggle
              text={t("staff.edit")}
              item={type.name}
              panelId={panelId}
              open={panel.isOpen(id, "edit")}
              disabled={busy}
              onToggle={() => panel.toggle(id, "edit")}
            />
            {type.active ? (
              <PanelToggle
                text={t("staff.ticketTypes.deactivate")}
                item={type.name}
                panelId={panelId}
                open={panel.isOpen(id, "deactivate")}
                disabled={busy}
                onToggle={() => panel.toggle(id, "deactivate")}
              />
            ) : (
              <button
                type="button"
                className="btn-secondary"
                disabled={busy}
                aria-label={`${t("staff.ticketTypes.reactivate")} ${type.name}`}
                onClick={() => onReplace(terms(true), "staff.ticketTypes.reactivated")}
              >
                {t("staff.ticketTypes.reactivate")}
              </button>
            )}
          </div>
        </td>
      </tr>
      {panel.isOpen(id, "edit") && (
        <RowPanel id={panelId} columns={TYPE_COLUMNS}>
          <p className="form-hint staff-panel-hint">{t("staff.ticketTypes.revisionHint")}</p>
          <TicketTypeForm
            initial={draftOf(type)}
            submitLabel={t("staff.ticketTypes.publishRevision")}
            busy={busy}
            showActive={false}
            onCancel={panel.close}
            onSubmit={(input) => {
              panel.close();
              onReplace(input, "staff.ticketTypes.revised");
            }}
          />
        </RowPanel>
      )}
      {type.active && panel.isOpen(id, "deactivate") && (
        <RowPanel id={panelId} columns={TYPE_COLUMNS}>
          <ConfirmBox
            label={`${t("staff.ticketTypes.deactivate")} ${type.name}`}
            question={t("staff.ticketTypes.deactivateQuestion")}
            confirmLabel={t("staff.ticketTypes.deactivate")}
            busy={busy}
            danger
            onCancel={panel.close}
            onConfirm={() => {
              panel.close();
              onReplace(terms(false), "staff.ticketTypes.deactivated");
            }}
          />
        </RowPanel>
      )}
      <RowFeedback feedback={feedback} at={id} columns={TYPE_COLUMNS} />
    </>
  );
}

/**
 * Ticket types, including inactive ones, with creation, revisions and (de)activation (FR-TKT-01,
 * FR-TKT-09, FR-TKT-10). Until Ticketing serves the staff list, the public catalogue stands in (TD-003).
 */
export function TicketTypesPage() {
  const { t } = useI18n();
  const { ticketing, token } = useStaff();
  const [formKey, setFormKey] = useState(0);
  const staffList = useStaffResource(
    useCallback((tk: string) => ticketing.listTicketTypes(tk), [ticketing])
  );
  const fallback = Boolean(staffList.error && isNotServedYet(staffList.error));
  const publicList = useStaffResource(
    useMemo(() => (fallback ? () => ticketing.listPublicTicketTypes() : null), [fallback, ticketing])
  );
  const list = fallback ? publicList : staffList;
  const types: StaffTicketType[] = list.data ?? [];
  const reload = fallback ? publicList.reload : staffList.reload;
  const { busy, feedback, run } = useStaffWrite();
  const { keyFor, reset } = useDraftKey();
  const panel = useRowPanel<"edit" | "deactivate">();

  const create = (input: TicketTypeInput) => {
    const key = keyFor(input);
    void run(() => ticketing.createTicketType(token, input, key), {
      write: "keyed-create",
      done: "staff.ticketTypes.created",
      reload,
      onSuccess: () => {
        reset();
        setFormKey((n) => n + 1);
      },
    });
  };
  const replace = (typeId: string) => (input: TicketTypeInput, done: TranslationKey) =>
    void run(() => ticketing.replaceTicketType(token, typeId, input), { write: "change", done, reload, at: typeId });

  // Searched in the browser; the form stays under the top bar (redesign-web-shell TD-014).
  const typeSearch = useListSearch(
    types,
    (type) => (isPublished(type) ? type.name : type.ticket_type_id),
    t("staff.ticketTypes.search")
  );
  const { visible: shownTypes, more: shownTypesMore, listRef: shownTypesRef } = useShowMore(
    typeSearch.results,
    typeSearch.query
  );

  return (
    <>
      <StaffTitle>{t("staff.ticketTypes.title")}</StaffTitle>
      <section className="card" aria-labelledby="ticket-type-create-heading">
        <h3 id="ticket-type-create-heading">{t("staff.ticketTypes.create")}</h3>
        <TicketTypeForm
          key={formKey}
          initial={draftOf()}
          submitLabel={t("staff.ticketTypes.createSubmit")}
          busy={busy}
          showActive
          onSubmit={create}
        />
        <WriteFeedback feedback={feedback} />
      </section>
      <section className="card" aria-labelledby="ticket-type-list-heading">
        <h3 id="ticket-type-list-heading">{t("staff.ticketTypes.listTitle")}</h3>
        {fallback && (
          <p className="feedback-warning" role="status">
            {t("staff.ticketTypes.inactiveNotServed")}
          </p>
        )}
        {typeSearch.form}
        {list.error ? (
          <StaffReadError error={list.error} onRetry={reload} />
        ) : list.loading || !list.data ? (
          <Loading />
        ) : types.length === 0 ? (
          <p>{t("staff.ticketTypes.none")}</p>
        ) : shownTypes.length === 0 ? (
          typeSearch.noMatch
        ) : (
          <>
            <TableScroll>
              <table className="data-table staff-table">
                <thead>
                  <tr>
                    <th scope="col">{t("staff.ticketTypes.name")}</th>
                    <th scope="col">{t("staff.col.price")}</th>
                    <th scope="col">{t("staff.col.duration")}</th>
                    <th scope="col">{t("staff.col.journeys")}</th>
                    <th scope="col">{t("staff.col.revision")}</th>
                    <th scope="col">{t("staff.col.status")}</th>
                    <th scope="col" className="staff-table__actions">
                      <span className="visually-hidden">{t("staff.col.actions")}</span>
                    </th>
                  </tr>
                </thead>
                <tbody ref={shownTypesRef}>
                  {shownTypes.map((type) => (
                    <TypeRow
                      key={`${type.ticket_type_id}-${type.revision}-${type.active}`}
                      type={type}
                      busy={busy}
                      feedback={feedback}
                      panel={panel}
                      onReplace={replace(type.ticket_type_id)}
                    />
                  ))}
                </tbody>
              </table>
            </TableScroll>
            {shownTypesMore}
          </>
        )}
      </section>
    </>
  );
}
