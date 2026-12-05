---
name: bio-mechanism-pathway
description: Build or edit evidence-grounded biological mechanism and pathway diagrams with correct activation, inhibition, binding, modification, transport, compartment and feedback semantics. Use for a biological_mechanism_pathway work order or molecular/cellular mechanism edit. Do not use for generic procedures, measured stat plots, a pictorial abstract or presentation assembly.
---

# Biological mechanism pathway

Create an **editable, scientifically justified mechanism map** from primary
research evidence. Mechanism semantics take precedence over icons, reference-
figure decoration or memorized biology. Success requires **completeness** (every
molecular identity, state, compartment, interaction and direction in the source
appears) and **genuine derivation** (every element has a primary-source quote).
Do not draw from memory or from a secondary `figure03` alone.

## Budget and read-once discipline

Limits: 64 model requests, 900 s, 16,384 tokens per response. Read the primary
article **once and completely**; do not re-read it or the references for every
case. The IR schema below is self-contained; `references/*.md` are optional deep
dives. Run one render and one validation per case; fix biology or geometry by
editing the IR/patch, not by blind re-runs.

## IR quick reference (self-contained)

Write `figure.json` directly. `entities` (alias `nodes`), `groups` (alias
`compartments`) and `edges` (alias `relations`) are accepted. Every scientific
element needs a `source` key naming an entry in `sources`; layout-only choices
are `layout_only` and must not add biological evidence.

```json
{
  "schema": "figurekit.ir.v2",
  "title": "Requested mechanism",
  "canvas": {"width_px": 1100, "height_px": 720, "auto_size": true,
             "font_family": "Arial, Helvetica, sans-serif", "padding": 48},
  "sources": {"paper": {"path": "material.pdf", "sha256": "hash",
              "page": 7, "figure": "Figure 3", "quote": "verbatim evidence"}},
  "entities": [
    {"id": "kinase", "label": "Exact kinase (state)", "group": "cytosol", "source": "paper"},
    {"id": "target_P", "label": "Phosphorylated target", "group": "cytosol", "source": "paper"},
    {"id": "phenotype", "label": "Downstream phenotype", "group": "nucleus", "source": "paper"}
  ],
  "groups": [
    {"id": "cytosol", "label": "Cytosol", "kind": "compartment", "source": "paper"},
    {"id": "nucleus", "label": "Nucleus", "kind": "membrane", "source": "paper"}
  ],
  "edges": [
    {"id": "r1", "from": "kinase", "to": "target_P", "kind": "modification",
     "route": "orthogonal", "source": "paper"},
    {"id": "r2", "from": "target_P", "to": "phenotype", "kind": "activation",
     "route": "orthogonal", "source": "paper"}
  ],
  "legend": "auto",
  "notes": [],
  "uncertainty": []
}
```

Shapes: `rect`/`rectangle`, `rounded`, `ellipse`/`circle`, `diamond`, `hexagon`,
`membrane`. Relation kinds: `activation` (directed arrow), `inhibition` (T-bar),
`binding` (normally undirected), `modification` (dashed arrow), `transport`
(origin→destination), `containment`, `flow`, `sequence`. Route: `straight`,
`orthogonal`, `curved`; use `source_port`/`target_port` or explicit coordinates
when routing or collision avoidance requires it. Omit `x`/`y` to allow automatic
layout. Compartment containment is real membership, never a generic association.

## Complete extraction (do not skip)

1. Run the inventory once and read the **primary article text page by page**:

   ```bash
   S=/skills/weekly-skill/scripts
   python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
   ```

   Read the paper's mechanism results, primary figures/captions and relevant
   supplementary pages. Match organism/system, compartment, molecular names and
   experimental state to the primary material, not to general knowledge.

2. Write `coverage.json` — an exhaustive mechanism ledger, each row with page
   and verbatim quote. List **every**:
   - molecular identity with its exact state (unmodified, phosphorylated, bound
     complex, translocated pool, downstream phenotype) and localization;
   - interaction with direction and kind (who acts on whom);
   - compartment/group and its membership;
   - feedback/cycle and any condition under which regulation differs.

3. Build `figure.json` only from the ledger. Reject any IR element without a
   ledger entry and any ledger entry missing from the IR. Preserve gene/protein
   identifiers, capitalization, P marks and transcript/protein qualifiers
   exactly; do not interchange molecular states.

4. Coverage audit before rendering: confirm every ledger molecule/state,
   interaction, direction and compartment appears in the IR with a `source`, and
   every IR element traces to the ledger. Do not infer activation from
   colocalization, causality from correlation, transport from a two-compartment
   picture, or specificity from unspecified background knowledge.

## Construct and render

```bash
python3 "$S/figurekit.py" create --ir figure.json --out mechanism.svg \
  --resolved mechanism.resolved.json --audit mechanism.audit.json \
  --png mechanism.png --pdf mechanism.pdf --dpi 300
python3 "$S/validatekit.py" --ir figure.json --svg mechanism.svg \
  --audit mechanism.audit.json --png mechanism.png --pdf mechanism.pdf \
  --out validation.json
```

For a supplied editable SVG run `figurekit.py inspect` first, then apply the
narrowest patch (`set_text`, `set_style`, `move`, `update_edge`, `remove` with
explicit `cascade`, `add_entity`/`add_edge`/`add_group`/`add_note`/`add_svg`),
each with a source and reason. Preserve unrelated objects, identifiers, source
layers and paths. Validate the **edited** resolved IR against the edited SVG:

```bash
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out edited.svg --resolved edited.resolved.json --audit edit.audit.json \
  --png edited.png --pdf edited.pdf
python3 "$S/validatekit.py" --ir edited.resolved.json --svg edited.svg \
  --audit edit.audit.json --png edited.png --pdf edited.pdf \
  --out edited.validation.json
```

Use `sequence`/`flow`/`containment` by meaning, `binding` only for genuine
association. Feedback/cycles are allowed when directly supported; use separate
paths or condition annotations rather than collapsing contradictory statements
into one arrow.

## Fidelity and visual self-audit before release

Resolve every validation error, then re-check completeness against
`coverage.json`. Open the real PNG/PDF and compare each relationship, state,
localization and direction to primary evidence; fix collisions via ports/routing
rather than by changing biology. Verify parallel regulation is not merged into
one route, compartments do not overlap accidentally, membrane crossing remains
transport, feedback is visible, modification dashes/glyphs survive export, and
no legend swatch contradicts the canvas. Check CJK/Greek/sub/superscript glyphs
and minimum text size.

## Deliver

Copy the final SVG, PNG, PDF, resolved IR, `coverage.json`, edit audit,
validation and visual review to `/app/output/`. In `summary.json` include
sources, source role, uncertainty, limitations, change records and real export
backends; be explicit about identity/source mismatches not silently corrected.
Then:

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

Unsupported biology or failed visual checking means partial with a specific
limitation, not a plausible diagram assembled from memory.
