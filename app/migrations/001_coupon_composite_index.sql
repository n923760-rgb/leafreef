-- Coupon lookup index for a validated PostgreSQL preview schema.
-- PostgreSQL creates the unqualified index name in the table's schema.
-- The runner checks equivalence and refuses conflicts before executing this DDL.
CREATE INDEX "idx_order_events_event_current"
    ON {schema}."order_events" USING btree ("event_type", "current");
