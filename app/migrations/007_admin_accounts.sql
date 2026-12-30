-- Individual admin accounts with roles + TOTP (admin completion).
-- Numbering: 006 is reserved for the parallel subscriptions package, which
-- is expected to merge first; this migration is 007 regardless of merge
-- order and does not depend on 006.
-- Idempotent: safe to re-run. Legacy audit/order rows keep NULL actor/ip
-- (rendered as system/unknown); no actor is invented for history.
-- password_hash is scrypt; totp_secret_enc is encrypt-then-MAC under a
-- server-side secret, never plaintext; recovery codes are SHA-256 hashes.
CREATE TABLE IF NOT EXISTS {schema}."admin_users" (
    "id" TEXT PRIMARY KEY,
    "username" TEXT NOT NULL UNIQUE,
    "password_hash" TEXT NOT NULL,
    "role" TEXT NOT NULL CHECK ("role" IN ('owner','operator','viewer')),
    "totp_secret_enc" TEXT,
    "totp_enabled" BIGINT NOT NULL DEFAULT 0,
    "totp_last_counter" BIGINT NOT NULL DEFAULT -1,
    "recovery_codes_json" TEXT NOT NULL DEFAULT '[]',
    "enabled" BIGINT NOT NULL DEFAULT 1,
    "session_version" BIGINT NOT NULL DEFAULT 0,
    "created_at" TEXT NOT NULL,
    "updated_at" TEXT NOT NULL,
    "last_login_at" TEXT
);
ALTER TABLE {schema}."audit_log" ADD COLUMN IF NOT EXISTS "actor" TEXT;
ALTER TABLE {schema}."audit_log" ADD COLUMN IF NOT EXISTS "ip" TEXT;
ALTER TABLE {schema}."order_events" ADD COLUMN IF NOT EXISTS "actor" TEXT;
ALTER TABLE {schema}."order_events" ADD COLUMN IF NOT EXISTS "ip" TEXT;
