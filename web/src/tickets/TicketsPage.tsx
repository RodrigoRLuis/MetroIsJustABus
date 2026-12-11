import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ApiError, generateCorrelationId, toApiError } from "../api/client";
import type { Money, Ticket, TicketingClient, TicketType, Validation } from "../api/ticketing";
import { useResource } from "../api/useResource";
import { useAuth } from "../auth/AuthContext";
import { instant } from "../api/coreNetwork";
import { isUnavailable, Link, Loading, useConsultation } from "../consultation/shared";
import { formatLisbonDateTime, localeTag } from "../format/time";
import { fill, useI18n } from "../i18n";
import { NavLink } from "../router";
import { useListSearch } from "../shell/ListSearch";
import { useShowMore } from "../shell/ShowMore";
import type { TranslationKey } from "../i18n/en";
import {
  clearIntent,
  loadIntent,
  purchaseFailure,
  saveIntent,
  type PurchaseIntent,
} from "./purchase";
import {
  boardingFailure,
  clearBoarding,
  loadBoarding,
  saveBoarding,
  type BoardingFailure,
  type BoardingIntent,
} from "./boarding";
import { BoardTicket, type BoardingChoice } from "./BoardTicket";
import { SubTabs } from "../shell/SubTabs";

type Translate = (key: TranslationKey) => string;

export function formatMoney(price: Money, locale: string): string {
  return new Intl.NumberFormat(localeTag(locale), {
    style: "currency",
    currency: price.currency,
  }).format(price.amount / 100);
}

/** Whole days or hours when the validity divides evenly, otherwise minutes. */
export function formatValidity(minutes: number, t: Translate): string {
  if (minutes % 1440 === 0) {
    const days = minutes / 1440;
    return `${days} ${t(days === 1 ? "tickets.unit.day" : "tickets.unit.days")}`;
  }
  if (minutes % 60 === 0) {
    const hours = minutes / 60;
    return `${hours} ${t(hours === 1 ? "tickets.unit.hour" : "tickets.unit.hours")}`;
  }
  return `${minutes} ${t("tickets.unit.minutes")}`;
}

// The contract's states (#36). A state added later shows its code, so it is never hidden (TD-003).
const STATE_KEY: Record<string, TranslationKey | undefined> = {
  issued: "tickets.state.issued",
  expired: "tickets.state.expired",
  exhausted: "tickets.state.exhausted",
};

/** A failed Ticketing read: a translated message, the correlation ID and a retry. */
export function TicketingError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const { t } = useI18n();
  return (
    <div className="feedback-error" role="alert">
      <p>
        {isUnavailable(error) || error.status === 503
          ? t("tickets.error.unavailable")
          : t("consult.error.generic")}
        {error.correlationId ? ` (${t("status.correlationId")}: ${error.correlationId})` : ""}
      </p>
      <button type="button" className="btn-secondary" onClick={onRetry}>
        {t("status.retry")}
      </button>
    </div>
  );
}

/** One whole sentence per rejection reason of ticketing-v1.yaml (FR-VAL-03). */
const REJECTION_KEY: Record<string, TranslationKey> = {
  TICKET_NOT_YET_VALID: "board.rejected.notYetValid",
  TICKET_EXPIRED: "board.rejected.expired",
  TICKET_EXHAUSTED: "board.rejected.exhausted",
  TRIP_CANCELLED: "board.rejected.tripCancelled",
  TRIP_WITHDRAWN: "board.rejected.tripWithdrawn",
  TRIP_OUTSIDE_BOARDING_WINDOW: "board.rejected.outsideWindow",
};

const FAILURE_KEY: Record<Exclude<BoardingFailure, "unconfirmed" | "expired">, TranslationKey> = {
  stopOutsideTrip: "board.stopOutsideTrip",
  notFound: "board.notFound",
  failed: "board.failed",
};

type Boarding =
  | { kind: "idle" }
  | { kind: "choosing"; ticketId: string }
  | { kind: "submitting"; intent: BoardingIntent }
  | { kind: "unconfirmed"; intent: BoardingIntent; error: ApiError | null }
  | { kind: "decided"; ticketId: string; validation: Validation }
  | { kind: "failed"; ticketId: string; failure: keyof typeof FAILURE_KEY; error: ApiError };

/** A ticket that can still board: issued with a journey left. Ticketing still checks its validity window. */
export const canBoard = (ticket: Ticket) => ticket.state === "issued" && ticket.remaining_journeys > 0;

type Phase =
  | { kind: "idle" }
  | { kind: "confirm"; typeId: string }
  | { kind: "submitting"; intent: PurchaseIntent }
  | { kind: "unconfirmed"; intent: PurchaseIntent; error: ApiError | null }
  | { kind: "purchased" }
  | { kind: "declined"; typeId: string; error: ApiError }
  | { kind: "cancelled"; error: ApiError }
  | { kind: "unavailable"; error: ApiError }
  | { kind: "failed"; error: ApiError };

/** Ticket types, buying a ticket and the passenger's own tickets (FR-TKT-02 to FR-TKT-06). */
/**
 * Tickets as two tabs: Buy tickets at /tickets, the catalogue anyone can read, and My tickets at /tickets/mine
 * (redesign-web-shell TD-010). The purchase and boarding state lives here, above both tabs, so switching tabs keeps
 * a purchase's outcome.
 */
export function TicketsPage({ ticketing, tab }: { ticketing: TicketingClient; tab: "buy" | "mine" }) {
  const { t, locale } = useI18n();
  const { token, claims, sessionExpired, expireSession } = useAuth();
  const passengerToken = claims?.role === "passenger" ? token : null;
  const accountId = passengerToken ? (claims?.sub ?? null) : null;

  const types = useResource(useCallback(() => ticketing.listTicketTypes(), [ticketing]));
  const tickets = useResource(
    useMemo(
      () => (passengerToken ? () => ticketing.listTickets(passengerToken) : null),
      [ticketing, passengerToken]
    )
  );

  // A purchase left unconfirmed before a reload is offered again, to its own account only.
  const [phase, setPhase] = useState<Phase>(() => {
    const saved = accountId ? loadIntent(accountId) : null;
    return saved ? { kind: "unconfirmed", intent: saved, error: null } : { kind: "idle" };
  });
  // Buy and Cancel replace the focused button, so focus moves to the button that takes its place: Confirm payment
  // when the confirmation opens, and the type's Buy again on Cancel. Otherwise keyboard focus falls back to the
  // top of the page (NFR-USA-03).
  const refocusBuy = useRef<string | null>(null);
  // Stable, so it focuses once when the button mounts and not again on every render.
  const focusOnMount = useCallback((button: HTMLButtonElement | null) => button?.focus(), []);

  // A boarding left unconfirmed before a reload is offered again, to its own account only (TD-002).
  const [boarding, setBoarding] = useState<Boarding>(() => {
    const saved = accountId ? loadBoarding(accountId) : null;
    return saved ? { kind: "unconfirmed", intent: saved, error: null } : { kind: "idle" };
  });
  const { nowSeconds, navigate } = useConsultation();

  useEffect(() => {
    if (tickets.error?.status === 401) {
      expireSession();
    }
  }, [tickets.error, expireSession]);

  const typeName = (typeId: string) => {
    const type = types.data?.find((candidate) => candidate.ticket_type_id === typeId);
    if (type) {
      return type.name;
    }
    return types.data
      ? t("tickets.typeNotSold")
      : types.error
        ? t("tickets.typeNameUnavailable")
        : t("consult.loading");
  };

  const submit = async (intent: PurchaseIntent) => {
    if (!passengerToken) {
      return;
    }
    setPhase({ kind: "submitting", intent });
    try {
      await ticketing.purchase(passengerToken, intent.ticketTypeId, intent.key);
      clearIntent(intent.accountId);
      setPhase({ kind: "purchased" });
      tickets.reload();
    } catch (reason) {
      const error = toApiError(reason);
      const failure = purchaseFailure(error);
      if (failure === "unconfirmed") {
        setPhase({ kind: "unconfirmed", intent, error });
        return;
      }
      if (failure === "expired") {
        // The intent stays saved, so the same account can retry it after signing in again.
        setPhase({ kind: "idle" });
        expireSession();
        return;
      }
      // A definitive answer from Ticketing: the intent is settled and its key is not reused.
      clearIntent(intent.accountId);
      if (failure === "declined") {
        setPhase({ kind: "declined", typeId: intent.ticketTypeId, error });
      } else if (failure === "cancelled") {
        setPhase({ kind: "cancelled", error });
      } else if (failure === "unavailable") {
        setPhase({ kind: "unavailable", error });
        types.reload();
      } else {
        setPhase({ kind: "failed", error });
      }
    }
  };

  // Each confirmed purchase is a new intent with a new key; retries reuse the intent (TD-002).
  const startPurchase = (typeId: string) => {
    if (!accountId) {
      return;
    }
    const intent = { accountId, ticketTypeId: typeId, key: generateCorrelationId() };
    saveIntent(intent);
    void submit(intent);
  };

  const sendBoarding = async (intent: BoardingIntent) => {
    if (!passengerToken) {
      return;
    }
    setBoarding({ kind: "submitting", intent });
    try {
      const validation = await ticketing.validate(passengerToken, intent.input, intent.key);
      clearBoarding(intent.accountId);
      setBoarding({ kind: "decided", ticketId: intent.input.ticket_id, validation });
      tickets.reload();
    } catch (reason) {
      const error = toApiError(reason);
      const failure = boardingFailure(error);
      if (failure === "unconfirmed") {
        setBoarding({ kind: "unconfirmed", intent, error });
        return;
      }
      if (failure === "expired") {
        // Kept saved, so the same account retries it with the same key after signing in again.
        setBoarding({ kind: "idle" });
        expireSession();
        return;
      }
      // A definitive answer: the key is not reused, and nothing was recorded.
      clearBoarding(intent.accountId);
      setBoarding({ kind: "failed", ticketId: intent.input.ticket_id, failure, error });
    }
  };

  // Each Validate is a new attempt with a new key and the instant it was pressed; a retry reuses both. The
  // form is shown only while choosing, so a second click or another ticket cannot start one meanwhile.
  const startBoarding = (ticketId: string, choice: BoardingChoice) => {
    if (!accountId) {
      return;
    }
    const validatedAt = new Date(nowSeconds() * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
    const intent: BoardingIntent = {
      accountId,
      key: generateCorrelationId(),
      input: { ticket_id: ticketId, trip_id: choice.tripId, stop_id: choice.stopId, validated_at: validatedAt },
    };
    saveBoarding(intent);
    void sendBoarding(intent);
  };

  const boardingBusy = boarding.kind === "submitting" || boarding.kind === "unconfirmed";

  const boardingArea = (ticket: Ticket, name: string) => {
    if (!accountId) {
      return null;
    }
    const mine = (id: string) => id === ticket.ticket_id;
    switch (boarding.kind) {
      case "choosing":
        if (mine(boarding.ticketId)) {
          return (
            <BoardTicket
              ticketName={name}
              busy={boardingBusy}
              onBoard={(choice) => startBoarding(ticket.ticket_id, choice)}
              onCancel={() => setBoarding({ kind: "idle" })}
            />
          );
        }
        break;
      case "submitting":
        if (mine(boarding.intent.input.ticket_id)) {
          return <p role="status">{t("board.processing")}</p>;
        }
        break;
      // The boarding may have been recorded, so it cannot be dismissed: only a retry with the same key gets
      // Ticketing's answer. Other boardings wait until then (FR-VAL-06, TD-002).
      case "unconfirmed":
        if (mine(boarding.intent.input.ticket_id)) {
          return (
            <div className="feedback-error" role="alert">
              <p>
                {t("board.unconfirmed")}
                {correlation(boarding.error)}
              </p>
              <p>{t("board.unconfirmedBlocks")}</p>
              <button type="button" className="btn-primary" onClick={() => void sendBoarding(boarding.intent)}>
                {t("board.retry")}
              </button>
            </div>
          );
        }
        break;
      case "decided":
        if (mine(boarding.ticketId)) {
          const { decision, reason_code: code } = boarding.validation;
          // Own keys only, so a code such as `constructor` is shown as a code, not looked up on the prototype.
          const reasonKey = code && Object.hasOwn(REJECTION_KEY, code) ? REJECTION_KEY[code] : undefined;
          return (
            <div className={decision === "accepted" ? "feedback-ok" : "feedback-error"} role="status">
              <p>
                {decision === "accepted"
                  ? t("board.accepted")
                  : reasonKey
                    ? t(reasonKey)
                    : fill(t("board.rejected.other"), { code: code ?? "" })}
              </p>
              <button type="button" className="btn-secondary" onClick={() => setBoarding({ kind: "idle" })}>
                {t("board.done")}
              </button>
            </div>
          );
        }
        break;
      case "failed":
        if (mine(boarding.ticketId)) {
          return (
            <div className="feedback-error" role="alert">
              <p>
                {t(FAILURE_KEY[boarding.failure])}
                {correlation(boarding.error)}
              </p>
              <button
                type="button"
                className="btn-secondary"
                onClick={() => setBoarding({ kind: "choosing", ticketId: ticket.ticket_id })}
              >
                {t("board.chooseAgain")}
              </button>
            </div>
          );
        }
        break;
    }
    if (!canBoard(ticket)) {
      return null;
    }
    return (
      <button
        type="button"
        className="btn-primary"
        disabled={boardingBusy}
        aria-label={`${t("board.button")} ${name}`}
        onClick={() => setBoarding({ kind: "choosing", ticketId: ticket.ticket_id })}
      >
        {t("board.button")}
      </button>
    );
  };

  const busy = phase.kind === "submitting" || phase.kind === "unconfirmed";
  const correlation = (error: ApiError | null) =>
    error?.correlationId ? ` (${t("status.correlationId")}: ${error.correlationId})` : "";

  const feedback = () => {
    switch (phase.kind) {
      case "submitting":
        return <p role="status">{t("tickets.processing")}</p>;
      // The request may still commit, so the intent cannot be dismissed: only a retry with the same
      // key gets Ticketing's definitive answer. Other purchases wait until then (TD-002, FR-TKT-05).
      case "unconfirmed":
        return (
          <div className="feedback-error" role="alert">
            <p>
              {typeName(phase.intent.ticketTypeId)}: {t("tickets.unconfirmed")}
              {correlation(phase.error)}
            </p>
            <p>{t(phase.error?.code === "PURCHASE_RECONCILIATION_REQUIRED"
              ? "tickets.reconciliationRequired"
              : "tickets.unconfirmedBlocks")}</p>
            <button
              type="button"
              className="btn-primary"
              onClick={() => void submit(phase.intent)}
            >
              {t("tickets.retryPurchase")}
            </button>
          </div>
        );
      case "purchased":
        return (
          <div className="feedback-ok" role="status">
            {t("tickets.purchased")}
          </div>
        );
      case "declined":
        return (
          <div className="feedback-error" role="alert">
            <p>
              {t("tickets.declined")}
              {correlation(phase.error)}
            </p>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => setPhase({ kind: "confirm", typeId: phase.typeId })}
            >
              {t("tickets.tryAgain")}
            </button>
          </div>
        );
      case "unavailable":
        return (
          <div className="feedback-error" role="alert">
            {t("tickets.unavailable")}
            {correlation(phase.error)}
          </div>
        );
      case "cancelled":
        return (
          <div className="feedback-error" role="alert">
            {t("tickets.cancelled")}
            {correlation(phase.error)}
          </div>
        );
      case "failed":
        return (
          <div className="feedback-error" role="alert">
            {t("tickets.failed")}
            {correlation(phase.error)}
          </div>
        );
      default:
        return null;
    }
  };

  // Both lists are searched in the browser (redesign-web-shell TD-014).
  const typeSearch = useListSearch(types.data, (type) => `${type.name} ${type.conditions}`, t("tickets.typeSearch"));
  const { visible: shownTypes, more: moreTypes, listRef: typesRef } = useShowMore(
    typeSearch.results,
    typeSearch.query
  );
  const newestFirst = useMemo(
    () => (tickets.data ? [...tickets.data].sort((a, b) => instant(b.valid_from) - instant(a.valid_from)) : null),
    [tickets.data]
  );
  const ticketSearch = useListSearch(
    newestFirst,
    (ticket) => {
      const stateKey = STATE_KEY[ticket.state];
      return `${typeName(ticket.ticket_type_id)} ${stateKey ? t(stateKey) : ticket.state}`;
    },
    t("tickets.ticketSearch")
  );
  const { visible: shownTickets, more: moreTickets, listRef: ticketsRef } = useShowMore(
    ticketSearch.results,
    ticketSearch.query
  );

  const buyArea = (type: TicketType) => {
    // A visitor's Buy is a link to the sign-in (redesign-web-shell TD-012); its name says so, and the visible
    // "Buy" starts it (WCAG 2.5.3). A staff account, which cannot buy, gets nothing.
    if (!token) {
      return (
        <NavLink
          to="/account"
          currentPath=""
          onNavigate={navigate}
          className="btn-primary btn-link"
          ariaLabel={fill(t("tickets.buySignInFirst"), { name: type.name })}
        >
          {t("tickets.buy")}
        </NavLink>
      );
    }
    if (!accountId) {
      return null;
    }
    if (phase.kind === "confirm" && phase.typeId === type.ticket_type_id) {
      return (
        <div className="purchase-confirm" role="group" aria-label={`${t("tickets.buy")} ${type.name}`}>
          <p>
            {t("tickets.confirmAmount")} <strong>{formatMoney(type.price, locale)}</strong>
          </p>
          <p>{t("tickets.simulatedNote")}</p>
          <div className="btn-row">
            <button
              type="button"
              className="btn-primary"
              ref={focusOnMount}
              onClick={() => startPurchase(type.ticket_type_id)}
            >
              {t("tickets.confirmPay")}
            </button>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => {
                refocusBuy.current = type.ticket_type_id;
                setPhase({ kind: "idle" });
              }}
            >
              {t("tickets.cancel")}
            </button>
          </div>
        </div>
      );
    }
    return (
      <button
        type="button"
        className="btn-primary"
        disabled={busy}
        aria-label={`${t("tickets.buy")} ${type.name}`}
        ref={(button) => {
          if (button && refocusBuy.current === type.ticket_type_id) {
            refocusBuy.current = null;
            button.focus();
          }
        }}
        onClick={() => setPhase({ kind: "confirm", typeId: type.ticket_type_id })}
      >
        {t("tickets.buy")}
      </button>
    );
  };

  const expired = sessionExpired && (
    <div className="feedback-error" role="alert">
      {t("auth.sessionExpired")}
    </div>
  );

  return (
    <>
      <SubTabs
        label={t("tickets.tabs")}
        tabs={[
          { to: "/tickets", label: t("tickets.tab.buy") },
          { to: "/tickets/mine", label: t("tickets.mineTitle") },
        ]}
        path={tab === "buy" ? "/tickets" : "/tickets/mine"}
        navigate={navigate}
      />
      {tab === "buy" ? (
        <section className="card" aria-labelledby="page-heading">
          <h2 id="page-heading">{t("tickets.typesTitle")}</h2>
          <p>{t("tickets.typesDescription")}</p>
          {expired}
          {!token && <p>{t("tickets.signInToBuy")}</p>}
          {claims?.role === "staff" && <p role="note">{t("tickets.passengerOnly")}</p>}
          {feedback()}

          {typeSearch.form}
          {types.error ? (
            <TicketingError error={types.error} onRetry={types.reload} />
          ) : types.loading || !types.data ? (
            <Loading />
          ) : types.data.length === 0 ? (
            <p>{t("tickets.noTypes")}</p>
          ) : shownTypes.length === 0 ? (
            typeSearch.noMatch
          ) : (
            <>
              <ul ref={typesRef} className="item-list ticket-list">
                {shownTypes.map((type) => (
                  <li key={type.ticket_type_id}>
                    <h3>{type.name}</h3>
                    <dl className="profile-list">
                      <dt>{t("tickets.price")}</dt>
                      <dd>{formatMoney(type.price, locale)}</dd>
                      <dt>{t("tickets.validity")}</dt>
                      <dd>{formatValidity(type.validity_minutes, t)}</dd>
                      <dt>{t("tickets.journeys")}</dt>
                      <dd>{type.permitted_journeys}</dd>
                      <dt>{t("tickets.conditions")}</dt>
                      <dd>{type.conditions}</dd>
                    </dl>
                    {buyArea(type)}
                  </li>
                ))}
              </ul>
              {moreTypes}
            </>
          )}
        </section>
      ) : (
        <section className="card" aria-labelledby="my-tickets-heading">
          <h2 id="my-tickets-heading">{t("tickets.mineTitle")}</h2>
          {expired}
          {!token && (
            <p>
              {/* "Sign in" is the link itself, inside the sentence (redesign-web-shell TD-012). */}
              {t("tickets.signInToSee")
                .split(/(\{signIn\})/)
                .map((part, index) =>
                  part === "{signIn}" ? (
                    <Link key={index} to="/account">
                      <strong>{t("tickets.signInLink")}</strong>
                    </Link>
                  ) : (
                    part
                  )
                )}
            </p>
          )}
          {claims?.role === "staff" && <p role="note">{t("tickets.minePassengerOnly")}</p>}
          {passengerToken && ticketSearch.form}
          {!passengerToken ? null : tickets.error ? (
            <TicketingError error={tickets.error} onRetry={tickets.reload} />
          ) : tickets.loading || !tickets.data ? (
            <Loading />
          ) : tickets.data.length === 0 ? (
            <p>{t("tickets.noTickets")}</p>
          ) : shownTickets.length === 0 ? (
            ticketSearch.noMatch
          ) : (
            <>
              <ul ref={ticketsRef} className="item-list ticket-list">
                {shownTickets.map((ticket) => (
                  <TicketItem key={ticket.ticket_id} ticket={ticket} name={typeName(ticket.ticket_type_id)}>
                    {boardingArea(ticket, typeName(ticket.ticket_type_id))}
                  </TicketItem>
                ))}
              </ul>
              {moreTickets}
            </>
          )}
        </section>
      )}
    </>
  );
}

function TicketItem({ ticket, name, children }: { ticket: Ticket; name: string; children?: ReactNode }) {
  const { t, locale } = useI18n();
  const stateKey = STATE_KEY[ticket.state];
  return (
    <li data-testid="ticket">
      <h3>{name}</h3>
      <dl className="profile-list">
        <dt>{t("tickets.state")}</dt>
        <dd>{stateKey ? t(stateKey) : <code>{ticket.state}</code>}</dd>
        <dt>{t("tickets.remaining")}</dt>
        <dd>{ticket.remaining_journeys}</dd>
        <dt>{t("tickets.validFrom")}</dt>
        <dd>
          <time dateTime={ticket.valid_from}>{formatLisbonDateTime(ticket.valid_from, locale)}</time>
        </dd>
        <dt>{t("tickets.validUntil")}</dt>
        <dd>
          <time dateTime={ticket.valid_until}>{formatLisbonDateTime(ticket.valid_until, locale)}</time>
        </dd>
        <dt>{t("tickets.ticketId")}</dt>
        <dd>
          <code className="ticket-id">{ticket.ticket_id}</code>
        </dd>
      </dl>
      {children}
    </li>
  );
}
