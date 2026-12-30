-- Reservation/payment columns for inventory-payment safety (PR1).
-- Idempotent: safe to re-run on a schema where an operator already added
-- some or all of these by hand. Legacy orders keep NULL payment_mode and
-- NULL reservation_expires_at on purpose (historical key-prefix fallback;
-- old orders never auto-expire). Only phone_normalized is backfilled, and
-- only where it is still empty, mirroring app.main.normalize_phone.
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "payment_mode" TEXT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "reservation_expires_at" TEXT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "reservation_expiry_retry_at" TEXT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "phone_normalized" TEXT;
UPDATE {schema}."orders" AS o
SET "phone_normalized" = c.normalized
FROM (
    SELECT s.id,
           CASE
               WHEN s.digits ~ '^05[0-9]{8}$' THEN '966' || substr(s.digits, 2)
               WHEN s.digits ~ '^9665[0-9]{8}$' THEN s.digits
           END AS normalized
    FROM (
        SELECT id,
               regexp_replace(
                   regexp_replace(
                       translate(phone, '٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹', '01234567890123456789'),
                       '[\s\-()]', '', 'g'),
                   '^(\+|00)', '') AS digits
        FROM {schema}."orders"
        WHERE "phone_normalized" IS NULL OR "phone_normalized" = ''
    ) AS s
) AS c
WHERE o.id = c.id AND c.normalized IS NOT NULL;
CREATE INDEX IF NOT EXISTS "idx_orders_phone_created"
    ON {schema}."orders" ("phone_normalized", "created" DESC);
CREATE INDEX IF NOT EXISTS "idx_orders_reservation_expiry"
    ON {schema}."orders" ("reservation_expires_at");
