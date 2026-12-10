import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

// Vitest runs from web/; jsdom gives import.meta.url no file scheme.
const css = readFileSync(resolve(process.cwd(), "src/styles.css"), "utf-8");

/** The `--name: #hex` tokens of the block that starts with `selector {`. */
function tokens(selector: string): Record<string, string> {
  const start = css.indexOf(`${selector} {`);
  expect(start, `${selector} block`).toBeGreaterThanOrEqual(0);
  const block = css.slice(start, css.indexOf("}", start));
  return Object.fromEntries([...block.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})\s*;/g)].map((m) => [m[1], m[2]]));
}

function luminance(hex: string): number {
  const [r, g, b] = [1, 3, 5]
    .map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
    .map((c) => (c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

const light = tokens(":root");
// The dark theme overrides the light tokens it names.
const dark = { ...light, ...tokens(':root[data-theme="dark"]') };

// Text and the background it is drawn on: WCAG 2.1 AA 1.4.3, 4.5:1. A new token or pair is added here in review.
const TEXT_PAIRS: Array<[string, string]> = [
  ["text", "bg"],
  ["text", "surface"],
  ["text-muted", "bg"],
  ["text-muted", "surface"],
  ["brand-text", "bg"],
  ["brand-text", "surface"],
  ["on-brand", "brand"],
  ["danger", "bg"],
  ["danger", "surface"],
  ["on-danger", "danger-solid"],
  ["on-badge", "badge"],
  ["ok-text", "ok-bg"],
  ["warn-text", "warn-bg"],
  ["planned-text", "planned-bg"],
];

// Input edges and the focus ring against what surrounds them: WCAG 2.1 AA 1.4.11, 3:1.
const CONTROL_PAIRS: Array<[string, string]> = [
  ["input-border", "bg"],
  ["input-border", "surface"],
  ["focus", "bg"],
  ["focus", "surface"],
  ["on-brand", "brand"],
];

describe("Colour tokens", () => {
  it("test_nfr_usa_03_palette_meets_aa_in_both_themes", () => {
    // The brand colours from the issue.
    expect(light.brand.toLowerCase()).toBe("#fcbd1b");
    expect(light["on-brand"].toLowerCase()).toBe("#141513");
    expect(dark.bg.toLowerCase()).toBe("#141513");

    for (const [theme, palette] of [
      ["light", light],
      ["dark", dark],
    ] as const) {
      for (const [minimum, pairs] of [
        [4.5, TEXT_PAIRS],
        [3, CONTROL_PAIRS],
      ] as const) {
        for (const [fg, bg] of pairs) {
          expect(palette[fg], `${theme} --${fg}`).toMatch(/^#[0-9a-fA-F]{6}$/);
          expect(palette[bg], `${theme} --${bg}`).toMatch(/^#[0-9a-fA-F]{6}$/);
          const ratio = contrast(palette[fg], palette[bg]);
          expect(ratio, `${theme}: --${fg} on --${bg} is ${ratio.toFixed(2)}:1`).toBeGreaterThanOrEqual(minimum);
        }
      }
    }
  });

  it("test_nfr_usa_03_no_colour_outside_the_tokens", () => {
    // Every rule after the two token blocks uses var(--…); a literal colour there would skip the dark theme.
    // Comments are left out: an issue number such as "#145" reads like a three-digit colour.
    const rules = css
      .slice(css.indexOf("}", css.indexOf(':root[data-theme="dark"] {')) + 1)
      .replace(/\/\*[\s\S]*?\*\//g, "");
    expect(rules.match(/#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(/g) ?? []).toEqual([]);
    // The well-known failures the issue warns about stay failures, so no one reaches for them.
    expect(contrast("#ffffff", light.brand)).toBeLessThan(3);
  });
});
