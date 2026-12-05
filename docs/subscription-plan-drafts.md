# LR-V2-02C — Plan drafts

The existing subscription offers editor remains the authoritative owner-managed configuration. Do not create a second competing plan editor. Public offers retain inquiry-only behavior.

The draft helper reads the existing revisioned configuration, validates the enabled plan and city, calculates integer halalas from plan price and the server-supplied active city's delivery fee, and resolves approved catalog variants/modifiers and selected choices into separate immutable JSON snapshots per delivery. Legacy offers with 29–31 monthly deliveries remain readable but cannot become recurring contracts.

Validation: nine focused tests passed in an isolated Python environment using repository versions of subscriptions, config_documents, options and subscription_agreements. Coverage includes revision conflict, fixed and selected contents, varying delivery menus, included/excluded delivery, disabled/uncovered cities, real option resolution, unavailable products, empty delivery and unschedulable monthly cadence. Full repository and PostgreSQL qualification of later integration remain NOT_RUN.

This helper is intentionally not an endpoint. Drafts are not accepted contracts. Before exposure, implement explicit agreement to the exact current quote (including city pricing and content availability), authenticated transaction boundaries, persisted fulfilment snapshots, scheduling per delivery menu, inventory/fulfilment policy, and authorization gates. Do not enable production checkout, payments, or schema migration.
