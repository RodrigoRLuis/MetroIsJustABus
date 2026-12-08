# Review: add-notification-matching-and-delivery

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-08): macOS, Python 3.11.15 in the venv used for the earlier notification changes.
The branch starts from #86's branch and merges `main` after #81, #84, #86 and #106 merged (`3d4ad5b`).

## Evidence

### 1.1 Decision

- Claim: The core owner (dragondann) approved ADR-010 on #43 on 2026-12-08
  ([comment](https://github.com/RodrigoRLuis/MetroIsJustABus/issues/43#issuecomment-7529235193)): match only on
  what core's events carry, with no local copy and no contract change. The comment confirms both assumptions of
  `tasks.md`. Every trip event with `cause_disruption_id` X is about a trip in X's `trip_ids`, which only grow
  (TD-006 of `add-disruption-management`). `core.trip.updated` is written only for a capacity override. It also
  asks to record the line-edit limit (TD-008 of `add-schedules-and-trips`) and to read a reinstated trip's
  `status`. These are the answers the core owner first sent by private message, which ADR-010, TD-001 to TD-003
  and the spec follow since `8998312`. `docs/adr/010-matching-from-event-relations.md` now says Accepted, and
  the design no longer lists the missing approval as a risk.
- Command: `gh issue view 43 --json comments --jq '.comments[] | select(.author.login == "dragondann") |
  [.createdAt, .url] | @tsv'` (one comment, `2026-12-08T19:51:15Z`, the URL above);
  `grep -n '^- Status' docs/adr/010-matching-from-event-relations.md` (`3:- Status: Accepted`);
  `openspec validate add-notification-matching-and-delivery --strict` (`Change ... is valid`).
- Exit code: 0
- Verdict: PASS

### 1.2 Project context

- Claim: `openspec/config.yaml` no longer lists indirect matching under the open decisions. A new matching
  decision names ADR-010 and keeps the sentence that notification needs no passenger contact data (ADR-007), as
  #91 did for the payment step and ADR-009. The notification owner asked for it on 2026-12-08, after the
  approval of 1.1.
- Command: `grep -n 'ADR-010' openspec/config.yaml` (line 71, under `# Matching decision`);
  `grep -n -i 'indirect' openspec/config.yaml` (exit 1: no match); `openspec validate --all --strict`
  (11 passed). No test reads `config.yaml` (`grep` over the test folders finds none).
- Exit code: 0 for the first and last commands; 1 for the second, as expected
- Verdict: PASS
