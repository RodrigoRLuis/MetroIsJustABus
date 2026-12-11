import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { createServiceClients } from "../api/services";
import { I18nProvider } from "../i18n";
import { networkFetch } from "../test/networkFixtures";
import { THEME_STORAGE_KEY } from "./ThemeContext";
import { openAppMenu } from "../test/appMenu";

// Vitest runs from web/; jsdom gives import.meta.url no file scheme.
const initScript = readFileSync(resolve(process.cwd(), "public/theme-init.js"), "utf-8");
const indexHtml = readFileSync(resolve(process.cwd(), "index.html"), "utf-8");

/** A system colour setting that can change, as `matchMedia("(prefers-color-scheme: dark)")` reports it. */
function systemScheme(initiallyDark: boolean) {
  let dark = initiallyDark;
  const listeners = new Set<() => void>();
  const query = {
    get matches() {
      return dark;
    },
    media: "(prefers-color-scheme: dark)",
    addEventListener: (_type: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_type: string, listener: () => void) => listeners.delete(listener),
  };
  window.matchMedia = vi.fn(() => query) as unknown as typeof window.matchMedia;
  return {
    set(next: boolean) {
      dark = next;
      listeners.forEach((listener) => listener());
    },
  };
}

function renderApp() {
  const clients = createServiceClients({
    coreBaseUrl: "http://core",
    ticketingBaseUrl: "http://ticketing",
    notificationBaseUrl: "http://notification",
    fetchImpl: networkFetch() as unknown as typeof fetch,
  });
  return render(
    <I18nProvider>
      <App clients={clients} />
    </I18nProvider>
  );
}

/**
 * An in-memory localStorage. Node 25+ defines its own `localStorage`, undefined without a storage file, which hides
 * jsdom's; installing one per test gives the same storage on the host's Node and on CI's Node 20.
 */
function installStorage(): Storage {
  const items = new Map<string, string>();
  const storage = {
    getItem: (key: string) => items.get(key) ?? null,
    setItem: (key: string, value: string) => void items.set(key, String(value)),
    removeItem: (key: string) => void items.delete(key),
    clear: () => items.clear(),
    key: (index: number) => [...items.keys()][index] ?? null,
    get length() {
      return items.size;
    },
  } as Storage;
  Object.defineProperty(window, "localStorage", { value: storage, configurable: true });
  return storage;
}

const theme = () => document.documentElement.getAttribute("data-theme");
const menuButton = (name: string) => within(openAppMenu()).getByRole("button", { name });

describe("Colour themes", () => {
  const originalMatchMedia = window.matchMedia;

  beforeEach(() => {
    installStorage();
    document.documentElement.removeAttribute("data-theme");
    window.history.pushState({}, "", "/");
  });

  afterEach(() => {
    window.matchMedia = originalMatchMedia;
    vi.restoreAllMocks();
  });

  it("test_nfr_usa_03_theme_follows_system_by_default", () => {
    systemScheme(true);
    renderApp();

    expect(theme()).toBe("dark");
    expect(menuButton("System")).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBeNull();
  });

  it("test_nfr_usa_03_theme_choice_kept", () => {
    systemScheme(true);
    const first = renderApp();

    fireEvent.click(menuButton("Light"));
    expect(theme()).toBe("light");
    expect(menuButton("Light")).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    first.unmount();

    // A reload keeps the choice whatever the system says.
    renderApp();
    expect(theme()).toBe("light");
    fireEvent.click(menuButton("Dark"));
    expect(theme()).toBe("dark");
    expect(window.localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");

    // Storage that refuses writes keeps the choice for the visit.
    vi.spyOn(window.localStorage, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    fireEvent.click(menuButton("Light"));
    expect(theme()).toBe("light");
  });

  it("test_nfr_usa_03_theme_follows_system_changes", () => {
    const system = systemScheme(false);
    renderApp();
    expect(theme()).toBe("light");

    act(() => system.set(true));
    expect(theme()).toBe("dark");

    // With an explicit choice, the system setting no longer matters.
    fireEvent.click(menuButton("Light"));
    act(() => system.set(false));
    act(() => system.set(true));
    expect(theme()).toBe("light");

    // An unknown stored value falls back to the system.
    window.localStorage.setItem(THEME_STORAGE_KEY, "purple");
    renderApp();
    expect(theme()).toBe("dark");
  });

  it("test_nfr_usa_03_tab_icon_follows_theme", () => {
    // One icon link in <head>, above theme-init.js, which sets it before the first paint (redesign-web-shell TD-013).
    const head = indexHtml.slice(0, indexHtml.indexOf("</head>"));
    expect(head.match(/rel="icon"/g)).toHaveLength(1);
    expect(head.indexOf('id="app-icon"')).toBeLessThan(head.indexOf("/theme-init.js"));
    const link = document.createElement("link");
    link.id = "app-icon";
    link.rel = "icon";
    document.head.append(link);
    const icon = () => link.getAttribute("href");
    try {
      systemScheme(true);
      new Function(initScript)();
      expect(icon()).toBe("/brand/logo-dark.svg");

      // The app then follows the theme in use, a choice in the menu or the system's change.
      const system = systemScheme(true);
      renderApp();
      expect(icon()).toBe("/brand/logo-dark.svg");
      fireEvent.click(menuButton("Light"));
      expect(icon()).toBe("/brand/logo-light.svg");
      fireEvent.click(menuButton("System"));
      act(() => system.set(false));
      expect(icon()).toBe("/brand/logo-light.svg");
      act(() => system.set(true));
      expect(icon()).toBe("/brand/logo-dark.svg");
    } finally {
      link.remove();
    }
  });

  it("test_nfr_usa_03_theme_applied_before_first_paint", () => {
    // Loaded in <head>, before the app's module, without async or defer: it runs before the body is parsed.
    const head = indexHtml.slice(0, indexHtml.indexOf("</head>"));
    expect(head).toMatch(/<script src="\/theme-init\.js"><\/script>/);
    expect(indexHtml.indexOf("/theme-init.js")).toBeLessThan(indexHtml.indexOf("/src/main.tsx"));

    const run = (stored: string | null, systemDark: boolean | null, storageThrows = false) => {
      document.documentElement.removeAttribute("data-theme");
      window.localStorage.clear();
      if (stored !== null) {
        window.localStorage.setItem(THEME_STORAGE_KEY, stored);
      }
      if (systemDark === null) {
        // @ts-expect-error: a browser without matchMedia.
        delete window.matchMedia;
      } else {
        systemScheme(systemDark);
      }
      const getItem = vi.spyOn(window.localStorage, "getItem");
      if (storageThrows) {
        getItem.mockImplementation(() => {
          throw new Error("blocked");
        });
      }
      new Function(initScript)();
      getItem.mockRestore();
      return theme();
    };

    expect(run(null, true)).toBe("dark");
    expect(run(null, false)).toBe("light");
    expect(run("system", true)).toBe("dark");
    expect(run("light", true)).toBe("light");
    expect(run("dark", false)).toBe("dark");
    expect(run("purple", true)).toBe("dark");
    expect(run("dark", true, true)).toBe("dark");
    expect(run("dark", false, true)).toBe("light");
    expect(run(null, null)).toBe("light");
  });
});
