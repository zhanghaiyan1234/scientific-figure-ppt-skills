---
name: apparatus-technical-route
description: Generate or edit editable experimental apparatus schematics and technical-route/process diagrams from supplied methods and figures, with correctly separated hardware, material, signal and procedure links. Use for an apparatus_and_technical_route work order; do not use for biological pathways, measured data charts, graphical abstracts or slide work.
---

# Apparatus and technical-route diagrams

Produce a clean editable SVG of the **actual experimental chain**: components,
instrumentation, material/sample/optical/signal flows, operations, controls and
outputs as stated in the source. Success requires **completeness** (every named
component, stage, branch, direction and unit in the source appears) and
**genuine derivation** (every element has a source quote). Do not draw generic
laboratory clip-art or insert common-but-absent equipment.

## Budget and read-once discipline

Limits: 64 model requests, 900 s, 16,384 tokens per response. Read the methods
and apparatus figures **once and completely**; do not re-read them or the
references for every case. The IR schema below is self-contained;
`references/*.md` are optional deep dives. Run one render and one validation per
case; fix engineering or geometry by editing the IR/patch, not by blind re-runs.

## IR quick reference (self-contained)

Write `figure.json` directly. `entities` (alias `nodes`), `groups` (alias
`compartments`) and `edges` (alias `relations`) are accepted. Every scientific
element needs a `source` key naming an entry in `sources`; layout-only choices
are `layout_only`.

```json
{
  "schema": "figurekit.ir.v2",
  "title": "Requested apparatus or technical route",
  "canvas": {"width_px": 1100, "height_px": 720, "auto_size": true,
             "font_family": "Arial, Helvetica, sans-serif", "padding": 48},
  "sources": {"methods": {"path": "material.pdf", "sha256": "hash",
              "page": 5, "figure": "Figure 1", "quote": "verbatim evidence"}},
  "entities": [
    {"id": "source", "label": "Exact source/intake", "shape": "rounded", "source": "methods"},
    {"id": "reactor", "label": "Exact treatment component", "group": "rig", "source": "methods"},
    {"id": "detector", "label": "Exact detector", "shape": "rect", "source": "methods"},
    {"id": "analysis", "label": "Exact acquisition/analysis", "shape": "rect", "source": "methods"}
  ],
  "groups": [
    {"id": "rig", "label": "Actual housing/subsystem", "kind": "compartment", "source": "methods"}
  ],
  "edges": [
    {"id": "m1", "from": "source", "to": "reactor", "kind": "flow",
     "route": "orthogonal", "label": "material", "source": "methods"},
    {"id": "s1", "from": "detector", "to": "analysis", "kind": "flow",
     "route": "orthogonal", "label": "signal", "source": "methods"}
  ],
  "legend": "auto",
  "notes": [],
  "uncertainty": []
}
```

Shapes: `rect`/`rectangle`, `rounded`, `ellipse`/`circle`, `diamond`, `hexagon`,
`membrane`. Relation kinds: `flow` (material/signal movement), `sequence`
(procedure order), `containment`, `binding` (genuine association, not generic
wiring), `transport`, `activation`, `inhibition`, `modification`. Use a label or
distinct declared style to separate material, sample, optical and measurement/
signal paths when the source distinguishes them. Route: `straight`,
`orthogonal`, `curved`; define `ports` for hardware connections. Omit `x`/`y`
to allow automatic layout.

## Complete extraction (do not skip)

1. Run the inventory once and read the **primary methods and apparatus figure**
   at full size:

   ```bash
   S=/skills/weekly-skill/scripts
   python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
   ```

   Clarify whether the output is apparatus, process route, comparison or
   composite panels, and record required output names, dimensions, aspect,
   caption, output fields and requested local changes.

2. Write `coverage.json` — two exhaustive lists, each item with doc/page and
   verbatim quote:
   - `hardware`: every component, port, connection, state, housing/subsystem;
   - `route`: every step, input, operation, condition, decision, branch,
     parallel/bypass, control, output and unit.

3. Build `figure.json` only from the ledger. Reject any IR element without a
   ledger entry and any ledger entry missing from the IR. Distinguish direct
   measured quantities from inferred/controlling factors and final endpoint;
   preserve source branch merges — do not omit them for aesthetic simplicity.

4. Coverage audit before rendering: confirm every hardware component and route
   stage appears in the IR with a `source`, and every IR element traces to the
   ledger. Do not invent feedback, automation, safety valves, split ratios,
   calibration, scale or sample repetitions, and do not assume a vertical
   component is the next process step.

## Construct or edit

```bash
python3 "$S/figurekit.py" create --ir figure.json --out apparatus.svg \
  --resolved apparatus.resolved.json --audit apparatus.audit.json \
  --png apparatus.png --pdf apparatus.pdf --dpi 300
python3 "$S/validatekit.py" --ir figure.json --svg apparatus.svg \
  --audit apparatus.audit.json --png apparatus.png --pdf apparatus.pdf \
  --out validation.json
```

For an editable supplied SVG run `figurekit.py inspect` first, then apply the
narrowest patch (`set_text`, `set_style`, `move`, `update_edge`, `remove` with
explicit `cascade`, `add_entity`/`add_edge`/`add_group`/`add_note`/`add_svg`),
each with a source and reason. Preserve IDs and unedited groups. For a
bitmap/PDF diagram record trace/reconstruction limits instead of implying
recovered portability or scale. Validate the **edited** resolved IR:

```bash
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out edited.svg --resolved edited.resolved.json --audit edit.audit.json \
  --png edited.png --pdf edited.pdf
python3 "$S/validatekit.py" --ir edited.resolved.json --svg edited.svg \
  --audit edit.audit.json --png edited.png --pdf edited.pdf \
  --out edited.validation.json
```

Run under `/app/work/<case_id>/`. Custom geometric symbols (sample compartments,
beams, lenses) go through source-inspected `add_svg` with unique IDs, never
arbitrary pictograms.

## Fidelity and visual self-audit before release

Resolve every validation error, then re-check completeness against
`coverage.json`. Open the real PNG/PDF and trace material/sample and measurement
signals one connection at a time; confirm every branch, stage, selector,
instrument name, arrow and panel has a source counterpart. Fix overflow,
crossings, ambiguous taps/ports, accidental containment, unused legends and
oversized empty regions. If geometry is not to scale, do not add a scale bar or
caption implying otherwise; mark unprovided dimensions as "not shown".

## Deliver

Output the SVG, PNG/PDF, resolved IR, `coverage.json`, hardware-route ledger,
audit and validation/visual-review reports to `/app/output/`. Give `summary.json`
actual sources, statistics (none invented), uncertainty, limitations, change
records and checks. Then:

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

Missing configuration or preview failure means a visible limitation and partial
status when necessary; never substitute a stock diagram for a source.
