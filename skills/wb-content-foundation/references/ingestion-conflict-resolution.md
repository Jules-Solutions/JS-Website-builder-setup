# Phase 6.5 — Artifact ingestion + conflict resolution reference

> Loaded when running phase 6.5. The 8-step flow in detail, the extractor matrix, reading a site or a screenshot, conflict-resolution patterns, the ingest-decision-log schema, and the canonical mom's-pattern walkthrough. Source of truth: `${CLAUDE_PLUGIN_ROOT}/phase-contracts/06.5-artifact-ingestion.md` + `DESIGN-ingestion-and-extraction.md` + `DESIGN-handoff-protocol.md`. Decisions: 15, 16, 24, 36.

## Why 6.5 is re-runnable

The website-builder picks users up wherever they are. 5 entry modes (greenfield / has-existing-site / has-ai-output / has-Framer-attempt / has-Figma-file). Modes 2-5 trigger 6.5 at session start. **But 6.5 is also re-runnable at ANY lifecycle point** — that is what makes the agent a long-term collaborator instead of a restart-or-lose tool.

`current_phase` is NOT advanced to 6.5 as a linear step. The agent records the *return phase* (where the project was when 6.5 fired) and resumes there. `next_phase: 7` is the entry-time route only (after onboarding-time artifact ingestion). There is no skip-authorization — 6.5 is re-runnable, not skippable; no artifact → it never fires.

## The 8-step flow

1. **Identify artifact type + select extractor** (matrix below).
2. **Run extractor; capture raw output.** Preserve the original in `inbox/` before normalization (provenance). design-language skill → `DESIGN.md`, board and measurements; AI-output parser → AST + strings + classes; Figma plugin → JSON; Playwright → DOM walk + per-section screenshots.
3. **Normalize into the 5 content layers:**
   - Layer 1 design tokens → `brand.yaml`
   - Layer 2 page structure → `sitemap.yaml`; section/component shapes → `components.yaml`
   - Layer 3 microcopy → `content/strings/{lang}.json`
   - Layer 4 page prose → `content/pages/{slug}.md`
   - Layer 5 iteration history → `briefs/{component}-{ts}.json`
4. **Detect conflicts** vs existing state — token / component / string / page.
5. **Surface every conflict** via `AskUserQuestion` (keep-current / use-incoming / merge) + per-option cost.
6. **Apply** non-conflicting changes + user-resolved conflicts.
7. **Re-run cross-layer validation** (same checks as the session-start hook: all YAML/JSON/MD parses, frontmatter conforms, `{strings.x.y.z}` refs resolve, sitemap pages exist in `content/pages/`, sections exist in `components.yaml`, token refs resolve).
8. **Determine next phase** — record `return_phase`; resume there. New content surfacing gaps → route to the relevant phase. Entry-time route → advance to phase 7.

## Extractor matrix

The design-language skill (decision 92), the AI-output parser and the JSON-handoff ingestor carry the MVP; divmagic + Figma-plugin + Peel/Codia are expansion paths.

| Artifact | Extractor | Notes |
|---|---|---|
| URL / deployed site | **design-language skill** + Playwright walk for pages and content | Reads the live pages in a real browser; no outside service |
| HTML / React / Vue / Svelte code | **AI-output parser** | Built-in; `has-ai-output` mode + phase-18 JSON-handoff round-trip (Flow B) |
| Live auth-walled / dynamic site | **Playwright walker** (`mcp__playwright__*`) | User supplies auth; walks authenticated state |
| Screenshot | **design-language skill** | Colours measured, the rest seen and marked so |
| JSON-handoff-protocol output | **AI-output parser** via the handoff ingestion contract | The Flow-B side of DESIGN-handoff-protocol.md |
| Figma file | Figma design-to-json plugin *(expansion; MVP fallback = an exported picture)* | `has-Figma-file` mode |
| Element-precision extract | divmagic API *(expansion beyond MVP)* | `keys.yaml` API key if user has one |

### Reading a site or a screenshot

The design-language skill (`${CLAUDE_PLUGIN_ROOT}/skills/design-language/SKILL.md`) carries the steps. What matters for this phase:

- Three to five pages of different kinds, not only the home page.
- The folder with the measurements goes to `inbox/existing-site/` as the raw record; `DESIGN.md` and the board go to `outputs/`.
- Every statement in `DESIGN.md` is marked: measured, seen, or interpreted. Only measured values become token drafts without a question.
- Its questions for the owner (what is forbidden, error and success colours, which oddities are on purpose) are asked together with the conflicts below.
- **The script ends with 2:** the site refuses automated visits, needs a sign-in, or the machine has no browser. Say which, and ask for screenshots or offer to install what is missing. Never fill the gap with guesses.
- **The user brings a `DESIGN.md` from another tool,** such as Google Stitch: treat it as an artifact to ingest (normalization: `${CLAUDE_PLUGIN_ROOT}/extraction/stitch.md` § "Output schema"), and check it against the live site with `compare.py`.

## Conflict-resolution patterns (decision 36 — halt + force user decision)

No silent overwrite (even "obviously better"). No silent merge. No partial ingestion reported as complete. No state mutation without a decision log. No phase advancement masked as ingestion. Always surface the *cost* of each option.

**Token conflict:** incoming `oklch(58% 0.16 240)` vs existing `oklch(60% 0.18 245)`, phase 17 complete + 4 components built against existing. Surface: *"(a) keep existing — the 4 components stay valid, incoming remapped to your token [recommended]; (b) accept incoming — phase-17 review re-runs + 4 components need token-ref re-check; (c) blend to intermediate with explicit reasoning. Which?"*

**Component conflict:** incoming `Hero {title, subtitle, cta_text, cta_href}` vs existing `Hero {headline, body, cta}`. Surface: *"(a) keep existing — incoming Hero re-mapped to your prop names; (b) accept incoming — existing Hero code at [path] needs prop renames; (c) per-prop audit and decide each. Which?"*

**String conflict:** incoming `cta.subscribe = "Sign up free"` vs existing `"Get the newsletter"`. Surface: keep existing / use incoming / update everywhere.

**Page conflict (recency-aware):** *"yours has 412 chars edited 12 min ago; incoming has 1,847 chars. (a) keep yours; (b) replace; (c) merge — I'll show both side-by-side, pick per-section; (d) save incoming as `about-v2.md`, decide later."* Recently-edited content gets extra framing weight (surface "you just edited this 12 minutes ago", don't bury it).

**Partial / incomplete artifact:** *"The code renders `<PricingCard />` three times but there's no `PricingCard` definition in the paste. (a) paste the missing component; (b) I infer its shape from usage, you confirm; (c) ingest the rest, log `PricingCard` as a known gap before phase 19."* Never report success on a partial ingestion.

**Stack mismatch / language mismatch / brand drift / hidden dependencies** — each surfaces as a *question of intent* with cost-laden options; hidden deps are surfaced per `tool-dependency-discipline.md` (verify real packages, never blind-install).

## Ingest decision log (always produced — even zero-conflict runs)

`.website-builder/decisions/ingest-{timestamp}.md`. Frontmatter: `type: decision`, `subtype: ingest`, `ingest_id`, `phase: "6.5"`, `fired_from` (return phase or `session-start`), `return_phase`, `entry_mode_at_session`, `artifact: {type, source, extractor}`, `conflicts_detected`, `conflicts_resolved: [{locus, incoming, existing, resolution, reasoning}]`, `files_modified`, `validation`. Body: full narrative — what the artifact was, what was extracted, what conflicted, how each conflict resolved, what changed, where the project resumes. This audit trail is what makes re-runnability safe + reversible.

## Mom's canonical pattern (the load-bearing use case)

1. Mom is at phase 18 (component build) — project mid-flight.
2. New idea for a Testimonials section; she generates it in ChatGPT (or her freelancer drafts it).
3. She pastes the output back.
4. 6.5 fires: AI-output parser extracts the Testimonials component shape + placeholder copy + inline tokens.
5. Conflict detected (ChatGPT output used its own blue; project primary is locked orange).
6. Surface the token conflict (keep existing orange, remap the incoming).
7. Integrate: new `Testimonials` → `components.yaml`; section → the relevant `content/pages/{slug}.md`; copy → `content/strings/{lang}.json`.
8. Log `decisions/ingest-{ts}.md` with `return_phase: 18`.
9. Resume phase 18 with the new component available. **No prior work lost. The project did not restart.**

Same flow for a human freelancer's HTML delivery (the JSON-handoff brief format is portable per DESIGN-handoff-protocol.md — JSON + markdown a freelancer can read).

## What does NOT go through 6.5

Direct edits are not ingestion: "add a Pricing page" (agent writes `content/pages/pricing.md` + updates `sitemap.yaml` inline); editing `brand.yaml` to change a color; `wb update content/pages/about.md`. 6.5 is specifically for ingesting *external artifacts* generated outside the agent's direct authorship.
