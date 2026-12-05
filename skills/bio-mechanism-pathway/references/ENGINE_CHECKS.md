# Engine checks and bounded editing behavior

These are local engineering fixes and synthetic regression checks, not claims
of official case-score gains or scientific validation.

## Implemented checks

- `resultkit.py` normalizes string artifact entries before inspecting them,
  rejects summary/case ID mismatches, preserves unlisted summary metadata, and
  writes a result on strict unresolved/invalid-artifact failure. A missing
  contract value is `null` plus an unresolved record; requirement specification
  text is never copied into that value. Strict success therefore requires real
  values, valid artifacts, and `status=success`.
- `figurekit.py` regenerates all lines and metadata for a semantic node text
  edit. Foreign text edits retain the original `<text>` formatting and replace
  old children with explicit tspans for multiline content. Auto legends refresh
  after edits and use the full relation/color/end/start/dash signature.
  `association` is a separate neutral undirected relation, not a binding alias.
- `validatekit.py` permits opposite regulation on the same ordered endpoints
  only with nonempty normalized condition/context alternatives that do not
  overlap. It compares actual node label lines, edge direction/glyph/dash/color,
  and legend direction/glyph/dash with resolved IR.
- IR-only matplotlib fallback is allowed only when visible SVG elements,
  attributes, text, and referenced markers match a fresh canonical IR render.
  Metadata and unreferenced stale marker definitions are ignored. Custom SVG or
  foreign local geometry consequently needs a real SVG renderer; otherwise the
  export report is `incomplete`, no replacement preview is produced, and IR/SVG
  validation fails. Simple generated figures and synchronized semantic edits
  retain fallback support. Chromium screenshots derive viewport size from SVG
  width/height or viewBox rather than fixed 1200x800 dimensions.

## Real SVG renderer for custom geometry

`exportkit.py` now also tries LibreOffice (`--convert-to png|pdf`) before the
IR-only fallback. It rasterises the **actual SVG**, so `add_svg`/foreign custom
geometry (lenses, beams, sample compartments, callouts) appears in real PNG/PDF
previews even when CairoSVG, rsvg-convert, Inkscape, resvg and Chromium are
absent. Verified locally with a synthetic figure containing a custom ellipse:
`ok=True`, `png_backend=libreoffice`, `pdf_backend=libreoffice`, and 5,950 green
pixels from the custom shape in the 901x501 PNG. LibreOffice output is a genuine
render of the editable SVG, not a substitute geometry; font substitution and
final raster resolution may differ from PowerPoint or a browser.

## Limits and honest partial output

The SVG comparison is deliberately conservative: an arbitrary XML/style local
edit that is not represented in IR is preserved in the SVG but cannot use the
IR-only preview fallback. Foreign SVG text/style/move/add_svg editing itself is
still supported. A requested-preview failure makes the figurekit CLI return 2
while leaving the edited SVG and audit available as partial output. Mechanical
checks do not certify visual quality, source interpretation, or scientific truth.

Run the identical dependency-local test in each skill:

```bash
python3 tests/smoke_test.py
```

The test uses only explicit SYNTHETIC data, performs no network operations,
returns nonzero on failure, and places temporary exports and matplotlib caches
in an automatically removed temporary directory. It covers creation, real
PNG/PDF export, validation/audit, multiline editing, auto-legend direction and
dash refresh, distinct/same-condition regulation, neutral association, custom
geometry fallback refusal, strict unresolved result handling, string artifacts,
summary-field preservation, and case mismatch rejection.
