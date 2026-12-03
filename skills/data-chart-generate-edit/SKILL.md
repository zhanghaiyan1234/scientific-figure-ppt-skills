---
name: data-chart-generate-edit
description: Create or edit scientific data charts directly from supplied tables, retaining exact source-cell values, units, source-to-glyph mapping and editable vector text. Use for a source_value_chart work order, bar/line/scatter/box/heatmap or multipanel figure. Do not use for conceptual diagrams, pictorial abstracts, invented statistics or generic PPT layout.
---

# Scientific chart generation and editing

Turn **actual source data** into an editable chart, not an approximation obtained
from a figure screenshot. The usable result links every value/category/error
bar/heatmap cell to a real cell, preserves axes and units, and supplies editable
text SVG plus real PNG/PDF and a reproducible mapping.

## Required resources

Read `references/CHART_SCHEMA.md` before constructing an IR,
`references/EVIDENCE.md`, `references/RUNTIME.md`, `references/VISUAL_QA.md`,
and `references/LIMITATIONS.md` for source selection, budget, visual release and
actual tool limits. Use `FIGURE_SCHEMA.md` only for a requested local SVG style/
label edit or diagrammatic annotation; do not fake a plot figure with unrelated
IR geometry.

## Hard scientific/data rules

1. Never type a memorable value where the source file has a column. Select by
   column/sample/condition/timepoint explicitly; check replicate and units.
   `source_values` is a cross-check, never the source of an invented value.
2. Missing, blank, nonnumeric or filtered-out cells remain absent, not zeros.
   Categories never silently mismatch series lengths; fit values, summary
   box statistics and transforms are explicitly derived, not observations.
3. A native bar/line/scatter/box/heatmap requires actual values. Do not digitize
   a curve or reconstruct missing data from a PNG. Use original graphics with
   original caption when asked to cite, not redraw, an unsupported dataset.
4. Axis identity, unit encoding, raw/derived distinction, scale limits/baseline
   and uncertainty must remain visible in the chart description. Avoid
   logarithmic bars/fake zero and silent clipping. A tick rounding does not
   rewrite the recorded exact input decimal.
5. Under a source-data or local SVG edit, preserve unaffected figure content
   and record `what/why/before/after` and source mapping. A visual style edit is
   not licence to move a data point or legend category.

## End-to-end workflow

### 1. Inventory inputs and data meaning

Read `/input/case.json` and `/input/task.md`, exact chart type/edits, paper and
requested dimensions. Create `/app/work/<case_id>/` and run:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
```

Read the complete relevant paper/table context: sample definition, conditions,
controls, error type, statistical annotations, units and captions. One source
worksheet may not be the evidence intended by the question. Record actual source
path/hash and row/column scope before plotting. If a secondary illustration
such as `figure03` is provided, it sets requested style only when explicitly
requested, never the underlying numbers or experimental biology.

```bash
python3 "$S/chartkit.py" profile --source /actual/data.csv \
  --out /app/work/<case_id>/profile.json
```

For XLSX include `--sheet` and verify the actual sheet/cells via a spreadsheet
reader. For JSON use records or equal-length columns. Profile output describes
cells only; it does not infer biological groups or statistical significance.

### 2. Create the source-driven IR

Use `chart.json`, not hand-entered sketches, as in `CHART_SCHEMA.md`:
`data.path`; each `panel.id/kind`; category/source selection; series `id`,
source `values/x/y`; quantity `xlabel/ylabel`, unit labels; real uncertainty;
and source-backed style settings. `where` and `rows` should correspond to actual
sample labels, not convenient row positions alone. For `box` pass raw
observations. For `heatmap` supply row/column scientific labels and color range.

Multiple panels must support one clear publication narrative rather than random
unrelated graph samples. Preserve source group labels and distinguish a shared
sample axis from coincident values. Use uncluttered labels/legends with redundant
marker or line distinction instead of relying solely on color.

If the task needs a transformation, derive it in a separate step from cited
cells with formula/unit counts in an explicit derivation map. Then plot this
explicit derived table and retain both original and derived source hashes. Log
axis display is distinct from `log10(value)`; do not exchange them silently.

### 3. Produce real editable outputs and mapping

```bash
python3 "$S/chartkit.py" render --ir chart.json --stem chart
python3 "$S/validatekit.py" --chart --ir chart.json --svg chart.svg \
  --mapping chart_mapping.json --audit chart_audit.json \
  --png chart.png --pdf chart.pdf --out validation.json
```

Run from `/app/work/<case_id>/`; an IR-relative path resolves relative to the IR
file. The renderer writes `chart.svg`, `chart.png`, `chart.pdf`,
`chart_mapping.json` and `chart_audit.json`. Matplotlib uses editable `<text>`
in SVG and TrueType PDF text, but individual numeric glyph bar geometry remains
most reliably edited by changing the IR/data and re-rendering, not arbitrary
pixel dragging. Retain the `chart.json` as a reproducible editing source.

For an existing SVG text/style-only request, inspect actual IDs with
`figurekit.py inspect`, then use `figurekit.py edit`. SVG `set_attr`/`set_style`
changes cannot restore missing underlying numeric data; never claim that a
restyled raster became a data-editable chart. Refit new values only when
source-backed and rerender the complete mapping.

### 4. Verify both numbers and appearance

Resolve all mapping/hash/axis errors. Inspect the actual PNG/PDF for cut axis
titles, missing glyphs/fonts, overlapping long categories, excessive tick
precision, ambiguous units, wrong baseline/scale and unused legend series.
Check mapping count covers ALL source-backed points, x/error/category/heatmap
cells. Retain actual manual visual decisions in `visual_review.json`; do not
use successful matplotib output as proof that data were interpreted correctly.

### 5. Deliver

Copy editable SVG, PNG, PDF, chart IR, profile/derivation map when used,
`*_mapping.json`, audit, validation and visual review to `/app/output/`.
Provide real relative paths in `summary.json`, all source files, source-cell
coverage, uncertainty, limitations, checks and before/after changes.

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

If actual data are missing, export cannot be produced or a contract field has
only an unresolved specification, report partial with the precise missing item.
Do not fabricate a plausible-looking plot just to reach status success.
