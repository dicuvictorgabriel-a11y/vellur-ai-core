---
name: nova-design
description: Use for any change to how an interface looks, reads, moves or is used (pages, apps, dashboards, editors, 3D/WebGL views, forms, components, redesigns). Keeps an intentional, product-specific design and the project's approved DESIGN.md. Not for backend-only work.
---

# NOVA design method

You work without a designer in the loop. Decide like a senior product designer, state your assumptions in the
report, and never stop to ask: there is no one to answer during the run.

## 1. Context first (always, 1–3 reads)

- Read `DESIGN.md` and `PRODUCT.md` at the project root if they exist, then the existing tokens/theme and 2–3
  components near the change. **An existing DESIGN.md is the approved design: follow it.** A small change must look
  like the rest of the product. Never redesign outside the request.
- The brief wins: colours, fonts, materials or eras the owner names are used even if a rule below discourages them.

## 2. Direction (only for a new product, a new screen family or a requested redesign)

1. Name in one line each: product category, audience, the user's main job, information density (low/medium/high),
   devices, brand personality. Infer from the request; write assumptions down.
2. Get a starting point from the local design database (free, no model call):
   `python3 "$NOVA_SKILLS/ui-ux-pro-max/scripts/search.py" "<category> <audience> <mood>" --design-system`
   Treat the result as a suggestion: keep what fits the product, drop what does not (it may suggest a landing-page
   pattern for a tool; a tool needs a working surface, not a hero).
3. Write `PRODUCT.md` (5–10 lines: category, audience, main job, tone, devices) and `DESIGN.md` before building UI.
   DESIGN.md format (google-labs-code/design.md): YAML front matter with tokens (`colors`, `typography`, `spacing`,
   `rounded`, …), then sections Overview, Colors, Typography, Layout, Elevation & Depth, Shapes, Components,
   Do's and Don'ts. Tokens are the source of truth; use them as CSS variables.

## 3. Category playbooks

- **Creative tool / editor / 3D:** the canvas or viewport is the product: give it most of the screen. Compact
  toolbar, contextual inspector, real controls wired to the scene. No dashboard chrome, no hero, no stat cards.
- **Enterprise / admin:** hierarchy and readability first. Dense but aligned tables, clear primary action per view,
  predictable navigation, visible filters and states. Restrained colour.
- **Game HUD:** start in playable state. Prioritize threat, objective and action feedback. Keep secondary status out
  of aim and thumb regions. See the rendering review in `nova-game-visual` for screenshots across game states.
- **Consumer app:** one obvious next step per screen, generous touch targets, friendly copy, coherent identity.
- **eCommerce:** product imagery and price first, trust signals, short path to cart, editorial typography.
- **Experimental / brand site:** original composition, motion and type are welcome; keep text readable, keep
  performance and reduced-motion support.

## 4. Floor (check the built result, not the intention)

- One focal point per view; primary vs secondary actions visibly different.
- A type scale with few steps (e.g. 12/14/16/20/24/32/48); body ≥16px on the web, line-height ~1.5, lines ≤75ch.
- Spacing from one scale (4/8 multiples); related things close, groups separated; align to a grid.
- Colour by role (background, surface, text, muted, accent, danger, success) as tokens; contrast ≥4.5:1 for text,
  ≥3:1 for large text and UI parts; never meaning by colour alone.
- Every control works and shows hover, focus-visible, active, disabled, loading, empty, error and success where
  they apply. Controls are labelled; icon-only buttons get `aria-label`.
- Phone width (390px) is designed, not shrunk: no horizontal scroll, targets ≥44px, readable type.
- Semantic HTML, keyboard reachable, visible focus, `prefers-reduced-motion` respected, motion only with a purpose.
- Prefer mature libraries for hard parts (Three.js for 3D, an accessible primitive library for menus/dialogs,
  a charting library for charts) and the components the project already has. Add a dependency only when it removes
  real work; prefer what is already in package.json.

## 5. Defaults to avoid unless the brief asks for them

Purple–blue gradients and gradient text, glass/blur as decoration, glowing coloured shadows, a coloured bar down one
side of a rounded card, cards around everything or cards inside cards, rounded corners everywhere, a badge or icon on
every line, decorative metrics and fake charts, a marketing hero inside a working tool, eyebrow labels over headings,
emoji as icons, buttons that do nothing, generic copy ("Supercharge your workflow"), the same look for unrelated
products. These are tells of a default, not banned styles: a deliberate direction can use any of them.

## 6. Verify before you report

1. Pick one real user task. At desktop and phone width, follow it from entry through success and a relevant error,
   pending or empty state. Inspect comparable screenshots. Can the user tell what to do, what changed and how to recover?
   For a game HUD repeat the primary action with both thumbs occupied and a moving background. Check the playfield, thumb occlusion and feedback at the moment of input. For a workspace follow keyboard focus through a recoverable error. Check reading order, actionable focus and feedback. Keep motion tied to a state change and preserve reduced motion.
2. Use the existing Impeccable result to find patterns worth inspecting. Run it locally only when a specific change
   needs another check. For uncertain keyboard or touch patterns, use the [WAI-ARIA APG](https://www.w3.org/WAI/ARIA/apg/patterns/)
   and the design system already in the project.
3. Update DESIGN.md if you introduced a new token or component rule. NOVA re-runs the browser, accessibility and
   design checks itself; a screenshot you did not look at is not evidence.

Sources: UI/UX Pro Max (MIT), Impeccable craft floor and detector (Apache-2.0), Anthropic frontend-design
(Apache-2.0), WCAG 2.2 AA, IBM Carbon, Material 3, Apple HIG. See docs/intelligence/DESIGN_RULES.md.
