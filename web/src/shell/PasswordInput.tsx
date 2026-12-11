import { useState, type InputHTMLAttributes } from "react";
import { useI18n } from "../i18n";

const eye = (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" />
    <circle cx="12" cy="12" r="3" />
  </svg>
);

const eyeOff = (
  <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
    <path d="M10.6 5.1A10.7 10.7 0 0 1 12 5c6.5 0 10 7 10 7a17.6 17.6 0 0 1-2.2 3.2M6.6 6.6C3.7 8.4 2 12 2 12s3.5 7 10 7a9.7 9.7 0 0 0 5.4-1.6" />
    <path d="M9.9 9.9a3 3 0 0 0 4.2 4.2M3 3l18 18" />
  </svg>
);

/**
 * A password field with a button inside its box that shows the password as text (redesign-web-shell TD-018). One
 * toggle button with a fixed name and `aria-pressed`, so a screen reader says whether the password is shown. A
 * repeat field takes none: it is typed to check the first, so seeing both would defeat it.
 */
export function PasswordInput(props: Omit<InputHTMLAttributes<HTMLInputElement>, "type">) {
  const { t } = useI18n();
  const [shown, setShown] = useState(false);
  return (
    <span className="password-field">
      <input {...props} type={shown ? "text" : "password"} />
      <button
        type="button"
        className="password-field__toggle"
        aria-label={t("auth.showPassword")}
        aria-pressed={shown}
        onClick={() => setShown((value) => !value)}
      >
        {shown ? eyeOff : eye}
      </button>
    </span>
  );
}
