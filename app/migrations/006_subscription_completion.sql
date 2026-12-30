-- Subscription completion (purchase, customer link, skip/pause/cancel,
-- payment gates, inventory holds). Numbered 006: next free after
-- 001 coupon index, 002 subscription schema, 003 reservation/payment
-- columns, 004 delivery schedule columns and 005 refund columns
-- (payment package, merged in #284). The DDL below is idempotent
-- and guarded.
--
-- Guarded: schemas without the subscription tables (002 never installed)
-- are left untouched, and a later fresh 002 install already creates the
-- complete schema from app/subscription_schema.py. Re-running converges.
DO $$
DECLARE
    constraint_row RECORD;
BEGIN
    IF to_regclass('{schema}.subscription_contracts') IS NULL THEN
        RETURN;
    END IF;

    CREATE TABLE IF NOT EXISTS {schema}."subscription_contract_details" (
        contract_id TEXT PRIMARY KEY NOT NULL
            REFERENCES {schema}."subscription_contracts"(id),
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
    );
    CREATE TABLE IF NOT EXISTS {schema}."subscription_delivery_details" (
        delivery_id TEXT PRIMARY KEY NOT NULL
            REFERENCES {schema}."subscription_deliveries"(id),
        city_name TEXT NOT NULL DEFAULT '',
        window_start TEXT NOT NULL DEFAULT '',
        window_end TEXT NOT NULL DEFAULT '',
        skip_reason TEXT NOT NULL DEFAULT '',
        credit_halalas INTEGER NOT NULL DEFAULT 0 CHECK (credit_halalas >= 0)
    );
    CREATE TABLE IF NOT EXISTS {schema}."subscription_customer_tokens" (
        contract_id TEXT PRIMARY KEY NOT NULL
            REFERENCES {schema}."subscription_contracts"(id),
        token_hash TEXT NOT NULL UNIQUE,
        created TEXT NOT NULL,
        revoked_at TEXT
    );
    CREATE TABLE IF NOT EXISTS {schema}."subscription_stock_holds" (
        delivery_id TEXT NOT NULL
            REFERENCES {schema}."subscription_deliveries"(id),
        product_id TEXT NOT NULL,
        variant_id TEXT NOT NULL,
        quantity INTEGER NOT NULL CHECK (quantity > 0),
        state TEXT NOT NULL DEFAULT 'held'
            CHECK (state IN ('held','released','consumed')),
        PRIMARY KEY (delivery_id, product_id, variant_id)
    );

    -- Allow the skipped delivery state. The original inline CHECK has a
    -- generated name; drop every status check on the table that does not
    -- yet mention 'skipped', then add the named replacement once.
    BEGIN
        FOR constraint_row IN
            SELECT conname FROM pg_catalog.pg_constraint
            WHERE conrelid = '{schema}.subscription_deliveries'::regclass
              AND contype = 'c'
              AND pg_catalog.pg_get_constraintdef(oid) LIKE '%status%'
              AND pg_catalog.pg_get_constraintdef(oid) NOT LIKE '%skipped%'
        LOOP
            EXECUTE format('ALTER TABLE {schema}."subscription_deliveries" DROP CONSTRAINT %I',
                           constraint_row.conname);
        END LOOP;
        IF NOT EXISTS (
            SELECT 1 FROM pg_catalog.pg_constraint
            WHERE conrelid = '{schema}.subscription_deliveries'::regclass
              AND conname = 'subscription_deliveries_status_check_v2'
        ) THEN
            ALTER TABLE {schema}."subscription_deliveries"
                ADD CONSTRAINT subscription_deliveries_status_check_v2
                CHECK (status IN ('scheduled','preparing','delivering',
                                  'delivered','canceled','skipped'));
        END IF;
    END;
    CREATE INDEX IF NOT EXISTS "idx_subscription_deliveries_date_status"
        ON {schema}."subscription_deliveries" ("delivery_date", "status");
END $$;
