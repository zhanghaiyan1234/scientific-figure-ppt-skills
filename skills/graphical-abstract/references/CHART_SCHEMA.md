# Source-cell chart IR

Use **source references**, not manually transcribed values, whenever the actual
CSV/TSV/JSON/table exists. Resolved values are checked against exact decimals,
then rendered with matplotlib; original exact-value/cell evidence is retained
in the mapping despite finite-float graphical arithmetic.

## Minimal source-driven chart

```json
{
  "schema":"chartkit.ir.v2",
  "title":"Source-supported comparison",
  "data":{"path":"measurements.csv","format":"csv"},
  "panels":[{
    "id":"a", "kind":"bar", "title":"Panel label",
    "categories":{"column":"condition", "rows":[1,2,4,5]},
    "xlabel":"Condition", "ylabel":"Response (unit)",
    "series":[
      {"id":"control", "label":"Control",
       "values":{"column":"response", "where":{"arm":"Control"}}},
      {"id":"treated", "label":"Treated",
       "values":{"column":"response", "where":{"arm":"Treated"}}}
    ],
    "ylim":[0,10]
  }],
  "uncertainty":[]
}
```

Every series in a grouped bar has one value per displayed category. For wide
wide-format conditions with one bar per category, use one series and two or more
rows; do not invent zero to fill an unmeasured treatment condition. Optional
`source_values` is a *cross check* on the actual source selection, not licence
to transcribe a different value. Wrong selections and unequal array lengths
reject the build.

```bash
S=/skills/weekly-skill/scripts
python3 "$S/chartkit.py" profile --source measurements.csv --out profile.json
python3 "$S/chartkit.py" render --ir chart.json --stem chart
python3 "$S/validatekit.py" --chart --ir chart.json --svg chart.svg \
  --mapping chart_mapping.json --audit chart_audit.json \
  --png chart.png --pdf chart.pdf --out validation.json
```

`rows` is a one-based list of **data-record** numbers (header is not a record).
`file_row` in the mapping preserves the actual physical CSV row. Filters
`where` compare exact raw string cell values. Aside from source `path`,
`sheet` selects a workbook; supported external table formats are `csv`, `tsv`,
`txt`, `json`, `xlsx`, `xlsm`. CSV supports UTF-8 BOM and explicitly optional
`delimiter`/`encoding`. JSON accepts `{records:[...]}`, a record array or equal-
length named columns. XLSX requires openpyxl.

Tables cannot contain empty/missing required observations, non-numeric values,
NaN or infinity. No zero imputation or silent `zip` truncation occurs. Inline
IR records/values are permitted for explicitly provided data: their mapping
kind is `inline` and needs an accompanying material-level citation in the final
sources/provenance. Numeric-profile output is descriptive and never a scientific
outlier diagnosis.

## Panels and encodings

Specify one top-level object, or `panels:[...]`, with `cols` (default at most
2), `panel_width`, `panel_height`, `dpi` and optional `title`. Each panel has a
unique `id`, title, labels, mapping, uncertainty where needed and exactly one
of these source-backed types:

* `bar`, `barh`: `categories`, `series[].values`, optional `series[].yerr`.
  Use the appropriate horizontal source-error column for `barh`; the engine
  maps `yerr` to horizontal error bars for this type. Errors require source
  values and must be nonnegative. Reject any attempt to use log scale on bars.
* `line`, `scatter`: each series has `x` and `y` arrays/source refs, optional
  declared `source_x`/`source_values`, markers/line/color and optional
  `fit:{"type":"linear"}`. Fit uses ordinary least squares and is stored as
  derived slope/intercept, not a new observation. Points map to both source
  cells. Never fit/reconstruct a curve from a bitmap.
* `box`: each named series contains the **raw source observations**. Mapping
  includes `n`, quantiles, numpy linear-percentile and matplotlib 1.5-IQR fence
  conventions. Do not pass a claimed min/median/max as raw observations.
* `heatmap`: `matrix` is an explicit rectangular matrix or
  `{columns:[...],rows:[...]}`, with `row_labels`, `col_labels`, `cmap`,
  optional `vmin`, `vmax`, `colorbar_label`. Each cell retains a source and
  rendered color/normalization. Report the expansion for a constant matrix.
  Missing labels trigger warnings rather than fabricated scientific names.

For each series, an optional `source` reference may replace repeated table
metadata. Specify `value_column`, `x_column`, `y_column` if raw source selection
uses this shared form. Alternatively write directly:
`values:{"column":"measurement","rows":[...]}`,
`x:{"column":"time"},"y:{"column":"signal"}`.
Specifying explicit arrays *and* external source references performs exact
cross-validation; it does not replace the source ref.

Labels accept `xlabel`/`ylabel`, preferred, or `x_label`/`y_label` and
`x_title`/`y_title`. Explicit `units.x`/`units.y`, panel `x_unit`/`y_unit`, or
unambiguous series units are appended to the correct axis once. Copy quantity
names and units with correct unicode/sub/superscript from the actual source.
`xlim`, `ylim`, `logx`, `logy`, `xtick_rotation`, `ytick_rotation`, `grid`,
per-panel/per-series explicit color/path tokens are available. Clipping source
values requires `allow_clipped:true` and an explicit reason/uncertainty record;
avoid it unless the task specifically requires a restricted domain.

Mapping reports include `glyph`, `value`, `source_value`, source `path`,
`sha256`, `sheet`, `row`, `file_row`, `column`, `cell`, `raw`, category/x/error
sources where relevant, legend series/color/glyph, derived fits and box stats,
warnings and output hashes. Validate it against the original IR/source inputs;
keep the mapping and audit alongside SVG, PNG and PDF.

## Scientific transformations

Do not silently convert a p value, absolute change, ratio, normalized quantity,
percent or test statistic. Log-scale display is distinct from transforming
observations. Where a derived statistic is requested, compute it separately
from the actual source table and preserve an additional derivation map with
source cells, formula, units, treatment/filter, original values and result.
Then feed that *explicit derived table* to the chart IR and link both input
hashes. For common row-wise transforms, use:

```bash
python3 "$S/derive_values.py" --source measurements.csv \
  --operation neglog10 --column pvalue --output-column minus_log10_p \
  --outdir derived
```

Supported formulas are `log10`, `neglog10`, `log2`, `ln`, `ratio` and
`percent_change`. Ratio/change take `--column numerator,denominator`; domain
errors and missing/non-finite numbers are rejected. `derived.csv`,
`derivation.json` and their hashes preserve source cells and finite-double
computations. Derived unit and scientific interpretation remain explicit review
items. Use `fit`/box statistics only for the operation actually requested.
No automatic significance letter, p value, error interval, biological grouping
or regression coefficient is invented because a chart type supports an axis.
