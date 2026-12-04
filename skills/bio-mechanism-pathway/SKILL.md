---
name: bio-mechanism-pathway
description: Build or edit evidence-grounded biological mechanism and pathway diagrams with correct activation, inhibition, binding, modification, transport, compartment and feedback semantics. Use for a biological_mechanism_pathway work order or molecular/cellular mechanism edit. Do not use for generic procedures, measured stat plots, a pictorial abstract or presentation assembly.
---

# Biological mechanism pathway

Create an **editable, scientifically justified mechanism map** from primary
research evidence. Mechanism semantics take precedence over attractive icons,
reference-figure decoration or memorized biology. Every molecular identity,
state, localization, direction and relationship needs explicit evidence.


## Completion contract

1. Scope coverage to the requested mechanism, not every molecule in the paper.
   Write `coverage.json` with `required`, `included` and `excluded` lists.
   Include the requested trigger/upstream states, direct interactions,
   compartments/conditions, parallel branches, feedback and requested downstream
   phenotype. Each included item has a primary-source `{doc/path, locator,
   quote}`; each exclusion has a reason. Do not omit a required branch merely
   because layout is difficult.
2. Check the ledger against the IR in both directions before rendering and
   again before delivery. Check every `output_contract` field against the final
   result. Requirement prose is not an answer: unresolved values stay `null`
   with explicit status and remaining work.
3. Read each source once, make one draft render, then apply targeted IR/patch
   corrections and render the corrected final figure. Avoid blind unchanged
   reruns. Reserve at least 120 seconds for final export, validation and
   packaging within the 900-second/64-request budget.
4. Condition-specific activation and inhibition between the same endpoints is
   valid only with distinct, source-backed, visible condition labels. Success
   requires editable SVG, truthful final PNG/PDF, mechanism/source mapping and
   final-artifact validation. `references/ENGINE_CHECKS.md` records tested
   behavior; `tests/smoke_test.py` is synthetic development regression, not an
   official case or runtime prerequisite.

## Read first

`references/EVIDENCE.md` (especially primary-vs-secondary sources),
`references/FIGURE_SCHEMA.md`, `references/RUNTIME.md`,
`references/VISUAL_QA.md`, and `references/LIMITATIONS.md`.

## Crucial biological rules

1. Match organism/system, cell/compartment, molecular names and experimental
   state to supplied primary material. A secondary reference named `figure03`
   may guide a requested visual edit/composition, but cannot supply the primary
   paper's mechanism, organism, subcellular location or assay magnitude.
2. Preserve named molecular states: an unmodified protein, phosphorylated form,
   bound complex, translocated pool and downstream phenotype are not freely
   interchangeable. Gene/protein identifiers, capitalization, P marks and
   transcript/protein qualifiers stay source-exact.
3. Activation uses a directed arrow; inhibition uses a T-bar; binding is
   normally undirected; modification is a source-qualified event; transport
   has origin and destination; compartment containment is actual membership.
   Do not infer activation from colocalization, causality from correlation,
   transport from a picture of two compartments, or specificity from
   unspecified general knowledge.
4. Feedback/cycles are allowed when directly supported. Use separate paths or
   condition annotations when regulation differs by experimental condition,
   rather than collapsing contradictory source statements into one arrow.
5. Group containment and membrane shapes communicate biological localization,
   not background decoration. Any assumed layout is `layout_only`, never new
   biological evidence. Missing labels or unresolved directions belong in
   `uncertainty`, not in model-memory completion.

## Workflow

### 1. Read biology and contract

Read `/input/case.json`, `/input/task.md`; identify requested mechanism, exact
source/reference, output language/dimensions/source constraints and `case_id`.
Create `/app/work/<case_id>/` and run once:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
```

Read the paper sections, primary source figures/captions and supplementary
pages that define the requested mechanism and its evidence boundaries. Make a
primary-source evidence ledger for each in-scope molecule (state included),
precursor/product, biological process, compartment and time/condition when
relevant. For each requested secondary reference, list the
separate concepts: requested labels/edits, styling-only choices and biological
statements needing primary support. Never blend systems.

Inspect any source SVG with `figurekit.py inspect` before planning edits. If
allowable creation rather than modifying the named reference, build new IR.
If local editing is requested, use minimal XML/IR edits and preserve unrelated
objects, identifiers, source layer styles and paths.

### 2. Resolve the mechanism before drawing

Create a table with `entity/state, compartment, interaction_kind, from, to,
condition, primary source+page/quote, confidence, depiction`. Decide which
relationship is direct and which is bounded interpretation. Hide no upstream
or phenotype simply because auto-layout is difficult. Use a note or visually
separate marker for uncertainty rather than assigning a stronger arrow type.

Choose a reading sequence and spatial nesting consistent with the primary
biology. Extracellular/intracellular/nuclear labels and membrane transitions
must match the actual experimental system. Feedback loops require routing and
labels that remain legible, not conversion to a different one-way model.

### 3. Construct and render source-backed IR

Write `figure.json` using exact `entities`, `groups` and `edges`. Give every
object a `source` reference; use `activation`, `inhibition`, `binding`,
`modification`, `transport`, `containment`, `flow`, or `sequence` deliberately.
Named `ports`, `route`, `label_offset`, distinct molecular states and explicit
coordinates are preferable to an unreadable automatic mechanism map.

```bash
python3 "$S/figurekit.py" create --ir figure.json --out mechanism.svg \
  --resolved mechanism.resolved.json --audit mechanism.audit.json \
  --png mechanism.png --pdf mechanism.pdf --dpi 300
python3 "$S/validatekit.py" --ir figure.json --svg mechanism.svg \
  --audit mechanism.audit.json --png mechanism.png --pdf mechanism.pdf \
  --out validation.json
```

For a supplied editable SVG use:

```bash
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out edited.svg --resolved edited.resolved.json --audit edit.audit.json \
  --png edited.png --pdf edited.pdf
python3 "$S/validatekit.py" --ir edited.resolved.json --svg edited.svg \
  --audit edit.audit.json --png edited.png --pdf edited.pdf \
  --out edited.validation.json
```

The `--resolved` file on edit is the actual edited IR; using the original IR
for validation would invalidate a moved node's geometry. T-bar/arrow semantics,
actual legend signatures and preservation records are checked. `--audit` and
checked source quotes do not certify biological entailment; read them yourself.

### 4. Review the real figure

Open real PNG/PDF and compare each source relationship, modification state,
localization and direction to primary evidence. Fix collisions through ports,
routing and geometry—not changed biology. Verify multiple parallel regulation
not erroneously drawn as one route, compartments do not overlap accidentally,
membrane crossing remains transport, feedback remains visible, modification
dashes/glyphs survive export, and no legend swatch contradicts the canvas.
Resolve `geometry.overlap`, `semantic_*`, source/canvas and legend errors.
Check actual CJK/Greek/sub/superscript letters and min-size labels.

### 5. Deliver

Copy final SVG, PNG, PDF, resolved IR, mechanism/source mapping, edit audit,
validation and visual review to `/app/output/`. In `summary.json` include
sources, source role, uncertainty, limitations, change records and real export
backends. Be explicit about identity/source mismatches not silently corrected.

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

Unsupported biology or failed visual checking means partial with a specific
limitation, not a plausible diagram assembled from memory.
