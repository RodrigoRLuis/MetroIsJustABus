# Tasks

## 1. Decision record

- [x] 1.1 Write `docs/adr/006-in-app-notifications-only.md` in the format of ADR-004 and ADR-005 (Status
  Proposed, date, Context, Decision, Consequences, Alternatives). It covers the in-app store per account,
  addressing by `sub`, web polling with optional push on top, NFR-PRF-03 measured until the notification is
  readable through the API, how FR-NOT-04 and FR-NOT-06 read under in-app delivery, cleanup on
  `core.account.deleted` including the FR-HIS-01 limit, the rejected alternatives, and the rule that a new
  channel needs a new ADR. Verify: the file exists and `grep -c "^## " docs/adr/006-in-app-notifications-only.md`
  prints 4. (Refs: FR-NOT-02, NFR-COM-04, NFR-ARC-05, TD-001, TD-003)

## 2. Requirements and project context

- [x] 2.1 Replace the text of FR-ACC-03, FR-SUB-03, FR-NOT-02 and FR-NOT-03 in `requirements.md` with the
  proposed text from proposal.md, keeping the IDs and priorities. Verify: `git diff --stat requirements.md`
  shows `4 insertions(+), 4 deletions(-)`, and the diff touches only those four rows. (Refs: FR-ACC-03,
  FR-SUB-03, FR-NOT-02, FR-NOT-03, TD-002)
- [x] 2.2 Update the open decisions in `openspec/config.yaml`. Remove "notification channels". Reduce the
  first item to the line, stop and trip relations for indirect matching (FR-NOT-01), with a note that contact
  data is not needed (ADR-006). Verify: `python3 -c "import yaml;yaml.safe_load(open('openspec/config.yaml'))"`
  exits 0 and `openspec validate --all --strict` passes. (Refs: NFR-MNT-02, TD-004)
- [x] 2.3 Check for drift: `grep -rniE "contact data|channel" requirements.md openspec/specs openspec/config.yaml
  contracts docs/adr README.md` returns hits only in ADR-006 and in places that describe the in-app channel.
  Report any other hit in review.md instead of fixing it silently. (Refs: NFR-MNT-02)

## 3. Follow-up issue text

- [x] 3.1 Draft replacement scope and acceptance-criteria text for issues #41 (no channel preferences), #44
  (deliver into the in-app store; channel decision done by ADR-006) and #49 (profile without contact data),
  and put it in review.md under "Issue updates". Do not edit the issues. A human posts the text after merge.
  Verify: review.md has one draft per issue. (Refs: FR-SUB-03, FR-NOT-02, FR-NOT-03, FR-ACC-03)

## 4. Review

- [x] 4.1 Write `openspec/changes/adopt-in-app-notifications/review.md`. Give each claim a PASS or DEFERRED
  verdict with the command and exit code: ADR-006 written, requirement rows reworded, config updated, drift
  check, `openspec validate adopt-in-app-notifications --strict`. Mark the acceptance tests for FR-ACC-03,
  FR-SUB-03, FR-NOT-02 and FR-NOT-03 DEFERRED, with #49, #41, #44 and #45 as the follow-ups that implement
  them. Mark the ADR-006 approval by the notification and core owners DEFERRED to PR review. Verify:
  `openspec validate adopt-in-app-notifications --strict` exits 0. (Refs: NFR-MNT-01, NFR-TST-09)

## Workflow follow-up

- Commit with `spec(spec): ...` and the footer `Refs: FR-ACC-03, FR-SUB-03, FR-NOT-02, FR-NOT-03,
  adopt-in-app-notifications/<task>`, on branch `spec/adopt-in-app-notifications`.
- PR review: one approval from a reviewer who is not the author. The notification and core owners approve
  ADR-006 and the requirement rows.
- Archive the change as the last commit of the PR when a human asks, then close #73 and post the issue updates
  from review.md.
