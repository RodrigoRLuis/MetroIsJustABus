# Reusable prompt: review a teammate's PR (MetroIsJustABus)

Automatic use: `.github/workflows/ai-pr-review.yml` runs this prompt when a team member listed in
`.github/ai-reviewers.json` is requested as a reviewer, with that member's own agent (Claude Code, Codex or Gemini CLI,
with an optional fallback agent) and API key. It fills in the INPUTS itself and posts `review-comment.md` as a PR comment.

Manual use: open a fresh AI session (e.g. Claude Code) **inside your local clone of the repo**, with `gh` signed in.
Fill in the three placeholders in the INPUTS block, paste everything between the two `=====` lines, and send.
The agent writes the comment to `review-comment.md` in the repo root (raw Markdown, nothing rendered).
Open that file, edit it, then post it from the file, never by copying from the chat window:

```bash
gh pr comment <PR> --body-file review-comment.md
rm review-comment.md   # don't commit it
```

=====

You are reviewing a teammate's pull request in the MetroIsJustABus course project (Automated Software Engineering).
I will post your output myself as one PR comment with `gh pr comment --body-file`, so it must be raw GitHub Markdown
that works without any editing.

## INPUTS

- PR: {{PR_URL_OR_NUMBER}}
- Linked issue: {{ISSUE_NUMBER}}   (if empty: use the issue the PR closes/references; if none, say so in the review)
- My notes / known decisions to respect: {{NOTES_OR_NONE}}
  (e.g. "judge as a first skeleton", "rule X in config is outdated, don't flag it")

## Ground rules

1. **The repo is the source of truth, not your memory and not this prompt.** Read the project's rules from the files
   listed in Step 1 on the PR's base branch. Do not invent or assume rules. Every finding must name the rule it is
   based on (file + section or quote) or be clearly marked as your own suggestion.
2. **Evidence over opinion.** Point to `path:line` for every finding. Run commands where you can and report them.
   Separate what you confirmed (ran it, saw it) from what you suspect (read it, didn't run it).
3. **Read only, don't change anything.** Don't push, commit, comment, approve, merge or flip any status/approval
   marker. Check out the PR branch in a separate worktree if you need to run things (`gh pr checkout` in a worktree,
   or `git worktree add`), and leave my working copy as it was.
4. If two project files contradict each other (e.g. `openspec/config.yaml` vs a conventions doc), don't pick a side:
   report the conflict and ask which one should be updated.
5. Respect my notes in INPUTS: don't flag what I said is accepted or out of scope for this PR.
6. English. Friendly, direct, colleague-to-colleague. No filler, no praise padding, no em-dash chains.

## Step 1: gather context (do all of this before judging anything)

1. PR: `gh pr view <PR> --json number,title,body,author,baseRefName,headRefName,commits,files,closingIssuesReferences,reviews,comments`
   and `gh pr diff <PR>`. Note the head commit SHA.
2. Issue: `gh issue view <ISSUE> --json title,body,labels,comments`. Extract the issue's scope as a checklist:
   in-scope items, out-of-scope items, acceptance criteria / "done when", requirement IDs (`FR-…`, `NFR-…`).
3. Project rules, from the base branch (find the actual locations; paths below are where they usually live):
   - `openspec/config.yaml` (`context:` and `rules:` per artifact), the main source of team decisions
   - any conventions / architecture / tech-stack docs that `config.yaml` or `AGENTS.md` / `CLAUDE.md` point to
     (e.g. `docs/conventions.md`, `docs/architecture.md`)
   - ADRs (`docs/adr/`), the requirements document (`docs/requirements.md` or wherever FR/NFR IDs are defined)
   - `.github/pull_request_template.md` (incl. the **AI usage** section), CI workflows in `.github/workflows/`
   - `openspec/specs/` (current system behaviour) and the OpenSpec change folder(s) this PR adds or edits under
     `openspec/changes/`
   Write yourself a short list of the concrete rules that apply to the files this PR touches. Use that list for Check 2.
4. OpenSpec tooling, if installed: `openspec list`, `openspec show <change>`, `openspec validate <change> --strict`
   (or `openspec validate --all --strict`). If the CLI isn't installed, check the format by hand and say so.
5. Verification: run what the repo's CI and README say to run (tests, lint, type check, `docker compose` build) on
   the PR's head commit. Record command, exit code and result. Also read the PR's CI status (`gh pr checks <PR>`).
   If something can't be run on this machine, say so and why. Don't guess the result.

## Step 2: Check 1 – scope vs. issue

- Does the PR deliver every in-scope item and acceptance criterion of the issue? List anything missing.
- Scope creep: list changes not asked for by the issue (new endpoints, refactors, dependency bumps, unrelated files).
  Small, clearly related cleanups are fine; say so. Bigger ones should be their own issue/PR.
- Does the OpenSpec change (proposal "What changes" / delta specs) describe the same scope as the issue? Flag any
  gap between issue ↔ proposal ↔ code.
- Are the requirement IDs from the issue carried through to the delta specs, tests and commit `Refs:`?

## Step 3: Check 2 – conventions and decisions applied

Check the diff against the rule list from Step 1.3. Typical areas (only check those the project actually defines):
- naming: domain words, API paths, event names, DB tables/columns, JSON fields, IDs, error codes, test names with requirement IDs
- error envelope and status codes; event envelope, versioning, outbox / idempotency / dedup rules
- architecture: component boundaries (no cross-component DB access, contracts in the shared contracts folder),
  handler → service → repository layering, timeouts/retries, config via env vars + `.env.example`, `/health` and `/version`, logging fields
- data rules (migrations, locking, append-only records), security (JWT + role check per service, no secrets or personal data in git or logs)
- tests required by the rules (unit / integration / contract / failure tests for unwanted-behaviour requirements; injected time)
- workflow: branch name, commit message format + `Refs:` footer, PR template filled in incl. **AI usage**
  (tool, delegated, human intervention level, validation, failures/rework), any approval/gate rules in config
- decisions recorded in ADRs or in earlier changes' `design.md` that this PR must not contradict

For each violation: the rule (where it's written), what the code does (`path:line`), and the fix.

## Step 4: Check 3 – OpenSpec documents

For the change folder(s) in this PR (`openspec/changes/<change>/`):
- **Present and complete:** `proposal.md`, delta specs under `specs/<capability>/spec.md`, `design.md` and `tasks.md`
  as required by the repo's config/schema. Change name is kebab-case and describes the change.
- **Format:** delta sections use `## ADDED Requirements` / `## MODIFIED Requirements` / `## REMOVED Requirements`
  (/ `## RENAMED Requirements`); each `### Requirement:` uses SHALL/MUST and has at least one `#### Scenario:` with
  WHEN/THEN; MODIFIED repeats the full updated requirement; REMOVED gives a reason. Plus every per-artifact rule in
  `config.yaml` `rules:` (e.g. requirement titles start with their FR/NFR ID). `openspec validate --strict` result.
- **Right capability:** deltas target the correct existing capability in `openspec/specs/` (MODIFIED/REMOVED refer to
  requirements that really exist there), and new capabilities aren't duplicates of existing ones.
- **Proposal:** why + what changes match the issue; out-of-scope stated.
- **Design ↔ code:** the code does what `design.md` says (structure, data model, endpoints, events, decisions).
  Undocumented design decisions in the code, or design sections that weren't built, are findings.
- **Specs ↔ code ↔ tests:** every requirement/scenario is implemented and has a test that names its ID; no behaviour
  in the code that no requirement covers.
- **Tasks:** every ticked `- [x]` task is really done in this PR (check the code and run its verification); unticked
  tasks are either still open on purpose or forgotten. Any review/verification evidence file (e.g. Claim / Command /
  Exit code / Verdict rows) must be reproducible: re-run a sample of the PASS rows and report.
- **Lifecycle:** is the change in the state the team's process expects for this PR (e.g. proposal-only PR before code,
  or implementation PR, archive after merge)? Was `openspec/specs/` edited directly instead of via a delta? Only flag
  what the repo's own rules require.

## Step 5: write the comment

Write exactly one Markdown document in the shape below to `review-comment.md` in the repo root (create or overwrite;
don't stage or commit it). In the chat, reply only with the file path and a 2-line summary, not the comment itself.
Keep it as short as the findings allow; omit empty sections.

Copy-safe formatting rules (the file goes to GitHub unchanged):
- Plain GitHub-flavored Markdown only: headings, lists, bold, inline code, fenced code blocks, one simple table.
- Table: one line per row, no line breaks inside a cell, no `|` character inside any cell (not even inside backticks;
  a command with a pipe goes into a list item or code block below the table instead), and no empty cells (use `—`).
  Every row has the same number of cells as the header. If a cell would get long, shorten it and explain below.
- No HTML, no footnotes, no emoji shortcodes, no smart quotes; use straight quotes and `-` for dashes.
- Use `path:line` as inline code; don't build links to lines unless you know the exact blob URL with the head SHA.

```markdown
## Review by <tool>, initiated by <my name>

Reviewed <head SHA> (`<branch>`) against issue #<n>, `openspec/config.yaml` <and other rule files you used>.

| Check | Command | Exit | Result |
|---|---|---:|---|
| <tests / lint / openspec validate / CI / reproduced PASS rows …> | `<command>` | <code or —> | <result, or "Not run: reason"> |

<1–3 sentences: overall verdict in plain words, what's good, and whether it can merge after the changes below.>

### Scope (issue #<n>)
- Missing: …   - Not asked for: …   (or "Matches the issue.")

### Please change before merge
1. **<short title>.** <what is wrong, path:line> <rule it breaks, with file/section> <concrete fix> <why it matters now>.

### Small things, fine as follow-ups
- …

### Questions
- <conflicts between project files, or unclear intent you couldn't resolve from the repo>

<closing line: e.g. "Happy to approve once 1–3 are in.">

---
_Generated by <tool>_
```

Severity guide: "before merge" = breaks an explicit project rule, misses issue scope, makes OpenSpec docs or evidence
untrue, or gets much more expensive to fix later (contracts, envelopes, migrations). "Follow-up" = real but cheap
to fix later, or style. Don't list the same point twice. Each finding says where it is, which rule, and the fix.

Before you answer, re-check: every finding has a `path:line` and a rule source (or is marked as a suggestion);
nothing contradicts my notes; "confirmed" claims come from commands you actually ran.

=====
