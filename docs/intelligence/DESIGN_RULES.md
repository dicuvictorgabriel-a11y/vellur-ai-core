# Design rules (the rules behind `agent/skills/nova-design`)

These rules are the long form of the `nova-design` skill. The skill itself stays short (about 5 KB), because the
agent loads its body into context. Every rule says where it comes from.

## 0. Precedence

1. **The owner's brief.** Named colours, fonts, materials and eras are used, even when a rule below discourages them.
2. **The project's approved `DESIGN.md`** (and its tokens, theme and existing components). A small change must look
   like the rest of the product.
3. **Optional owner design preferences** (Settings → Notes). They apply only where the project has no decision.
4. **The rules below.**

## 1. Product-aware method (only for a new product, a new screen family or a requested redesign)

Name the product category, audience, main job, information density, devices and brand personality. Inferred values
are written down as assumptions. *Sources:* UI/UX Pro Max (reasoning rules by product category); Impeccable
(PRODUCT.md, "register"); Anthropic frontend-design ("commit to a direction").

Then get a starting point from `ui-ux-pro-max/scripts/search.py --design-system` and judge it against the product.
*Evidence:* `evidence/ui-ux-pro-max-bakery.txt` (a bakery got a 3-step funnel and an emerald palette) and
`evidence/ui-ux-pro-max-3d-editor.txt` (a 3D editor got Claymorphism with a landing-page pattern). The database is a
useful vocabulary, but it is not product-aware enough to follow blindly.

Write `PRODUCT.md` and `DESIGN.md` (the google-labs-code/design.md format: YAML tokens, then Overview, Colors,
Typography, Layout, Elevation & Depth, Shapes, Components, Do's and Don'ts).

## 2. Category playbooks

| Category | Rule | Sources |
|---|---|---|
| Creative tool / editor / 3D | The viewport is the product: most of the screen, compact toolbar, contextual inspector, real controls wired to the scene, no hero, no stat cards | Spectrum (Adobe tools), Apple HIG (pro apps), NOVA's own 3D Studio handover |
| Enterprise / admin | Hierarchy and readability first; dense, aligned tables; one primary action per view; visible filters and states; restrained colour | IBM Carbon, Polaris, USWDS |
| Consumer app | One obvious next step, ≥44 px targets, friendly copy, coherent identity | Apple HIG, Material 3 |
| eCommerce | Imagery and price first, trust signals, short path to cart | Polaris, Baymard-style conventions (methodology) |
| Experimental / brand | Original composition, motion and type welcome; readable text; performance; reduced motion | Anthropic frontend-design, Impeccable "brand" register |

## 3. Universal floor (checked on the built result)

| Rule | Measure | Sources |
|---|---|---|
| Hierarchy | One focal point per view; primary vs secondary visibly different | Laws of UX (Von Restorff, Hick), Carbon |
| Type | Few steps (e.g. 12/14/16/20/24/32/48), body ≥16 px on the web, line-height ≈1.5, ≤75 characters per line | Material 3 type scale, Impeccable craft floor, WCAG 1.4.12 |
| Spacing | One 4/8-based scale; proximity groups; a grid | Carbon 2x grid, Material 3, Laws of UX (proximity) |
| Colour | Roles as tokens (background, surface, text, muted, accent, danger, success); text contrast ≥4.5:1, large text and UI parts ≥3:1; never meaning by colour alone | WCAG 2.2 1.4.3, 1.4.11, 1.4.1; Radix colors (roles) |
| States | hover, focus-visible, active, disabled, loading, empty, error, success where they apply | Carbon, React Aria, Polaris |
| Controls | Labelled; icon-only buttons get `aria-label`; keyboard reachable; visible focus | WCAG 2.2 2.1.1, 2.4.7, 4.1.2; React Aria; Radix primitives |
| Phone | 390 px designed, not shrunk; no horizontal scroll; targets ≥44 px | Apple HIG, WCAG 2.2 1.4.10, 2.5.8 |
| Motion | Only with a purpose; respect `prefers-reduced-motion` | WCAG 2.3.3, Material 3 motion |
| Libraries | Mature libraries for hard parts (Three.js, accessible primitives such as Radix/React Aria/shadcn, a charting library); prefer what package.json already has | Anthropic frontend-design, shadcn, NOVA practice |

## 4. Defaults to avoid unless briefed (anti-"AI slop")

These are **tells of a default, not banned styles**. A deliberate direction can use any of them.

- purple–blue gradients and gradient text;
- glass or blur as decoration;
- glowing coloured shadows;
- a coloured side bar on a rounded card;
- cards around everything, or nested cards;
- rounded corners everywhere;
- a badge or icon on every line;
- decorative metrics and fake charts;
- a marketing hero inside a working tool;
- eyebrow labels over headings;
- emoji as icons;
- buttons that do nothing;
- generic copy ("Supercharge your workflow");
- the same look for unrelated products.

*Sources:* Impeccable's detector rules (observed: `side-tab`, `gradient-text`, `dark-glow`, `nested-cards`,
`ai-color-palette`, `overused-font` and `marketing-buzzword` fired on `evidence/impeccable-fixture.html`), Impeccable
craft floor, Anthropic frontend-design ("avoid generic AI aesthetics").

## 5. Verification

The agent checks its own work with `playwright-cli` at 1280×800 and 390×844, looks at the screenshots, runs
`impeccable detect --json <changed files>` and fixes real findings. NOVA then re-runs the browser, accessibility and
design checks on its own (see [DESIGN_INTELLIGENCE.md](DESIGN_INTELLIGENCE.md)).
