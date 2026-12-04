---
name: apparatus-technical-route
description: Generate or edit editable experimental apparatus schematics and technical-route/process diagrams from supplied methods and figures, with correctly separated hardware, material, signal and procedure links. Use for an apparatus_and_technical_route work order; do not use for biological pathways, measured data charts, graphical abstracts or slide work.
---

# Apparatus and technical-route diagrams

Produce a clean editable SVG representing the actual experimental chain:
components, instrumentation, material/sample/optical/signal flows, operations,
controls and outputs as stated in the source. Preserve engineering meaning and
requested apparatus structure, not generic laboratory clip-art.


## Mandatory case checklist (do these, in order)

1. Finish the full pipeline for this case within the 64-request/900-second
   budget: read each source once, render once, validate once; fix by editing
   the IR/patch, never by blind re-reading or re-rendering.
2. Extract **every** named entity, state, relation (with its direction),
   numeric annotation, unit and group from the source into a ledger with
   page/quote for each; the IR must contain only ledger items, and no ledger
   item may be missing from the IR. Check this twice: before rendering and
   again before delivery.
3. Read the `output_contract` in `/input/case.json` and `/input/task.md` and
   fill **every** required field in the final `result.json`; give honest
   explicit values — never omit a key, never invent a value.
4. Render real SVG + PNG + PDF, resolve every validation error, then open the
   actual PNG once at full size: legible labels, correct directions and
   endpoints, no overlaps, orphan edges or missing groups.
5. If something cannot be completed, deliver the real partial artifacts and
   state exactly what is missing; never fabricate a replacement.

## Required resources

Read `references/FIGURE_SCHEMA.md`, `references/EVIDENCE.md`,
`references/RUNTIME.md`, `references/VISUAL_QA.md` and
`references/LIMITATIONS.md`.

## Domain rules

1. Extract actual component and process names, control variables, configurations
   (parallel/serial/bypass/feedback), input/output direction and units from the
   material. No generic laser, sensor, incubator, detector or control loop is
   inserted because it is common elsewhere.
2. Separate instrument apparatus from technical procedure. Hardware component
   connections are not automatically method-step order. Sample/material flows,
   optical paths and measurement/signal transmission need visibly distinct,
   declared styles when the source distinguishes them.
3. A detector result goes to the processing/upstream-analysis block only when
   the source supports it. Do not invent feedback, automation, safety valves,
   split ratios, calibration, scale or sample repetitions.
4. Distinguish direct measured quantities from inferred/controlling factors and
   final endpoint. Preserve sources' branch merges and no omissions caused
   by aesthetic simplification. Apparatus is schematic and not to scale unless
   the material explicitly supplies verified dimensions/scale.
5. Treat supplied reference apparatus/schematic as the named source for a local
   edit. Primary methods/captions determine scientific configuration even if a
   secondary illustration supplies only appearance guidance.

## Efficient workflow

### 1. Inspect inputs

Read `/input/case.json`, `/input/task.md`; clarify whether required output is
apparatus, process route, comparison, or composite panels. Record formal output
names, dimensions, aspect, caption, output fields and requested local changes.
Create `/app/work/<case_id>/` and run:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
```

Inspect primary methods, apparatus figure and captions at full size. Build two
lists when appropriate: `hardware/components/ports/connections/states` and
`steps/inputs/operations/conditions/outputs/decision/control`. Every item records
source doc/page/quoted clue. Verify actual transfer direction and bypass/
parallel relationships; a vertical component drawn in a reference is not
necessarily the next process step.

For an editable supplied SVG run `figurekit.py inspect`, then preserve IDs
and unedited groups via a targeted patch. For a bitmap/PDF technical diagram,
record trace/reconstruction limits instead of implying recovered portability
or a scale. Label custom vector parts with unique IDs and source evidence.

### 2. Design the interaction/layout model

Draw a draft adjacency and procedure order separately before designing boxes.
Apparatus descriptions often need intake/source → treatment/interaction →
measurement → acquisition/analysis; technical routes often need material →
preparation → key operation(s) → measurement → outcome. Use actual source
terms instead of injecting that generic sequence where a method has branches
or ordering constraints.

Use panels for referenced variants and align shared input/output stages only
where comparison is scientifically meaningful. Group enclosures for actual
housing/subsystem, not decoration. Apply real component geometry and ports on
shape boundaries. Indicate line semantics in an accurate compact legend.
Custom geometric symbols (e.g. sample compartments, beams, lenses) are retained
as editable SVG via source-inspected `add_svg`, not arbitrary pictograms or
unsupported biological glyphs.

### 3. Render or edit

```bash
python3 "$S/figurekit.py" create --ir figure.json --out apparatus.svg \
  --resolved apparatus.resolved.json --audit apparatus.audit.json \
  --png apparatus.png --pdf apparatus.pdf
python3 "$S/validatekit.py" --ir figure.json --svg apparatus.svg \
  --audit apparatus.audit.json --png apparatus.png --pdf apparatus.pdf \
  --out validation.json
```

For local edit replace creation with:

```bash
python3 "$S/figurekit.py" edit --svg existing.svg --patch patch.json \
  --out edited.svg --resolved edited.resolved.json --audit edit.audit.json \
  --png edited.png --pdf edited.pdf
python3 "$S/validatekit.py" --ir edited.resolved.json --svg edited.svg \
  --audit edit.audit.json --png edited.png --pdf edited.pdf \
  --out edited.validation.json
```

Run within `/app/work/<case_id>/`. Define `ports` and `route` for hardware
connections, not lines ending in arbitrary whitespace. Use `sequence` vs
`flow` vs `containment` by meaning. Use `binding` only for genuine association
rather than generic wiring. `add_svg` can incorporate source-grounded custom
vector geometry; it does not automatically infer semantic interactions.

### 4. Verify engineering and appearance

Review actual PNG/PDF by following sample/material and measurement signals one
connection at a time. Confirm every required branch, stage, apparatus selector,
instrument name, arrow and panel has the correct counterpart in the source.
Correct overflow, crossings, ambiguous taps/ports, accidental containment,
unused legends and oversized empty regions. If geometry is not to scale, avoid
any scale bar/caption implying otherwise. Mark any unprovided dimensions as
not shown rather than numbers on decorative drawings.

### 5. Deliver a reviewable artifact

Output the SVG, PNG/PDF, resolved IR/source mapping, hardware-route/adjacency
ledger, audit and validation/visual-review reports. Give `summary.json`
actual sources, statistics (none invented), uncertainty, limitations,
change records and checks.

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

Missing configuration or preview failure results in a visible limitation and
partial status when necessary; never substitute a stock diagram for a source.
