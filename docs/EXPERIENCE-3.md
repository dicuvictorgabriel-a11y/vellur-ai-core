# NOVA Experience 3.0 — presentation layer reconstruction (2026-11-29)

> **2026-12-03 (owner decision):** Home/Mission Control, Projects, Music and the "everything" sheet were removed. NOVA
> keeps Service Desk, Chat and 3D Studio plus Settings; see `AGENTS.md` (Reformation → Navigation). The rest of this
> page is the historical record of Experience 3.0.

Visual references: the two approved "Material Depth" mockups (lavender/pearl Mission Control with Theme Studio) and
the rejected phone screenshot of 2.0. Screenshots of the result: `docs/experience-3/` (`compare-*` = before | after).

## What changed (implemented)

**Shell** (`components/AppShell.tsx`, `styles/shell.css`) — Carbon Header/SideNav replaced by a floating material rail
(groups Workspace / Create / System, running-task badge, live System pill, collapsible; cookie `nova_rail`), a top bar
inside the workspace (search pill → command palette, Theme Studio, pearl account) and, on phones, a floating tab bar
(Home · Chat · **+** · Agent · More) with a "start something new" sheet and an "everything" sheet. One navigation
system per form factor. Tablet: icon rail.

**Design system** (`styles/nova.css`) — semantic tokens (`--n-*`) over the theme's Carbon tokens; surface ROLES
`.n-rail`, `.n-panel`, `.n-tile` (+ `.is-feature`), `.n-control`, `.n-quiet`; own primitives `n-btn`, `n-chip`,
`n-dot`, `n-seg`, `n-row`, `n-tabs`, `n-progress`, `n-sheet`; and a global restyle of Carbon controls (buttons, fields,
combobox menus, notifications, tags, tables, modals, sliders) so every remaining screen inherits the language.

**Materials** (`material.tsx`) — Aluminium, Glass (default), Frosted, Graphite, Ceramic, Resin, Flat. Each material is
a recipe per role, not a texture on cards: aluminium = broad satin reflection + luminance (brushing is a near-invisible
procedural grain), glass = translucent layers over a static ambient light field, graphite = deep tonal sheen, ceramic =
matte quiet surfaces, resin = accent-tinted clear with lit edges. Knobs: intensity, transparency, edge light, texture.
**Custom accent** (presets Lavender Pearl, Acid Lime, Electric Coral, Ice Cyan, Amber, or any colour) overrides the
palette's accent including Carbon's interactive tokens; readable ink is computed. Recipe
`<material>:<i>:<t>:<e>:<x>[:<hex>]` in cookie `nova_material` + validated setting `ui_material`.

**Mission Control** (`views/HomeView.tsx`) — header, four instrument tiles (feature tile in the hero material), NOVA
composer (pearl, readiness from the real agent state, "Ask" → new conversation, "Delegate to agent" → new task with the
text carried over), **Needs you**, Continue (recent conversations, tasks, projects), real month spend bars
(`costs.by_day`), recent activity (`timeline`).

**Attention** (`attention.ts`) — running (never dismissable) → ready to review → failures of the last 72 h → history
(older or acknowledged, collapsed). Human summaries ("ran out of memory", "workspace unreachable"…), raw error behind a
details button. Dismiss is persisted in the validated setting `ui_attention_ack` (task ids).

**Agent** (`views/AgentView.tsx`, `views/agent/parts.tsx`)
- List: filter Running / To review / Failed, search, human failure reasons.
- New task: prompt first; searchable repository combobox (projects + GitHub list + owner/name, explicit "empty
  workspace"), default = most recently used repository (else NOVA itself); model roles with live availability;
  branch/limits under "advanced"; text and repository can arrive from Mission Control, Chat or a project.
- **Unified task workspace**: lifecycle strip (run state + delivery stages; unconfirmed = unknown), tabs Overview ·
  Activity · Changes · Preview · Delivery, inspector (facts, PR link, Stop), checkpoints, follow-up composer.
  Overview = result/human error/not-done, checks, screenshots, instructions, latest activity. Changes = per-file diff.
  Preview = live preview with desktop/tablet/phone widths + screenshot gallery (lightbox). Delivery = publish (PR /
  push, with the "never installs" explanation) + release status.

**Chat** (`views/ChatView.tsx`) — conversation list grouped by recency (drawer on phones), editorial assistant
messages, user bubbles, copy, edit-and-resend, floating composer with model chip, **Make it a task** (choose the
goal and which messages travel as context → new task).

**Theme Studio** (`views/ThemeStudio.tsx`) — editor (Material · Palette · Customize) + live preview built from the real
primitives; material swatches, accent presets + custom colour, knobs, follow-device day/night, recipe copy/paste, reset.

**Projects** — "New task in this project" (repository carried over) and "Discuss an idea".

## Not changed / limits
- Backend contracts unchanged except two validated settings (`ui_material` accent suffix, `ui_attention_ack`).
- Screens not rebuilt structurally (Models, Costs, GPU, Library, Music, Tools, Release, Activity, Settings, Objectives)
  use the new design language through the global restyle; their layouts are as before.
- CSS bundle is large because Carbon's full stylesheet is still imported (Carbon React components remain in use).
- Verified in the staging preview (Chromium, 1440×900 and 390×844), not on a real iPhone or the live server.
