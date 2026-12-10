import type { ApiError } from "../api/client";
import { isUnavailable } from "../consultation/shared";

/** One purchase intent: the key is reused only to retry this intent (TD-002, FR-TKT-05). */
export interface PurchaseIntent {
  accountId: string;
  ticketTypeId: string;
  key: string;
}

/**
 * One storage entry per account, so another account signing in on the same tab and buying never
 * overwrites or clears a pending intent (TD-002).
 */
export function pendingPurchaseKey(accountId: string): string {
  return `metro_pending_purchase:${accountId}`;
}

/**
 * Saved before the call and cleared only once Ticketing gives a definitive outcome, so a reload
 * after a lost response retries with the same key instead of starting a second purchase.
 */
export function saveIntent(intent: PurchaseIntent): void {
  try {
    window.sessionStorage.setItem(pendingPurchaseKey(intent.accountId), JSON.stringify(intent));
  } catch {
    // Storage can be unavailable; the intent then only survives in the page.
  }
}

export function clearIntent(accountId: string): void {
  try {
    window.sessionStorage.removeItem(pendingPurchaseKey(accountId));
  } catch {
    // Nothing to clear.
  }
}

/** The saved intent of this account, if any. Another account's intent is never offered. */
export function loadIntent(accountId: string): PurchaseIntent | null {
  try {
    const stored = window.sessionStorage.getItem(pendingPurchaseKey(accountId));
    const intent = stored ? (JSON.parse(stored) as Partial<PurchaseIntent>) : null;
    if (
      intent &&
      intent.accountId === accountId &&
      typeof intent.ticketTypeId === "string" &&
      typeof intent.key === "string" &&
      intent.key !== ""
    ) {
      return intent as PurchaseIntent;
    }
  } catch {
    // Unreadable entry: treat as none.
  }
  return null;
}

export type PurchaseFailure = "declined" | "cancelled" | "unavailable" | "unconfirmed" | "expired" | "failed";

/** Maps a failed purchase to what the screen does next (design TD-002). Branches on code, never message. */
export function purchaseFailure(error: ApiError): PurchaseFailure {
  if (error.code === "PAYMENT_DECLINED") {
    return "declined";
  }
  if (error.code === "PURCHASE_CANCELLED") {
    return "cancelled";
  }
  if (error.code === "TICKET_TYPE_UNAVAILABLE" || error.status === 404) {
    return "unavailable";
  }
  if (error.status === 401) {
    return "expired";
  }
  // No answer, or Ticketing down: the purchase may have committed, so only a retry with the same
  // key can tell.
  if (error.status === 0 || error.status === 503 || isUnavailable(error)) {
    return "unconfirmed";
  }
  return "failed";
}
