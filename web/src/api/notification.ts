import type { BackendClient } from "./client";

// Shapes of the passenger operations in contracts/openapi/notification-v1.yaml.

export type TargetType = "line" | "stop" | "trip";

export type EventType = "delay" | "cancellation" | "diversion" | "schedule_change";

export const EVENT_TYPES: EventType[] = ["delay", "cancellation", "diversion", "schedule_change"];

export interface Subscription {
  subscription_id: string;
  target_type: TargetType;
  target_id: string;
  active: boolean;
  created_at: string;
  updated_at: string;
}

export interface NotificationPreferences {
  event_types: EventType[];
}

export interface Notification {
  notification_id: string;
  event_type: EventType;
  /** One of the core event types in the contract's ChangeType; web reads it as text (TD-003). */
  change_type: string;
  event_version: number;
  occurred_at: string;
  delivered_at: string;
  /** The core event's data. Its fields are read defensively, since the schema depends on the version. */
  snapshot: Record<string, unknown>;
}

export interface NotificationPage {
  items: Notification[];
  next_cursor: string | null;
}

export const NOTIFICATION_PAGE_SIZE = 20;

/**
 * Writes wait up to 1 s and are never retried by the client (TD-001): a write that timed out may
 * have committed, and the passenger decides to repeat it. Every write is safe to repeat.
 */
export const NOTIFICATION_WRITE_TIMEOUT_MS = 1000;

const id = (value: string) => encodeURIComponent(value);

/** Every operation acts on the token's account; reads use the client's consultation profile. */
export class NotificationClient {
  constructor(private readonly client: BackendClient) {}

  async listSubscriptions(token: string): Promise<Subscription[]> {
    return (await this.client.get<{ items: Subscription[] }>("/api/v1/subscriptions", { token }))
      .items;
  }

  subscribe(token: string, targetType: TargetType, targetId: string): Promise<Subscription> {
    return this.client.post<Subscription>(
      "/api/v1/subscriptions",
      { target_type: targetType, target_id: targetId },
      { token, timeoutMs: NOTIFICATION_WRITE_TIMEOUT_MS }
    );
  }

  setActive(token: string, subscriptionId: string, active: boolean): Promise<Subscription> {
    return this.client.patch<Subscription>(
      `/api/v1/subscriptions/${id(subscriptionId)}`,
      { active },
      { token, timeoutMs: NOTIFICATION_WRITE_TIMEOUT_MS }
    );
  }

  unsubscribe(token: string, subscriptionId: string): Promise<void> {
    return this.client.delete(`/api/v1/subscriptions/${id(subscriptionId)}`, {
      token,
      timeoutMs: NOTIFICATION_WRITE_TIMEOUT_MS,
    });
  }

  getPreferences(token: string): Promise<NotificationPreferences> {
    return this.client.get<NotificationPreferences>("/api/v1/notification-preferences", { token });
  }

  replacePreferences(token: string, eventTypes: EventType[]): Promise<NotificationPreferences> {
    return this.client.put<NotificationPreferences>(
      "/api/v1/notification-preferences",
      { event_types: eventTypes },
      { token, timeoutMs: NOTIFICATION_WRITE_TIMEOUT_MS }
    );
  }

  listNotifications(token: string, cursor?: string): Promise<NotificationPage> {
    const params = new URLSearchParams({ limit: String(NOTIFICATION_PAGE_SIZE) });
    if (cursor) {
      params.set("cursor", cursor);
    }
    return this.client.get<NotificationPage>(`/api/v1/notifications?${params.toString()}`, {
      token,
    });
  }
}
