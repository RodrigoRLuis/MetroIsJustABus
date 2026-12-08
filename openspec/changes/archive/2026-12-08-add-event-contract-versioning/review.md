# Implementation Review

## Evidence

### Event versioning documentation

- Claim: The contracts guide documents optional event additions, breaking changes that require a new version, retention of prior schemas, and the pull-request-base compatibility check.
- Command: `rg -n "optional event field|breaking event change|pull request base|unchanged event version|enum|tightening a constraint" contracts/README.md`
- Exit code: 0
- Verdict: PASS
- Command: `git --no-pager diff --check`
- Exit code: 0
- Verdict: PASS

### Event schema compatibility

- Claim: The compatibility checker compares each retained event version and its transitive referenced schemas with a supplied base revision, validates prior examples, and detects breaking structural changes while allowing optional additions and new versions.
- Command: `python -m pytest tests/test_contracts.py -k event_schema_compatibility --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (11 passed). `--confcutdir=tests` avoids the root conftest's OpenSSL-dependent test-key setup, which is unavailable in this local environment.
- Command: `$sha = (git rev-parse HEAD).Trim(); python -c "from testsupport.event_compatibility import check_event_contract_compatibility; import sys; issues=check_event_contract_compatibility('$sha'); print('\n'.join(issues) if issues else 'No compatibility issues against '+ '$sha'); sys.exit(bool(issues))"`
- Exit code: 0
- Verdict: PASS (no compatibility issues against base revision `f64ce099903dba6e18a1e1d6a273e174645165a8`).
- Command: `python -m ruff check tests/test_contracts.py testsupport/event_compatibility.py`
- Exit code: 0
- Verdict: PASS
- Command: `git diff --check`
- Exit code: 0
- Verdict: PASS

### Envelope-aware compatibility fixture

- Claim: The compatibility fixture retains v1, broadens the shared envelope to positive event versions, and proves a breaking v2 schema can compose with that envelope and validate its example.
- Command: `python -m pytest tests/test_contracts.py -k event_schema_compatibility --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (11 passed).
- Command: `python -m ruff check tests/test_contracts.py testsupport/event_compatibility.py`
- Exit code: 0
- Verdict: PASS

### Pull-request compatibility gate

- Claim: CI provides the pull request base SHA (or the previous pushed SHA), fetches complete Git history, and the gate fails visibly when the revision is absent or unreadable.
- Command: `$env:EVENT_CONTRACT_BASE_REF = (git rev-parse HEAD).Trim(); python -m pytest tests/test_contracts.py -k compatibility_gate --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (3 passed, including missing-variable and unavailable-history cases).
- Command: `$env:EVENT_CONTRACT_BASE_REF = (git rev-parse HEAD).Trim(); python -m pytest tests/test_contracts.py --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (153 passed).
- Command:
  ```powershell
  @'
  from pathlib import Path
  import yaml
  workflow = yaml.load(Path('.github\\workflows\\ci-cd.yml').read_text(encoding='utf-8'), Loader=yaml.BaseLoader)
  job = workflow['jobs']['backend-quality-and-tests']
  assert job['env']['EVENT_CONTRACT_BASE_REF'] == '${{ github.event.pull_request.base.sha || github.event.before }}'
  assert job['steps'][0]['with']['fetch-depth'] == '0'
  print('CI workflow YAML and event-base wiring are valid')
  '@ | python -
  ```
- Exit code: 0
- Verdict: PASS
- Claim: The GitHub-hosted workflow has executed this uncommitted change.
- Command: Not run; this worktree change cannot trigger a hosted workflow before it is pushed.
- Exit code: N/A
- Verdict: DEFERRED. Follow up by confirming the `Backend Quality & Tests` job on the implementation PR.

### Runtime event schema validator

- Claim: The shared validator accepts every catalogued event example, validates a v2 event schema with the shared envelope, and rejects invalid envelopes and payloads, unknown event types, unsupported versions, unavailable schemas, and invalid formats.
- Command: `python -m pytest tests/test_messaging.py -k event_schema_validator --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (28 passed, 6 deselected). `--confcutdir=tests` avoids the root conftest's OpenSSL-dependent test-key setup, which is unavailable in this local environment.
- Command: `python -m ruff check shared/platform_common/events.py tests/test_messaging.py testsupport/event_compatibility.py tests/test_contracts.py`
- Exit code: 0
- Verdict: PASS

### Core producer contract

- Claim: Every catalogued event example validates through Core serialization, outbox append, and publisher publication; invalid payloads are rejected before database persistence or broker publication.
- Command: `python -m pytest tests/test_messaging.py -k core_event_contract --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (21 passed).
- Command: `python -m pytest tests/test_foundation.py --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (3 passed).

### Ticketing and Notification consumer contracts

- Claim: Both consumers validate all assigned catalogued event examples before processing, reject invalid events before deduplication or processing callbacks, and reject valid events not assigned to them.
- Command: `python -m pytest tests/test_messaging.py -k consumer_event_contract --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (6 passed).
- Command: `python -m pytest tests/test_messaging.py -k "event_schema_validator or core_event_contract or consumer_event_contract" --confcutdir=tests`
- Exit code: 0
- Verdict: PASS (55 passed, 3 deselected).
- Command: `python -m ruff check shared/platform_common/events.py core/messaging.py core/outbox.py ticketing/consumer.py notification/consumer.py tests/test_messaging.py tests/test_foundation.py`
- Exit code: 0
- Verdict: PASS

### Runtime image contract assets

- Claim: Core, Ticketing and Notification images contain the canonical contracts and can load and validate a real event schema using their installed runtime dependencies.
- Command: `docker compose --env-file .env.example build core ticketing notification`
- Exit code: 0
- Verdict: PASS (all three backend images built).
- Command: `python tests/smoke_event_contract_images.py`
- Exit code: 0
- Verdict: PASS (schema lookup and validation succeeded in all three images).
- Command: `docker compose --env-file .env.example config`
- Exit code: 0
- Verdict: PASS

### End-to-end verification

- Claim: The full unit and contract suite passes with the event compatibility base configured; all real-dependency integration tests pass against disposable PostgreSQL and RabbitMQ containers.
- Command: `$env:PATH = "C:\Program Files\Git\usr\bin;$env:PATH"; $env:EVENT_CONTRACT_BASE_REF = (git rev-parse HEAD).Trim(); python -m pytest -k "not test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it"`
- Exit code: 0
- Verdict: PASS (348 passed, 111 integration tests skipped because this invocation had no integration URLs, and one Windows-incompatible test deselected).
- Command: `python -m pytest -m integration` with `TEST_POSTGRES_URL`, `TEST_RABBITMQ_URL`, `RABBITMQ_URL`, and `RABBITMQ_MANAGEMENT_URL` pointed at disposable containers.
- Exit code: 0
- Verdict: PASS (110 passed, 1 skipped; the broker-restart test requires its separate Compose project setting).
- Claim: The backend quality gate passes across all project Python sources.
- Command: `python -m ruff check shared core ticketing notification tests testsupport conftest.py infra`
- Exit code: 0
- Verdict: PASS
- Claim: The Compose configuration resolves and the three backend images build with runtime validation enabled.
- Command: `docker compose --env-file .env.example config`
- Exit code: 0
- Verdict: PASS
- Command: `docker compose --env-file .env.example build core ticketing notification`
- Exit code: 0
- Verdict: PASS (all three images built).
- Claim: The CI image-smoke step is valid and ordered after the build and before deployment.
- Command:
  ```powershell
  @'
  from pathlib import Path
  import yaml
  workflow = yaml.load(Path('.github\\workflows\\ci-cd.yml').read_text(encoding='utf-8'), Loader=yaml.BaseLoader)
  steps = workflow['jobs']['container-build-and-deploy-check']['steps']
  names = [step.get('name') for step in steps]
  assert names.index('Build container images') < names.index('Smoke-test event contracts in backend images') < names.index('Deploy to development environment')
  '@ | python -
  ```
- Exit code: 0
- Verdict: PASS
- Claim: The deployment-config test that invokes a Linux Bash script could not be verified on this Windows host.
- Command: `python -m pytest tests/test_deployment_config.py::test_nfr_sec_02_key_step_exports_a_valid_pair_without_printing_it --confcutdir=tests`
- Exit code: 1
- Verdict: DEFERRED. The test passes a Linux-only `/usr/bin:/bin` PATH to `bash`; on this Windows host the command resolves to the WSL launcher and fails. Follow up by running this test in the Linux CI environment; it is unrelated to event contracts.
- Claim: The change artifacts pass strict OpenSpec validation.
- Command: `openspec validate "add-event-contract-versioning" --strict`
- Exit code: 0
- Verdict: PASS
- Claim: Every review claim includes its command, exit code and verdict, with a reason and follow-up for deferred findings.
- Command:
  ```powershell
  @'
  from pathlib import Path
  text = Path('openspec\\changes\\add-event-contract-versioning\\review.md').read_text(encoding='utf-8')
  lines = text.splitlines()
  starts = [index for index, line in enumerate(lines) if line.startswith('- Claim:')]
  claims = [
      lines[start:starts[index + 1] if index + 1 < len(starts) else len(lines)]
      for index, start in enumerate(starts)
  ]
  assert claims
  for index, block in enumerate(claims, 1):
      block = '\n'.join(block)
      for field in ('- Command:', '- Exit code:', '- Verdict:'):
          assert field in block, f'Claim {index} is missing {field}'
      if '- Verdict: DEFERRED' in block:
          assert 'Follow up' in block, f'Deferred claim {index} is missing its follow-up'
  print(f'Validated {len(claims)} review claims and required evidence fields')
  '@ | python -
  ```
- Exit code: 0
- Verdict: PASS (all review claims have the required evidence fields).
- Claim: The final worktree diff has no whitespace errors.
- Command: `git diff --check`
- Exit code: 0
- Verdict: PASS
- Claim: Local event compatibility runs default to `git merge-base` with `origin/main` (or `main`) when `EVENT_CONTRACT_BASE_REF` is unset and `CI` is not `true`, while `CI=true` without `EVENT_CONTRACT_BASE_REF` still fails.
- Command: `python -m pytest --noconftest tests/test_contracts.py` (with `EVENT_CONTRACT_BASE_REF` and `CI` unset) and `$env:CI='true'; python -c "from testsupport.event_compatibility import required_event_contract_base_revision; required_event_contract_base_revision()"`
- Exit code: 0 (local pytest: 153 passed) / 1 (`CI=true`: `RuntimeError: EVENT_CONTRACT_BASE_REF is required to run the event contract compatibility gate`)
- Verdict: PASS
