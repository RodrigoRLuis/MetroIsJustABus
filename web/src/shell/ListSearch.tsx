import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useI18n } from "../i18n";

/** Lower case without accents, so "praca" finds "Praça" (redesign-web-shell TD-014). */
export function searchable(text: string): string {
  return text.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
}

/** True when every word of the query is in the text, in any order. */
export function matchesQuery(text: string, query: string): boolean {
  const haystack = searchable(text);
  return searchable(query)
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word));
}

/**
 * The search form above a list (TD-014). It stays under the top bar while the page scrolls (styles.css), so a long
 * list is searched without scrolling back up. The search runs on submit, as the stops search on the server does.
 */
export function ListSearch({
  label,
  value,
  onChange,
  onSubmit,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
}) {
  const { t } = useI18n();
  return (
    <form
      className="search-form search-form--sticky"
      role="search"
      onSubmit={(event: FormEvent) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <label className="form-field">
        <span>{label}</span>
        <input
          className="form-input"
          type="search"
          maxLength={200}
          value={value}
          onChange={(e) => onChange(e.target.value)}
        />
      </label>
      <button type="submit" className="btn-primary">
        {t("consult.search")}
      </button>
    </form>
  );
}

/**
 * Searches a list the server sends whole, in the browser (TD-014). textOf gives the text an item is found by.
 * Returns the items that match the last search, the query (a reset key for useShowMore), the form, and the message
 * to show instead of the list when nothing matches.
 */
export function useListSearch<T>(
  items: readonly T[] | null | undefined,
  textOf: (item: T) => string,
  label: string
): { results: readonly T[] | null; query: string; form: ReactNode; noMatch: ReactNode } {
  const { t } = useI18n();
  const [input, setInput] = useState("");
  const [query, setQuery] = useState("");
  const results = useMemo(
    () => (items ? (query ? items.filter((item) => matchesQuery(textOf(item), query)) : items) : null),
    // textOf is usually an inline function: the items and the query decide the result.
    [items, query]
  );
  const form = <ListSearch label={label} value={input} onChange={setInput} onSubmit={() => setQuery(input.trim())} />;
  const noMatch =
    query && results && results.length === 0 && items && items.length > 0 ? (
      <p role="status">{t("list.noMatch")}</p>
    ) : null;
  return { results, query, form, noMatch };
}

/**
 * Keeps a CSS custom property on `target` equal to the element's height while both are mounted, so what sticks under
 * the element sits right below it as it grows and shrinks (TD-013, TD-014, TD-017). The property is removed when the
 * element goes, so nothing keeps room for a bar that is no longer there.
 */
export function useHeightVariable(element: HTMLElement | null, name: string, target: HTMLElement | null) {
  useEffect(() => {
    if (!element || !target || typeof ResizeObserver === "undefined") {
      return;
    }
    const update = () => target.style.setProperty(name, `${element.getBoundingClientRect().height}px`);
    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => {
      observer.disconnect();
      target.style.removeProperty(name);
    };
  }, [element, name, target]);
}

/** Keeps --top-bar-h on the root element equal to the top bar's height (TD-013, TD-014). */
export function useTopBarHeight(element: HTMLElement | null) {
  useHeightVariable(element, "--top-bar-h", typeof document === "undefined" ? null : document.documentElement);
}
