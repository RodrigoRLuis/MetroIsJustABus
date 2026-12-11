import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { type ApiError, toApiError } from "../api/client";
import type { Line } from "../api/coreNetwork";
import type { Notification } from "../api/notification";
import { useResource } from "../api/useResource";
import { ClockTimeText, Link, Loading, useConsultation } from "../consultation/shared";
import { formatLisbonDateTime, scheduleClockTime } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { EVENT_TYPE_KEY, PassengerOnly } from "./SubscriptionsPage";
import { NotificationError, useSubscriptions } from "./SubscriptionsContext";
import { useUnreadNotifications } from "./UnreadContext";

/**
 * One sentence per core event type in the contract's ChangeType (TD-003). `core.trip.updated` is no
 * longer delivered since #129, but older notifications may carry it.
 */
const SENTENCE_KEY: Record<string, TranslationKey | undefined> = {
  "core.trip.delayed": "notify.change.trip.delayed",
  "core.trip.cancelled": "notify.change.trip.cancelled",
  "core.trip.reinstated": "notify.change.trip.reinstated",
  "core.trip.diverted": "notify.change.trip.diverted",
  "core.trip.updated": "notify.change.trip.updated",
  "core.trip.withdrawn": "notify.change.trip.withdrawn",
  "core.disruption.registered": "notify.change.disruption.registered",
  "core.disruption.updated": "notify.change.disruption.updated",
  "core.disruption.resolved": "notify.change.disruption.resolved",
  "core.disruption.withdrawn": "notify.change.disruption.withdrawn",
  "core.schedule.published": "notify.change.schedule.published",
  "core.schedule.withdrawn": "notify.change.schedule.withdrawn",
  "core.line.updated": "notify.change.line.updated",
  "core.line.deactivated": "notify.change.line.deactivated",
  "core.stop.updated": "notify.change.stop.updated",
  "core.stop.deactivated": "notify.change.stop.deactivated",
};

/**
 * A reinstated trip may still not run: notification marks one brought back inside an open
 * cancellation as `cancellation`, and one that runs again as `schedule_change` (TD-001).
 */
function sentenceKey(notification: Notification): TranslationKey | undefined {
  if (notification.change_type === "core.trip.reinstated") {
    return notification.event_type === "cancellation"
      ? "notify.change.trip.reinstatedCancelled"
      : "notify.change.trip.reinstated";
  }
  return SENTENCE_KEY[notification.change_type];
}

const text = (value: unknown): string | null => (typeof value === "string" && value !== "" ? value : null);
/** A date-time string that can be formatted; `Intl` throws on an invalid date (TD-003). */
const instantText = (value: unknown): string | null => {
  const found = text(value);
  return found && !Number.isNaN(Date.parse(found)) ? found : null;
};

/**
 * Details from the snapshot, read field by field: the snapshot follows the core event's schema and
 * version, so a field that is missing or of another type means no details, never a broken screen.
 */
function Details({ notification, lines }: { notification: Notification; lines: Line[] | null }) {
  const { t, locale } = useI18n();
  const snapshot = notification.snapshot ?? {};
  const kind = notification.change_type.split(".")[1];
  const lineCode = (lineId: unknown) => lines?.find((l) => l.line_id === lineId)?.code;
  const parts: ReactNode[] = [];

  if (kind === "trip") {
    const tripId = text(snapshot.trip_id);
    const serviceDay = text(snapshot.service_day);
    const stops = Array.isArray(snapshot.stops) ? snapshot.stops : [];
    const firstTime = text((stops[0] as Record<string, unknown> | undefined)?.local_time);
    if (tripId && serviceDay && firstTime) {
      const code = lineCode(snapshot.line_id);
      parts.push(
        <Link key="trip" to={`/trips/${tripId}`}>
          {code ? `${t("consult.line")} ${code} · ` : ""}
          {t("consult.trip")} <ClockTimeText value={scheduleClockTime(firstTime)} /> · {serviceDay}
        </Link>
      );
    }
  } else if (kind === "disruption") {
    const type = text(snapshot.type);
    const description = text(snapshot.description);
    const startsAt = instantText(snapshot.starts_at);
    if ((type === "delay" || type === "cancellation" || type === "diversion") && description && startsAt) {
      const endsAt = instantText(snapshot.ends_at);
      // The title row already carries the type as a tag, so the details start with the description.
      parts.push(
        <span key="description">{description}</span>,
        <span key="window" className="notification__window">
          {t("disruption.from")} {formatLisbonDateTime(startsAt, locale)}
          {endsAt ? ` ${t("disruption.until")} ${formatLisbonDateTime(endsAt, locale)}` : ""}
        </span>
      );
    }
  } else if (kind === "schedule") {
    const name = text(snapshot.name);
    const from = text(snapshot.valid_from);
    const to = text(snapshot.valid_to);
    if (name && from && to) {
      const code = lineCode(snapshot.line_id);
      parts.push(
        <span key="schedule">
          {code ? `${t("consult.line")} ${code} · ` : ""}
          {name} ({from} – {to})
        </span>
      );
    }
  } else if (kind === "line") {
    const code = text(snapshot.code);
    const name = text(snapshot.name);
    const lineId = text(snapshot.line_id);
    if (code && name && lineId) {
      parts.push(
        <Link key="line" to={`/lines/${lineId}`}>
          <span className="line-code">{code}</span> {name}
        </Link>
      );
    }
  } else if (kind === "stop") {
    const name = text(snapshot.name);
    const stopId = text(snapshot.stop_id);
    if (name && stopId) {
      parts.push(
        <Link key="stop" to={`/stops/${stopId}`}>
          {name}
        </Link>
      );
    }
  }

  return parts.length > 0 ? <p className="notification__details">{parts}</p> : null;
}

function NotificationItem({ notification, lines }: { notification: Notification; lines: Line[] | null }) {
  const { t, locale } = useI18n();
  const sentence = sentenceKey(notification);
  const eventKey = EVENT_TYPE_KEY[notification.event_type];
  // Unread as the page was read: the highlight stays for the visit, so the passenger sees what was new (TD-004).
  const unread = notification.read_at === null;
  return (
    <li data-testid="notification" className={unread ? "notification--unread" : undefined}>
      <p className="notification__title">
        {unread && <span className="notification__tag notification__unread">{t("notify.unreadTag")}</span>}{" "}
        {eventKey && <span className="notification__tag">{t(eventKey)}</span>}{" "}
        <strong>{t(sentence ?? "notify.change.generic")}</strong>
      </p>
      {sentence && <Details notification={notification} lines={lines} />}
      <dl className="profile-list notification__times">
        <dt>{t("notify.occurredAt")}</dt>
        <dd>
          <time dateTime={notification.occurred_at}>
            {instantText(notification.occurred_at)
              ? formatLisbonDateTime(notification.occurred_at, locale)
              : notification.occurred_at}
          </time>
        </dd>
        <dt>{t("notify.deliveredAt")}</dt>
        <dd>
          <time dateTime={notification.delivered_at}>
            {instantText(notification.delivered_at)
              ? formatLisbonDateTime(notification.delivered_at, locale)
              : notification.delivered_at}
          </time>
        </dd>
      </dl>
    </li>
  );
}

interface HistoryState {
  items: Notification[];
  next: string | null;
  loading: boolean;
  error: ApiError | null;
  /** The cursor of the read that failed, so Retry repeats it; undefined is the first page. */
  failedCursor?: string;
}

/** The passenger's notification history, newest first, by page (FR-NOT-06, TD-003, TD-004). */
export function NotificationsPage() {
  const { t } = useI18n();
  const { network } = useConsultation();
  const { client, token, expire } = useSubscriptions();
  const { setUnread } = useUnreadNotifications();
  const [state, setState] = useState<HistoryState>({
    items: [],
    next: null,
    loading: token !== null,
    error: null,
  });
  const lines = useResource(
    useMemo(() => (token ? () => network.listLines() : null), [network, token])
  );
  // Answers that arrive after the screen is left, or after a newer read, are dropped.
  const generation = useRef(0);

  /**
   * Marks read everything up to the newest notification shown and gives the badge the count left (TD-004). Sent
   * once with the write timeout; a failure leaves the list as it is and the next visit or Refresh sends it again.
   */
  const markRead = useCallback(
    async (upTo: string) => {
      if (!token) {
        return;
      }
      try {
        setUnread(await client.markReadUpTo(token, upTo));
      } catch (reason) {
        if (toApiError(reason).status === 401) {
          expire();
        }
      }
    },
    [client, token, setUnread, expire]
  );

  const load = useCallback(
    async (cursor?: string) => {
      if (!token) {
        return;
      }
      const current = ++generation.current;
      setState((s) => ({ ...s, loading: true, error: null }));
      try {
        const page = await client.listNotifications(token, cursor);
        if (current === generation.current) {
          setState((s) => ({
            items: cursor ? [...s.items, ...page.items] : page.items,
            next: page.next_cursor,
            loading: false,
            error: null,
          }));
          // The first page is newest first, so its first item bounds everything shown.
          if (!cursor && page.items.length > 0) {
            void markRead(page.items[0].delivered_at);
          }
        }
      } catch (reason) {
        // A `401` to a read keeps the session and is shown as a Notification failure (TD-002).
        const error = toApiError(reason);
        if (current === generation.current) {
          setState((s) => ({ ...s, loading: false, error, failedCursor: cursor }));
        }
      }
    },
    [client, token, markRead]
  );

  useEffect(() => {
    void load();
    return () => {
      generation.current += 1;
    };
  }, [load]);

  if (!token) {
    return (
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("notify.title")}</h2>
        <PassengerOnly note="notify.passengerOnly" />
      </section>
    );
  }

  return (
    <section className="card" aria-labelledby="page-heading">
      <h2 id="page-heading">{t("notify.title")}</h2>
      {/* Refresh to the right of the description, under it on a narrow screen (redesign-web-shell TD-015). */}
      <div className="split-row">
        <p>{t("notify.description")}</p>
        <button
          type="button"
          className="btn-secondary"
          disabled={state.loading}
          onClick={() => void load()}
        >
          {t("notify.refresh")}
        </button>
      </div>
      {state.items.length > 0 && (
        <ul className="item-list notification-list">
          {state.items.map((notification) => (
            <NotificationItem
              key={notification.notification_id}
              notification={notification}
              lines={lines.data}
            />
          ))}
        </ul>
      )}
      {state.error ? (
        <NotificationError error={state.error} onRetry={() => void load(state.failedCursor)} />
      ) : state.loading ? (
        <Loading />
      ) : state.items.length === 0 ? (
        <p>{t("notify.empty")}</p>
      ) : (
        state.next && (
          <button
            type="button"
            className="btn-secondary"
            onClick={() => void load(state.next ?? undefined)}
          >
            {t("notify.older")}
          </button>
        )
      )}
    </section>
  );
}
