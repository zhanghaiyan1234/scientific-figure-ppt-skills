---
name: graphical-abstract
description: Generate or locally edit evidence-bounded graphical abstracts that communicate one research contribution through source-correct inputs, methods, mechanisms, findings and conclusions. Use for a graphical_abstract work order or concise journal visual summary. Do not use for full statistical charting, general flow diagrams only, dense biological pathways or PPT production.
---

# Graphical abstract

Distil a primary study into one legible **editable scientific visual summary**,
not a collage of generic icons or a text poster. The abstract is successful only
if its **central claim is genuinely derived** from the material (every science
object has a source quote) and it is **complete enough to convey the study**
(problem/input, essential method or mechanism, finding, and bounded conclusion,
with real directionality and qualifiers). Do not draw from memory or from a
cover-style thumbnail alone.

## Budget and read-once discipline

Limits: 64 model requests, 900 s, 16,384 tokens per response. Read the actual
article text **once and completely**; do not re-read a PDF or reference for
every case. The IR schema below is self-contained; `references/*.md` are
optional deep dives. Run one render and one validation per case; fix issues by
editing the IR/patch, not by blind re-runs.

## IR quick reference (self-contained)

Write `abstract.json` directly. `entities` (alias `nodes`), `groups` (alias
`compartments`) and `edges` (alias `relations`) are accepted. Each scientific
element needs a `source` key naming an entry in `sources`; layout-only choices
are marked `layout_only` and must not change scientific implication.

```json
{
  "schema": "figurekit.ir.v2",
  "title": "One-sentence take-home claim",
  "canvas": {"width_px": 1100, "height_px": 720, "auto_size": true,
             "font_family": "Arial, Helvetica, sans-serif", "padding": 48},
  "sources": {"paper": {"path": "material.pdf", "sha256": "hash",
              "page": 7, "figure": "Figure 3", "quote": "verbatim evidence"}},
  "entities": [
    {"id": "system", "label": "Exact experimental system", "shape": "rounded", "source": "paper"},
    {"id": "method", "label": "Exact essential method", "shape": "rect", "source": "paper"},
    {"id": "finding", "label": "Source-qualified finding", "shape": "rounded", "source": "paper"},
    {"id": "conclusion", "label": "Bounded conclusion", "shape": "rounded", "source": "paper"}
  ],
  "groups": [],
  "edges": [
    {"id": "r1", "from": "method", "to": "finding", "kind": "sequence", "route": "orthogonal", "source": "paper"}
  ],
  "legend": "auto",
  "notes": [],
  "uncertainty": []
}
```

Shapes: `rect`/`rectangle`, `rounded`, `ellipse`/`circle`, `diamond`, `hexagon`,
`membrane`. Relation kinds: `activation`, `inhibition`, `binding`,
`modification`, `transport`, `containment`, `flow`, `sequence`. Use
`sequence`/`flow` for method direction and correct regulation semantics only
when a mechanism is included. Route: `straight`, `orthogonal`, `curved`. Omit
`x`/`y` to allow automatic layout. Use one left-to-right or clearly numbered
reading path.

## Claim-bound complete extraction (do not skip)

1. State the single take-home message internally, then verify the source
   demonstrates it. If the source does not show causality, significance or a
   magnitude, the abstract must not depict them.

2. Run the inventory once and read the **actual article text page by page**:

   ```bash
   S=/skills/weekly-skill/scripts
   python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
   ```

   Read the central methods/results/captions and limitations, and inspect the
   decisive original figures. Prefer primary research over a secondary
   `figure03` for biology or quantitative meaning.

3. Write `coverage.json` — an exhaustive claim ledger. For each candidate
   element record a page/line and verbatim quote, plus whether it is necessary
   to understand the abstract. Include: the experimental system and entity
   states; the essential operation/mechanism; the main finding with
   directionality and outcome qualifiers; the bounded conclusion; every number,
   unit, group comparison, caption and sub-figure label you intend to show.

4. Build `abstract.json` only from the ledger. Reject any ledger entry missing
   from the IR and any IR element missing from the ledger. Verify each direction
   and qualifier before rendering — an invented arrow, upward trend, bar, p-value,
   sample count or environmental icon is a scientific error, not a style choice.

5. Coverage audit: confirm the four required beats (system → operation/mechanism
   → finding → conclusion) are all present and source-backed, and that every
   drawn element traces to the ledger. Use a real plotted subset only when
   adequate source values, axes, labels and mapping exist; otherwise draw the
   source-supported qualitative outcome and state its uncertainty.

## Build or locally edit

```bash
python3 "$S/figurekit.py" create --ir abstract.json --out abstract.svg \
  --resolved abstract.resolved.json --audit abstract.audit.json \
  --png abstract.png --pdf abstract.pdf --dpi 300
python3 "$S/validatekit.py" --ir abstract.json --svg abstract.svg \
  --audit abstract.audit.json --png abstract.png --pdf abstract.pdf \
  --out validation.json
```

For an existing SVG run `figurekit.py inspect` first, then apply the narrowest
patch (`set_text`, `set_style`, `move`, `update_edge`, `remove` with explicit
`cascade`, `add_entity`/`add_edge`/`add_note`/`add_svg`), each with a source and
reason. Preserve unaffected labels, edge semantics and qualifiers. Validate the
**edited** resolved IR against the edited SVG:

```bash
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out abstract_edited.svg --resolved abstract_edited.resolved.json \
  --audit edit.audit.json --png abstract_edited.png --pdf abstract_edited.pdf
python3 "$S/validatekit.py" --ir abstract_edited.resolved.json \
  --svg abstract_edited.svg --audit edit.audit.json \
  --png abstract_edited.png --pdf abstract_edited.pdf --out validation.json
```

Operate under `/app/work/<case_id>/`. Use a restrained palette and readable
minimum text size; any custom `add_svg` geometry must be source-supported with a
unique ID.

## Fidelity and visual self-audit before release

Resolve every validation error, then re-check completeness against
`coverage.json`. Open the real PNG/PDF at full size **and** at the intended
thumbnail/abstract size: confirm the primary claim and reading path, no cut
labels or text rotation, direction/colour legend consistency, whitespace
balance, glyph rendering, and that no critical qualifier was hidden for
cleanliness. Remove ornament only when it removes no evidence or required
content. Record genuine aesthetic refinements in change records.

## Deliver

Copy the final editable SVG, PNG, PDF, IR, `coverage.json`, audits, validation
and visual-review note to `/app/output/`. Write `summary.json` with true sources,
uncertainty, limitations, change records, intended aspect/preview backend and
what remains unverified. Then:

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

A visually plausible graphic whose source claim was not checked is not a
successful graphical abstract. Keep partial status and honest remaining work
when source or render constraints prevent faithful completion.
