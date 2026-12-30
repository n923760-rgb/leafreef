"""Reviewed subscription DDL contract; not invoked at application startup.

Fresh installations (migration 002) create the complete schema below.
Existing installations gain the completion tables and the ``skipped``
delivery state through numbered migration 006
(``app/migrations/006_subscription_completion.sql``); 006 follows
001/002/003/004 and the payment package's 005_refund_columns (#284).
The SQL is idempotent and guarded.
"""
SUBSCRIPTION_TABLES = (
    "subscription_customers", "subscription_contracts", "subscription_cycles",
    "subscription_deliveries", "subscription_payments", "subscription_events",
    "subscription_contract_details", "subscription_delivery_details",
    "subscription_customer_tokens", "subscription_stock_holds",
)

# Portable DDL for isolated SQLite and PostgreSQL qualification.
# Caller owns the transaction and must select the dedicated schema.
DDL = (
    """CREATE TABLE subscription_customers (
        id TEXT PRIMARY KEY NOT NULL,
        name TEXT NOT NULL,
        phone TEXT NOT NULL,
        created TEXT NOT NULL
    )""",
    """CREATE TABLE subscription_contracts (
        id TEXT PRIMARY KEY NOT NULL,
        customer_id TEXT NOT NULL REFERENCES subscription_customers(id),
        request_id TEXT NOT NULL UNIQUE,
        terms_json TEXT NOT NULL,
        anchor_date TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('pending','active','paused','canceled','completed')),
        created TEXT NOT NULL
    )""",
    """CREATE TABLE subscription_cycles (
        id TEXT PRIMARY KEY NOT NULL,
        contract_id TEXT NOT NULL REFERENCES subscription_contracts(id),
        cycle_index INTEGER NOT NULL CHECK (cycle_index >= 0),
        start_date TEXT NOT NULL,
        end_date TEXT NOT NULL CHECK (end_date > start_date),
        due_halalas INTEGER NOT NULL CHECK (due_halalas > 0),
        UNIQUE (contract_id, cycle_index)
    )""",
    """CREATE TABLE subscription_deliveries (
        id TEXT PRIMARY KEY NOT NULL,
        cycle_id TEXT NOT NULL REFERENCES subscription_cycles(id),
        delivery_date TEXT NOT NULL,
        contents_json TEXT NOT NULL,
        address_json TEXT NOT NULL,
        status TEXT NOT NULL CHECK (status IN ('scheduled','preparing','delivering','delivered','canceled','skipped')),
        UNIQUE (cycle_id, delivery_date)
    )""",
    """CREATE TABLE subscription_payments (
        id TEXT PRIMARY KEY NOT NULL,
        cycle_id TEXT NOT NULL REFERENCES subscription_cycles(id),
        request_id TEXT NOT NULL UNIQUE,
        amount_halalas INTEGER NOT NULL CHECK (amount_halalas > 0),
        created TEXT NOT NULL
    )""",
    """CREATE TABLE subscription_events (
        id TEXT PRIMARY KEY NOT NULL,
        contract_id TEXT NOT NULL REFERENCES subscription_contracts(id),
        event_type TEXT NOT NULL,
        created TEXT NOT NULL
    )""",
    # Completion state lives in side tables so the original positional
    # contract/delivery rows (and their immutable snapshots) never change.
    """CREATE TABLE subscription_contract_details (
        contract_id TEXT PRIMARY KEY NOT NULL REFERENCES subscription_contracts(id),
        address_json TEXT NOT NULL DEFAULT '{}',
        city_name TEXT NOT NULL DEFAULT '',
        window_start TEXT NOT NULL DEFAULT '',
        window_end TEXT NOT NULL DEFAULT '',
        payment_method TEXT NOT NULL DEFAULT '',
        transfer_account_json TEXT NOT NULL DEFAULT '{}',
        purchase_fingerprint TEXT NOT NULL DEFAULT '',
        paused_from TEXT,
        shift_days INTEGER NOT NULL DEFAULT 0 CHECK (shift_days >= 0),
        cancel_effective_date TEXT,
        credit_halalas INTEGER NOT NULL DEFAULT 0 CHECK (credit_halalas >= 0),
        invoice_id TEXT,
        invoice_url TEXT,
        invoice_token_hash TEXT,
        payment_mode TEXT
    )""",
    """CREATE TABLE subscription_delivery_details (
        delivery_id TEXT PRIMARY KEY NOT NULL REFERENCES subscription_deliveries(id),
        city_name TEXT NOT NULL DEFAULT '',
        window_start TEXT NOT NULL DEFAULT '',
        window_end TEXT NOT NULL DEFAULT '',
        skip_reason TEXT NOT NULL DEFAULT '',
        credit_halalas INTEGER NOT NULL DEFAULT 0 CHECK (credit_halalas >= 0)
    )""",
    """CREATE TABLE subscription_customer_tokens (
        contract_id TEXT PRIMARY KEY NOT NULL REFERENCES subscription_contracts(id),
        token_hash TEXT NOT NULL UNIQUE,
        created TEXT NOT NULL,
        revoked_at TEXT
    )""",
    """CREATE TABLE subscription_stock_holds (
        delivery_id TEXT NOT NULL REFERENCES subscription_deliveries(id),
        product_id TEXT NOT NULL,
        variant_id TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK (quantity > 0),
        state TEXT NOT NULL DEFAULT 'held' CHECK (state IN ('held','released','consumed')),
        PRIMARY KEY (delivery_id, product_id, variant_id)
    )""",
)
