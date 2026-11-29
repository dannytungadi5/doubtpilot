# DoubtPilot brand (direction A: boarding pass and ink stamp)

**Idea.** The agent files the routine and stamps HOLD on the rest. The look is a paper boarding pass with rubber stamps: cream paper, blue-black ink, one stamp orange.

## Logo files (`docs/brand/`)

| File | Use |
|---|---|
| `logo-horizontal.svg` | cream lockup: README header, light slides |
| `logo-horizontal-dark.svg` | ink lockup: dark backgrounds, video title card |
| `logo-mark.svg` | cream tile, orange stamp |
| `logo-mark-ink.svg` | ink tile, orange ring, cream plane (app icon) |
| `logo-mono-dark.svg` | one colour, transparent, for print |
| `favicon.svg`, `favicon.ico` (16+32), `favicon-32.png` | browser tab |
| `apple-touch-icon.png` (180), `icon-192.png`, `icon-512.png` | home-screen and app icons |
| `og-image.png` (1200x630) | link preview |

The mark is a double ring (thin outer, thick inner) with a paper plane inside, drawn as a rubber stamp. The lockup letters are outlines, so no font is needed.

## Colour

| Name | Hex | Use |
|---|---|---|
| Paper | `#f2ead8` | background |
| Card | `#fbf6e8` | tickets and forms |
| Ink | `#121a33` | text, borders, shadows |
| Stamp | `#e2461b` | brand, HOLD, primary button |
| Cleared | `#1e6b4a` | FILED, passed |
| Muted | `#625f55` | labels |

## Type (all embedded in the page, SIL Open Font License)

- Display: Noto Sans Display Extra Condensed Black, all caps.
- Body: Noto Serif.
- Labels and data: Noto Sans Mono, typewriter caps with wide spacing.

## Voice

Calm and plain, like a checklist read aloud, and willing to say "I am not sure". That is the whole brand: the agent raises its hand when it doubts. Say what it did and what it did not do. Give the real numbers, first run first.
Say: "Held for a human." "I am not sure." "Cannot move money."
Do not say: "AI-powered fraud shield!" "100% accurate." "Military-grade."

## Tagline

**The only AI that raises its hand when it doubts.**

Supporting headline: Files the routine. Holds the rest.

## Landing page

`site/index.html` is one static file (fonts and styles inlined; the logo and icon files sit in `site/brand/`). No build, no network, no tracker. Motion respects `prefers-reduced-motion`.
