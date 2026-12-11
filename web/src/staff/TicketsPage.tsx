import { useCallback, useMemo, useState, type FormEvent } from "react";
import type { Ticket } from "../api/ticketing";
import { isNotServedYet, type StaffTicket, type TicketFilter } from "../api/ticketingAdmin";
import { Loading } from "../consultation/shared";
import { formatLisbonDateTime, lisbonDayRange } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { periodRule, UUID } from "./rules";
import { LoadMore, StaffReadError, StaffTitle, useStaff, useStaffPages, useStaffResource } from "./shared";

const STATES: Ticket["state"][] = ["issued", "expired", "exhausted"];

const STATE_KEY: Record<Ticket["state"], TranslationKey> = {
  issued: "tickets.state.issued",
  expired: "tickets.state.expired",
  exhausted: "tickets.state.exhausted",
};

function TicketDetails({ ticket, typeName }: { ticket: StaffTicket; typeName: string }) {
  const { t, locale } = useI18n();
  const state = STATE_KEY[ticket.state] ? t(STATE_KEY[ticket.state]) : ticket.state;
  return (
    <>
      <h4>
        {typeName} <span className={`status-tag status-tag--${ticket.state}`}>{state}</span>
      </h4>
      <dl className="detail-list">
        <dt>{t("staff.tickets.ticketId")}</dt>
        <dd>{ticket.ticket_id}</dd>
        <dt>{t("staff.tickets.owner")}</dt>
        <dd>{ticket.account_id}</dd>
        <dt>{t("staff.tickets.journeysLeft")}</dt>
        <dd>{ticket.remaining_journeys}</dd>
        <dt>{t("staff.tickets.purchasedAt")}</dt>
        <dd>{formatLisbonDateTime(ticket.purchased_at, locale)}</dd>
        <dt>{t("staff.tickets.validity")}</dt>
        <dd>
          {formatLisbonDateTime(ticket.valid_from, locale)} – {formatLisbonDateTime(ticket.valid_until, locale)}
        </dd>
      </dl>
    </>
  );
}

/** One ticket by its id (FR-TKT-10). */
function TicketLookup({ typeName }: { typeName: (id: string) => string }) {
  const { t } = useI18n();
  const { ticketing } = useStaff();
  const [input, setInput] = useState("");
  const [ticketId, setTicketId] = useState<string | null>(null);
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const ticket = useStaffResource(
    useMemo(
      () => (ticketId ? (tk: string) => ticketing.getTicket(tk, ticketId) : null),
      [ticketing, ticketId]
    )
  );
  const submit = (event: FormEvent) => {
    event.preventDefault();
    const value = input.trim();
    const valid = UUID.test(value);
    setRule(valid ? null : "staff.rule.ticketId");
    setTicketId(valid ? value.toLowerCase() : null);
  };

  return (
    <section className="card" aria-labelledby="ticket-lookup-heading">
      <h3 id="ticket-lookup-heading">{t("staff.tickets.lookup")}</h3>
      <form className="inline-form staff-lookup" onSubmit={submit}>
        <label className="form-field">
          <span>{t("staff.tickets.ticketId")}</span>
          <input className="form-input" value={input} onChange={(e) => setInput(e.target.value)} />
        </label>
        <button type="submit" className="btn-primary">
          {t("staff.tickets.lookupSubmit")}
        </button>
      </form>
      {rule && (
        <p className="feedback-error" role="alert">
          {t(rule)}
        </p>
      )}
      {!ticketId ? null : ticket.error ? (
        ticket.error.code === "NOT_FOUND" ? (
          <p role="alert">{t("staff.tickets.notFound")}</p>
        ) : (
          <StaffReadError error={ticket.error} onRetry={ticket.reload} />
        )
      ) : ticket.loading || !ticket.data ? (
        <Loading />
      ) : (
        <div data-testid="staff-ticket-found">
          <TicketDetails ticket={ticket.data} typeName={typeName(ticket.data.ticket_type_id)} />
        </div>
      )}
    </section>
  );
}

/**
 * Ticket search and lookup (FR-TKT-10). Both reads are planned in the contract (#125); until Ticketing
 * serves them, the screen says so and offers no lookup (TD-003).
 */
export function TicketsPage() {
  const { t } = useI18n();
  const { ticketing } = useStaff();
  const types = useStaffResource(useCallback(() => ticketing.listPublicTicketTypes(), [ticketing]));
  const [typeId, setTypeId] = useState("");
  const [accountId, setAccountId] = useState("");
  const [state, setState] = useState<Ticket["state"] | "">("");
  const [first, setFirst] = useState("");
  const [last, setLast] = useState("");
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const [filter, setFilter] = useState<TicketFilter>({});
  const search = useStaffPages<StaffTicket>(
    useCallback(
      async (tk: string, cursor?: string) => {
        const page = await ticketing.listTickets(tk, filter, cursor);
        return { items: page.items, next: page.next_cursor };
      },
      [ticketing, filter]
    )
  );
  const typeName = (id: string) => types.data?.find((x) => x.ticket_type_id === id)?.name ?? id;
  const notServed = Boolean(search.first.error && isNotServedYet(search.first.error));

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const account = accountId.trim();
    if (account && !UUID.test(account)) {
      setRule("staff.rule.accountId");
      return;
    }
    const periodBroken = first || last ? periodRule(first, last) : null;
    const range = first && last && !periodBroken ? lisbonDayRange(first, last) : null;
    setRule(periodBroken);
    if (periodBroken) {
      return;
    }
    setFilter({
      ticketTypeId: typeId || undefined,
      accountId: account ? account.toLowerCase() : undefined,
      state: state || undefined,
      from: range?.from,
      until: range?.until,
    });
  };

  if (notServed) {
    return (
      <>
        <StaffTitle>{t("staff.tickets.title")}</StaffTitle>
        <section className="card" aria-labelledby="page-heading">
          <p className="feedback-warning" role="status">
            {t("staff.tickets.notServed")}
          </p>
        </section>
      </>
    );
  }

  return (
    <>
      <StaffTitle>{t("staff.tickets.title")}</StaffTitle>
      <TicketLookup typeName={typeName} />
      <section className="card" aria-labelledby="ticket-search-heading">
        <h3 id="ticket-search-heading">{t("staff.tickets.searchTitle")}</h3>
        <form className="form-stack form-stack--wide" onSubmit={submit}>
          <div className="filter-row">
            <label className="form-field">
              <span>{t("staff.tickets.type")}</span>
              <select className="form-input" value={typeId} onChange={(e) => setTypeId(e.target.value)}>
                <option value="">{t("staff.tickets.anyType")}</option>
                {(types.data ?? []).map((type) => (
                  <option key={type.ticket_type_id} value={type.ticket_type_id}>
                    {type.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-field">
              <span>{t("staff.tickets.state")}</span>
              <select
                className="form-input"
                value={state}
                onChange={(e) => setState(e.target.value as Ticket["state"] | "")}
              >
                <option value="">{t("staff.tickets.anyState")}</option>
                {STATES.map((s) => (
                  <option key={s} value={s}>
                    {t(STATE_KEY[s])}
                  </option>
                ))}
              </select>
            </label>
            <label className="form-field">
              <span>{t("staff.tickets.owner")}</span>
              <input className="form-input" value={accountId} onChange={(e) => setAccountId(e.target.value)} />
            </label>
          </div>
          <div className="filter-row">
            <label className="form-field">
              <span>{t("staff.tickets.purchasedFrom")}</span>
              <input className="form-input" type="date" value={first} onChange={(e) => setFirst(e.target.value)} />
            </label>
            <label className="form-field">
              <span>{t("staff.tickets.purchasedTo")}</span>
              <input className="form-input" type="date" value={last} onChange={(e) => setLast(e.target.value)} />
            </label>
          </div>
          {rule && (
            <p className="feedback-error" role="alert">
              {t(rule)}
            </p>
          )}
          <div className="btn-row btn-row--end">
            <button type="submit" className="btn-primary">
              {t("staff.tickets.search")}
            </button>
          </div>
        </form>
        {search.first.error ? (
          <StaffReadError error={search.first.error} onRetry={search.first.reload} />
        ) : search.first.loading || !search.first.data ? (
          <Loading />
        ) : search.items.length === 0 ? (
          <p>{t("staff.tickets.none")}</p>
        ) : (
          <ul className="item-list staff-list">
            {search.items.map((ticket) => (
              <li key={ticket.ticket_id} data-testid="staff-ticket">
                <TicketDetails ticket={ticket} typeName={typeName(ticket.ticket_type_id)} />
              </li>
            ))}
          </ul>
        )}
        <LoadMore
          next={search.next}
          loading={search.loadingMore}
          error={search.moreError}
          onLoad={() => void search.loadMore()}
        />
      </section>
    </>
  );
}
