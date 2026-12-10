import { useEffect, useState, type FormEvent } from "react";
import { ApiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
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
    setSubmitting(true);
    setErrorMsg(null);
    setSuccessMsg(null);
    try {
      await register({
        email: email.trim(),
        password,
        display_name: displayName.trim(),
      });
      setPassword("");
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
            <dl className="profile-list">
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

            {/* Save profile sits to the right of the name it saves (redesign-web-shell TD-015). */}
            <form className="inline-form" onSubmit={(e) => void handleUpdateProfile(e)}>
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
              <button type="submit" className="btn-primary" disabled={submitting}>
                {t("auth.updateProfileSubmit")}
              </button>
            </form>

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
            <input
              className="form-input"
              type="password"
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
            <input
              className="form-input"
              type="password"
              required
              minLength={12}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
            />
            <span className="form-hint">{t("auth.passwordHint")}</span>
          </label>
          <button type="submit" className="btn-primary" disabled={submitting}>
            {t("auth.signUpSubmit")}
          </button>
        </form>
      )}
    </section>
  );
}
