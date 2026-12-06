import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { en } from "./en";
import { pt } from "./pt";
import { I18nProvider, useI18n } from "./index";

function TestHarness() {
  const { locale, setLocale, t } = useI18n();
  return (
    <div>
      <span data-testid="locale">{locale}</span>
      <h1 data-testid="title">{t("page.home.title")}</h1>
      <button onClick={() => setLocale(locale === "en" ? "pt" : "en")}>
        {t("lang.label")}
      </button>
    </div>
  );
}

describe("i18n translations", () => {
  it("test_nfr_usa_04_language_switching", () => {
    expect(Object.keys(pt).sort()).toEqual(Object.keys(en).sort());

    render(
      <I18nProvider>
        <TestHarness />
      </I18nProvider>
    );

    expect(screen.getByTestId("locale")).toHaveTextContent("en");
    expect(screen.getByTestId("title")).toHaveTextContent(en["page.home.title"]);

    fireEvent.click(screen.getByRole("button"));

    expect(screen.getByTestId("locale")).toHaveTextContent("pt");
    expect(screen.getByTestId("title")).toHaveTextContent(pt["page.home.title"]);
  });
});
