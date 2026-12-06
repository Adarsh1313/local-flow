# LocalFlow landing page: brief

The app's brief and system live in DESIGN.md. This covers only the landing page.

## Problem and who
- **Problem:** good dictation (Wispr Flow) sends your voice to the cloud and charges
  monthly; local models "need" a big GPU.
- **Who:** (1) a recruiter or hiring manager clicking from a resume, ~10 seconds,
  mostly desktop, often on a Mac; (2) a Windows user who dictates and wants it private
  and free. One visit, rarely a return.

## The one job
**Persuade.** The app itself operates (quiet end of the tokens); this page is the loud end:
display type, the signature element (pill and hover bar), one orchestrated motion moment.

## Journeys
1. Recruiter wants to judge the project → sees it work in the first viewport, reads
   three numbers → ends on GitHub (README, code).
2. Windows user wants private dictation → sees the hotkey and the latency → ends on
   GitHub setup steps (`setup.bat`).

## Alternatives and how this differs
- Wispr Flow: cloud, $12–15/month, polished marketing. Here: nothing leaves the laptop, $0.
- Windows Voice Typing (Win+H): free but no cleanup. Here: punctuated, fillers dropped.
- Feel: a real tool shown working, not a marketing site. Proof over adjectives.

## Personality
Quiet, exact, private. Never: hype.

## First viewport (must have)
- Headline, one-line value prop, a real dictation demo, one CTA (GitHub; no installer
  release exists yet).
- Demo = animated real UI: the recording pill (red dot, waveform), then text landing
  in a field, built from tokens. A recorded clip, if added later, loads on interaction
  and its poster lazy-loads.

## Hard constraints
- Graphite Capsule tokens only (design/tokens.css); landing-only additions go in a
  marked block there. Dark only. No web fonts: Segoe on Windows, system sans elsewhere.
- Static, no build step, deploys to Vercel. No analytics, no third-party requests
  (the product promise is "nothing leaves").
- LCP < 2.5 s, WCAG AA, visible focus, prefers-reduced-motion, mobile width.

## Anti-references
Wispr-style gradient hero, "Introducing" chip, three-icon feature grid, fade-up on
every section, "Get started", purple. Everything in DESIGN.md's anti-references.
