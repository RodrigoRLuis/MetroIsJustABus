import type { TargetType } from "../api/notification";
import { useAuth } from "../auth/AuthContext";
import { Link } from "../consultation/shared";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import {
  NotificationError,
  SubscriptionActions,
  useSubscriptionAction,
  useSubscriptions,
} from "./SubscriptionsContext";

const FOLLOW_KEY: Record<TargetType, TranslationKey> = {
  line: "follow.line",
  stop: "follow.stop",
  trip: "follow.trip",
};
const FOLLOWING_KEY: Record<TargetType, TranslationKey> = {
  line: "follow.followingLine",
  stop: "follow.followingStop",
  trip: "follow.followingTrip",
};
const PAUSED_KEY: Record<TargetType, TranslationKey> = {
  line: "follow.pausedLine",
  stop: "follow.pausedStop",
  trip: "follow.pausedTrip",
};

/**
 * Follow, pause, resume or stop following the line, stop or trip on screen (FR-SUB-01, FR-SUB-02).
 * Only signed-in passengers see it. A Notification failure stays inside it (NFR-AVL-01).
 */
export function FollowControl({ targetType, targetId }: { targetType: TargetType; targetId: string }) {
  const { t } = useI18n();
  const { sessionExpired } = useAuth();
  const subscriptions = useSubscriptions();
  const { busy, failure, act, retry } = useSubscriptionAction();

  if (!subscriptions.token) {
    // After a `401` to the passenger's action, say why the control went away (TD-002).
    return sessionExpired ? (
      <div className="follow feedback-error" role="alert" data-testid="follow">
        {t("auth.sessionExpired")} <Link to="/account">{t("tickets.signIn")}</Link>
      </div>
    ) : null;
  }
  if (subscriptions.error) {
    return (
      <div className="follow" data-testid="follow">
        <NotificationError error={subscriptions.error} onRetry={subscriptions.reload} />
      </div>
    );
  }
  if (!subscriptions.items) {
    return null;
  }

  const subscription = subscriptions.find(targetType, targetId);

  return (
    <div className="follow" data-testid="follow">
      {subscription ? (
        <>
          <p role="status">
            {t(subscription.active ? FOLLOWING_KEY[targetType] : PAUSED_KEY[targetType])}
          </p>
          <SubscriptionActions
            subscription={subscription}
            removeLabel="follow.unfollow"
            busy={busy}
            act={act}
          />
        </>
      ) : (
        <button
          type="button"
          className="btn-primary"
          disabled={busy}
          onClick={() => void act(() => subscriptions.follow(targetType, targetId))}
        >
          {t(FOLLOW_KEY[targetType])}
        </button>
      )}
      {failure && (
        <NotificationError
          error={failure.error}
          limit={failure.kind === "limit"}
          onRetry={failure.kind === "limit" ? undefined : retry}
        />
      )}
    </div>
  );
}
