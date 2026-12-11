import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { fill, useI18n } from "../i18n";

/** How many items a long list shows at first and adds on each press (redesign-web-shell TD-011). */
export const SHOW_MORE_STEP = 15;

/**
 * Shows the first SHOW_MORE_STEP items of a list the server sends whole, and a "Show more" button under it while
 * items remain (TD-011). Pass listRef to the element whose children are the items, a list or a table body: a press moves the focus to the first item it revealed,
 * so a keyboard or screen reader user carries on from there, and the focus is not lost when the last press removes
 * the button. A new resetKey, such as a new search, starts again from the first step.
 */
export function useShowMore<T>(
  items: readonly T[] | null | undefined,
  resetKey: unknown = undefined
): { visible: readonly T[]; more: ReactNode; listRef: (element: HTMLElement | null) => void } {
  const { t } = useI18n();
  const [limit, setLimit] = useState(SHOW_MORE_STEP);
  const listElement = useRef<HTMLElement | null>(null);
  const listRef = useCallback((element: HTMLElement | null) => {
    listElement.current = element;
  }, []);
  const focusFrom = useRef<number | null>(null);
  useEffect(() => setLimit(SHOW_MORE_STEP), [resetKey]);

  useEffect(() => {
    const index = focusFrom.current;
    focusFrom.current = null;
    // A table's edit or confirmation rows (data-row-panel) are not items.
    const items = Array.from(listElement.current?.children ?? []).filter((child) => !child.hasAttribute("data-row-panel"));
    const item = index === null ? undefined : items[index];
    if (item instanceof HTMLElement) {
      // Focusable by script only, so the item does not become an extra Tab stop.
      item.tabIndex = -1;
      item.focus();
    }
  }, [limit]);

  const list = items ?? [];
  const visible = list.length > limit ? list.slice(0, limit) : list;
  const remaining = list.length - visible.length;
  const more =
    remaining > 0 ? (
      <p className="show-more">
        <button
          type="button"
          className="btn-secondary"
          onClick={() => {
            focusFrom.current = visible.length;
            setLimit(visible.length + SHOW_MORE_STEP);
          }}
        >
          {fill(t("list.showMore"), { count: String(remaining) })}
        </button>
      </p>
    ) : null;
  return { visible, more, listRef };
}
