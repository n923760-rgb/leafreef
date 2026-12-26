# Contributing

## Before you start

- Read `README.md` and `AGENTS.md`. Keep the project's safety boundaries:
  this repository is a development preview and does not authorize production
  deployment or live payments.
- Never commit `.env` files, credentials, databases, SQL exports, customer data
  or local backups.
- Keep `LEAFREEF_ALLOW_CHECKOUT=0`, `LEAFREEF_ALLOW_LIVE_PAYMENTS=0` and
  `MOYASAR_SECRET_KEY` empty in development and tests.

## Development workflow

1. Create a focused branch from the latest `main`.
2. Make the smallest safe change and add or update tests for the behavior.
3. Run the repository checks before opening a pull request:

```bash
python scripts/check_repository_hygiene.py
python -m pytest -q -rs
node --test tests/*.test.cjs
```

The qualification workflow runs the full PostgreSQL, container, browser and
notification checks. Browser checks must use synthetic local data only.

## Pull requests

- Describe the change, the risk level and the verification performed.
- Include screenshots for storefront or admin visual changes when relevant.
- Do not add secrets to workflow files or test fixtures.
- Keep new dependencies justified; pinned versions, lock files and hashes are
  preferred where the existing tooling supports them.
- Follow the existing Arabic UI/RTL conventions and preserve the project's
  accessibility and mobile touch-target requirements.

## Reporting security issues

Do not open a public issue. Follow `SECURITY.md`.
