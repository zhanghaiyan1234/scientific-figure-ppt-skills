# Runtime contract and efficient execution

## Mandatory paths and output discipline

The skill is installed at `/skills/weekly-skill`, inputs at `/input/case.json`
and `/input/task.md`, intermediate work at `/app/work/<case_id>/`, and final
editable results/previews at `/app/output/`. Do not place only documentation or
a final `result.json` there. Use unique filenames for this case, not generic
names that overwrite previous runs.

1. Inventory inputs once. Check file sizes, capabilities and page counts. Work
   from actual paths; inspect all supplied material types, not just convenient
   title-page text. Allocate most of the execution budget to source-grounded
   content and visual revision, not repeated trial infrastructure.
2. Create the content/evidence specification in work, including the raw sources,
   uncertainty and planned element/page inventory. Save the machine-rendered
   mapping and audit reports.
3. Generate the editable primary artifact in work. Export real PNG and PDF.
   Examine the PNG/PDF themselves at display and thumbnail size. Correct the
   content or geometry and regenerate; a self-consistency check is not adequate.
4. Copy only the true final deliverables, preview(s), mapping/audit and
   validation summaries into `/app/output/` by copying file bytes without
   altering serialised content. The editable authority remains primary; PNG is
   not a replacement for editability.
5. Write actual `summary.json` and run `resultkit.py` as the final packaging
   step. Check `unresolved_contract_fields` and `missing_or_invalid_artifacts`
   before returning. All original contract field names must remain present.
   Explicitly populate summary keys whose requested values the field-inference
   aliases cannot safely infer. Never manually copy a requirement sentence and
   call it evidence of completion.

`status=success` is warranted only when the complete requested artifact and
exports exist, their validation errors are resolved, visual review happened,
and no contract field remains unresolved. Otherwise use `partial` with an
executable remaining-work entry. Do not hide a source ambiguity merely to get
a green contract result. On an unresolved strict run, `resultkit.py` still writes
`result.json` and returns nonzero; retain that truthful partial result instead of
discarding it or entering an unchanged retry loop.

## Budget tactics (64 model requests / 900 seconds when specified)

- Batch source reading and evidence extraction: use a single inventory call,
  then read large paginated text excerpts while reviewing decisive original
  figure/table pages together.
- Resolve once which actual file is primary, secondary illustration, starting
  artifact, template, or data table. Avoid reopening large binaries needlessly.
- Draft IR/spec and evidence map together; avoid separate ungrounded creative
  passes followed by an evidence reconstruction pass.
- Use scripts for deterministic layout, rendering, counts, hashes and mapping;
  use scientific reasoning for source interpretation, narrative and visual
  economy. Do not expand the engine to handle a once-off exception more cheaply
  handled by a source annotation or real local SVG edit.
- Reserve at least one generation/export/inspection correction cycle. Prefer a
  meaningful smaller deliverable that meets the request to a visually crowded
  or redundant larger one. Stop when source coverage, page/element constraints,
  preview legibility and contract fields are actually met.

## Boundary

Fonts, renderer and slide applications may differ across environments. Declare
actual exports and concrete font warnings. No script or text resource contains
fixed-case answers, hidden-case predictions, network dependencies or expected
benchmark scores.
