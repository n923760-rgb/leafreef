-- Hardening completion (008): CHECK constraints, orders.zone_id FK,
-- UNIQUE zones(city,district), query-confirmed indexes, and epoch columns
-- for the operations summary.
--
-- Fail-safe contract: every constraint is added NOT VALID and then
-- VALIDATEd inside the caller's transaction. If historical rows violate
-- a constraint (negative amounts, unknown statuses, duplicate
-- city/district pairs, orders pointing at a deleted zone), VALIDATE /
-- the unique index fails, the whole migration rolls back, and nothing
-- is recorded in the migration registry. The operator fixes or consciously
-- dispositions the offending rows and re-runs; no data is rewritten,
-- deleted or silently exempted here. Idempotent: safe to re-run after a
-- partial manual application (existing named constraints are kept and
-- re-validated).
--
-- Epoch backfill honours the offset in the ISO text; rows without an
-- offset or with unparseable text keep NULL (counted as invalid by the
-- operations summary, as before) instead of guessing a timezone.

-- Columns SQLite boot has long added in place; align older PG schemas.
ALTER TABLE {schema}."categories" ADD COLUMN IF NOT EXISTS "enabled" BIGINT NOT NULL DEFAULT 1;
ALTER TABLE {schema}."products" ADD COLUMN IF NOT EXISTS "archived" BIGINT NOT NULL DEFAULT 0;
ALTER TABLE {schema}."products" ADD COLUMN IF NOT EXISTS "price_approved" BIGINT NOT NULL DEFAULT 0;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "created_epoch_us" BIGINT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "delivered_epoch_us" BIGINT;

DO $$
DECLARE r record;
BEGIN
    FOR r IN SELECT id, created, delivered_at, created_epoch_us, delivered_epoch_us
             FROM {schema}."orders"
             WHERE created_epoch_us IS NULL OR delivered_epoch_us IS NULL
    LOOP
        BEGIN
            IF r.created_epoch_us IS NULL
               AND r.created ~ '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$' THEN
                UPDATE {schema}."orders"
                SET created_epoch_us = floor(extract(epoch FROM r.created::timestamptz) * 1000000)::bigint
                WHERE id = r.id;
            END IF;
        EXCEPTION WHEN others THEN NULL;  -- unparseable: stays NULL/invalid
        END;
        BEGIN
            IF r.delivered_epoch_us IS NULL AND r.delivered_at IS NOT NULL
               AND r.delivered_at ~ '^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:\d{2})$' THEN
                UPDATE {schema}."orders"
                SET delivered_epoch_us = floor(extract(epoch FROM r.delivered_at::timestamptz) * 1000000)::bigint
                WHERE id = r.id;
            END IF;
        EXCEPTION WHEN others THEN NULL;
        END;
    END LOOP;
END $$;


DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_orders_amounts_nonneg'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."orders" ADD CONSTRAINT "ck_orders_amounts_nonneg" CHECK (subtotal>=0 AND shipping>=0 AND total>=0) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."orders" VALIDATE CONSTRAINT "ck_orders_amounts_nonneg";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_orders_refunded_bounds'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."orders" ADD CONSTRAINT "ck_orders_refunded_bounds" CHECK (refunded_halalas>=0 AND refunded_halalas<=total AND refund_pending_halalas>=0 AND refund_pending_halalas<=total) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."orders" VALIDATE CONSTRAINT "ck_orders_refunded_bounds";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_orders_method'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."orders" ADD CONSTRAINT "ck_orders_method" CHECK (method IN ('whatsapp','bank','moyasar')) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."orders" VALIDATE CONSTRAINT "ck_orders_method";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_orders_payment_status'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."orders" ADD CONSTRAINT "ck_orders_payment_status" CHECK (payment_status IN ('awaiting_payment','payment_setup_failed','awaiting_transfer','awaiting_confirmation','paid','test_paid','refunded','expired','canceled')) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."orders" VALIDATE CONSTRAINT "ck_orders_payment_status";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_orders_fulfilment_status'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."orders" ADD CONSTRAINT "ck_orders_fulfilment_status" CHECK (fulfilment_status IN ('new','accepted','preparing','delivering','delivered','canceled')) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."orders" VALIDATE CONSTRAINT "ck_orders_fulfilment_status";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_orders_refund_status'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."orders" ADD CONSTRAINT "ck_orders_refund_status" CHECK (refund_status IS NULL OR refund_status IN ('partial','processing','refunded')) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."orders" VALIDATE CONSTRAINT "ck_orders_refund_status";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_products_weight_price'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."products" ADD CONSTRAINT "ck_products_weight_price" CHECK (weight>0 AND (price_halalas IS NULL OR price_halalas>=0)) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."products" VALIDATE CONSTRAINT "ck_products_weight_price";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_products_flags'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."products" ADD CONSTRAINT "ck_products_flags" CHECK (enabled IN (0,1) AND archived IN (0,1) AND price_approved IN (0,1)) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."products" VALIDATE CONSTRAINT "ck_products_flags";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_categories_enabled'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."categories" ADD CONSTRAINT "ck_categories_enabled" CHECK (enabled IN (0,1)) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."categories" VALIDATE CONSTRAINT "ck_categories_enabled";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_zones_fee_enabled'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."zones" ADD CONSTRAINT "ck_zones_fee_enabled" CHECK (fee_halalas>=0 AND enabled IN (0,1)) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."zones" VALIDATE CONSTRAINT "ck_zones_fee_enabled";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_transfer_accounts_kind_enabled'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."transfer_accounts" ADD CONSTRAINT "ck_transfer_accounts_kind_enabled" CHECK (kind IN ('bank','wallet') AND enabled IN (0,1)) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."transfer_accounts" VALIDATE CONSTRAINT "ck_transfer_accounts_kind_enabled";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_admin_users_role'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."admin_users" ADD CONSTRAINT "ck_admin_users_role" CHECK (role IN ('owner','operator','viewer')) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."admin_users" VALIDATE CONSTRAINT "ck_admin_users_role";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_admin_users_flags'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."admin_users" ADD CONSTRAINT "ck_admin_users_flags" CHECK (totp_enabled IN (0,1) AND enabled IN (0,1) AND session_version>=0 AND totp_last_counter>=-1) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."admin_users" VALIDATE CONSTRAINT "ck_admin_users_flags";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'ck_stock_reservations_quantity_state'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."stock_reservations" ADD CONSTRAINT "ck_stock_reservations_quantity_state" CHECK (quantity>0 AND state IN ('held','released','consumed')) NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."stock_reservations" VALIDATE CONSTRAINT "ck_stock_reservations_quantity_state";

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_constraint
                   WHERE conname = 'fk_orders_zone'
                     AND connamespace = (SELECT oid FROM pg_catalog.pg_namespace WHERE nspname = '{schema_name}')) THEN
        ALTER TABLE {schema}."orders" ADD CONSTRAINT "fk_orders_zone"
            FOREIGN KEY ("zone_id") REFERENCES {schema}."zones" ("id") NOT VALID;
    END IF;
END $$;
ALTER TABLE {schema}."orders" VALIDATE CONSTRAINT "fk_orders_zone";

CREATE UNIQUE INDEX IF NOT EXISTS "idx_zones_city_district_unique"
    ON {schema}."zones" ("city", "district");
CREATE INDEX IF NOT EXISTS "idx_orders_created_epoch"
    ON {schema}."orders" ("created_epoch_us");
CREATE INDEX IF NOT EXISTS "idx_orders_status_created"
    ON {schema}."orders" ("fulfilment_status", "payment_status", "created" DESC);
CREATE INDEX IF NOT EXISTS "idx_products_cat_enabled"
    ON {schema}."products" ("cat", "enabled", "archived", "sort");
CREATE INDEX IF NOT EXISTS "idx_audit_log_action_created"
    ON {schema}."audit_log" ("action", "created");
CREATE INDEX IF NOT EXISTS "idx_order_events_type_created"
    ON {schema}."order_events" ("event_type", "created");
CREATE INDEX IF NOT EXISTS "idx_stock_reservations_product"
    ON {schema}."stock_reservations" ("product_id", "variant_id", "state");
