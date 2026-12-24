# Hermes Design Intelligence V1.0 — implementation report

Date: 2026-12-14
Scope: native Hermes skills/knowledge; no Hermes V5 infrastructure changes.

## HDI-01 — discovery and baseline (PASS)

Reused:
- Native skill roots: `~/.hermes/skills` (categorized), plus profile skill roots.
- Existing `product-engineering-standard` and `creative/visual-design-quality`.
- Native toolsets: browser/Playwright, vision, memory, web, terminal.
- Chromium: `/home/hermes/.hermes/tools/chromium-1254/chrome-linux64/chrome`.
- Lighthouse: available through the existing npx cache.
- Codex and OpenCode CLIs are installed.
- Project registry and Broker/review/delegation controls.
- Memory limits: 2200 chars; skills are the correct home for reusable method.
- Storage observed: 4.3 GB `.hermes`, 242 MB engineering workspace.

Constraints observed:
- `flutter`, `dart`, `adb`, `gradle` are not runnable by the Hermes user on this
  host; the toolkit registry records them as present but cross-UID inaccessible.
- Playwright WebKit was installed but its host libraries are incomplete; Chromium
  is the qualified browser. Do not claim WebKit execution locally.
- `vision_analyze` works and was used on actual Leaf Reef screenshots.

## HDI-02 — external source qualification (PASS)

All sources were inspected read-only; no installer was executed.

| Source | Pin | License | Decision |
|---|---|---|---|
| UI UX Pro Max | `dc798091282c826f85948d65968ac75492e62b9d` | MIT | Reference taxonomy only |
| Awesome DESIGN.md | `f263c872e7ca1d41581cfee762df0017ce9018cc` | MIT | Reference index only |
| Taste Skill | `952435f63acece7d2fcb4b4d3c1786c1c43603e0` | MIT | NOT imported; executable hook/gate |
| Anthropic Agent Skills | `c82f95bc9d46711013adb11f692bcd915f559ce0` | Per-skill; frontend-design Apache-2.0 | Reference only |
| Google Stitch Skills | `953d8f86cb1d19517afc93350e376b56778ee73e` | Apache-2.0 | NOT imported; MCP/API key |
| Vercel Agent Skills | `18e8440f8e9eebe072fe1617bf19af957e942a97` | No repo LICENSE found | Reference only; commercial reuse unverified |
| Superdesign Skill | `f9f05cd988c247dce6c072eaf9ac6b162f2ffc4b` | MIT | NOT imported; external CLI/service |

Security findings:
- Taste Skill’s `hooks: Stop` and `gate.mjs` execution are unsuitable for native
  Hermes and were not imported.
- Stitch requires credentials and an external MCP service.
- Superdesign requires an external canvas/CLI and model providers.
- No credential request, telemetry or auto-install was introduced.

## HDI-03/04/05 — native integration and knowledge (PASS)

Created:
- `creative/design-intelligence/SKILL.md`
- `references/source-registry.md`
- `references/source-audit.md`
- `references/design-principles.md`
- `references/platforms.md`
- `references/review-rubric.md`
- `references/testing.md`
- `references/learning-loop.md`
- `references/project-profiles.md`

Updated:
- `creative/visual-design-quality` metadata and cross-links.
- `product-engineering-standard` now routes visual work to both design skills.
- `~/engineering/design-profiles/` contains a template plus draft contracts for
  MONOPINK, MADAR, MASARI, TYFINO, and Telegram Services Platform.
- Leaf Reef’s repository `DESIGN.md` now records Fresh Minimal+ and anti-patterns.

No third-party skill was copied wholesale. No parallel orchestrator was created.

## Applied source practices

The skills are not merely catalogued. `design-intelligence/references/field-notes.md`
records the specific practices extracted from the approved sources and how they
were applied:

- UI UX Pro Max: visual language selected from audience/product before components;
  compact rule sheet; existing stack retained.
- Taste: rejected generic centered/AI-default composition; one composition idea,
  type/spacing before decoration.
- Awesome DESIGN.md: compact project contract with exact tokens and anti-patterns.
- Anthropic Frontend Design: subject-specific produce/harvest identity; production
  states and responsive behavior, not a static mock.

The executable Taste hook, Stitch MCP, Superdesign CLI and Vercel text were not
imported.

## Visual gate result

Score: 51/64 (3.19/4). Accessibility, RTL and overflow pass; performance is 2/4
because the 95+/LCP target is not met. The visual gate is therefore PASS for the
desktop/mobile visual package, but **not** a performance-target sign-off.

## HDI-06 — visual quality gate (PASS)

`references/review-rubric.md` defines a 16-dimension 0–4 rubric with evidence
requirements, hard blocks for accessibility/RTL/overflow, and a 3/4 average gate.
`references/testing.md` requires real screenshots, Playwright/Lighthouse results
and vision-model critique; source inspection alone is not a visual review.

## HDI-07 — controlled learning (PASS)

`references/learning-loop.md` defines capture, evidence, reuse scope, versioning,
independent review and anti-duplication. Shared lessons cannot overwrite project
contracts automatically.

## HDI-08 — Leaf Reef qualification (PARTIAL)

Actual work:
- Modern 4.1 visual layer: editorial hero, uncropped packshots, responsive 400px
  sources, palette-aware surfaces.
- Attention-first admin home; mobile totals retained after independent review.
- Local font use; removed external Google Fonts import.
- Fresh Minimal+ design contract recorded.

Evidence:
- pytest: 657 passed / 112 skipped.
- Node: 275 passed.
- Chromium catalog: PASS at 320/390/768/1280.
- Chromium coupons/checkout: PASS.
- Lighthouse: performance 87, accessibility 100, best-practices 93, SEO 66;
  LCP 3.7s, CLS 0.013.
- Vision review performed on actual before/after screenshots; it identified
  hero-image scale and crop balance issues, which were corrected in the final
  media sizing.
- Before/after: `~/engineering/research/leafreef-benchmark/modern4/hdi-leaf-before-after.png`.

Limitation:
- The corrected Leaf 4.1 head has not been merged. PR #234 passed CI but its
  earlier head was rejected for two issues that were fixed; three attempts to
  publish the corrected head on new branches returned empty
  `GIT_OPERATION_FAILED` (not an authorization denial). The Broker's publish
  path only pushes new branches and rejects existing branches with
  `REMOTE_BRANCH_CONFLICT`, so the corrected head cannot replace the old PR head
  without a Broker fix or an owner-authorized branch operation. PR #232 remains an older accessibility follow-up. The preview runs
  the corrected working tree, but `main` is still at `1258342`.

## HDI-09 — cross-platform qualification (PARTIAL)

- Web storefront/admin: Chromium PASS at mobile/desktop widths.
- RTL/Arabic: checked in Chromium screenshots and DOM.
- TV, Flutter, Android, iOS: NOT_RUN; the required runtimes are absent or
  inaccessible to this user. Do not claim them.
- Browser simulation is explicitly not real-device qualification.

## HDI-10 — maintenance and rollback (PASS)

- Source pins and decisions live in `references/source-registry.md`.
- Re-audit instructions live in `references/source-audit.md`.
- Rollback: remove `~/.hermes/skills/creative/design-intelligence/` and
  `~/.hermes/skills/creative/visual-design-quality/` (or restore their previous
  skill versions), and remove `~/engineering/design-profiles/` drafts. No database,
  Broker or production data is touched.
- Update procedure: fetch a new commit, audit scripts/hooks/licenses, update the
  pin and changelog, reload the skill, and run a small design-review fixture.

## Resource and cost

- No subscriptions, paid APIs or servers were provisioned.
- No third-party dependency was installed.
- Added text-only skills/references; no runtime services.
- Codex review quota was a temporary external constraint during Leaf delivery;
  no workaround or bypass was attempted.

## Security boundaries

- Project repositories and design contracts remain isolated.
- No production data, payments or customer data were touched.
- No repository installer, hook, credential request or telemetry was imported.
- Leaf Reef authorization is not extended to other repositories.

## Delivery blocker diagnosis

The corrected Leaf branch (`bd4a73a`) passes evidence and local qualification,
but cannot be published:

1. `evidence` returns PASS for every bundle.
2. `publish` on new `feat/*` and `fix/*` branches returns empty
   `BROKER_BLOCKED=GIT_OPERATION_FAILED:` before a PR is created.
3. `publish` on an existing branch cannot be used because Broker's `_publish`
   only calls git when `_remote_branch()` is `None`; otherwise it raises
   `REMOTE_BRANCH_CONFLICT`.
4. This is not an authorization failure (`AUTHORIZATION_*`), not a CI failure
   and not a Gate failure. The write path is the blocker.

Open PRs at the time of this report: #232 (`feat/modern4-a11y2`, older),
#233 (`feat/modern41`, older) and #234 (`feat/modern41b`, older). #233/#234 are
duplicate visual attempts at stale heads; #232 is an older accessibility branch.
They should be closed or superseded only after a working write path exists.

## Functional backlog status

| Area | Status | Evidence/limit |
|---|---|---|
| Homepage copy, images, category style, order/hide | PASS | Existing appearance APIs/tests |
| Full arbitrary homepage composer | PARTIAL | Current model supports three optional sections, not a full block composer |
| Products/categories/options/packages | PASS | Existing browser/API suites |
| Inventory movements and batches | PASS for recorded movements; expiry NOT VERIFIED | Inventory movement tests; expiry UI not exercised here |
| Box builder and components | PASS by existing suite; not re-qualified visually this package | Existing tests |
| Weekly/monthly subscriptions | PASS by existing suite; not re-qualified visually this package | Existing tests |
| Delivery/cities/schedules | PASS | Existing checkout/browser tests |
| Performance 95+/LCP ≤2.5s | FAIL | 87 / 3.7s measured |
| Commercial launch readiness | PARTIAL | Delivery blocker and performance gap remain |

## Remaining gaps

1. Performance 95+ and LCP ≤2.5s are not met; the legacy CSS/catalog render path
   needs a dedicated performance package.
2. TV/Flutter/Android/iOS visual qualification is NOT_RUN.
3. Leaf 4.1 merge is blocked by a Broker git-operation failure after CI success;
   this is an external delivery blocker, not a design or authorization gap.
4. Project profiles for non-Leaf projects are drafts pending owner input.
