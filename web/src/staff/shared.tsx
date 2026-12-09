import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { type ApiError, toApiError } from "../api/client";
import type { CoreAdminClient } from "../api/coreAdmin";
import { type Resource, useResource } from "../api/useResource";
import { useAuth } from "../auth/AuthContext";
import { isUnavailable } from "../consultation/shared";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";

interface StaffContextValue {
  admin: CoreAdminClient;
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
function useAuthorityOf(error: ApiError | null) {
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

/** A failed staff read: a translated message, the correlation id and a retry. */
export function StaffReadError({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  const { t } = useI18n();
  if (error.status === 401 || error.status === 403) {
    return null;
  }
  return (
    <div className="feedback-error" role="alert">
      <p>
        {isUnavailable(error) || error.status === 503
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

/** A create is never resent by itself; a change is safe to send again (TD-002). */
export type WriteKind = "create" | "change";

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
};

export type Feedback =
  | { kind: "done"; message: TranslationKey }
  | { kind: "failed"; error: ApiError; write: WriteKind; retry?: () => void };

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
    async <T,>(send: () => Promise<T>, options: WriteOptions<T>): Promise<boolean> => {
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
        if (unconfirmed || (options.reloadWhenRejected && error.status === 422)) {
          options.reload();
        }
        // A conflict changed nothing, so even a create is safe to send again; an unconfirmed create
        // may have been committed, so staff check the reloaded list instead.
        const resend =
          error.code === "CONCURRENT_CHANGE" || (unconfirmed && options.write === "change");
        setFeedback({
          kind: "failed",
          error,
          write: options.write,
          retry: resend ? () => void run(send, options) : undefined,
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
  const message = isUnconfirmed(error)
    ? t(write === "create" ? "staff.error.unconfirmedCreate" : "staff.error.unconfirmedChange")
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
