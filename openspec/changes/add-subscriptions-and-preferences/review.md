# Review: add-subscriptions-and-preferences

Evidence log written during apply. Each entry records the claim, the command that was actually run in the
implementing session, its exit code and a verdict. DEFERRED entries name why the check could not run and the
follow-up that closes it.

Session environment (2026-12-06): macOS, Python 3.11.15 in a venv installed with
`uv pip install -r core/requirements.txt -r notification/requirements.txt pytest-cov typeguard`, as the CI
backend job does after task 1.1. Docker 29.8.2 with Compose 5.5.0 (OrbStack) for the integration tests and the
compose smoke check. Planning artifacts were approved by the notification owner (JSimoes04) before apply.

Baseline before any code change: `python -m pytest -q -m "not integration"`: 159 passed, exit 0.

## Evidence

### 1.1 Dependencies and CI install

- Claim: `notification/requirements.txt` pins `PyJWT[crypto]==2.15.1` and `cryptography==51.0.1`; the CI backend
  job installs `notification/requirements.txt` next to `core/requirements.txt`.
- Command: `uv pip install --python venv311/bin/python -r core/requirements.txt -r notification/requirements.txt
  pytest-cov typeguard`, then `python -c "import jwt"`.
- Exit code: 0, 0
- Verdict: PASS
