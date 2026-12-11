import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { type ApiError, generateCorrelationId, toApiError } from "../api/client";
import type { CoreAdminClient } from "../api/coreAdmin";
import { isNotServedYet, type TicketingAdminClient } from "../api/ticketingAdmin";
import { type Resource, useResource } from "../api/useResource";
import { useAuth } from "../auth/AuthContext";
import { isUnavailable } from "../consultation/shared";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";

interface StaffContextValue {
  admin: CoreAdminClient;
  ticketing: TicketingAdminClient;
  token: string;
  /** Core answered 403: the screen falls back to the access notice (TD-001). */
  deny: () => void;
}

const StaffContext = createContext<StaffContextValue | null>(null);

export function StaffProvider({ children, ...value }: StaffContextValue & { children: ReactNode }) {
  return <StaffContext.Provider value={value}>{children}</StaffContext.Provider>;
}

export function useStaff(): StaffContextValue {
  const ctx = useContext(StaffContext);
  if (!ctx) {
    throw new Error("useStaff must be used within a StaffProvider");
  }
  return ctx;
}

/** Core's answer on the token decides, not the role the browser read from it (TD-001). */
export function useAuthorityOf(error: ApiError | null) {
  const { expireSession } = useAuth();
  const { deny } = useStaff();
  useEffect(() => {
    if (error?.status === 401) {
      expireSession();
    } else if (error?.status === 403) {
      deny();
    }
  }, [error, expireSession, deny]);
}

/** A staff read with the staff token; `load` must be memoized by the caller. */
export function useStaffResource<T>(load: ((token: string) => Promise<T>) | null): Resource<T> {
  const { token } = useStaff();
  const resource = useResource(useMemo(() => (load ? () => load(token) : null), [load, token]));
  useAuthorityOf(resource.error);
  return resource;
}

/** One page of a staff list: its items and the cursor of the next page, null on the last. */
export interface Paged<T> {
  items: T[];
  next: string | null;
}

/**
 * A paged staff list: the first page loads with the query, and "Load more" sends the next cursor of the
 * same query. A new query (a new `loadPage`) starts again from its first page (TD-007).
 */
export function useStaffPages<T, P extends Paged<T> = Paged<T>>(
  loadPage: ((token: string, cursor?: string) => Promise<P>) | null
) {
  const { token } = useStaff();
  const first = useStaffResource(
    useMemo(() => (loadPage ? (tk: string) => loadPage(tk) : null), [loadPage])
  );
  // Later pages belong to the first page they followed; a reload or a new query drops them.
  const [extra, setExtra] = useState<{ base: P; items: T[]; next: string | null } | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [moreError, setMoreError] = useState<ApiError | null>(null);
  useAuthorityOf(moreError);

  const current = extra && extra.base === first.data ? extra : null;
  const items = first.data ? [...first.data.items, ...(current?.items ?? [])] : [];
  const next = current ? current.next : (first.data?.next ?? null);

  const loadMore = useCallback(async () => {
    if (!loadPage || !first.data || !next) {
      return;
    }
    const base = first.data;
    setLoadingMore(true);
    setMoreError(null);
    try {
      const page = await loadPage(token, next);
      setExtra((prev) => ({
        base,
        items: [...(prev && prev.base === base ? prev.items : []), ...page.items],
        next: page.next,
      }));
    } catch (reason) {
      setMoreError(toApiError(reason));
    } finally {
      setLoadingMore(false);
    }
  }, [loadPage, first.data, next, token]);

  return { first, items, next, loadMore, loadingMore, moreError };
}

/** "Load more" while the list has a next page, with the error of the last attempt. */
export function LoadMore({
  next,
  loading,
  error,
  onLoad,
}: {
  next: string | null;
  loading: boolean;
  error: ApiError | null;
  onLoad: () => void;
}) {
  const { t } = useI18n();
  return (
    <>
      {error && <StaffReadError error={error} onRetry={onLoad} />}
      {next && !error && (
        <button type="button" className="btn-secondary" disabled={loading} onClick={onLoad}>
          {loading ? t("staff.loading") : t("staff.loadMore")}
        </button>
      )}
    </>
  );
}

/** A failed staff read: a translated message, the correlation id and a retry. */
export function StaffReadError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const { t } = useI18n();
  if (error.status === 401 || error.status === 403) {
    return null;
  }
  return (
    <div className="feedback-error" role="alert">
      <p>
        {isNotServedYet(error)
          ? t("staff.error.notServedYet")
          : isUnavailable(error) || error.status === 503
          ? t("staff.error.readUnavailable")
          : `${t("staff.error.readFailed")} (${error.code})`}
        {error.correlationId ? ` (${t("status.correlationId")}: ${error.correlationId})` : ""}
      </p>
      <button type="button" className="btn-secondary" onClick={onRetry}>
        {t("status.retry")}
      </button>
    </div>
  );
}

// ---- Writes (TD-002) ----

/**
 * A create is never resent by itself; a change, a create sent with the draft's idempotency key, and a
 * create that core keeps unique (a repeat answers 409) are safe to send again (TD-002 of both staff
 * changes, TD-003 of add-web-staff-accounts).
 */
export type WriteKind = "create" | "keyed-create" | "unique-create" | "change";

/** No definitive answer: the write may or may not have been committed. */
export function isUnconfirmed(error: ApiError): boolean {
  return isUnavailable(error) || error.status === 503;
}

// Business codes of the staff operations in core-v1.yaml; clients branch on the code (config.yaml).
const CODE_KEY: Record<string, TranslationKey> = {
  CONCURRENT_CHANGE: "staff.error.concurrentChange",
  LINE_CODE_TAKEN: "staff.error.lineCodeTaken",
  STOP_IN_USE: "staff.error.stopInUse",
  LINE_IN_USE: "staff.error.lineInUse",
  STOP_NOT_ACTIVE: "staff.error.stopNotActive",
  LINE_NOT_ACTIVE: "staff.error.lineNotActive",
  INVALID_SCHEDULE: "staff.error.invalidSchedule",
  SCHEDULE_CONFLICT: "staff.error.scheduleConflict",
  SCHEDULE_STATE_INVALID: "staff.error.scheduleStateInvalid",
  TRIP_STATE_INVALID: "staff.error.tripStateInvalid",
  VALIDATION_ERROR: "staff.error.validation",
  STOP_NOT_FOUND: "staff.error.notFound",
  LINE_NOT_FOUND: "staff.error.notFound",
  SCHEDULE_NOT_FOUND: "staff.error.notFound",
  TRIP_NOT_FOUND: "staff.error.notFound",
  DISRUPTION_NOT_FOUND: "staff.error.notFound",
  NOT_FOUND: "staff.error.notFound",
  INVALID_DISRUPTION_SCOPE: "staff.error.invalidDisruptionScope",
  DISRUPTION_CLOSED: "staff.error.disruptionClosed",
  IDEMPOTENCY_CONFLICT: "staff.error.idempotencyConflict",
  INVALID_INPUT: "staff.error.validation",
  EMAIL_ALREADY_REGISTERED: "staff.error.emailTaken",
};

export type Feedback =
  | { kind: "done"; message: TranslationKey }
  | { kind: "failed"; error: ApiError; write: WriteKind; retry?: () => void; message?: TranslationKey };

interface WriteOptions<T> {
  write: WriteKind;
  /** Message once core confirms the write. */
  done: TranslationKey;
  /** Reloads what the write changed, after a success or an unconfirmed write. */
  reload: () => void;
  onSuccess?: (value: T) => void;
  /** Also reload after a business rejection (422), when it means the item changed meanwhile. */
  reloadWhenRejected?: boolean;
}

/**
 * One staff write at a time per screen. The client sends it once (10 s, no retry); an unconfirmed
 * write reloads the list, and only staff decide to send it again (TD-002, NFR-COM-06).
 */
export function useStaffWrite() {
  const { expireSession } = useAuth();
  const { deny } = useStaff();
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<Feedback | null>(null);

  const run = useCallback(
    // `resent` is set by Send again only: the answer may be about the write an earlier, unconfirmed attempt made.
    async <T,>(send: () => Promise<T>, options: WriteOptions<T>, resent = false): Promise<boolean> => {
      setBusy(true);
      setFeedback(null);
      try {
        const value = await send();
        setFeedback({ kind: "done", message: options.done });
        options.onSuccess?.(value);
        options.reload();
        return true;
      } catch (reason) {
        const error = toApiError(reason);
        if (error.status === 401) {
          expireSession();
          return false;
        }
        if (error.status === 403) {
          deny();
          return false;
        }
        const unconfirmed = isUnconfirmed(error);
        // A unique create sent again and refused as taken was most likely made by the attempt whose answer was
        // lost: the list is reloaded and the message says to look there before trying another email (TD-003).
        const takenByEarlierAttempt =
          resent && options.write === "unique-create" && error.code === "EMAIL_ALREADY_REGISTERED";
        if (unconfirmed || takenByEarlierAttempt || (options.reloadWhenRejected && error.status === 422)) {
          options.reload();
        }
        // A conflict changed nothing, so even a create is safe to send again; an unconfirmed create
        // may have been committed, so staff check the reloaded list instead.
        const resend =
          error.code === "CONCURRENT_CHANGE" || (unconfirmed && options.write !== "create");
        setFeedback({
          kind: "failed",
          error,
          write: options.write,
          retry: resend ? () => void run(send, options, true) : undefined,
          message: takenByEarlierAttempt ? "staff.error.emailTakenAfterResend" : undefined,
        });
        return false;
      } finally {
        setBusy(false);
      }
    },
    [expireSession, deny]
  );

  return { busy, feedback, run, clear: useCallback(() => setFeedback(null), []) };
}

/**
 * One idempotency key per draft: the same body gets the same key until `reset` after a success, and
 * any change to the body gets a new one, so a key never meets another body (TD-002).
 */
export function useDraftKey() {
  const draft = useRef<{ body: string; key: string } | null>(null);
  const keyFor = useCallback((body: unknown) => {
    const text = JSON.stringify(body);
    if (draft.current?.body !== text) {
      draft.current = { body: text, key: generateCorrelationId() };
    }
    return draft.current.key;
  }, []);
  const reset = useCallback(() => {
    draft.current = null;
  }, []);
  return { keyFor, reset };
}

const UNCONFIRMED_KEY: Record<WriteKind, TranslationKey> = {
  create: "staff.error.unconfirmedCreate",
  "keyed-create": "staff.error.unconfirmedKeyedCreate",
  "unique-create": "staff.error.unconfirmedUniqueCreate",
  change: "staff.error.unconfirmedChange",
};

export function WriteFeedback({ feedback }: { feedback: Feedback | null }) {
  const { t } = useI18n();
  if (!feedback) {
    return null;
  }
  if (feedback.kind === "done") {
    return (
      <div className="feedback-ok" role="status">
        {t(feedback.message)}
      </div>
    );
  }
  const { error, write, retry } = feedback;
  const known = CODE_KEY[error.code];
  const message = feedback.message
    ? t(feedback.message)
    : isUnconfirmed(error)
      ? t(UNCONFIRMED_KEY[write])
      : known
        ? t(known)
        : `${t("staff.error.failed")} (${error.code})`;
  return (
    <div className="feedback-error" role="alert">
      <p>
        {message}
        {error.correlationId ? ` (${t("status.correlationId")}: ${error.correlationId})` : ""}
      </p>
      {retry && (
        <button type="button" className="btn-secondary" onClick={retry}>
          {t("staff.sendAgain")}
        </button>
      )}
    </div>
  );
}

/** Asks before a permanent or far-reaching action. */
export function ConfirmAction({
  label,
  question,
  confirmLabel,
  busy,
  onConfirm,
  danger = false,
}: {
  label: string;
  question: string;
  confirmLabel: string;
  busy: boolean;
  onConfirm: () => void;
  danger?: boolean;
}) {
  const { t } = useI18n();
  const [asking, setAsking] = useState(false);
  if (!asking) {
    return (
      <button type="button" className="btn-secondary" disabled={busy} onClick={() => setAsking(true)}>
        {label}
      </button>
    );
  }
  return (
    <div className="confirm-box" role="group" aria-label={label}>
      <p>{question}</p>
      <div className="btn-row">
        <button
          type="button"
          className={danger ? "btn-danger" : "btn-primary"}
          disabled={busy}
          onClick={() => {
            setAsking(false);
            onConfirm();
          }}
        >
          {confirmLabel}
        </button>
        <button type="button" className="btn-secondary" onClick={() => setAsking(false)}>
          {t("staff.cancel")}
        </button>
      </div>
    </div>
  );
}

export function StatusLabel({ status }: { status: "active" | "deactivated" }) {
  const { t } = useI18n();
  return (
    <span className={`status-tag status-tag--${status}`}>
      {t(status === "active" ? "staff.status.active" : "staff.status.deactivated")}
    </span>
  );
}
