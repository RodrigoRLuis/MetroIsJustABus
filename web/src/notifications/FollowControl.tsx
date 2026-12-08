import { useState } from "react";
import type { TargetType } from "../api/notification";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { NotificationError, useSubscriptions, type ActionFailure } from "./SubscriptionsContext";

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
  const subscriptions = useSubscriptions();
  const [busy, setBusy] = useState(false);
  const [failure, setFailure] = useState<ActionFailure | null>(null);

  if (!subscriptions.token) {
    return null;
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

  const act = async (action: () => Promise<ActionFailure | null>) => {
    setBusy(true);
    setFailure(null);
    setFailure(await action());
    setBusy(false);
  };
  const subscription = subscriptions.find(targetType, targetId);

  return (
    <div className="follow" data-testid="follow">
      {subscription ? (
        <>
          <p role="status">
            {t(subscription.active ? FOLLOWING_KEY[targetType] : PAUSED_KEY[targetType])}
          </p>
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
              {t("follow.unfollow")}
            </button>
          </div>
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
      {failure && <NotificationError error={failure.error} limit={failure.kind === "limit"} />}
    </div>
  );
}
