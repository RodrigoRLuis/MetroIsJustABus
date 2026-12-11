import { Fragment, useCallback, useEffect, useMemo, useState } from "react";
import { instant, type Disruption, type Line, type Stop } from "../api/coreNetwork";
import { type ApiError, toApiError } from "../api/client";
import { EVENT_TYPES, type EventType, type Subscription, type TargetType } from "../api/notification";
import { useResource, type Resource } from "../api/useResource";
import { useAuth } from "../auth/AuthContext";
import {
  affecting,
  affectingAny,
  ClockTimeText,
  DisruptionBadge,
  Link,
  Loading,
  useConsultation,
} from "../consultation/shared";
import { lisbonClockTime } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import {
  NotificationError,
  SubscriptionActions,
  useSubscriptionAction,
  useSubscriptions,
} from "./SubscriptionsContext";
import { TimeWindowsSection } from "./TimeWindowsSection";
import { useListSearch } from "../shell/ListSearch";
import { useShowMore } from "../shell/ShowMore";

export const TARGET_KEY: Record<TargetType, TranslationKey> = {
  line: "subs.type.line",
  stop: "subs.type.stop",
  trip: "subs.type.trip",
};

export const EVENT_TYPE_KEY: Record<EventType, TranslationKey> = {
  delay: "disruption.type.delay",
  cancellation: "disruption.type.cancellation",
  diversion: "disruption.type.diversion",
  schedule_change: "notify.eventType.schedule_change",
};

/** Sign-in prompt for visitors and the passenger-only note for staff, shared by both screens. */
export function PassengerOnly({ note }: { note: TranslationKey }) {
  const { t } = useI18n();
  const { claims, sessionExpired } = useAuth();
  if (claims?.role === "staff") {
    return <p role="note">{t(note)}</p>;
  }
  return (
    <>
      {sessionExpired && (
        <div className="feedback-error" role="alert">
          {t("auth.sessionExpired")}
        </div>
      )}
      <p>
        {t("subs.signIn")} <Link to="/account">{t("tickets.signIn")}</Link>
      </p>
    </>
  );
}

/** The followed line, stop or trip, named from core; a failure only affects this name (TD-002). */
function TargetName({
  subscription,
  lines,
  stops,
  disruptions,
}: {
  subscription: Subscription;
  lines: Resource<Line[]>;
  stops: Resource<Stop[]>;
  disruptions: Disruption[] | null;
}) {
  const { t } = useI18n();
  if (subscription.target_type === "trip") {
    return <TripName tripId={subscription.target_id} lines={lines} disruptions={disruptions} />;
  }
  const source = subscription.target_type === "line" ? lines : stops;
  if (!source.data) {
    return <>{source.error ? t("subs.nameUnavailable") : t("consult.loading")}</>;
  }
  if (subscription.target_type === "line") {
    const line = lines.data?.find((l) => l.line_id === subscription.target_id);
    return line ? (
      <>
        <Link to={`/lines/${line.line_id}`}>
          <span className="line-code">{line.code}</span> {line.name}
        </Link>{" "}
        <DisruptionBadge disruptions={affecting(disruptions, "line", line.line_id)} />
      </>
    ) : (
      <>{t("subs.notInService")}</>
    );
  }
  const stop = stops.data?.find((s) => s.stop_id === subscription.target_id);
  return stop ? (
    <>
      <Link to={`/stops/${stop.stop_id}`}>{stop.name}</Link>{" "}
      <DisruptionBadge disruptions={affecting(disruptions, "stop", stop.stop_id)} />
    </>
  ) : (
    <>{t("subs.notInService")}</>
  );
}

function TripName({
  tripId,
  lines,
  disruptions,
}: {
  tripId: string;
  lines: Resource<Line[]>;
  disruptions: Disruption[] | null;
}) {
  const { t } = useI18n();
  const { network, nowSeconds } = useConsultation();
  const trip = useResource(useCallback(() => network.getTrip(tripId), [network, tripId]));
  if (trip.error) {
    return <>{trip.error.status === 404 ? t("subs.notInService") : t("subs.nameUnavailable")}</>;
  }
  if (!trip.data) {
    return <>{t("consult.loading")}</>;
  }
  const data = trip.data;
  // Core keeps trips that have run and answers 200 for them, so the screen decides from the trip.
  // The clock is read at render: with no polling (Invariant 8), a trip that ends while the screen is
  // open keeps its link until the screen is shown again.
  const last = data.stops[data.stops.length - 1];
  const hasRun = last !== undefined && instant(last.expected_at) <= nowSeconds() * 1000;
  if (data.status === "withdrawn" || hasRun) {
    return <>{t("subs.notInService")}</>;
  }
  const line = lines.data?.find((l) => l.line_id === data.line_id);
  return (
    <>
      <Link to={`/trips/${data.trip_id}`}>
        {line ? `${t("consult.line")} ${line.code} · ` : ""}
        <ClockTimeText value={lisbonClockTime(data.stops[0].scheduled_at, data.service_day)} /> ·{" "}
        {data.service_day}
      </Link>{" "}
      {data.status === "cancelled" && (
        <span className="trip-status trip-status--alert">{t("trip.status.cancelled")}</span>
      )}{" "}
      <DisruptionBadge
        disruptions={affectingAny(disruptions, [
          ["trip", data.trip_id],
          ["line", data.line_id],
        ])}
      />
    </>
  );
}

const SUBSCRIPTION_COLUMNS = 4;

/**
 * One followed line, stop or trip as a table row like the other lists: its name, its type, whether it notifies
 * and its buttons; a failed action shows in a row right under it (redesign-web-shell TD-021).
 */
function SubscriptionItem({
  subscription,
  lines,
  stops,
  disruptions,
}: {
  subscription: Subscription;
  lines: Resource<Line[]>;
  stops: Resource<Stop[]>;
  disruptions: Disruption[] | null;
}) {
  const { t } = useI18n();
  const { busy, failure, act, retry } = useSubscriptionAction();
  return (
    <Fragment>
      <tr data-testid="subscription">
        <th scope="row">
          <span className="staff-table__text">
            <TargetName subscription={subscription} lines={lines} stops={stops} disruptions={disruptions} />
          </span>
        </th>
        <td data-label={t("subs.type")}>{t(TARGET_KEY[subscription.target_type])}</td>
        <td className="staff-table__status">
          <span className={`status-tag status-tag--${subscription.active ? "active" : "draft"}`}>
            {t(subscription.active ? "subs.active" : "subs.paused")}
          </span>
        </td>
        <td className="staff-table__actions">
          <SubscriptionActions subscription={subscription} removeLabel="subs.remove" busy={busy} act={act} />
        </td>
      </tr>
      {failure && (
        <tr className="staff-table__panel staff-table__feedback" data-row-panel="">
          <td colSpan={SUBSCRIPTION_COLUMNS}>
            <NotificationError error={failure.error} onRetry={retry} />
          </td>
        </tr>
      )}
    </Fragment>
  );
}

/** The event types of interest, replaced as a whole on save (FR-SUB-03, TD-005). */
function PreferencesSection() {
  const { t } = useI18n();
  const { client, token, expire } = useSubscriptions();
  const stored = useResource(
    useMemo(() => (token ? () => client.getPreferences(token) : null), [client, token])
  );
  const [selected, setSelected] = useState<EventType[] | null>(null);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);
  const [saveError, setSaveError] = useState<ApiError | null>(null);

  useEffect(() => {
    if (stored.data) {
      setSelected(stored.data.event_types);
    }
  }, [stored.data]);

  const toggle = (type: EventType) => {
    setSaved(false);
    setSelected((current) =>
      (current ?? []).includes(type)
        ? (current ?? []).filter((value) => value !== type)
        : [...(current ?? []), type]
    );
  };

  const save = async () => {
    if (!token || !selected) {
      return;
    }
    setSaving(true);
    setSaveError(null);
    setSaved(false);
    try {
      // Sent in the contract's order, so the same choice always sends the same body.
      const result = await client.replacePreferences(
        token,
        EVENT_TYPES.filter((type) => selected.includes(type))
      );
      setSelected(result.event_types);
      setSaved(true);
    } catch (reason) {
      const error = toApiError(reason);
      if (error.status === 401) {
        expire();
      } else {
        setSaveError(error);
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="card" aria-labelledby="preferences-heading">
      <h2 id="preferences-heading">{t("prefs.title")}</h2>
      <p>{t("prefs.description")}</p>
      {stored.error ? (
        <NotificationError error={stored.error} onRetry={stored.reload} />
      ) : !selected ? (
        <Loading />
      ) : (
        <form
          onSubmit={(event) => {
            event.preventDefault();
            void save();
          }}
        >
          <fieldset className="preference-list" disabled={saving}>
            <legend>{t("prefs.legend")}</legend>
            {EVENT_TYPES.map((type) => (
              <label key={type} className="preference">
                <input
                  type="checkbox"
                  checked={selected.includes(type)}
                  onChange={() => toggle(type)}
                />{" "}
                {t(EVENT_TYPE_KEY[type])}
              </label>
            ))}
          </fieldset>
          {selected.length === 0 && <p role="note">{t("prefs.none")}</p>}
          <div className="btn-row btn-row--end">
            <button type="submit" className="btn-primary" disabled={saving}>
              {t("prefs.save")}
            </button>
          </div>
          {saved && (
            <p className="feedback-ok" role="status">
              {t("prefs.saved")}
            </p>
          )}
          {saveError && <NotificationError error={saveError} onRetry={() => void save()} />}
        </form>
      )}
    </section>
  );
}

/** The passenger's subscriptions, notification preferences and time windows (FR-SUB-02 to FR-SUB-04). */
export function SubscriptionsPage() {
  const { t } = useI18n();
  const { network } = useConsultation();
  const subscriptions = useSubscriptions();
  const signedIn = subscriptions.token !== null;

  const lines = useResource(
    useMemo(() => (signedIn ? () => network.listLines() : null), [network, signedIn])
  );
  const stops = useResource(
    useMemo(() => (signedIn ? () => network.listStops() : null), [network, signedIn])
  );
  // Only the highlight depends on it, so a failure leaves the list without highlights.
  const disruptions = useResource(
    useMemo(() => (signedIn ? () => network.listDisruptions() : null), [network, signedIn])
  );

  // Found by the name of what it follows, its kind and its state, in the browser (redesign-web-shell TD-014).
  const subscriptionText = (subscription: Subscription) => {
    const target =
      subscription.target_type === "line"
        ? lines.data?.find((l) => l.line_id === subscription.target_id)
        : subscription.target_type === "stop"
          ? stops.data?.find((s) => s.stop_id === subscription.target_id)
          : undefined;
    const name = target ? ("code" in target ? `${target.code} ${target.name}` : target.name) : "";
    const state = t(subscription.active ? "subs.active" : "subs.paused");
    return `${name} ${t(TARGET_KEY[subscription.target_type])} ${state}`;
  };
  const search = useListSearch(subscriptions.items, subscriptionText, t("subs.search"));
  const { visible: shownSubscriptions, more: shownSubscriptionsMore, listRef: shownSubscriptionsRef } = useShowMore(
    search.results,
    search.query
  );

  return (
    <>
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("subs.title")}</h2>
        <p>{t("subs.description")}</p>
        {!signedIn ? (
          <PassengerOnly note="subs.passengerOnly" />
        ) : subscriptions.error ? (
          <NotificationError error={subscriptions.error} onRetry={subscriptions.reload} />
        ) : !subscriptions.items ? (
          <Loading />
        ) : subscriptions.items.length === 0 ? (
          <p>{t("subs.empty")}</p>
        ) : (
          <>
            {search.form}
            {shownSubscriptions.length === 0 && search.noMatch}
            {shownSubscriptions.length > 0 && (
              <div className="table-scroll">
                <table className="data-table staff-table subscription-table">
                  <thead>
                    <tr>
                      <th scope="col">{t("subs.col.following")}</th>
                      <th scope="col">{t("subs.type")}</th>
                      <th scope="col">{t("subs.state")}</th>
                      <th scope="col" className="staff-table__actions">
                        <span className="visually-hidden">{t("staff.col.actions")}</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody ref={shownSubscriptionsRef}>
                    {shownSubscriptions.map((subscription) => (
                      <SubscriptionItem
                        key={subscription.subscription_id}
                        subscription={subscription}
                        lines={lines}
                        stops={stops}
                        disruptions={disruptions.data}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            {shownSubscriptionsMore}
          </>
        )}
      </section>
      {signedIn && <PreferencesSection />}
      {signedIn && <TimeWindowsSection />}
    </>
  );
}
