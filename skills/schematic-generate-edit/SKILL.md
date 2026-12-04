---
name: schematic-generate-edit
description: Generate or locally edit source-bound scientific process, structure and relationship schematics. Use for an editable_relationship_schematic work order, flow diagram, structural schematic or requested SVG revision with editable vectors, real previews and evidence. Do not use for biological activation/inhibition semantics, plotted data charts, graphical abstracts or PPT assembly.
---

# Scientific schematics — create and edit

Produce an **editable SVG with selectable text and independently addressable
entities/relations**, not an image prompt plus flattened PNG. Respect the source
system and requested create/edit operation, export real PNG/PDF, and retain an
element-level provenance/change trail.


## Completion contract

1. Scope coverage to the requested figure, not the whole paper. Write
   `coverage.json` with `required`, `included` and `excluded` lists. Include
   every task-required entity, relation, direction, group, label, numeric
   annotation and unit, plus everything needed for the selected source-supported
   chain. Each included item has `{doc/path, locator, quote}`; each exclusion
   has a reason. Irrelevant paper content is excluded, not silently dropped.
2. Check the ledger against the IR in both directions before rendering and
   again before delivery. Check every `output_contract` field against the final
   result. Requirement prose is not an answer: unresolved values stay `null`
   with explicit status and remaining work.
3. Read each source once, make one draft render, then apply targeted IR/patch
   corrections and render the corrected final figure. Avoid blind unchanged
   reruns. Reserve at least 120 seconds for final export, validation and
   packaging within the 900-second/64-request budget.
4. Success requires editable SVG, truthful final PNG/PDF, source mapping,
   change records and validation of the final—not a stale draft—artifacts.
   `references/ENGINE_CHECKS.md` records tested engine behavior;
   `tests/smoke_test.py` is a synthetic development regression, not an official
   case and not a runtime prerequisite.

## Required resources

Read `references/FIGURE_SCHEMA.md` for the IR/patch API,
`references/EVIDENCE.md` for source priority, `references/RUNTIME.md` for the
900-second/64-request budget and `/app/output` contract, and
`references/VISUAL_QA.md` before release. `references/LIMITATIONS.md` gives
accurate engine boundaries.

## Non-negotiable rules

1. Use actual material, not remembered structures. Every entity,
   relation, direction, numeric annotation, unit and requested local change has
   `{doc/path, locator, quote}` evidence and a source role.
2. Preserve hierarchy: containment is a group/declared nesting, not an arrow
   pretending to be containment; a group is not a generic visual association.
3. Under a **local edit**, preserve all unintended SVG objects and the subject,
   endpoint semantics and requested source content. Do not conceal a global
   redraw as a local edit or leave orphan edges.
4. SVG is editable authority. Text stays `<text>`; shapes, edges, legends and
   groups retain IDs; PNG/PDF are truthful previews, not substitutes for source.
5. Never fabricate entities, arrows, values or an export. Omissions, ambiguous
   direction, rendering/font failures and unresolved contract fields are explicit.

## Efficient end-to-end workflow

### 1. Inventory and plan

Read `/input/case.json` and `/input/task.md`, noting exact required dimensions,
aspect, language, source and output fields. From the actual case ID make
`/app/work/<case_id>/` and run once:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
```

Inspect source text and all decisive rendered original pages. If several source
illustrations exist, select by requested subject/evidence level, not appearance;
use primary research over a secondary `figure03` for scientific meaning without
silently changing its requested styling. Record a source/element ledger and the
chosen primary/editable input. Copy task constraints to a work manifest.

### 2. Choose the source-preserving route

* **Creation:** draft entity and relation lists first. Use separate nodes for
  different named states and separate groups for actual hierarchy. Write IR
  `figure.json`, recording source IDs on all entities/edges/groups. Choose left
  to right flow, top to bottom protocol, or requested geometry.
* **Existing SVG:** run `figurekit.py inspect` before writing any patch. Check
  `has_ir_metadata`, real IDs, layer grouping and relation endpoints. Apply the
  narrowest valid operation in `patch.json`; source each change and its reason.
* **Raster/PDF/other vector:** inspect the original at full resolution. Rebuild
  only what can be source-supported in vector; preserve identifiers exactly.
  Do not call background pixels editable objects or invent source chart data.
  Mark any raster included by necessity and its resolution/uncertainty.

### 3. Render or edit

Creation:

```bash
python3 "$S/figurekit.py" create --ir figure.json --out figure.svg \
  --resolved figure.resolved.json --audit figure.audit.json \
  --png figure.png --pdf figure.pdf --dpi 300
python3 "$S/validatekit.py" --ir figure.json --svg figure.svg \
  --audit figure.audit.json --png figure.png --pdf figure.pdf \
  --out validation.json
```

Local edit:

```bash
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out edited.svg --resolved edited.resolved.json --audit edit.audit.json \
  --png edited.png --pdf edited.pdf --dpi 300
python3 "$S/validatekit.py" --ir edited.resolved.json --svg edited.svg \
  --audit edit.audit.json --png edited.png --pdf edited.pdf \
  --out edited.validation.json
```

Ensure paths above refer to files under `/app/work/<case_id>/`. The engine
supports deterministic automatic packing, frozen explicit coordinates, nesting,
source/target ports, orthogonal routing, wrapping and actual legend signatures.
Use explicit coordinates/ports when source-salient layout or collision checking
requires it. For a changed SVG, validate the **edited** IR, not stale original.

### 4. Meaning and appearance pass

Resolve every validation error, then open actual PNG/PDF. Check label readability,
line crossings and endpoints, port attachment, accidental overlap/nesting,
reverse sequence steps, omitted groups, legend glyph correspondence and negative
space. Do not let a structural pass stand in for scientific or visual review.
For small quality problems update the IR or local patch; never text-edit an
exported PNG. Record rerender attempts and unused content decisions.

### 5. Deliver auditable files

Place final editable SVG, PNG, PDF, resolved IR and source mapping, audit,
validation and visual-review note in `/app/output/`. Summarize real files in
`summary.json` with status, artifact role/path, sources, uncertainty, limitations,
checks and `change_records` (`what`, `why`, `before`, `after`, source).
Supply explicit values for any output-contract keys invented inference cannot
determine; unknown requirement sentences must not become false claims.

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

Review unresolved fields or missing/invalid artifacts. If a dependency really
prevents full delivery, retain the real SVG and evidence, report partial status
and concrete remaining work rather than manufacturing a replacement preview.

## Domain-specific semantics

Separate **procedure order** (`sequence`), **information/material flow**
(`flow`) and **containment**. Passive wording does not invert direction: for
“X is produced by Y”, map Y to X. Do not infer physical scale, apparatus
geometry or biological activation/inhibition from an otherwise noncommittal
association. Structural resemblance is not membership. If a source lacks a
relationship direction, preserve it as an explicitly sourced association-style
schematic only within this task's scope; mark uncertain semantics without
introducing an unsupported arrow.
