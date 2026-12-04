# Capabilities and known limits

These tools provide deterministic construction and mechanical QA; they do not
extract scientific truth automatically, accept a guessed citation or certify a
source claim. Text layout is estimated under different renderers; inspect real
final previews.

* `figurekit.py` uses no network or Graphviz. It handles grouped relations with
  straight/orthogonal/curved routes and limited automatic packing, not general
  constraint-optimised graph drawing. Complex pathways/apparatus need explicit
  ports/coordinates or panel geometry after the first visual pass.
* SVG source edits target XML. True semantic additions need embedded IR. Foreign
  bitmap/PDF/vector formats must not be renamed to pretend they are editable;
  raster/source screenshot redraws are source-bounded reconstructions, not true
  recovery of omitted source data or object-level editability.
* `chartkit.py` needs matplotlib and supports CSV/TSV/JSON/XLSX input (XLSX via
  openpyxl), supported chart encodings and explicit linear fits. XLS requires
  an available trusted conversion workflow. Inline values are labelled inline;
  provide their material citation separately. Floats driving graphics cannot
  preserve arbitrary precision, therefore the original exact decimal strings
  and equality checks remain in the mapping.
* Previews fall back from available SVG backends to geometry-preserving
  matplotlib only when the visible SVG still matches its resolved IR. Custom
  `add_svg`/foreign geometry needs a real SVG backend; otherwise export is
  explicitly incomplete and validation reports the IR/SVG mismatch. Backend-
  specific differences and font substitution remain possible.
* `deckkit.py` requires python-pptx and Pillow; native chart creation also uses
  XlsxWriter. LibreOffice and pdftoppm generate real PDF/PNG only if present.
  python-pptx cannot perfectly predict final PowerPoint line breaking. Preserve
  templates, transitions, OLE/SmartArt and existing visuals conservatively;
  arbitrary master/deck structure conversion is not claimed.
* Local PPT edits preserve unedited slide/notes XML parts byte-for-byte, not
  necessarily the entire ZIP package or core metadata. Adding/deleting/reordering
  pages and edit-time arbitrary XML/theme rewrites need an explicit redesign
  workflow, not a false claim of local editing.
* `resultkit.py` accepts mapping/list forms of the runtime contract. Missing
  actual values are null and unresolved; requirement text is retained only in
  `contract_specification`, never substituted as a result. Unresolved fields
  prevent success and fail strict mode. Provide actual values in `summary.json`
  where a human can determine them.

An inability to complete an exact requested representation is a visible partial
result, never an invitation to fabricate scientific facts or output artifacts.
