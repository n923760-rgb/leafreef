# Security Policy

## Supported versions

The current `main` branch is the only supported version. Older branches and
deployments may not receive security fixes.

## Reporting a vulnerability

Please do **not** open a public issue for security problems.

Use GitHub's private vulnerability reporting feature on this repository:

1. Open the repository's **Security** tab.
2. Select **Report a vulnerability**.
3. Include the affected route or file, reproduction steps, impact, and any
   proof of concept that does not expose real customer data or credentials.

If private reporting is not available in your account's view, contact the
repository owner privately through GitHub and wait for a secure channel.

## Scope

This repository is a development preview. The following are especially
important:

- authentication and session handling for the administration panel;
- CSRF, login throttling and trusted proxy handling;
- payment verification, order totals, stock reservations and coupon rules;
- authorization checks on admin endpoints;
- upload validation and media path handling;
- accidental exposure of environment secrets, databases, SQL exports or customer
  data.

Do not test against production data or live payment accounts. Use synthetic
data and a local or disposable environment.

## Safe harbour

We will not pursue action against researchers who report findings in good
faith, avoid privacy violations and data destruction, and give the owner a
reasonable opportunity to fix the issue before public disclosure.
