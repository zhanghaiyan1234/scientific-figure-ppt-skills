# Visual and scientific release checklist

Perform this review on the actual final SVG/PPTX and PNG/PDF, not on a proxy.

## Figure/diagram

- Read the source beside the figure: same system, entities, modification state,
  direction, containment, transport origin/destination and uncertainty.
- All required names, units, panel tags, legend swatches, scales and captions
  are present and legible at intended display size. Verify CJK, Greek letters,
  mathematical signs, super/subscripts and minus signs in the real export.
- Edges meet node borders and markers, not node centres. Arrow vs T-bar is
  biologically meaningful. Binding is not silently directed. An association is
  not promoted to causation; a decoration/feedback loop has distinct semantics.
- Crossing routes, labels or unrelated nodes, ambiguous port connections,
  disconnected orphans not required by the source, accidentally nested groups,
  excessive whitespace and cropped labels must be corrected before success.
  If automatic placement is poor, use explicit group/node coordinates, ports,
  route (straight/orthogonal/curved) and label offsets; do not change semantics
  to make the layout easier.
- Use a restrained palette with shape/line/marker redundancy rather than colour
  alone. Never claim that a purely decorative gradient or icon adds a result.
- Every used legend visual signature occurs in the figure exactly once in the
  legend. Heatmap colours and box/fitted statistics remain source-linked with
  calculation convention declared separately.

## Chart

- Inspect actual header names and selected source rows. No mismatched sample,
  group, control/treatment, replicate or timepoint.
- Axes communicate quantity and unit from the source. Keep a meaningful
  baseline, do not clip observations unless explicitly authorised, and reject
  logarithmic bars with a fake zero. Missing observations remain absent.
- Exact source data -> drawn geometry mapping covers every point, error bar,
  heatmap cell and category; a computed curve or box summary is labelled
  derived. Rounding in visual ticks does not change mapped source observation.
- Prefer simple uncluttered encodings. Use color only if it conveys scientific
  category; group labels and series dictionary are what the source states.

## Academic deck

- One central page claim; concise visible copy is presentation-grade, while
  notes provide transitions, methods caveats and likely questions rather than
  duplicating visible bullets. Page order implements audience/time/purpose.
- Important visible numeric claims, captions and identifiers match cited
  page/figure/table. Limitations are not buried or dropped.
- Real template/layout masters remain attached. Title/body/image/chart slots,
  typography/colors/margins are a coherent family; no text-over-image,
  distorted figures, cropped captions or unreadable notes placeholders.
- Actual template elements not needed for this content are left hidden or
  removed only through supported layout selection, never flattened into a
  fake editable template. Generic icons cannot replace scientific content.
- Render all slides, review a contact sheet and every warning, then re-render
  after the correction. For adaptation inspect any page affected indirectly
  by a global theme or layout change; `diff` alone does not judge appearance.

Release `validation.json`, source/evidence mapping, export report, visual-review
notes and change records. A structural pass is *not* scientific certification.
