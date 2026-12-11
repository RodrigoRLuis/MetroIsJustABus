import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Disruption } from "../api/coreNetwork";
import type { Ticket, TicketingClient } from "../api/ticketing";
import { useResource } from "../api/useResource";
import { useAuth } from "../auth/AuthContext";
import { DisruptionSummary } from "../consultation/DisruptionsPage";
import { ErrorNotice, Link, Loading, useConsultation } from "../consultation/shared";
import { formatLisbonDateTime } from "../format/time";
import { fill, useI18n } from "../i18n";
import { NotificationError, useSubscriptions } from "../notifications/SubscriptionsContext";
import { canBoard, TicketingError } from "../tickets/TicketsPage";
import { ICONS } from "../shell/Shell";

const HOME_LIMIT = 3;

/** How many disruptions the home block shows before its list scrolls (redesign-web-shell TD-006). */
export const HOME_DISRUPTIONS_VISIBLE = 3;
/** How far, in pixels, the fourth disruption shows under the third, as a sign that the list scrolls. */
const HOME_DISRUPTIONS_PEEK = 40;

/** The disruptions in effect now, the active ones, by start; planned ones are on the Disruptions screen (TD-006). */
export function disruptionsInEffect(disruptions: Disruption[]): Disruption[] {
  return disruptions
    .filter((d) => d.status === "active")
    .sort((a, b) => a.starts_at.localeCompare(b.starts_at));
}

/**
 * Every disruption in effect, in a list as tall as the first three: the rest scroll inside it (TD-006). A list that
 * scrolls is a Tab stop with a name, so a keyboard user can scroll it too (WCAG 2.1.1).
 */
function DisruptionsBlock() {
  const { t } = useI18n();
  const { network } = useConsultation();
  const disruptions = useResource(useCallback(() => network.listDisruptions(), [network]));
  const shown = disruptionsInEffect(disruptions.data ?? []);
  const scrolls = shown.length > HOME_DISRUPTIONS_VISIBLE;
  const listRef = useRef<HTMLUListElement>(null);
  const [maxHeight, setMaxHeight] = useState<number | undefined>(undefined);
  useLayoutEffect(() => {
    const list = listRef.current;
    if (!list || !scrolls) {
      setMaxHeight(undefined);
      return;
    }
    // The list is the items' offset parent (styles.css): the next item's top is where the first three end. The
    // next one peeks in by HOME_DISRUPTIONS_PEEK, so the list shows there is more even where scroll bars hide.
    const measure = () => {
      const next = list.children[HOME_DISRUPTIONS_VISIBLE];
      const height = next instanceof HTMLElement ? next.offsetTop : 0;
      setMaxHeight(height > 0 ? height + HOME_DISRUPTIONS_PEEK : undefined);
    };
    measure();
    if (typeof ResizeObserver === "undefined") {
      return;
    }
    const observer = new ResizeObserver(measure);
    observer.observe(list);
    return () => observer.disconnect();
  }, [scrolls, shown.length]);
  return (
    <section className="card" aria-labelledby="home-disruptions">
      <h3 id="home-disruptions">{t("home.disruptions.title")}</h3>
      {disruptions.error ? (
        <ErrorNotice error={disruptions.error} onRetry={disruptions.reload} />
      ) : disruptions.loading ? (
        <Loading />
      ) : shown.length === 0 ? (
        <p>{t("home.disruptions.none")}</p>
      ) : (
        <ul
          ref={listRef}
          className={scrolls ? "home-disruptions home-disruptions--scroll" : "home-disruptions"}
          style={scrolls && maxHeight ? { maxHeight } : undefined}
          tabIndex={scrolls ? 0 : undefined}
          aria-label={scrolls ? fill(t("home.disruptions.scroll"), { count: shown.length }) : undefined}
        >
          {shown.map((disruption) => (
            <li key={disruption.disruption_id}>
              <DisruptionSummary disruption={disruption} />
            </li>
          ))}
        </ul>
      )}
      <p>
        <Link to="/disruptions">{t("home.disruptions.all")}</Link>
      </p>
    </section>
  );
}

/** Tickets that can still be used: journeys left and a validity window that has not ended (TD-006). */
export function usableTickets(tickets: Ticket[], nowSeconds: number): Ticket[] {
  return tickets
    .filter((ticket) => canBoard(ticket) && Date.parse(ticket.valid_until) / 1000 > nowSeconds)
    .slice(0, HOME_LIMIT);
}

function TicketsBlock({ ticketing, token }: { ticketing: TicketingClient; token: string }) {
  const { t, locale } = useI18n();
  const { nowSeconds } = useConsultation();
  const { expireSession } = useAuth();
  const tickets = useResource(useCallback(() => ticketing.listTickets(token), [ticketing, token]));
  const types = useResource(useCallback(() => ticketing.listTicketTypes(), [ticketing]));
  useEffect(() => {
    if (tickets.error?.status === 401) {
      expireSession();
    }
  }, [tickets.error, expireSession]);
  const usable = usableTickets(tickets.data ?? [], nowSeconds());
  const typeName = (typeId: string) =>
    types.data?.find((type) => type.ticket_type_id === typeId)?.name ?? t("tickets.typeNameUnavailable");
  return (
    <section className="card" aria-labelledby="home-tickets">
      <h3 id="home-tickets">{t("tickets.mineTitle")}</h3>
      {tickets.error ? (
        <TicketingError error={tickets.error} onRetry={tickets.reload} />
      ) : tickets.loading ? (
        <Loading />
      ) : usable.length === 0 ? (
        <p>{t("home.tickets.none")}</p>
      ) : (
        <ul className="item-list">
          {usable.map((ticket) => (
            <li key={ticket.ticket_id} data-testid="home-ticket">
              <strong>{typeName(ticket.ticket_type_id)}</strong>
              <span>
                {t("tickets.remaining")}: {ticket.remaining_journeys}
              </span>
              <span>
                {t("tickets.validUntil")}: {formatLisbonDateTime(ticket.valid_until, locale)}
              </span>
            </li>
          ))}
        </ul>
      )}
      <p>
        <Link to="/tickets/mine">{t("home.tickets.all")}</Link>
      </p>
    </section>
  );
}

function FollowedLinesBlock() {
  const { t } = useI18n();
  const { network } = useConsultation();
  const { items, error, loading, reload } = useSubscriptions();
  const followed = (items ?? []).filter((s) => s.target_type === "line" && s.active);
  // Line names come from core only when there is a line to name.
  const anyFollowed = followed.length > 0;
  const lines = useResource(useMemo(() => (anyFollowed ? () => network.listLines() : null), [network, anyFollowed]));
  return (
    <section className="card" aria-labelledby="home-lines">
      <h3 id="home-lines">{t("home.lines.title")}</h3>
      {error ? (
        <NotificationError error={error} onRetry={reload} />
      ) : loading || items === null ? (
        <Loading />
      ) : followed.length === 0 ? (
        <p>{t("home.lines.none")}</p>
      ) : (
        <>
          {lines.error && <ErrorNotice error={lines.error} onRetry={lines.reload} />}
          <ul className="item-list">
            {followed.map((subscription) => {
              const line = lines.data?.find((l) => l.line_id === subscription.target_id);
              return (
                <li key={subscription.subscription_id} data-testid="home-line">
                  <Link to={`/lines/${subscription.target_id}`}>
                    {line ? (
                      <>
                        <span className="line-code">{line.code}</span> {line.name}
                      </>
                    ) : lines.data ? (
                      t("subs.notInService")
                    ) : (
                      t("subs.nameUnavailable")
                    )}
                  </Link>
                </li>
              );
            })}
          </ul>
        </>
      )}
      <p>
        <Link to="/subscriptions">{t("home.lines.all")}</Link>
      </p>
    </section>
  );
}

/**
 * Quick actions and live summaries (redesign-web-shell TD-006). Each block reads its own backend and shows its
 * own notice and retry, so one backend down leaves the rest working (NFR-AVL-03).
 */
export function HomePage({ ticketing }: { ticketing: TicketingClient }) {
  const { t } = useI18n();
  const { token, claims } = useAuth();
  const passengerToken = claims?.role === "passenger" ? token : null;
  return (
    <>
      <section className="hero" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("page.home.title")}</h2>
        <p>{t("page.home.description")}</p>
        <nav aria-label={t("home.actions")}>
          <ul className="quick-actions">
            <li>
              <Link to="/lines">
                {ICONS.lines}
                {t("home.action.lines")}
              </Link>
            </li>
            <li>
              <Link to="/disruptions">
                {ICONS.disruptions}
                {t("home.action.disruptions")}
              </Link>
            </li>
            <li>
              <Link to="/tickets">
                {ICONS.tickets}
                {t("home.action.tickets")}
              </Link>
            </li>
          </ul>
        </nav>
      </section>
      <div className="home-grid">
        <DisruptionsBlock />
        {passengerToken && <TicketsBlock ticketing={ticketing} token={passengerToken} />}
        {passengerToken && <FollowedLinesBlock />}
      </div>
    </>
  );
}
