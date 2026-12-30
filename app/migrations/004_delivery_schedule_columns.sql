-- Delivery schedule snapshot columns (PR2: date/window/capacity per city).
-- Idempotent: safe to re-run on a schema where an operator already added
-- some or all of these by hand. Legacy orders keep NULL delivery columns
-- on purpose: they were placed before scheduled delivery existed and stay
-- valid history; they never count against a delivery day's capacity.
-- delivery_city is the city-name snapshot the capacity count groups by.
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "delivery_date" TEXT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "delivery_window_start" TEXT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "delivery_window_end" TEXT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "delivery_city" TEXT;
CREATE INDEX IF NOT EXISTS "idx_orders_delivery_slot"
    ON {schema}."orders" ("delivery_city", "delivery_date");
