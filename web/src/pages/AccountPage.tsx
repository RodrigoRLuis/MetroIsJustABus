import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { isUnavailable } from "../consultation/shared";
import { PasswordInput } from "../shell/PasswordInput";
import { useI18n } from "../i18n";
import type { TranslationKey } from "../i18n/en";

function translateAuthError(error: unknown, t: (key: TranslationKey) => string): string {
  if (error instanceof ApiError) {
    let messageKey: TranslationKey = "auth.error.generic";
    switch (error.code) {
      case "INVALID_CREDENTIALS":
        messageKey = "auth.error.invalidCredentials";
        break;
      case "EMAIL_ALREADY_REGISTERED":
        messageKey = "auth.error.emailExists";
        break;
      case "AUTHENTICATION_REQUIRED":
        messageKey = "auth.error.authRequired";
        break;
      case "VALIDATION_ERROR":
        messageKey = "auth.error.validation";
        break;
      case "DEPENDENCY_UNAVAILABLE":
      case "REQUEST_TIMEOUT":
        messageKey = "auth.error.unavailable";
        break;
    }
    return error.correlationId
      ? `${t(messageKey)} (${t("status.correlationId")}: ${error.correlationId})`
      : t(messageKey);
  }
  return t("auth.error.generic");
}

function withCorrelation(message: string, error: ApiError, t: (key: TranslationKey) => string): string {
  return error.correlationId ? `${message} (${t("status.correlationId")}: ${error.correlationId})` : message;
}

// Bounds of `PasswordChange` in core-v1.yaml: both passwords up to 200, the new one from 12. JSON Schema counts characters, not UTF-16 units.
const NEW_PASSWORD_MIN = 12;
const PASSWORD_MAX = 200;

/** The first rule of add-web-password-change TD-001 the input breaks, or null when it can be sent. */
export function passwordRuleBroken(current: string, next: string, confirmation: string): TranslationKey | null {
  const length = Array.from(next).length;
  if (length < NEW_PASSWORD_MIN || length > PASSWORD_MAX) {
    return "auth.password.rule.length";
  }
  if (confirmation !== next) {
    return "auth.password.rule.mismatch";
  }
  if (next === current) {
    return "auth.password.rule.unchanged";
  }
  return null;
}

function passwordChangeError(error: unknown, t: (key: TranslationKey) => string): string {
  if (!(error instanceof ApiError)) {
    return t("auth.error.generic");
  }
  const keys: Record<string, TranslationKey> = {
    CURRENT_PASSWORD_INCORRECT: "auth.password.error.incorrect",
    PASSWORD_UNCHANGED: "auth.password.rule.unchanged",
    VALIDATION_ERROR: "auth.error.validation",
  };
  // No answer, core down, or nginx's 502/504 for a core that crashed or did not answer: the change may have
  // committed (TD-002).
  const key = isUnavailable(error)
    ? "auth.password.error.unknown"
    : Object.hasOwn(keys, error.code)
      ? keys[error.code]
      : "auth.error.generic";
  return withCorrelation(t(key), error, t);
}

/**
 * Change password section of the signed-in Account screen (add-web-password-change). Sent once, never retried.
 * A wrong current password clears that field only, so the new one need not be typed twice again; every other
 * answer clears the three fields, as the change may have been made (TD-002, redesign-web-shell TD-021).
 */
function ChangePasswordSection() {
  const { t } = useI18n();
  const { changePassword } = useAuth();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [sending, setSending] = useState(false);
  const [okMsg, setOkMsg] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);

  const clearFields = () => {
    setCurrent("");
    setNext("");
    setConfirmation("");
  };

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (sending) {
      return;
    }
    setOkMsg(null);
    setErrMsg(null);
    const broken = passwordRuleBroken(current, next, confirmation);
    if (broken) {
      // Nothing was sent, so the fields stay for the person to fix the one that is wrong.
      setErrMsg(t(broken));
      return;
    }
    setSending(true);
    try {
      await changePassword({ current_password: current, new_password: next });
      setOkMsg(t("auth.password.success"));
      clearFields();
    } catch (error) {
      setErrMsg(passwordChangeError(error, t));
      if (error instanceof ApiError && error.code === "CURRENT_PASSWORD_INCORRECT") {
        setCurrent("");
      } else {
        clearFields();
      }
    } finally {
      setSending(false);
    }
  };

  return (
    <section aria-labelledby="password-heading">
      <h3 id="password-heading">{t("auth.password.title")}</h3>
      {okMsg && (
        <div className="feedback-ok" role="status">
          {okMsg}
        </div>
      )}
      {errMsg && (
        <div className="feedback-error" role="alert">
          {errMsg}
        </div>
      )}
      <form className="form-stack form-stack--centred" onSubmit={(e) => void handleSubmit(e)}>
        <label className="form-field">
          <span>{t("auth.password.current")}</span>
          <PasswordInput
            className="form-input"
            autoComplete="current-password"
            required
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
          />
        </label>
        <label className="form-field">
          <span>{t("auth.password.new")}</span>
          <PasswordInput
            className="form-input"
            autoComplete="new-password"
            required
            minLength={NEW_PASSWORD_MIN}
            value={next}
            onChange={(e) => setNext(e.target.value)}
          />
          <span className="form-hint">{t("auth.passwordHint")}</span>
        </label>
        <label className="form-field">
          <span>{t("auth.password.confirm")}</span>
          <input
            className="form-input"
            type="password"
            autoComplete="new-password"
            required
            value={confirmation}
            onChange={(e) => setConfirmation(e.target.value)}
          />
        </label>
        <div className="btn-row btn-row--end">
          <button type="submit" className="btn-primary" disabled={sending}>
            {t("auth.password.submit")}
          </button>
        </div>
      </form>
    </section>
  );
}

// Instants arrive in UTC; the UI shows them in Europe/Lisbon (config.yaml, Values).
function formatInstant(iso: string, locale: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return new Intl.DateTimeFormat(locale === "pt" ? "pt-PT" : "en-GB", {
    dateStyle: "long",
    timeZone: "Europe/Lisbon",
  }).format(date);
}

export function AccountPage() {
  const { t, locale } = useI18n();
  const {
    token,
    account,
    loadError,
    reloadAccount,
    sessionExpired,
    signIn,
    register,
    updateProfile,
    deleteAccount,
    signOut,
  } = useAuth();

  const [mode, setMode] = useState<"signIn" | "signUp">("signIn");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordRepeat, setPasswordRepeat] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [profileName, setProfileName] = useState("");
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (account) {
      setProfileName(account.display_name);
    }
  }, [account]);

  const handleSignIn = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await signIn({ email: email.trim(), password });
      setPassword("");
    } catch (error) {
      setErrorMsg(translateAuthError(error, t));
    } finally {
      setSubmitting(false);
    }
  };

  const handleSignUp = async (event: FormEvent) => {
    event.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);
    if (password !== passwordRepeat) {
      // Nothing is sent; both fields stay so the person can see which one to fix.
      setErrorMsg(t("auth.rule.passwordsDiffer"));
      return;
    }
    setSubmitting(true);
    try {
      await register({
        email: email.trim(),
        password,
        display_name: displayName.trim(),
      });
      setPassword("");
      setPasswordRepeat("");
      setMode("signIn");
      setSuccessMsg(t("auth.registerSuccess"));
    } catch (error) {
      setErrorMsg(translateAuthError(error, t));
    } finally {
      setSubmitting(false);
    }
  };

  const handleUpdateProfile = async (event: FormEvent) => {
    event.preventDefault();
    setSubmitting(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await updateProfile({ display_name: profileName.trim() });
      setSuccessMsg(t("auth.updateProfileSuccess"));
    } catch (error) {
      setErrorMsg(translateAuthError(error, t));
    } finally {
      setSubmitting(false);
    }
  };

  const handleDeleteAccount = async () => {
    setSubmitting(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await deleteAccount();
      setConfirmingDelete(false);
    } catch (error) {
      setErrorMsg(translateAuthError(error, t));
    } finally {
      setSubmitting(false);
    }
  };

  if (token) {
    return (
      <section className="card" aria-labelledby="page-heading">
        <h2 id="page-heading">{t("auth.profileTitle")}</h2>

        {successMsg && (
          <div className="feedback-ok" role="status">
            {successMsg}
          </div>
        )}
        {errorMsg && (
          <div className="feedback-error" role="alert">
            {errorMsg}
          </div>
        )}

        {account ? (
          <>
            <dl className="profile-list profile-list--centred">
              <dt>{t("auth.email")}</dt>
              <dd>{account.email}</dd>
              <dt>{t("auth.displayName")}</dt>
              <dd>{account.display_name}</dd>
              <dt>{t("auth.profileRole")}</dt>
              <dd>
                {account.role === "staff" ? t("auth.role.staff") : t("auth.role.passenger")}
              </dd>
              <dt>{t("auth.profileCreatedAt")}</dt>
              <dd>
                <time dateTime={account.created_at}>
                  {formatInstant(account.created_at, locale)}
                </time>
              </dd>
            </dl>

            {/* Under its heading, the field centred and its button under it on the right (redesign-web-shell TD-015). */}
            <section aria-labelledby="name-heading">
              <h3 id="name-heading">{t("auth.nameTitle")}</h3>
              <form className="form-stack form-stack--centred" onSubmit={(e) => void handleUpdateProfile(e)}>
                <label className="form-field">
                  <span>{t("auth.displayName")}</span>
                  <input
                    className="form-input"
                    type="text"
                    required
                    minLength={1}
                    maxLength={100}
                    value={profileName}
                    onChange={(e) => setProfileName(e.target.value)}
                  />
                </label>
                <div className="btn-row btn-row--end">
                  <button type="submit" className="btn-primary" disabled={submitting}>
                    {t("auth.updateProfileSubmit")}
                  </button>
                </div>
              </form>
            </section>

            <hr className="divider" />
            <ChangePasswordSection />

            {/* FR-ACC-05 covers passengers; staff accounts are not self-deleted here. */}
            {account.role === "passenger" && (
              <>
                <hr className="divider" />

                <h3>{t("auth.deleteTitle")}</h3>
                {/* The button to the right of what it does; under it on a narrow screen (TD-015). */}
                <div className="split-row">
                  <p>{t("auth.deleteDescription")}</p>
                  {confirmingDelete ? (
                    <div className="btn-row" role="group" aria-label={t("auth.deleteTitle")}>
                      <span>{t("auth.deleteConfirmPrompt")}</span>
                      <button
                        type="button"
                        className="btn-danger"
                        disabled={submitting}
                        onClick={() => void handleDeleteAccount()}
                      >
                        {t("auth.deleteConfirmSubmit")}
                      </button>
                      <button
                        type="button"
                        className="btn-secondary"
                        disabled={submitting}
                        onClick={() => setConfirmingDelete(false)}
                      >
                        {t("auth.deleteCancel")}
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      className="btn-danger"
                      onClick={() => setConfirmingDelete(true)}
                    >
                      {t("auth.deleteButton")}
                    </button>
                  )}
                </div>
              </>
            )}
          </>
        ) : loadError ? (
          <div className="feedback-error" role="alert">
            <p>{translateAuthError(loadError, t)}</p>
            <button type="button" className="btn-secondary" onClick={reloadAccount}>
              {t("status.retry")}
            </button>
          </div>
        ) : (
          <p>{t("status.checking")}</p>
        )}

        <hr className="divider" />
        {/* Outside the profile branch so sign-out stays reachable when loading fails (TD-004). */}
        <div className="btn-row btn-row--end">
          <button type="button" className="btn-secondary" onClick={signOut}>
            {t("auth.signOut")}
          </button>
        </div>
      </section>
    );
  }

  return (
    <section className="card" aria-labelledby="page-heading">
      <h2 id="page-heading">{t("page.account.title")}</h2>
      <p>{t("page.account.description")}</p>

      {sessionExpired && (
        <div className="feedback-error" role="alert">
          {t("auth.sessionExpired")}
        </div>
      )}
      {successMsg && (
        <div className="feedback-ok" role="status">
          {successMsg}
        </div>
      )}
      {errorMsg && (
        <div className="feedback-error" role="alert">
          {errorMsg}
        </div>
      )}

      <div className="tab-group" role="tablist" aria-label={t("page.account.title")}>
        <button
          type="button"
          role="tab"
          aria-selected={mode === "signIn"}
          className={mode === "signIn" ? "btn-primary" : "btn-secondary"}
          onClick={() => {
            setMode("signIn");
            setErrorMsg(null);
          }}
        >
          {t("auth.tab.signIn")}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={mode === "signUp"}
          className={mode === "signUp" ? "btn-primary" : "btn-secondary"}
          onClick={() => {
            setMode("signUp");
            setErrorMsg(null);
            setSuccessMsg(null);
          }}
        >
          {t("auth.tab.signUp")}
        </button>
      </div>

      {mode === "signIn" ? (
        <form className="form-stack" onSubmit={(e) => void handleSignIn(e)}>
          <label className="form-field">
            <span>{t("auth.email")}</span>
            <input
              className="form-input"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label className="form-field">
            <span>{t("auth.password")}</span>
            <PasswordInput
              className="form-input"
              autoComplete="current-password"
              required
              minLength={1}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
          </label>
          <button type="submit" className="btn-primary" disabled={submitting}>
            {t("auth.signInSubmit")}
          </button>
        </form>
      ) : (
        <form className="form-stack" onSubmit={(e) => void handleSignUp(e)}>
          <label className="form-field">
            <span>{t("auth.email")}</span>
            <input
              className="form-input"
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
            />
          </label>
          <label className="form-field">
            <span>{t("auth.displayName")}</span>
            <input
              className="form-input"
              type="text"
              required
              minLength={1}
              maxLength={100}
              value={displayName}
              onChange={(e) => setDisplayName(e.target.value)}
            />
          </label>
          <label className="form-field">
            <span>{t("auth.password")}</span>
            <PasswordInput
              className="form-input"
              autoComplete="new-password"
              required
              minLength={12}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <span className="form-hint">{t("auth.passwordHint")}</span>
          </label>
          {/* Typed again, without a show button, to catch a typo before the account exists (TD-018). */}
          <label className="form-field">
            <span>{t("auth.passwordRepeat")}</span>
            <input
              className="form-input"
              type="password"
              autoComplete="new-password"
              required
              value={passwordRepeat}
              onChange={(e) => setPasswordRepeat(e.target.value)}
            />
          </label>
          <button type="submit" className="btn-primary" disabled={submitting}>
            {t("auth.signUpSubmit")}
          </button>
        </form>
      )}
    </section>
  );
}
