---
name: graphical-abstract
description: Generate or locally edit evidence-bounded graphical abstracts that communicate one research contribution through source-correct inputs, methods, mechanisms, findings and conclusions. Use for a graphical_abstract work order or concise journal visual summary. Do not use for full statistical charting, general flow diagrams only, dense biological pathways or PPT production.
---

# Graphical abstract

Distil a primary research study into one legible **editable scientific visual
summary**, rather than a collage of generic icons or a text-only poster. Keep
the central claim bounded by the actual material, prioritize a single reading
path and provide SVG, PNG/PDF and evidence mapping.

## Required resources

Read `references/EVIDENCE.md`, `references/FIGURE_SCHEMA.md`,
`references/RUNTIME.md`, `references/VISUAL_QA.md` and
`references/LIMITATIONS.md`. The compact shape/edge vocabulary and audit schema
are shared with mechanism drawing, but visual economy and narrative focus are
this task's distinct responsibility.

## Quality bar

1. State one primary-source-supported take-home message internally before
   drawing. If the source does not demonstrate causality, significance or a
   magnitude, the abstract must not depict it as such.
2. Reserve focus for the study's decisive problem/input, essential method or
   mechanism, finding, and conclusion. Do not reproduce all study detail.
   Use short source-grounded labels; never truncate a scientific name into an
   ambiguous one merely to fit an icon.
3. Maintain the actual experimental system, entity states, group comparison,
   directionality and outcome qualifiers. A secondary `figure03` or cover-style
   sample may guide composition only as requested, never supply biology or
   quantitative data unsupported by the paper.
4. No invented arrows, upward trends, bars, controls, p-values, sample counts,
   confidence intervals or environmental icons. Use a real plotted subset
   only if adequate source values, axes, labels and mapping exist. Otherwise
   draw source-supported qualitative outcome and state its uncertainty.
5. Every science object is traceable to a source; decorative/layout choices
   are marked `layout_only` and must not alter scientific implication. SVG
   remains editable on entities, relations, labels and legends; real previews
   must be reviewed at intended thumbnail/abstract size.

## Workflow

### 1. Read and choose the narrative

Read `/input/case.json`, `/input/task.md`; identify intended journal/audience
if supplied, target aspect/dimensions, named figure/edit, caption and output
fields. Create `/app/work/<case_id>/` and inventory:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
```

Read the whole relevant article and examine original figures, especially the
central methods/results/captions and limitations. Build a claim-evidence ledger
for take-home finding and each candidate panel. Record the scientific source,
location and whether each candidate is necessary to understand the abstract.

Draft a short storyboard: `research problem/system -> critical operation or
mechanism -> main finding -> bounded conclusion`. This is an available organizing
scheme, not a licence to insert absent stages for comparison. For edits keep
reference subject/read order unless explicitly asked to change it. Prefer one
left-to-right or clearly numbered reading path and source-supported panel tags.
No reference thumbnail collection with unrelated style/perspective.

### 2. Fidelity before aesthetic refinement

Write `figure.json` with actual elements, relationships, compartments/panels
and source records. Use vector nodes for molecular/material systems, process
blocks for operations, `sequence/flow` for method direction, and correct
relationship semantics for regulation when a mechanism is included. Different
outcome groups require source-backed group labels and a clear comparison;
descriptive differences are not unrequested causal/quantitative marks.

Use a consistent restrained palette, readable categorical contrast, editable
symbols and minimum-size text. Any custom vector symbol through `add_svg`
must be source-supported geometry and have a unique ID. Use rebuilt panels and
simple aligned compositions rather than dozens of small captions. Hide no
critical qualifiers just to make the abstract look clean; put alternatives and
unsupported details in limitations instead of implying certainty.

For an existing SVG run `figurekit.py inspect`; use the narrowest patch rather
than replacing the entire design. Retain source graph data and unaffected
labels exactly; targeted text/move/style edits should not silently disable
edge semantics or remove qualifiers. `remove` requires explicit cascade when
incident relations would be orphaned.

### 3. Build editable and preview artifacts

```bash
python3 "$S/figurekit.py" create --ir abstract.json --out abstract.svg \
  --resolved abstract.resolved.json --audit abstract.audit.json \
  --png abstract.png --pdf abstract.pdf --dpi 300
python3 "$S/validatekit.py" --ir abstract.json --svg abstract.svg \
  --audit abstract.audit.json --png abstract.png --pdf abstract.pdf \
  --out validation.json
```

For editing:

```bash
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out abstract_edited.svg --resolved abstract_edited.resolved.json \
  --audit edit.audit.json --png abstract_edited.png --pdf abstract_edited.pdf
python3 "$S/validatekit.py" --ir abstract_edited.resolved.json \
  --svg abstract_edited.svg --audit edit.audit.json \
  --png abstract_edited.png --pdf abstract_edited.pdf --out validation.json
```

Operate in `/app/work/<case_id>/`. Resolve source/legend/geometry problems,
then review true PNG/PDF both full size and thumbnail. Check primary claim,
path through panels, lack of cut labels/text rot, direction/colour legend
consistency, whitespace balance, glyph rendering and actual source boundaries.
Remove ornamental complexity only when doing so does not remove evidence or
required output content. Record genuine aesthetic refinements in change records.

### 4. Deliver

Copy final editable SVG, PNG, PDF, IR, storyboard/claim-source mapping, audits,
validation and visual review to `/app/output/`. Include true sources,
uncertainty, limitations, change records, intended aspect/preview backend
and what remains unverified in `summary.json`.

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

A visually plausible graphic whose source claim was not checked is not a
successful graphical abstract. Keep partial status and honest remaining work
when source or render constraints prevent faithful completion.
