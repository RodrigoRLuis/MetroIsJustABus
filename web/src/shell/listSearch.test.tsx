import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "../i18n";
import { matchesQuery, searchable, useHeightVariable, useListSearch, useTopBarHeight } from "./ListSearch";
import { useShowMore } from "./ShowMore";

function SearchedList({ items }: { items: string[] }) {
  const { results, query, form, noMatch } = useListSearch(items, (item) => item, "Search things");
  const { visible, more, listRef } = useShowMore(results, query);
  return (
    <>
      {form}
      {noMatch}
      <ul ref={listRef}>
        {visible.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      {more}
    </>
  );
}

const search = (text: string) => {
  fireEvent.change(screen.getByRole("searchbox", { name: "Search things" }), { target: { value: text } });
  fireEvent.click(screen.getByRole("button", { name: "Search" }));
};

describe("List search", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    document.documentElement.style.removeProperty("--top-bar-h");
  });

  it("test_nfr_usa_01_search_ignores_case_accents_and_word_order", () => {
    expect(searchable("Praça do COMÉRCIO")).toBe("praca do comercio");
    expect(matchesQuery("Praça do Comércio - Alcântara", "alcantara praca")).toBe(true);
    expect(matchesQuery("Praça do Comércio - Alcântara", "  ")).toBe(true);
    expect(matchesQuery("Praça do Comércio - Alcântara", "praca santos")).toBe(false);
  });

  it("test_nfr_usa_01_search_runs_on_submit_and_restarts_show_more", () => {
    const items = [
      ...Array.from({ length: 20 }, (_, n) => `Alpha ${n + 1}`),
      ...Array.from({ length: 20 }, (_, n) => `Beta ${n + 1}`),
    ];
    render(
      <I18nProvider>
        <SearchedList items={items} />
      </I18nProvider>
    );
    expect(screen.getByRole("search")).toHaveClass("search-form--sticky");
    expect(screen.getAllByRole("listitem")).toHaveLength(15);
    fireEvent.click(screen.getByRole("button", { name: "Show more (25 left)" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(30);

    // Typing alone changes nothing; the search applies on submit, and starts again from the first step.
    fireEvent.change(screen.getByRole("searchbox", { name: "Search things" }), { target: { value: "beta" } });
    expect(screen.getAllByRole("listitem")).toHaveLength(30);
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(15);
    expect(screen.getAllByRole("listitem").every((item) => item.textContent?.startsWith("Beta"))).toBe(true);
    expect(screen.getByRole("button", { name: "Show more (5 left)" })).toBeInTheDocument();

    search("gamma");
    expect(screen.queryAllByRole("listitem")).toHaveLength(0);
    expect(screen.getByRole("status")).toHaveTextContent("Nothing matches your search.");

    search("");
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
    expect(screen.getAllByRole("listitem")).toHaveLength(15);
  });

  it("test_nfr_usa_01_empty_list_is_not_a_failed_search", () => {
    render(
      <I18nProvider>
        <SearchedList items={[]} />
      </I18nProvider>
    );
    search("anything");
    // The screen's own "none yet" message speaks for an empty list, not "nothing matches".
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("test_nfr_usa_01_sticky_search_sits_under_the_top_bar", () => {
    // A stand-in observer that reports a resize only for the elements it was asked to watch.
    let callback: () => void = () => undefined;
    const watched: Element[] = [];
    const notify = () => watched.length > 0 && callback();
    const disconnect = vi.fn();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(onResize: () => void) {
          callback = onResize;
        }
        observe(element: Element) {
          watched.push(element);
        }
        disconnect = disconnect;
      }
    );
    let height = 120;
    const header = document.createElement("header");
    header.getBoundingClientRect = () => ({ height }) as DOMRect;
    function Bar() {
      useTopBarHeight(header);
      return null;
    }
    const view = render(<Bar />);
    expect(document.documentElement.style.getPropertyValue("--top-bar-h")).toBe("120px");
    expect(watched).toEqual([header]);
    // The logo shrinks on scroll: the variable follows.
    height = 84;
    act(() => notify());
    expect(document.documentElement.style.getPropertyValue("--top-bar-h")).toBe("84px");
    view.unmount();
    expect(disconnect).toHaveBeenCalled();
  });

  it("test_nfr_usa_01_staff_menu_height_moves_sticky_forms", () => {
    // The staff sections publish their height on the staff area, and take it away when they go (TD-017).
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      }
    );
    const nav = document.createElement("nav");
    nav.getBoundingClientRect = () => ({ height: 96 }) as DOMRect;
    const area = document.createElement("div");
    function Frame() {
      useHeightVariable(nav, "--staff-nav-h", area);
      return null;
    }
    const view = render(<Frame />);
    expect(area.style.getPropertyValue("--staff-nav-h")).toBe("96px");
    expect(document.documentElement.style.getPropertyValue("--staff-nav-h")).toBe("");
    view.unmount();
    expect(area.style.getPropertyValue("--staff-nav-h")).toBe("");
    vi.unstubAllGlobals();
  });
});
