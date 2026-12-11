import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { toApiError } from "../api/client";
import type { NotificationClient } from "../api/notification";
import { useAuth } from "../auth/AuthContext";

/** How often the count is read while the tab is visible (redesign-web-shell TD-003). */
export const UNREAD_POLL_MS = 60_000;

interface UnreadValue {
  /** The passenger's unread count, or null when unknown: visitor, staff, not read yet, or the read failed. */
  unread: number | null;
  /** Sets the count the notifications screen got back from marking notifications read (TD-004). */
  setUnread: (unread: number) => void;
}

const UnreadContext = createContext<UnreadValue | null>(null);

/**
 * The signed-in passenger's unread notification count for the bell (TD-003). It is read when a passenger token
 * appears, when the window regains focus or the tab becomes visible, and every 60 s while visible; never for
 * visitors or staff, and never while the tab is hidden. A failed read hides the badge; a `401` ends the session.
 */
export function UnreadNotificationsProvider({
  client,
  children,
  pollMs = UNREAD_POLL_MS,
}: {
  client: NotificationClient;
  children: ReactNode;
  pollMs?: number;
}) {
  const { token, claims, expireSession } = useAuth();
  const passengerToken = claims?.role === "passenger" ? token : null;
  const [unread, setUnreadState] = useState<number | null>(null);
  // Answers for an earlier token are dropped; a read in flight is not doubled by focus and visibility together.
  const currentToken = useRef(passengerToken);
  currentToken.current = passengerToken;
  const inFlight = useRef<string | null>(null);

  const refresh = useCallback(async () => {
    if (!passengerToken || document.visibilityState === "hidden" || inFlight.current === passengerToken) {
      return;
    }
    inFlight.current = passengerToken;
    try {
      const count = await client.getUnreadCount(passengerToken);
      if (currentToken.current === passengerToken) {
        setUnreadState(count);
      }
    } catch (reason) {
      if (currentToken.current !== passengerToken) {
        return;
      }
      if (toApiError(reason).status === 401) {
        expireSession();
        return;
      }
      setUnreadState(null);
    } finally {
      if (inFlight.current === passengerToken) {
        inFlight.current = null;
      }
    }
  }, [client, passengerToken, expireSession]);

  useEffect(() => {
    setUnreadState(null);
    if (!passengerToken) {
      return;
    }
    void refresh();
    const onFocus = () => void refresh();
    const onVisibility = () => {
      if (document.visibilityState === "visible") {
        void refresh();
      }
    };
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onVisibility);
    const timer = window.setInterval(() => void refresh(), pollMs);
    return () => {
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onVisibility);
      window.clearInterval(timer);
    };
  }, [passengerToken, refresh, pollMs]);

  const setUnread = useCallback((count: number) => setUnreadState(count), []);

  return <UnreadContext.Provider value={{ unread, setUnread }}>{children}</UnreadContext.Provider>;
}

export function useUnreadNotifications(): UnreadValue {
  const ctx = useContext(UnreadContext);
  if (!ctx) {
    throw new Error("useUnreadNotifications must be used within an UnreadNotificationsProvider");
  }
  return ctx;
}
