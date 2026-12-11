import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { I18nProvider } from "../i18n";
import { SHOW_MORE_STEP, useShowMore } from "./ShowMore";

function List({ count, resetKey }: { count: number; resetKey?: string }) {
  const items = Array.from({ length: count }, (_, index) => `Item ${index + 1}`);
  const { visible, more, listRef } = useShowMore(items, resetKey);
  return (
    <>
      <ul ref={listRef}>
        {visible.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      {more}
    </>
  );
}

/** A table whose second item has its edit row open under it, as a staff table does (TD-017). */
function Table({ count }: { count: number }) {
  const items = Array.from({ length: count }, (_, index) => `Item ${index + 1}`);
  const { visible, more, listRef } = useShowMore(items);
  return (
    <>
      <table>
        <tbody ref={listRef}>
          {visible.flatMap((item, index) => [
            <tr key={item}>
              <td>{item}</td>
            </tr>,
            ...(index === 1
              ? [
                  <tr key="panel" data-row-panel="">
                    <td>Edit form</td>
                  </tr>,
                ]
              : []),
          ])}
        </tbody>
      </table>
      {more}
    </>
  );
}

const renderList = (count: number, resetKey?: string) =>
  render(
    <I18nProvider>
      <List count={count} resetKey={resetKey} />
    </I18nProvider>
  );

describe("Show more on long lists", () => {
  it("test_nfr_usa_01_show_more_skips_row_panels", () => {
    // An open edit row is not an item: the focus goes to the first revealed item, not one row early.
    render(
      <I18nProvider>
        <Table count={20} />
      </I18nProvider>
    );
    fireEvent.click(screen.getByRole("button", { name: "Show more (5 left)" }));
    expect(screen.getByText("Item 16").closest("tr")).toHaveFocus();
  });

  it("test_nfr_usa_01_long_list_shows_more_in_steps", () => {
    expect(SHOW_MORE_STEP).toBe(15);
    renderList(40);

    expect(screen.getAllByRole("listitem")).toHaveLength(15);
    expect(screen.getByText("Item 15")).toBeInTheDocument();
    expect(screen.queryByText("Item 16")).not.toBeInTheDocument();
    // In the middle under the list (styles.css centres .show-more).
    expect(screen.getByRole("button", { name: "Show more (25 left)" }).parentElement).toHaveClass("show-more");

    // Each press moves the focus to the first item it revealed, also when it removes the button.
    fireEvent.click(screen.getByRole("button", { name: "Show more (25 left)" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(30);
    expect(screen.getByText("Item 16")).toHaveFocus();
    expect(screen.getByText("Item 16")).toHaveAttribute("tabindex", "-1");
    fireEvent.click(screen.getByRole("button", { name: "Show more (10 left)" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(40);
    expect(screen.getByText("Item 31")).toHaveFocus();
    expect(screen.queryByRole("button", { name: /^Show more/ })).not.toBeInTheDocument();
  });

  it("test_nfr_usa_01_short_list_has_no_show_more", () => {
    renderList(15);
    expect(screen.getAllByRole("listitem")).toHaveLength(15);
    expect(screen.queryByRole("button", { name: /^Show more/ })).not.toBeInTheDocument();
  });

  it("test_nfr_usa_01_new_search_starts_from_first_step", () => {
    const view = renderList(40, "first");
    fireEvent.click(screen.getByRole("button", { name: "Show more (25 left)" }));
    expect(screen.getAllByRole("listitem")).toHaveLength(30);
    expect(screen.getByText("Item 16")).toHaveFocus();

    view.rerender(
      <I18nProvider>
        <List count={40} resetKey="second" />
      </I18nProvider>
    );
    expect(screen.getAllByRole("listitem")).toHaveLength(15);
    // A reset is not a press: it moves the focus to no item.
    expect(document.body).toHaveFocus();
  });
});
