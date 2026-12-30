-- In-system Moyasar refund state (payment completion).
-- Idempotent: safe to re-run on a schema where an operator already added
-- some or all of these by hand. Legacy orders keep NULL payment_id and
-- refund_status with zero refunded/pending halalas: no refund is invented
-- for history, and the first refund discovers the payment from the
-- provider invoice before claiming anything.
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "payment_id" TEXT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "refund_status" TEXT;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "refunded_halalas" BIGINT NOT NULL DEFAULT 0;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "refund_pending_halalas" BIGINT NOT NULL DEFAULT 0;
ALTER TABLE {schema}."orders" ADD COLUMN IF NOT EXISTS "refund_claimed_at" TEXT;
