# Spec: LocalFlow landing page

Status: in progress · Branch: `landing` (from `project-setup`) · Date: 2026-12-06
Read first: design/brief.md (job, journeys, constraints), design/DESIGN.md, design/tokens.css
(the "Landing page only" block), design/hero-directions.html (direction A, chosen).

## Problem
The resume links LocalFlow's GitHub repo. A recruiter gets a README, not proof. The page
must persuade in ~10 s and show dictation working.

## Decisions
- **Hero: direction A, "In your app".** Headline and value prop left; right, an email draft
  where the demo runs: Right Ctrl key goes white, the pill records (red dot, waveform),
  the spoken words fill in muted (fillers included), three dots, then the cleaned
  sentence lands in the draft. Plays once when visible, then stops; "Play again" replays.
- **Demo is animated real UI, not a clip.** No video, so nothing heavy to lazy-load. If a
  recorded clip is added later: it loads on click, its poster has `loading="lazy"`.
- **One CTA:** "Get it on GitHub" (no installer release exists).
- **Home:** `site/` — static `index.html`, no build step. `design/tokens.css` is inlined in
  its `<style id="tokens">` block (no render-blocking request); a pytest test fails if they
  differ. Vercel project root = `site`.
- **No third-party requests, no web fonts, no analytics** (the promise is "nothing leaves").
- Below the hero: proof numbers (stats-corner style), what it does (one card, divided
  rows, not an icon grid), a real Settings screenshot (lazy), how it was built (link to
  README), footer. Section entrances do not animate.

## Done when
- First viewport (1280×800 and 390×844): headline, value prop, demo, CTA all visible.
- Every value from a token; visible focus; reduced motion shows the end state; AA contrast;
  LCP < 2.5 s (text LCP, ~0 blocking requests beyond tokens.css).
- unslop and checklist-design run, findings fixed or noted.

## Deploy (owner, when ready)
`vercel --cwd site` (first run links a new project), then `vercel --cwd site --prod`.
Or import the repo in Vercel with Root Directory `site`, framework "Other".

## Progress
- [x] Brief, landing tokens, two hero directions (A picked)
- [x] Slice 1: `site/` page: hero with demo, proof, what it does, screenshot, footer; token-sync test
- [x] Slice 2: unslop review applied
- [x] Slice 3: checklist-design review applied; self-check (focus, motion, mobile, AA, LCP)
- [x] Slice 4: desktop and mobile screenshots verified; deploy step named

## Review notes (2026-12-06)
- checklist-design (Website › Landing page): added "Run it" (objections: Windows only,
  650 MB one-time download, no GPU needed) and a repeated CTA. Social proof stays as
  measured numbers; there are no users or reviews to cite.
- unslop: light polish only (trailing periods, section title, tabular figures).
- Kept on purpose: the pill animates `width` (one 40 px element, once, as in the app).
- Self-check: LCP 0.9 s (h1) at 1280×800 and at 390×844 with slow 4G + 4× CPU; no
  horizontal overflow at 390; reduced motion shows the end state; focus ring is white
  2 px on every link and button; text roles pass AA (muted 6:1 on surface).
- Follow-up: docs/screenshots/settings-*.png predate Graphite Capsule (blue switches,
  side-tab selection). Retake them, then swap site/img/settings-general.png.

## Deployed (2026-12-06)
Live: https://localflow-sigma.vercel.app (Vercel project adarsh1313s-projects/localflow,
linked from `site/`; redeploy with `vercel deploy --prod --cwd site`). CLI deploy, not
Git-connected: pushing the branch does not redeploy.
Live LCP (h1): 0.5 s desktop; 1.4–2.9 s on emulated slow 4G + 4× CPU, the 2.9 s on a cold
first load. Then tokens.css was inlined: cold-load LCP (fresh profile, 5 runs) 1.95–2.33 s
on slow 4G + 4× CPU at 390×844; 1.4 s cold desktop unthrottled.
