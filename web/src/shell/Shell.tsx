import { useEffect, useId, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { useAuth } from "../auth/AuthContext";
import { fill, useI18n } from "../i18n";
import { useUnreadNotifications } from "../notifications/UnreadContext";
import { NavLink } from "../router";
import { THEME_CHOICES, useTheme, type ThemeChoice } from "../theme/ThemeContext";
import type { TranslationKey } from "../i18n/en";
import { useTopBarHeight } from "./ListSearch";

const THEME_KEY: Record<ThemeChoice, TranslationKey> = {
  light: "theme.light",
  dark: "theme.dark",
  system: "theme.system",
};

/** Initials of the first two words of the display name, else the email's first letter (redesign-web-shell TD-002). */
export function initials(displayName?: string | null, email?: string | null): string {
  const words = (displayName ?? "").trim().split(/\s+/).filter(Boolean);
  // Array.from takes whole characters, so a name starting with an accent or an emoji is not split.
  const letters = words.slice(0, 2).map((word) => Array.from(word)[0]);
  if (letters.length > 0) {
    return letters.join("").toLocaleUpperCase();
  }
  const first = Array.from((email ?? "").trim())[0];
  return first ? first.toLocaleUpperCase() : "";
}

/** The badge text: the count, or "9+" above nine (TD-003). */
export function badgeText(unread: number): string {
  return unread > 9 ? "9+" : String(unread);
}

function Icon({ children }: { children: ReactNode }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {children}
    </svg>
  );
}

/** The section icons, shared by the primary navigation and the home page's quick actions. */
export const ICONS = {
  lines: <Icon><circle cx="6" cy="18" r="2" /><circle cx="18" cy="6" r="2" /><path d="M8 18h5a3 3 0 0 0 3-3V9a1 1 0 0 1 1-1" /></Icon>,
  disruptions: <Icon><path d="M12 3 2 20h20L12 3Z" /><path d="M12 10v4M12 17h.01" /></Icon>,
  tickets: <Icon><path d="M3 8a2 2 0 0 0 0 4v4h18v-4a2 2 0 0 0 0-4V4H3v4Z" transform="translate(0 2)" /><path d="M14 6v12" strokeDasharray="2 2" /></Icon>,
  bell: <Icon><path d="M6 8a6 6 0 1 1 12 0c0 7 3 9 3 9H3s3-2 3-9" /><path d="M10.3 21a1.94 1.94 0 0 0 3.4 0" /></Icon>,
  person: <Icon><circle cx="12" cy="8" r="4" /><path d="M4 21a8 8 0 0 1 16 0" /></Icon>,
  operations: <Icon><rect x="5" y="4" width="14" height="17" rx="2" /><path d="M9 4V2.5h6V4M9 10h6M9 14h6M9 18h3" /></Icon>,
  gear: <Icon><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z" /></Icon>,
};

/**
 * Lines & Stops, Disruptions and Tickets, and Operations for staff: a bottom bar on phones, centred in the top bar on
 * wide screens (TD-001, TD-017). System status belongs to the staff sections, so Operations stays marked there.
 */
function PrimaryNav({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { t } = useI18n();
  const { claims } = useAuth();
  return (
    <nav className="app-nav" aria-label={t("nav.mainLabel")}>
      <NavLink to="/lines" sections={["/stops", "/trips"]} currentPath={path} onNavigate={navigate} className="nav-link">
        {ICONS.lines}
        <span>{t("nav.lines")}</span>
      </NavLink>
      <NavLink to="/disruptions" currentPath={path} onNavigate={navigate} className="nav-link">
        {ICONS.disruptions}
        <span>{t("nav.disruptions")}</span>
      </NavLink>
      <NavLink to="/tickets" currentPath={path} onNavigate={navigate} className="nav-link">
        {ICONS.tickets}
        <span>{t("nav.tickets")}</span>
      </NavLink>
      {claims?.role === "staff" && (
        <NavLink to="/staff" sections={["/status"]} currentPath={path} onNavigate={navigate} className="nav-link">
          {ICONS.operations}
          <span>{t("nav.operations")}</span>
        </NavLink>
      )}
    </nav>
  );
}

/** The passenger's bell, a link to the notifications screen with the unread badge (TD-003). */
function NotificationBell({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { t } = useI18n();
  const { unread } = useUnreadNotifications();
  const shown = unread !== null && unread > 0;
  const label = shown
    ? `${t("nav.notifications")}, ${fill(t(unread === 1 ? "notify.unread.one" : "notify.unread.other"), { count: unread })}`
    : t("nav.notifications");
  return (
    <NavLink to="/notifications" currentPath={path} onNavigate={navigate} className="icon-button" ariaLabel={label}>
      {ICONS.bell}
      {shown && (
        <span className="badge" aria-hidden="true" data-testid="unread-badge">
          {badgeText(unread)}
        </span>
      )}
    </NavLink>
  );
}

/**
 * The logo's two versions, vector drawings from the owner with the lettering converted to outlines, so they are
 * sharp at every size and pixel density and need no font (TD-013). Both share an 800 x 440 canvas.
 */
const LOGO_RATIO = 800 / 440;
/** The logo's full height on wide screens, matching .app-brand__logo in styles.css. */
const LOGO_HEIGHT = 72;

export function logoSource(theme: "light" | "dark") {
  return { src: `/brand/logo-${theme}.svg`, width: Math.round(LOGO_HEIGHT * LOGO_RATIO), height: LOGO_HEIGHT };
}

/** Scroll needed in one direction before the top bar changes size, so small or layout-made moves do not flip it. */
export const COMPACT_TRAVEL = 32;

/**
 * Whether the top bar is compact: after the user scrolls down COMPACT_TRAVEL pixels, until they scroll up as far or
 * reach the top (TD-013). Counting travel in one direction keeps the bar from flipping back when its own change of
 * height moves the page, such as near the end of a short page.
 */
export function useCompactOnScroll(): boolean {
  const [compact, setCompact] = useState(false);
  useEffect(() => {
    let last = window.scrollY;
    let travel = 0;
    let state = false;
    const onScroll = () => {
      const y = window.scrollY;
      const delta = y - last;
      last = y;
      if (y <= 8) {
        travel = 0;
        if (state) {
          state = false;
          setCompact(false);
        }
        return;
      }
      const towardChange = state ? delta < 0 : delta > 0;
      travel = towardChange ? travel + Math.abs(delta) : 0;
      if (travel >= COMPACT_TRAVEL) {
        travel = 0;
        state = !state;
        setCompact(state);
      }
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);
  return compact;
}

/**
 * The parody logo, in its light or dark version for the theme in use (TD-013). One image, named with the app's
 * name, so the link home keeps a single accessible name whichever version shows.
 */
function BrandLogo() {
  const { t } = useI18n();
  const { theme } = useTheme();
  const logo = logoSource(theme);
  return <img className="app-brand__logo" src={logo.src} alt={t("app.name")} width={logo.width} height={logo.height} />;
}

/** The language choice as two toggle buttons, in the menu for everyone (TD-002, TD-008). */
function LanguageButtons() {
  const { locale, setLocale, t } = useI18n();
  const labelId = useId();
  return (
    <div>
      <span className="segmented-label" id={labelId}>
        {t("lang.label")}
      </span>
      <div className="segmented" role="group" aria-labelledby={labelId}>
        <button type="button" aria-pressed={locale === "en"} onClick={() => setLocale("en")}>
          {t("lang.en")}
        </button>
        <button type="button" aria-pressed={locale === "pt"} onClick={() => setLocale("pt")}>
          {t("lang.pt")}
        </button>
      </div>
    </div>
  );
}

/** The theme choice as three toggle buttons, in the menu for everyone (TD-005, TD-008). */
function ThemeButtons() {
  const { t } = useI18n();
  const { choice, setChoice } = useTheme();
  const labelId = useId();
  return (
    <div>
      <span className="segmented-label" id={labelId}>
        {t("theme.label")}
      </span>
      <div className="segmented" role="group" aria-labelledby={labelId}>
        {THEME_CHOICES.map((option) => (
          <button key={option} type="button" aria-pressed={choice === option} onClick={() => setChoice(option)}>
            {t(THEME_KEY[option])}
          </button>
        ))}
      </div>
    </div>
  );
}

/** Screens with nothing to show once signed out: the staff area, the subscriptions and the notifications. */
export function needsAccount(path: string): boolean {
  return (
    path === "/staff" || path.startsWith("/staff/") || path === "/subscriptions" || path === "/notifications"
  );
}

/**
 * The menu at the end of the top bar, for everyone: a gear for visitors, beside the Sign in button, and the avatar
 * once signed in (TD-002). It holds the account's pages, the language, the theme and System status, so none of
 * them needs a footer. Staff reach their screens from the primary navigation (TD-017). A disclosure rather than an
 * ARIA menu: links stay links and Tab moves through them. Escape closes it and returns the focus to its button; a
 * choice or a press outside closes it.
 */
function AppMenu({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { t } = useI18n();
  const { claims, account, signOut } = useAuth();
  const [open, setOpen] = useState(false);
  const wrapper = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();

  useEffect(() => {
    if (!open) {
      return;
    }
    const onPointerDown = (event: Event) => {
      if (!wrapper.current?.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        // Focus returns to the avatar only from inside the menu; Escape elsewhere must not move it.
        if (wrapper.current?.contains(document.activeElement)) {
          button.current?.focus();
        }
      }
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open]);

  const go = (to: string) => {
    setOpen(false);
    navigate(to);
  };
  const letters = initials(account?.display_name, account?.email);
  const name = account?.display_name?.trim() || account?.email || "";

  return (
    <div className="account-menu" ref={wrapper}>
      <button
        ref={button}
        type="button"
        className={claims ? "avatar" : "avatar avatar--gear"}
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
      >
        {/* The initials and the gear are pictures, hidden from assistive technology; the button is named by text
            instead (WCAG 2.5.3 applies to text labels). */}
        <span aria-hidden="true">{claims ? letters || ICONS.person : ICONS.gear}</span>
        <span className="visually-hidden">
          {!claims
            ? t("nav.menu")
            : name
              ? fill(t("nav.accountMenu"), { name })
              : t("nav.accountMenuAnonymous")}
        </span>
      </button>
      <div className="account-menu__panel" id={panelId} hidden={!open}>
        {claims && account && (
          <p className="account-menu__who">
            <strong>{account.display_name}</strong>
            <span>{account.email}</span>
          </p>
        )}
        {claims && (
          <ul className="account-menu__list">
            <li>
              <MenuLink to="/account" path={path} onNavigate={go}>
                {t("nav.settings")}
              </MenuLink>
            </li>
            {claims.role === "passenger" && (
              <li>
                <MenuLink to="/subscriptions" path={path} onNavigate={go}>
                  {t("nav.subscriptions")}
                </MenuLink>
              </li>
            )}
          </ul>
        )}
        <div className="account-menu__section account-menu__section--padded account-menu__choices">
          <LanguageButtons />
          <ThemeButtons />
        </div>
        <ul className="account-menu__list account-menu__section">
          <li>
            <MenuLink to="/status" path={path} onNavigate={go}>
              {t("status.title")}
            </MenuLink>
          </li>
        </ul>
        {claims && (
          <div className="account-menu__section">
            <button
              type="button"
              className="account-menu__item"
              onClick={() => {
                setOpen(false);
                signOut();
                // A screen that only a signed-in account can use would be left showing a refusal, so its
                // reader goes home instead (redesign-web-shell TD-021).
                if (needsAccount(path)) {
                  navigate("/");
                }
              }}
            >
              {t("auth.signOut")}
            </button>
          </div>
        )}
      </div>
    </div>
  );
}

function MenuLink({
  to,
  path,
  onNavigate,
  children,
}: {
  to: string;
  path: string;
  onNavigate: (to: string) => void;
  children: ReactNode;
}) {
  return (
    <NavLink to={to} currentPath={path} onNavigate={onNavigate} className="account-menu__item">
      {children}
    </NavLink>
  );
}

/** The top bar: the app name links home, the primary navigation, and the account area (TD-001, TD-002, TD-003). */
export function TopBar({ path, navigate }: { path: string; navigate: (to: string) => void }) {
  const { t } = useI18n();
  const { claims } = useAuth();
  const goHome = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    navigate("/");
  };
  const compact = useCompactOnScroll();
  // A sticky search form sits under the bar, whatever height the logo gives it (TD-014).
  const [header, setHeader] = useState<HTMLElement | null>(null);
  useTopBarHeight(header);
  return (
    <header ref={setHeader} className={compact ? "top-bar top-bar--compact" : "top-bar"}>
      <div className="top-bar__inner">
        <p className="app-brand">
          <a href="/" onClick={goHome} aria-current={path === "/" ? "page" : undefined}>
            <BrandLogo />
          </a>
        </p>
        <PrimaryNav path={path} navigate={navigate} />
        {/* On phones the logo is centred, the bell or Sign in on its left and the menu on its right (TD-013). */}
        <div className="account-area">
          {claims?.role !== "staff" && (
            <div className="account-area__lead">
              {claims?.role === "passenger" && <NotificationBell path={path} navigate={navigate} />}
              {!claims && (
                <NavLink to="/account" currentPath={path} onNavigate={navigate} className="btn-sign-in">
                  {t("nav.signIn")}
                </NavLink>
              )}
            </div>
          )}
          <AppMenu path={path} navigate={navigate} />
        </div>
      </div>
    </header>
  );
}

/**
 * The page footer: only the logo's notice, on every screen, at the bottom of the page rather than after the last
 * block of a screen (TD-013). The settings stay in the top bar menu (TD-008).
 */
export function Footer() {
  const { t } = useI18n();
  return (
    <footer className="app-footer">
      <p className="disclaimer">{t("footer.disclaimer")}</p>
    </footer>
  );
}
