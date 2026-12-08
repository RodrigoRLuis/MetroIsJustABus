import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { type ApiError, toApiError } from "../api/client";
import type { NotificationClient, Subscription, TargetType } from "../api/notification";
import { useResource } from "../api/useResource";
import { useAuth } from "../auth/AuthContext";
import { isUnavailable } from "../consultation/shared";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";

/** Why a subscription action did not apply. A `401` to an action ends the session instead (TD-002). */
export interface ActionFailure {
  kind: "limit" | "failed";
  error: ApiError;
}

interface SubscriptionsValue {
  client: NotificationClient;
  /** The passenger's token, or null for visitors and staff, who read nothing. */
  token: string | null;
  items: Subscription[] | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
  find: (targetType: TargetType, targetId: string) => Subscription | undefined;
  follow: (targetType: TargetType, targetId: string) => Promise<ActionFailure | null>;
  setActive: (subscription: Subscription, active: boolean) => Promise<ActionFailure | null>;
  remove: (subscription: Subscription) => Promise<ActionFailure | null>;
  /** Ends the session after a `401` to the passenger's own action. */
  expire: () => void;
}

const SubscriptionsContext = createContext<SubscriptionsValue | null>(null);

/**
 * The signed-in passenger's subscriptions, read once and shared by every follow control and the
 * subscriptions screen, so a change on one shows on the others without another read (TD-002).
 */
export function SubscriptionsProvider({
  client,
  children,
}: {
  client: NotificationClient;
  children: ReactNode;
}) {
  const { token, claims, expireSession } = useAuth();
  const passengerToken = claims?.role === "passenger" ? token : null;

  const list = useResource(
    useMemo(
      () => (passengerToken ? () => client.listSubscriptions(passengerToken) : null),
      [client, passengerToken]
    )
  );
  const [items, setItems] = useState<Subscription[] | null>(null);
  useEffect(() => setItems(list.data), [list.data]);
  // A `401` to this background read is shown as a Notification failure and keeps the session: it is
  // read on every screen, and ending the session would sign the passenger out of everything (TD-002).

  const { reload } = list;
  const run = useCallback(
    async <T,>(call: (token: string) => Promise<T>, apply: (value: T) => void) => {
      if (!passengerToken) {
        return null;
      }
      try {
        apply(await call(passengerToken));
        return null;
      } catch (reason) {
        const error = toApiError(reason);
        if (error.status === 401) {
          expireSession();
          return null;
        }
        // A repeated subscribe, or a subscription removed elsewhere: the list on the server is the
        // answer, so it is read again (TD-001, NFR-COM-06).
        if (error.code === "SUBSCRIPTION_ALREADY_EXISTS" || error.code === "SUBSCRIPTION_NOT_FOUND") {
          reload();
          return null;
        }
        return {
          kind: error.code === "SUBSCRIPTION_LIMIT_REACHED" ? "limit" : "failed",
          error,
        } satisfies ActionFailure;
      }
    },
    [passengerToken, expireSession, reload]
  );

  const value: SubscriptionsValue = {
    client,
    token: passengerToken,
    items,
    error: list.error,
    loading: list.loading,
    reload,
    find: (targetType, targetId) =>
      items?.find((s) => s.target_type === targetType && s.target_id === targetId),
    follow: (targetType, targetId) =>
      run(
        (t) => client.subscribe(t, targetType, targetId),
        (created) => setItems((current) => [created, ...(current ?? [])])
      ),
    setActive: (subscription, active) =>
      run(
        (t) => client.setActive(t, subscription.subscription_id, active),
        (updated) =>
          setItems((current) =>
            (current ?? []).map((s) => (s.subscription_id === updated.subscription_id ? updated : s))
          )
      ),
    remove: (subscription) =>
      run(
        (t) => client.unsubscribe(t, subscription.subscription_id),
        () =>
          setItems((current) =>
            (current ?? []).filter((s) => s.subscription_id !== subscription.subscription_id)
          )
      ),
    expire: expireSession,
  };

  return <SubscriptionsContext.Provider value={value}>{children}</SubscriptionsContext.Provider>;
}

/**
 * One subscription action at a time, for a follow control or a list item: its failure, and a retry
 * that repeats the same action (TD-002).
 */
export function useSubscriptionAction() {
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<ActionFailure | null>(null);
  const [last, setLast] = useState<(() => Promise<ActionFailure | null>) | null>(null);
  const act = async (action: () => Promise<ActionFailure | null>) => {
    setBusy(true);
    setFailure(null);
    setLast(() => action);
    setFailure(await action());
    setBusy(false);
  };
  const retry = last ? () => void act(last) : undefined;
  return { busy, failure, act, retry };
}

/** Pause or resume, and remove, for a subscription the passenger has. */
export function SubscriptionActions({
  subscription,
  removeLabel,
  busy,
  act,
}: {
  subscription: Subscription;
  removeLabel: TranslationKey;
  busy: boolean;
  act: (action: () => Promise<ActionFailure | null>) => Promise<void>;
}) {
  const { t } = useI18n();
  const subscriptions = useSubscriptions();
  return (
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
        {t(removeLabel)}
      </button>
    </div>
  );
}

export function useSubscriptions(): SubscriptionsValue {
  const ctx = useContext(SubscriptionsContext);
  if (!ctx) {
    throw new Error("useSubscriptions must be used within a SubscriptionsProvider");
  }
  return ctx;
}

/** A failed Notification call: a translated message, the correlation ID and, if given, a retry. */
export function NotificationError({
  error,
  limit = false,
  onRetry,
}: {
  error: ApiError;
  limit?: boolean;
  onRetry?: () => void;
}) {
  const { t } = useI18n();
  const message = limit
    ? t("follow.limit")
    : error.status === 401
      ? t("notify.error.session")
      : isUnavailable(error) || error.status === 503
      ? t("notify.error.unavailable")
      : t("notify.error.generic");
  return (
    <div className="feedback-error" role="alert">
      <p>
        {message}
        {error.correlationId ? ` (${t("status.correlationId")}: ${error.correlationId})` : ""}
      </p>
      {onRetry && (
        <button type="button" className="btn-secondary" onClick={onRetry}>
          {t("status.retry")}
        </button>
      )}
    </div>
  );
}
