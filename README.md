# Leaf reef

Arabic storefront and mobile-first administration for prepared produce in Abha and Khamis Mushait.

**Development preview — not approved for production.** Checkout and live payments remain disabled. Real products, prices, images and delivery coverage require owner approval.

## Current implementation

- RTL storefront, category navigation, product details and basket.
- Administration for products, optional package/preparation choices, categories, orders, delivery zones and a unified bank/wallet account list.
- Server-calculated integer halala totals, order idempotency, stock reservations and payment verification rules.
- SQLite development backend; experimental closed PostgreSQL administration profile and an opt-in standalone PostgreSQL test harness.

## Local preview

Use Python 3.12. Create an isolated environment and install `requirements.txt`. Copy `.env.example` to a private environment configuration and set a unique administrator password of at least 16 characters. The application reads process environment variables; it does not automatically load a `.env` file.

Keep `LEAFREEF_ALLOW_CHECKOUT=0`, `LEAFREEF_ALLOW_LIVE_PAYMENTS=0` and `MOYASAR_SECRET_KEY` empty. Run `uvicorn app.main:app --host 127.0.0.1 --port 8080` with that environment. Compose preview instructions are in [PRIVATE_PREVIEW_AR.md](PRIVATE_PREVIEW_AR.md).

## Verification

The current test suite passes **687 Python tests with 112 skips** and **281 JavaScript tests**; CI runs both in `.github/workflows/qualification.yml` alongside native PostgreSQL, container-preview, browser-catalog and notification checks. [Standalone PostgreSQL 17 qualification](https://github.com/n923760-rgb/leafreef/actions/runs/41673821038/job/126049275835) passed **30 cases with zero skips**, including migration, concurrency, backup recovery, and TCP disconnect/retry checks before and after COMMIT. [Actual isolated container acceptance](https://github.com/n923760-rgb/leafreef/actions/runs/41773312130/job/126387790612?pr=3) passed one compound case without skips: image build, synthetic import, admin access, closed checkout, persistence, database outage and recovery. See [POSTGRES_CONTAINER_PREVIEW_AR.md](POSTGRES_CONTAINER_PREVIEW_AR.md). Eight locally skipped cases run in the separate native/container jobs; the legacy pgserver path remains unexecuted. Production recovery, TLS and broader fault qualification remain pending. See [POSTGRES_DISCONNECT_AR.md](POSTGRES_DISCONNECT_AR.md) and [POSTGRES_RECOVERY_AR.md](POSTGRES_RECOVERY_AR.md).

```bash
python -m pytest -q -rs
node --test tests/*.test.cjs
```

Optional embedded PostgreSQL tests require the module paths documented in [POSTGRES_MIGRATION_AR.md](POSTGRES_MIGRATION_AR.md). Without those dependencies, additional tests skip. Standalone concurrency tests require the separate disposable test database described in [POSTGRES_NATIVE_TEST_AR.md](POSTGRES_NATIVE_TEST_AR.md).

## Project references

- [AGENTS.md](AGENTS.md): implementation boundaries and verify-before-next-step rule.
- [MANUAL_COLLECTION_AR.md](MANUAL_COLLECTION_AR.md): independent audited manual collection before or after delivery, with validation and launch limits.
- [README_AR_V6.md](README_AR_V6.md): Arabic implementation history.
- [VERIFICATION_2026_11_04.md](VERIFICATION_2026_11_04.md): isolated PostgreSQL container acceptance.
- [VERIFICATION_2026_11_03.md](VERIFICATION_2026_11_03.md): acceptance evidence and open limitations.
- [PORTABILITY_AR.md](PORTABILITY_AR.md): SQLite backup and restoration.
- [RELEASE_CHECKLIST_AR.md](RELEASE_CHECKLIST_AR.md): release requirements.
- [ADMIN_LOGIN_SECURITY_AR.md](ADMIN_LOGIN_SECURITY_AR.md): failed-login throttling, exact trusted proxy configuration, validation and single-worker limits.
- [SECURITY.md](SECURITY.md): vulnerability reporting and security scope.
- [CONTRIBUTING.md](CONTRIBUTING.md): development, testing and pull-request rules.

Do not commit environment secrets, databases, customer data, SQL exports or local backups. This repository does not authorize production deployment or changes to other VPS projects.
