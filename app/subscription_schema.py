"""Reviewed subscription DDL contract; not invoked at application startup."""
SUBSCRIPTION_TABLES = (
    "subscription_customers", "subscription_contracts", "subscription_cycles",
    "subscription_deliveries", "subscription_payments", "subscription_events",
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
        status TEXT NOT NULL CHECK (status IN ('scheduled','preparing','delivering','delivered','canceled')),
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
)
