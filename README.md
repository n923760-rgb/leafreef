# Leaf reef

Arabic RTL storefront and mobile-first administration for prepared produce in Abha and Khamis Mushait.

**Status: environment-gated.** Code and CI default to closed checkout/payments/subscriptions for staging; verify the actual environment gates before any operation. The production instance currently runs manual-order checkout (`LEAFREEF_ALLOW_CHECKOUT=1`) with live electronic payments and subscriptions off. `app/seed.json` is demo data, not an approved launch catalogue; real products, prices, images, delivery schedules and legal texts require owner approval.

## Current architecture

- FastAPI application (`app/main.py` plus `app/` service modules) with static HTML/JS/CSS for the storefront and admin.
- Customer pages load `app/static/storefront.css`; admin pages load `app/static/admin.css` (split from the legacy bundle; customer-only rules removed).
- Money is integer halalas; totals, reservations and payment states are recomputed server-side.
- Explicit PostgreSQL modes (`postgres-preview`, `postgres-manual`, `postgres-live`) plus SQLite for local development/tests. Only `postgres-live` permits electronic payment, and every checkout/payment env gate must still be enabled explicitly.
- PostgreSQL migrations `001`, `003`–`008` live in `app/migrations/`; runtime schema checks fail closed when required columns are missing. Back up and prove restore before migrating an existing database.
- Inventory reservations, delivery dates/windows/city capacity, Moyasar payment/refund/recovery flows, subscriptions (gated), box customisation, customer order lookup, privacy/terms pages and a content readiness gate.
- Admin accounts, roles, TOTP 2FA for the owner, CSRF binding, audit events and reports.
- Hardening: enforced strict CSP, 256 KiB streamed JSON body cap, admin HTML blocked from public static, log rotation templates, `/api/health/deep`, and digest-pinned Docker images.

## Safety and launch gates

- Keep `LEAFREEF_ALLOW_CHECKOUT=0` and `LEAFREEF_ALLOW_LIVE_PAYMENTS=0` for staging.
- Never enable production checkout, live Moyasar keys, DNS changes or production deployment without explicit owner authorization; see `AGENTS.md`.
- The application refuses to start in `postgres-preview`/`postgres-manual` modes with payment keys, and schema/config readiness gates block opening the store with incomplete or demo content.
- Offsite backup, monitoring and alert templates are gated and inactive until an owner-approved destination, encryption key custody and alert channel exist (`docs/OFFSITE_BACKUP.md`, `docs/OPERATIONS_AR.md`).

## Local preview

Use Python 3.12. Create an isolated environment and install `requirements.txt`. Copy `.env.example` to a private configuration and set a unique administrator password of at least 16 characters. The application reads process environment variables; it does not load `.env` automatically.

Keep `LEAFREEF_ALLOW_CHECKOUT=0`, `LEAFREEF_ALLOW_LIVE_PAYMENTS=0` and `MOYASAR_SECRET_KEY` empty. Run:

```bash
uvicorn app.main:app --host 127.0.0.1 --port 8080
```

## Verification

```bash
python -m pytest -q -rs
node --test tests/*.test.cjs
python scripts/check_repository_hygiene.py
python scripts/check_code_quality.py
python -m compileall -q app scripts deploy tests
for f in app/static/*.js scripts/*.cjs tests/*.cjs; do node --check "$f"; done
```

CI (`.github/workflows/qualification.yml`) runs regression, native PostgreSQL, container preview, browser catalogue, notifications/mobile, CodeQL and hygiene checks on pull requests. Application-level CI green does not replace a tested backup/restore or owner-approved production deployment.

## Project references

- [AGENTS.md](AGENTS.md): implementation boundaries, verification rule and production authorization limits.
- [Arabic repository guide](README_AR.md) and [operations runbook](docs/OPERATIONS_AR.md).
- [Offsite backup design and gates](docs/OFFSITE_BACKUP.md).
- [Release checklist](RELEASE_CHECKLIST_AR.md).
- [Admin accounts and roles](ADMIN_ACCOUNTS_AR.md), [delivery schedule](DELIVERY_SCHEDULE_AR.md), [payment recovery](PAYMENT_RECOVERY_AR.md), [reservation limits](RESERVATION_LIMITS_AR.md).
- [Historical documents](docs/archive/README.md) — archived for reference only; current files and `main` govern.

Do not commit environment secrets, databases, customer data, SQL exports or local backups. Application code and CI do not authorize production deployment or changes to other VPS projects.
