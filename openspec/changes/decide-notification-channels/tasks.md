# Tasks

Assumptions recorded while planning (confirm in review):

- This change implements no behaviour, so it has no acceptance or failure tests. Verification is document checks
  and `openspec validate --strict`. The in-app behaviour gets its tests in FEAT-NOT-02 to -06 and FEAT-WEB-05.
- The change branch is `spec/decide-notification-channels`. ADR-005 references ADR-004, which exists only on
  `feat/add-core-schema-and-contracts` until that PR merges; the number 005 is taken because 003 and 004 are
  reserved there.
- An agent drafts edits to `requirements.md`, `openspec/config.yaml` and GitHub issues; a human approves each
  before it is applied or posted.

## 1. Architecture decision

- [ ] 1.1 Write `docs/adr/005-in-app-notifications-only.md` in the format of ADR-003 and ADR-004 (Status, Date,
  Context, Decision, Consequences, Alternatives), with `Status: Proposed`. Context: channels and contact data are an
  open decision; notification never calls core; the brief names no channel. Decision: in-app only, stored per
  account in notification's database and shown in web; another channel needs a new ADR. Consequences: addressing
  by account id and no contact data anywhere (TD-002, TD-010 stays); web polls, push optional (TD-003); NFR-PRF-03
  measured to readability through notification's API (TD-004); on `core.account.deleted` subscriptions and
  preferences are deleted and notification history is kept, noting the deviation from issue #73 (TD-005); the
  requirement edits of TD-006. Alternatives: email, web push, SMS, stubbed email, and the three contact-data
  options, each with its rejection reason from TD-001 and TD-002. Verify that every section is present and that
  each rejection reason matches the design. (Refs: NFR-ARC-05, NFR-SEC-06, NFR-MNT-03, TD-001, TD-002, TD-003,
  TD-004, TD-005)
- [ ] 1.2 Ask the notification owner (author) and the core owner (approver) to review ADR-005 on the PR; record
  their answer in `review.md`. Leave the status Proposed until both agree; then set `Status: Accepted` and verify
  that the file shows it. (Refs: NFR-ARC-05, TD-001)

## 2. Requirement edits

- [ ] 2.1 Present the three rows of TD-006 (FR-ACC-03, FR-SUB-03, FR-NOT-02) to the team as a requirements.md
  diff in the PR description, and record which rows are approved, rejected or changed in `review.md`. Verify that
  every row has a recorded answer. (Refs: FR-ACC-03, FR-SUB-03, FR-NOT-02, NFR-MNT-02, TD-006)
- [ ] 2.2 Apply only the approved rows to `requirements.md`, keeping IDs and priorities, and update ADR-005's
  Consequences if a row was rejected or changed. Verify with `git diff requirements.md` that only approved rows
  changed and no ID or priority changed, and with `grep -n -i "channel\|contact data" requirements.md` that the
  remaining matches are FR-NOT-03 only (or the rows the team chose to keep). (Refs: FR-ACC-03, FR-SUB-03,
  FR-NOT-02, NFR-MNT-02, TD-006)

## 3. Project context and issues

- [ ] 3.1 After ADR-005 is Accepted, draft the edit to "Open decisions" in `openspec/config.yaml`: remove
  "notification channels" from the second bullet and reduce the first bullet to the line, stop and trip relations
  for indirect matching (FR-NOT-01), pointing to ADR-005 for contact data. Apply it after human approval and
  verify that `openspec validate decide-notification-channels --strict` still passes with the edited config.
  (Refs: NFR-MNT-02, NFR-MNT-03, TD-002)
- [ ] 3.2 Rewrite the issues whose scope or acceptance criteria come from the old requirement wording, so each
  matches the approved `requirements.md` rows and ADR-005: #40 (uniqueness "per passenger and change", no
  channel), #41 (preferences are types of events of interest; subscriptions and preferences deleted on
  `core.account.deleted`), #43 (no "enabled channels"; FR-NOT-02 in-app), #44 (in-app delivery as a store step;
  remove "decide the supported notification channels", now ADR-005), #45 (history kept after account deletion),
  #49 and #57 (profile without contact data), #60 (preferences screen without channels; notifications read by
  polling) and #73 (deletion consequence per TD-005). Draft each rewrite in `review.md` as old and new text,
  post it only after the user confirms, and verify with `gh issue view <n>` that the posted text matches the
  draft. (Refs: FR-SUB-03, FR-NOT-02, FR-NOT-03, FR-ACC-03, FR-ACC-05, FR-HIS-01, NFR-MNT-02, TD-003, TD-004,
  TD-005, TD-006)

## 4. Integration check

- [ ] 4.1 Check that ADR-005, `requirements.md`, `openspec/config.yaml`, `features.md` and the in-flight design of
  `add-core-schema-and-contracts` (TD-010, TD-013) agree, report any drift instead of fixing it silently, and
  run `openspec validate decide-notification-channels --strict`; verify it exits 0. (Refs: NFR-MNT-01, NFR-MNT-02)
- [ ] 4.2 Write `review.md` in the change folder with Claim, Command, Exit code and Verdict (PASS or DEFERRED with
  reason and follow-up) for every task above, including the owners' and team's recorded answers. Verify that no
  claim is left without a verdict. (Refs: NFR-MNT-01, NFR-TST-09)

## Workflow follow-up

- Close issue #73 when the PR merges, with a link to ADR-005.
- Archive the change as the last commit of its PR, after a human asks and all verdicts are PASS or DEFERRED.
