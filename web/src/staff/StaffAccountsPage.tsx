import { useCallback, useId, useState, type FormEvent } from "react";
import type { RegisterAccountInput } from "../api/coreAccounts";
import { Loading } from "../consultation/shared";
import { formatLisbonDateTime } from "../format/time";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";
import { useListSearch } from "../shell/ListSearch";
import { PasswordInput } from "../shell/PasswordInput";
import { useShowMore } from "../shell/ShowMore";
import { staffAccountBody, type StaffAccountDraft } from "./rules";
import {
  StaffReadError,
  StaffTitle,
  TableScroll,
  useStaff,
  useStaffResource,
  useStaffWrite,
  WriteFeedback,
} from "./shared";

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
        <PasswordInput
          className="form-input"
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
      <div className="btn-row btn-row--end">
        <button type="submit" className="btn-primary" disabled={busy}>
          {busy ? t("staff.sending") : t("staff.accounts.createSubmit")}
        </button>
      </div>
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
  // Searched in the browser, by name or email (redesign-web-shell TD-014, TD-017).
  const accountSearch = useListSearch(
    list.data,
    (account) => `${account.display_name} ${account.email}`,
    t("staff.accounts.search")
  );
  const { visible: shownAccounts, more: shownAccountsMore, listRef: shownAccountsRef } = useShowMore(
    accountSearch.results,
    accountSearch.query
  );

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
      <StaffTitle>{t("staff.accounts.title")}</StaffTitle>
      <section className="card" aria-labelledby="staff-account-create-heading">
        <h3 id="staff-account-create-heading">{t("staff.accounts.create")}</h3>
        <p className="form-hint staff-form-lead">{t("staff.accounts.createHint")}</p>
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
        <h3 id="staff-account-list-heading">{t("staff.accounts.listTitle")}</h3>
        {accountSearch.form}
        {list.error ? (
          <StaffReadError error={list.error} onRetry={list.reload} />
        ) : list.loading || !list.data ? (
          <Loading />
        ) : list.data.length === 0 ? (
          <p>{t("staff.accounts.none")}</p>
        ) : shownAccounts.length === 0 ? (
          accountSearch.noMatch
        ) : (
          <>
            <TableScroll>
              <table className="data-table staff-table">
                <thead>
                  <tr>
                    <th scope="col">{t("staff.accounts.displayName")}</th>
                    <th scope="col">{t("staff.accounts.email")}</th>
                    <th scope="col">{t("staff.accounts.createdAt")}</th>
                  </tr>
                </thead>
                <tbody ref={shownAccountsRef}>
                  {shownAccounts.map((account) => (
                    <tr key={account.account_id} data-testid="staff-account">
                      <th scope="row">
                        <span className="staff-table__text">
                          {account.display_name}
                        </span>
                      </th>
                      <td>
                        <span className="staff-table__text">
                          {account.email}
                        </span>
                      </td>
                      <td className="staff-table__nowrap">{formatLisbonDateTime(account.created_at, locale)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
            {shownAccountsMore}
          </>
        )}
      </section>
    </>
  );
}
