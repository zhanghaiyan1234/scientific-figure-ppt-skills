---
name: academic-report-organization
description: Organize academic reports and presentations around a defensible research question, method, evidence, results, integrative argument and bounded conclusion, then deliver an editable source-mapped PPTX with separated notes and previews. Use for academic_report_organization or literature/material synthesis tasks; do not use for raw stat plotting, drawing figures or arbitrary template-only recoloring.
---

# Academic report and presentation organization

Turn supplied research material into a **controlled scientific argument**, then
implement that argument as editable slides. Page economy, logical transitions,
evidence decomposition and uncertainty—not a generic eight-heading article
outline—drive the result.

## Read first

`references/DECK_SCHEMA.md`, `references/EVIDENCE.md`,
`references/RUNTIME.md`, `references/VISUAL_QA.md` and
`references/LIMITATIONS.md`.

## Organizational rules

1. Separate research question, prior gap (only when supplied), hypothesis,
   operational method, measurement/observations, interpretation, limitations
   and conclusion. Never let an inference masquerade as a measurement or a
   title claim stronger than its cited evidence.
2. Each page is one claim with doc/page/figure/table/quote evidence. Page titles
   in results should communicate the bounded finding, not merely “Results”.
   Every page, including title/transition/Q&A, has distinct useful speaker
   notes and explicit time allocation within the requested total.
3. Preserve important negative, inconsistent and null findings stated in the
   source; do not optimize the narrative by deleting them. Keep identifiers,
   directions, magnitudes and units exact. Use a specific documented flag when
   a source leaves something uncertain, never a fabricated resolution.
4. Sequence horizontally across pages with explicit transitions. Background and
   method details are proportional to the audience, page/time budget and what
   is required to interpret results; they are not pasted introductory prose.
5. Use real template master/layout/placeholders, source figures with actual
   captions, and editable native objects. Replots require source data, not
   screenshots. Deliver PPTX/PDF/PNG with page-by-page source coverage and
   visual verification, not only an outline.

## Workflow

### 1. Audit complete material and actual template

Read `/input/case.json` and `/input/task.md`; identify request (synthesis,
report, presentation, named sections), audience, fixed time/pages/language,
primary and secondary sources, template, starting deck if any and contract.
Make `/app/work/<case_id>/`; then:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
python3 "$S/deckkit.py" inspect /actual/template.pptx --json template_inspection.json
```

Inspect every primary document/figure/table with actual rendered pages. Treat
secondary figure/reference material as secondary in the evidence ledger, not
a substitute for primary study conclusions. Build `argument_map.json` containing
research question, genuine context/gap, methods/design, observations, conclusions,
qualifiers and citations. Include all mandatory sections even when evidence
quality differs across them.

### 2. Select and order claims

Construct a provisional page table:
`slot | claim | evidence/locator | evidence type | visual option | qualifier |
minutes | transition | intended audience function`.

Available logic is:

- question/gap → proposed approach and necessary method;
- measurement → observation → interpretation (kept explicitly distinct);
- related results → comparison/integration;
- boundary/limitation → source-supported conclusion or open question.

Choose a coherent conversation rather than replicating all article section
headings. Resolve whether to use chronological study design, problem→method→
evidence or cross-source thematic synthesis based on the actual request and
materials. Annotate which quoted sentences directly support a claim vs bounded
inference, and place limitation/method qualification where it can affect
interpretation. If literature sources disagree, report the disagreement
explicitly with their respective scopes.

Cut repeated background, ornamental agenda pages and generic results-page titles
only where doing so preserves message and fixed page counts. Slide estimates
must sum no more than time allotted. Specific Q&A/back-up pages must preserve
source evidence and count toward stated page/time constraints. Avoid adding
Q&A merely to consume an unused slot.

### 3. Translate argument into a real deck

Use the exact inspected template path and exact slot `layout_name`/`layout_index`
where appropriate. Populate `deck.json` with `request.audience/time_min/
slide_count/page_limit`, full sources and text paths, slides, notes, evidence,
uncertainty. The visible page should be economical; notes explain transitions,
interpretation and listener questions, not copy the bullets.

Source figures need exact number/caption/panel, contained aspect ratio and alt text. A native bar/column/line/pie/scatter chart is allowed only from explicit
source categories/series values with the original quantity/unit. Do not use
pie charts to imply data the source does not provide. No automatic significance
arrow, regression/correlation, missing sample or guessed title affiliation.
Figure/table evidence is bounded by what the source caption supports.

Build and test all slides:

```bash
python3 "$S/deckkit.py" build --spec deck.json --out report.pptx
python3 "$S/exportoffice.py" --pptx report.pptx --outdir previews \
  --report export_report.json
python3 "$S/validateppt.py" --spec deck.json --pptx report.pptx \
  --export-report export_report.json --out validation.json
```

### 4. Scientific, organizational and visual review

Resolve validation structure/evidence/numeric-string problems. Inspect every
actual slide PNG and ask: what should the listener now understand, does the
cited document entail that claim, is the transition accurate, is the figure
legible, is essential limitation retained, is audience/time/page fit correct?
Review template style, margins, title overflow, fonts/CJK, equations, scale
legends and figure aspect rather than relying only on text-fit estimates.
Return to `argument_map.json` for missing evidence; do not decorate a conclusion
into a stronger claim. Export again after corrections.

For material-only post-edits keep the last revision, source ledger, raw spec
and a concise change record in `/app/work`; final file includes intended state.

### 5. Deliver the editable report and its argument

Deliver PPTX, PDF, all PNGs, spec/argument map, `report_evidence.json`, export/
validation/visual review and any requested external outline/notes as separate
artifacts. An outline never substitutes for the requested actual PPTX.
`summary.json` retains the request counts, logical arc, page-source coverage,
status, uncertainty, conflicts, limitations and revisions.

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

Only success when full requested deck, source evidence, previews and visual
review exist. Dependency or evidence deficits are explicit partial results.
