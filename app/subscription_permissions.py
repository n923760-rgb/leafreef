"""Explicit grants for existing subscription tables; never run at startup."""
from app.pg_migrations import validate_schema, quote_identifier
from app.subscription_schema import SUBSCRIPTION_TABLES


def grant_statements(schema):
    prefix = quote_identifier(validate_schema(schema)) + "."
    role = '"leafreef_app"'
    statements = []
    for table in SUBSCRIPTION_TABLES:
        target = prefix + quote_identifier(table)
        statements.append(f"REVOKE ALL ON TABLE {target} FROM PUBLIC, {role}")
        statements.append(f"GRANT SELECT, INSERT ON TABLE {target} TO {role}")
    for table, columns in (
        ("subscription_customers", "name, phone"),
        ("subscription_contracts", "status"),
        ("subscription_deliveries", "status, delivery_date"),
        ("subscription_cycles", "start_date, end_date"),
        ("subscription_contract_details",
         "address_json, city_name, window_start, window_end, payment_method, "
         "transfer_account_json, purchase_fingerprint, paused_from, shift_days, "
         "cancel_effective_date, credit_halalas, invoice_id, invoice_url, "
         "invoice_token_hash, payment_mode"),
        ("subscription_delivery_details", "skip_reason, credit_halalas"),
        ("subscription_customer_tokens", "token_hash, created, revoked_at"),
        ("subscription_stock_holds", "delivery_id, quantity, state"),
    ):
        target = prefix + quote_identifier(table)
        statements.append(f"GRANT UPDATE ({columns}) ON TABLE {target} TO {role}")
    return tuple(statements)
