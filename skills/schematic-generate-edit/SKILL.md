---
name: schematic-generate-edit
description: Generate or locally edit source-bound scientific process, structure and relationship schematics. Use for an editable_relationship_schematic work order, flow diagram, structural schematic or requested SVG revision with editable vectors, real previews and evidence. Do not use for biological activation/inhibition semantics, plotted data charts, graphical abstracts or PPT assembly.
---

# Scientific schematics — create and edit

Deliver an **editable SVG with selectable text and per-element IDs**, exported as
real PNG/PDF, plus a provenance/change trail. A schematic is only successful if
it is **complete** (every named entity, state, relation, direction, numeric
annotation and group in the source appears) and **genuinely derived** (every
element traces to a source quote). Do not draw from memory or from a caption
thumbnail alone.

## Budget and read-once discipline

Limits: 64 model requests, 900 s, 16,384 tokens per response. Read each source
**once and completely**; do not re-read a reference or PDF for every case. The IR
schema below is self-contained; `references/*.md` are optional deep dives only
when a specific edge case appears. Run at most one render + one validation per
case, and fix problems by editing the IR/patch rather than by re-running blindly.

## IR quick reference (self-contained)

Write `figure.json` directly from the schema below. `entities` (alias `nodes`),
`groups` (alias `compartments`) and `edges` (alias `relations`) are accepted.
Every scientific element needs a `source` key that names an entry in `sources`.

```json
{
  "schema": "figurekit.ir.v2",
  "title": "Requested figure subject",
  "canvas": {"width_px": 1100, "height_px": 720, "auto_size": true,
             "font_family": "Arial, Helvetica, sans-serif", "padding": 48},
  "sources": {"paper": {"path": "material.pdf", "sha256": "hash",
              "page": 7, "figure": "Figure 3", "quote": "verbatim evidence"}},
  "entities": [
    {"id": "input", "label": "Exact input name", "shape": "rounded", "source": "paper"},
    {"id": "enzyme", "label": "Exact enzyme name", "group": "cytosol", "source": "paper"},
    {"id": "output", "label": "Exact output name", "group": "nucleus", "source": "paper"}
  ],
  "groups": [
    {"id": "cytosol", "label": "Cytosol", "kind": "compartment", "source": "paper"},
    {"id": "nucleus", "label": "Nucleus", "kind": "membrane", "source": "paper"}
  ],
  "edges": [
    {"id": "r1", "from": "input", "to": "enzyme", "kind": "flow",
     "route": "orthogonal", "source": "paper"}
  ],
  "legend": "auto",
  "notes": [],
  "uncertainty": []
}
```

Shapes: `rect`/`rectangle`, `rounded`, `ellipse`/`circle`, `diamond`, `hexagon`,
`membrane`. Relation kinds: `activation` (closed arrow), `inhibition` (T-bar),
`binding` (undirected), `modification` (dashed arrow), `transport` (open arrow),
`containment`, `flow`, `sequence`. Route: `straight`, `orthogonal`, `curved`.
Use `source_port`/`target_port` (`left/right/top/bottom`) or explicit
coordinates only when source-salient layout or collision avoidance requires it.
Omit `x`/`y` to allow deterministic automatic layout. `auto_size` may enlarge
the canvas. Containment is a group/nesting, never an arrow; a group is not a
generic visual association.

## Complete extraction (do not skip)

1. Run the inventory once and read the **actual PDF text page by page**:

   ```bash
   S=/skills/weekly-skill/scripts
   python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
   ```

   Inspect the requested subject's primary source text and its decisive
   rendered pages. Prefer primary research over a secondary `figure03` for
   scientific meaning, without silently changing requested styling.

2. Write `coverage.json` — an **exhaustive ledger**, not a summary. List, each
   with a page/line and verbatim quote:

   - every named entity, component, state and process;
   - every relationship together with its direction (who acts on whom);
   - every numeric annotation, value, unit, caption and sub-figure label;
   - every hierarchy/compartment/group the source declares.

3. Build `figure.json` **only from the ledger**. Reject any element that has no
   ledger entry, and reject any ledger entry that does not appear in the IR.

4. Run the coverage audit before rendering: for every ledger entity/relation,
   confirm a matching `entity`/`edge`/`group` exists in `figure.json` with a
   `source`; for every IR element, confirm it is in the ledger. Fix omissions
   now — a missing entity or a guessed arrow is the dominant cause of partial
   credit.

## Create or locally edit

Creation:

```bash
python3 "$S/figurekit.py" create --ir figure.json --out figure.svg \
  --resolved figure.resolved.json --audit figure.audit.json \
  --png figure.png --pdf figure.pdf --dpi 300
python3 "$S/validatekit.py" --ir figure.json --svg figure.svg \
  --audit figure.audit.json --png figure.png --pdf figure.pdf \
  --out validation.json
```

Existing SVG: run `figurekit.py inspect` first, then apply the narrowest patch
(`set_text`, `set_style`, `move`, `update_edge`, `remove` with explicit
`cascade`, `add_entity`/`add_edge`/`add_group`/`add_note`/`add_svg`), each with
a source and reason. Preserve all unintended objects, subject, endpoints and
labels; never conceal a full redraw as a local edit. Validate the **edited**
resolved IR against the edited SVG:

```bash
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out edited.svg --resolved edited.resolved.json --audit edit.audit.json \
  --png edited.png --pdf edited.pdf --dpi 300
python3 "$S/validatekit.py" --ir edited.resolved.json --svg edited.svg \
  --audit edit.audit.json --png edited.png --pdf edited.pdf \
  --out edited.validation.json
```

All paths above live under `/app/work/<case_id>/`. Text stays `<text>`; shapes,
edges, legends and groups keep IDs; PNG/PDF are truthful previews, not
substitutes for source.

## Fidelity and visual self-audit before release

Resolve every validation error, then re-check completeness against `coverage.json`
(not just file existence). Open the actual PNG/PDF and check: all ledger labels
present and legible; correct direction/endpoints; no accidental overlap,
orphaned edge, omitted group or reverse step; legend glyphs match what is drawn;
no element without a source. Do not let a structural pass substitute for
scientific or visual review. For small problems edit the IR/patch — never
text-edit an exported PNG. Record rerender attempts and unused-content decisions.

## Deliver

Copy the final editable SVG, PNG, PDF, resolved IR, `coverage.json`, audit,
validation and visual-review note to `/app/output/`. Write `summary.json` with
status, artifact role/path, sources, uncertainty, limitations, checks and
`change_records` (`what`, `why`, `before`, `after`, source). Then:

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

Never fabricate an entity, arrow, value or export. Report omissions, ambiguous
direction, font/render failures and unresolved contract fields explicitly. If a
dependency truly prevents full delivery, keep the real SVG/evidence, mark the
result partial and state the remaining work rather than manufacturing a preview.

## Domain semantics

Separate `sequence` (procedure order), `flow` (information/material movement)
and containment. Passive wording does not invert direction: for "X is produced
by Y", map Y → X. Do not infer scale, apparatus geometry or biological
activation/inhibition from a noncommittal association. Structural resemblance is
not membership. Where a source lacks direction, keep an explicitly sourced
association and mark the uncertainty; do not add an unsupported arrow.
