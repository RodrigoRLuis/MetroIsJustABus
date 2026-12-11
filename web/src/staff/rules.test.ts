import { describe, expect, it } from "vitest";
import {
  disruptionBody,
  type DisruptionDraft,
  staffAccountBody,
  type StaffAccountDraft,
} from "./rules";

const PASSWORD = "correct-horse-battery";
const draft = (change: Partial<StaffAccountDraft> = {}): StaffAccountDraft => ({
  email: "rui@example.org",
  displayName: "Rui",
  password: PASSWORD,
  repeatPassword: change.password ?? PASSWORD,
  ...change,
});

describe("staffAccountBody", () => {
  it("test_fr_acc_02_staff_account_rules_match_core", () => {
    // Trimmed email and name; the password is sent exactly as typed, spaces included.
    expect(
      staffAccountBody(
        draft({
          email: " rui@example.org ",
          displayName: " Rui ",
          password: ` ${PASSWORD} `,
        }),
      ),
    ).toEqual({
      body: {
        email: "rui@example.org",
        password: ` ${PASSWORD} `,
        display_name: "Rui",
      },
    });

    // Core's email pattern: one @, no whitespace, a dot in the domain; at most 320 characters.
    for (const email of [
      "rui",
      "rui@",
      "@example.org",
      "rui@example",
      "r ui@example.org",
      "rui@@example.org",
      "",
    ]) {
      expect(staffAccountBody(draft({ email }))).toEqual({
        rule: "staff.rule.email",
      });
    }
    const local = "r".repeat(320 - "@example.org".length);
    expect(
      staffAccountBody(draft({ email: `${local}@example.org` })),
    ).toHaveProperty("body");
    expect(staffAccountBody(draft({ email: `${local}r@example.org` }))).toEqual(
      { rule: "staff.rule.email" },
    );

    // Display name: 1 to 100 characters after trimming.
    expect(staffAccountBody(draft({ displayName: "  " }))).toEqual({
      rule: "staff.rule.displayName",
    });
    expect(
      staffAccountBody(draft({ displayName: "a".repeat(100) })),
    ).toHaveProperty("body");
    expect(staffAccountBody(draft({ displayName: "a".repeat(101) }))).toEqual({
      rule: "staff.rule.displayName",
    });
    // Counted by code point as core counts them: 100 emoji are 200 UTF-16 units and still valid.
    expect(
      staffAccountBody(draft({ displayName: "🚌".repeat(100) })),
    ).toHaveProperty("body");

    // Password: 12 to 200 characters, by code point.
    expect(staffAccountBody(draft({ password: "x".repeat(11) }))).toEqual({
      rule: "staff.rule.password",
    });
    expect(
      staffAccountBody(draft({ password: "x".repeat(12) })),
    ).toHaveProperty("body");
    expect(
      staffAccountBody(draft({ password: "x".repeat(200) })),
    ).toHaveProperty("body");
    expect(staffAccountBody(draft({ password: "x".repeat(201) }))).toEqual({
      rule: "staff.rule.password",
    });
    expect(
      staffAccountBody(draft({ password: "🔑".repeat(12) })),
    ).toHaveProperty("body");
    expect(staffAccountBody(draft({ password: "🔑".repeat(6) }))).toEqual({
      rule: "staff.rule.password",
    });

    // Both password fields must match exactly.
    expect(staffAccountBody(draft({ repeatPassword: `${PASSWORD} ` }))).toEqual(
      { rule: "staff.rule.passwordsDiffer" },
    );
  });
});

describe("disruptionBody", () => {
  const toUtc = (local: string) => `${local}:00Z`;
  const empty: DisruptionDraft = {
    type: "delay",
    description: "",
    startsLocal: "",
    endsLocal: "",
    cancelBy: "lines",
    lineIds: [],
    tripIds: [],
    stops: [],
    delayMinutes: "",
    delayFromSequence: "",
  };

  it("test_fr_dis_01_every_broken_rule_listed_at_once", () => {
    // An empty delay misses its description, start, trip, first delayed stop and minutes, in the form's order.
    expect(disruptionBody(empty, toUtc)).toEqual({
      rules: [
        "staff.rule.description",
        "staff.rule.start",
        "staff.rule.delayTrip",
        "staff.rule.delayFrom",
        "staff.rule.delayMinutes",
      ],
    });
    expect(
      disruptionBody(
        {
          ...empty,
          type: "diversion",
          startsLocal: "2026-12-11T10:00",
          endsLocal: "2026-12-11T09:00",
        },
        toUtc,
      ),
    ).toEqual({
      rules: [
        "staff.rule.description",
        "staff.rule.endAfterStart",
        "staff.rule.oneLine",
        "staff.rule.someStops",
      ],
    });
    expect(
      disruptionBody(
        {
          ...empty,
          type: "cancellation",
          cancelBy: "trips",
          description: "x",
          startsLocal: "2026-12-11T10:00",
        },
        toUtc,
      ),
    ).toEqual({
      rules: ["staff.rule.someTrips"],
    });
  });

  it("test_fr_dis_01_complete_draft_gives_its_body", () => {
    expect(
      disruptionBody(
        {
          ...empty,
          description: " Late ",
          startsLocal: "2026-12-11T10:00",
          tripIds: ["t1"],
          delayMinutes: "5",
          delayFromSequence: "2",
        },
        toUtc,
      ),
    ).toEqual({
      body: {
        type: "delay",
        description: "Late",
        starts_at: "2026-12-11T10:00:00Z",
        ends_at: null,
        trip_ids: ["t1"],
        delay_minutes: 5,
        delay_from_sequence: 2,
      },
    });
  });
});
