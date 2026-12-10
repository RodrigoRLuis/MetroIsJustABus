import { useCallback, useId, useState, type FormEvent } from "react";
import type { RegisterAccountInput } from "../api/coreAccounts";
import { Loading } from "../consultation/shared";
import { formatLisbonDateTime } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { staffAccountBody, type StaffAccountDraft } from "./rules";
import { StaffReadError, useStaff, useStaffResource, useStaffWrite, WriteFeedback } from "./shared";

const EMPTY: StaffAccountDraft = { email: "", displayName: "", password: "", repeatPassword: "" };

/**
 * The creation form. It keeps its input until core confirms the account; the parent remounts it empty
 * afterwards, so the password leaves the screen (TD-004).
 */
function StaffAccountForm({ busy, onSubmit }: { busy: boolean; onSubmit: (body: RegisterAccountInput) => void }) {
  const { t } = useI18n();
  const [draft, setDraft] = useState(EMPTY);
  const [rule, setRule] = useState<TranslationKey | null>(null);
  const passwordHint = useId();
  const field = (name: keyof StaffAccountDraft) => (e: { target: { value: string } }) => {
    const value = e.target.value;
    setDraft((current) => ({ ...current, [name]: value }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const result = staffAccountBody(draft);
    setRule("rule" in result ? result.rule : null);
    if ("body" in result) {
      onSubmit(result.body);
    }
  };

  return (
    <form className="form-stack" noValidate onSubmit={submit}>
      <label className="form-field">
        <span>{t("staff.accounts.email")}</span>
        <input
          className="form-input"
          type="email"
          autoComplete="off"
          value={draft.email}
          onChange={field("email")}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.accounts.displayName")}</span>
        <input
          className="form-input"
          autoComplete="off"
          value={draft.displayName}
          onChange={field("displayName")}
        />
      </label>
      <label className="form-field">
        <span>{t("staff.accounts.password")}</span>
        <input
          className="form-input"
          type="password"
          autoComplete="new-password"
          aria-describedby={passwordHint}
          value={draft.password}
          onChange={field("password")}
        />
      </label>
      <p id={passwordHint} className="form-hint">
        {t("staff.accounts.passwordHint")}
      </p>
      <label className="form-field">
        <span>{t("staff.accounts.repeatPassword")}</span>
        <input
          className="form-input"
          type="password"
          autoComplete="new-password"
          value={draft.repeatPassword}
          onChange={field("repeatPassword")}
        />
      </label>
      {rule && (
        <p className="feedback-error" role="alert">
          {t(rule)}
        </p>
      )}
      <button type="submit" className="btn-primary" disabled={busy}>
        {busy ? t("staff.sending") : t("staff.accounts.createSubmit")}
      </button>
    </form>
  );
}

/** Who has staff access, and creation of staff accounts (FR-ACC-04, TD-001). */
export function StaffAccountsPage() {
  const { t, locale } = useI18n();
  const { admin, token } = useStaff();
  const list = useStaffResource(useCallback((tk: string) => admin.listStaffAccounts(tk), [admin]));
  const { busy, feedback, run } = useStaffWrite();
  const [formKey, setFormKey] = useState(0);
  const [created, setCreated] = useState<string | null>(null);

  const create = (body: RegisterAccountInput) => {
    setCreated(null);
    // Sent once; Send again after an unconfirmed answer is safe because core keeps emails unique (TD-003).
    void run(() => admin.createStaffAccount(token, body), {
      write: "unique-create",
      done: "staff.accounts.created",
      reload: list.reload,
      onSuccess: (account) => {
        setCreated(account.email);
        setFormKey((n) => n + 1);
      },
    });
  };

  return (
    <>
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("staff.accounts.title")}</h2>
        <h3>{t("staff.accounts.create")}</h3>
        <p className="form-hint">{t("staff.accounts.createHint")}</p>
        <StaffAccountForm key={formKey} busy={busy} onSubmit={create} />
        {feedback?.kind === "done" && created ? (
          <div className="feedback-ok" role="status">
            <p>
              {t("staff.accounts.created")}: <strong>{created}</strong>
            </p>
            <p>{t("staff.accounts.shareHint")}</p>
          </div>
        ) : (
          <WriteFeedback feedback={feedback} />
        )}
      </section>
      <section className="card" aria-labelledby="staff-account-list-heading">
        <h2 id="staff-account-list-heading">{t("staff.accounts.listTitle")}</h2>
        {list.error ? (
          <StaffReadError error={list.error} onRetry={list.reload} />
        ) : list.loading || !list.data ? (
          <Loading />
        ) : list.data.length === 0 ? (
          <p>{t("staff.accounts.none")}</p>
        ) : (
          <ul className="item-list staff-list">
            {list.data.map((account) => (
              <li key={account.account_id} data-testid="staff-account">
                <h3>{account.display_name}</h3>
                <p>{account.email}</p>
                <p className="form-hint">
                  {t("staff.accounts.createdAt")}: {formatLisbonDateTime(account.created_at, locale)}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}
