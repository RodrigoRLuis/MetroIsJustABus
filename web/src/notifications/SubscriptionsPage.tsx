import { useCallback, useEffect, useMemo, useState } from "react";
import type { Line, Stop } from "../api/coreNetwork";
import type { ApiError } from "../api/client";
import { EVENT_TYPES, type EventType, type Subscription, type TargetType } from "../api/notification";
import { useResource, type Resource } from "../api/useResource";
import { useAuth } from "../auth/AuthContext";
import { ClockTimeText, Link, Loading, useConsultation } from "../consultation/shared";
import { lisbonClockTime } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import {
  NotificationError,
  toApiError,
  useSubscriptions,
  type ActionFailure,
} from "./SubscriptionsContext";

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
}: {
  subscription: Subscription;
  lines: Resource<Line[]>;
  stops: Resource<Stop[]>;
}) {
  const { t } = useI18n();
  if (subscription.target_type === "trip") {
    return <TripName tripId={subscription.target_id} lines={lines} />;
  }
  const source = subscription.target_type === "line" ? lines : stops;
  if (!source.data) {
    return <>{source.error ? t("subs.nameUnavailable") : t("consult.loading")}</>;
  }
  if (subscription.target_type === "line") {
    const line = lines.data?.find((l) => l.line_id === subscription.target_id);
    return line ? (
      <Link to={`/lines/${line.line_id}`}>
        <span className="line-code">{line.code}</span> {line.name}
      </Link>
    ) : (
      <>{t("subs.notInService")}</>
    );
  }
  const stop = stops.data?.find((s) => s.stop_id === subscription.target_id);
  return stop ? <Link to={`/stops/${stop.stop_id}`}>{stop.name}</Link> : <>{t("subs.notInService")}</>;
}

function TripName({ tripId, lines }: { tripId: string; lines: Resource<Line[]> }) {
  const { t } = useI18n();
  const { network } = useConsultation();
  const trip = useResource(useCallback(() => network.getTrip(tripId), [network, tripId]));
  if (trip.error) {
    return <>{trip.error.status === 404 ? t("subs.notInService") : t("subs.nameUnavailable")}</>;
  }
  if (!trip.data) {
    return <>{t("consult.loading")}</>;
  }
  const data = trip.data;
  const line = lines.data?.find((l) => l.line_id === data.line_id);
  return (
    <Link to={`/trips/${data.trip_id}`}>
      {line ? `${t("consult.line")} ${line.code} · ` : ""}
      <ClockTimeText value={lisbonClockTime(data.stops[0].scheduled_at, data.service_day)} /> ·{" "}
      {data.service_day}
    </Link>
  );
}

function SubscriptionItem({
  subscription,
  lines,
  stops,
}: {
  subscription: Subscription;
  lines: Resource<Line[]>;
  stops: Resource<Stop[]>;
}) {
  const { t } = useI18n();
  const subscriptions = useSubscriptions();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<ActionFailure | null>(null);
  const act = async (action: () => Promise<ActionFailure | null>) => {
    setBusy(true);
    setFailure(null);
    setFailure(await action());
    setBusy(false);
  };
  return (
    <li data-testid="subscription">
      <h3>
        <TargetName subscription={subscription} lines={lines} stops={stops} />
      </h3>
      <dl className="profile-list">
        <dt>{t("subs.type")}</dt>
        <dd>{t(TARGET_KEY[subscription.target_type])}</dd>
        <dt>{t("subs.state")}</dt>
        <dd>{t(subscription.active ? "subs.active" : "subs.paused")}</dd>
      </dl>
      <div className="btn-row">
        <button
          type="button"
          className="btn-secondary"
          disabled={busy}
          onClick={() => void act(() => subscriptions.setActive(subscription, !subscription.active))}
        >
          {t(subscription.active ? "follow.pause" : "follow.resume")}
        </button>
        <button
          type="button"
          className="btn-secondary"
          disabled={busy}
          onClick={() => void act(() => subscriptions.remove(subscription))}
        >
          {t("subs.remove")}
        </button>
      </div>
      {failure && <NotificationError error={failure.error} />}
    </li>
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
  useEffect(() => {
    if (stored.error?.status === 401) {
      expire();
    }
  }, [stored.error, expire]);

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
          <fieldset className="preference-list">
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
          <button type="submit" className="btn-primary" disabled={saving}>
            {t("prefs.save")}
          </button>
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

/** The passenger's subscriptions and notification preferences (FR-SUB-02, FR-SUB-03). */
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
          <ul className="item-list subscription-list">
            {subscriptions.items.map((subscription) => (
              <SubscriptionItem
                key={subscription.subscription_id}
                subscription={subscription}
                lines={lines}
                stops={stops}
              />
            ))}
          </ul>
        )}
        {signedIn && (
          <p>
            <Link to="/notifications">{t("subs.toHistory")}</Link>
          </p>
        )}
      </section>
      {signedIn && <PreferencesSection />}
    </>
  );
}
