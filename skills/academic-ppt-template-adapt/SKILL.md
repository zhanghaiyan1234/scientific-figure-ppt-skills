---
name: academic-ppt-template-adapt
description: Adapt source-grounded academic content to an actual supplied PowerPoint template using its master, layouts, placeholders, theme fonts and colors without flattening them. Use for template application, layout inheritance and PPT format adaptation with editable text/figures, notes and previews; do not use for arbitrary scientific image generation or unsupported numeric replotting.
---

# Academic PPT template and format adaptation

Bind content to the **real template's masters, layouts and placeholders**, not
merely mimic colors or add its name to a blank presentation. Preserve the
source's scientific claims/evidence and the template's attached style hierarchy
through real editable PPTX delivery and rendered review.


## Completion contract

1. Bind every slide to an actual template layout and retain its requested and
   actual `layout_binding` part names. Use semantic placeholders for body,
   comparison, picture and caption content. Orphaned template parts, a stock
   theme and bitmap-flattened masters do not establish inheritance.
2. Preserve inherited font size and paragraph spacing unless explicit styling
   or measured overflow requires a documented local adjustment. Preserve figure
   aspect ratio and attach each caption to its evidence-bound figure or chart.
3. Inspect source and template once, make one initial build/export, inspect
   every slide, apply targeted spec corrections, then re-export and inspect the
   affected final slides. Avoid blind unchanged reruns; reserve packaging time.
4. Check every `output_contract` field against the final result. Requirement
   prose is not an answer: unresolved values stay `null` with explicit status
   and remaining work. Preview reports must match the final PPTX SHA256; stale
   or hashless preview reports cannot certify success.
5. For migration, keep a per-slide object-disposition ledger: source object,
   output object, preserved/converted/unsupported status and limitation.
   Unsupported objects remain explicit partial work, not silent omissions.
   `references/ENGINE_CHECKS.md` records the real synthetic PPTX regression;
   `tests/smoke_test.py` is not an official case or runtime prerequisite.

## Required resources

Read `references/DECK_SCHEMA.md` (layout slots/build/local adaptation),
`references/EVIDENCE.md`, `references/RUNTIME.md`,
`references/VISUAL_QA.md` and `references/LIMITATIONS.md`.

## Template fidelity rules

1. Inspect the actual `.pptx/.potx` to enumerate master/layout names, indexes,
   placeholders, theme font/color definitions, notes and page geometry. The
   selected path is `spec.template`; an actual inherited layout is not optional
   decoration. Use exact `layout_name` or `layout_index` whenever possible.
2. Keep theme/master/layout parts attached and do not replace them with bitmap
   screenshots. Do not globally override font family/colour, crop placeholders,
   inject a stock blue theme or redraw all components as floating default text.
   Local font sizing for overflow is allowed within documented minimums and
   rendered checks; it is not a false claim of exact master editing.
3. Use the template's semantic slots for title/body/comparison/picture/caption.
   If a fallback is unavoidable, record requested and actual layout and inspect
   spacing. Preserve native object/placeholder semantics, aspect ratio and
   figure captions. Do not stretch graphics to cover mismatched boxes.
4. Content remains anchored to the actual paper/material, with one claim and
   evidence per page, required audience/time/count constraints and notes that
   do not repeat visible copy. Template requirements never justify inventing
   missing source text or a numeric chart.
5. For a source deck that already uses the correct template, edit locally and
   preserve unedited pages. For applying a *new* template to an existing deck,
   create a source-grounded build spec using the actual new template slots,
   preserve original figures/captions as their actual supported formats and
   disclose any non-native conversion; do not pretend a `LOCAL adapt` call
   performs arbitrary cross-deck master migration.

## Workflow

### 1. Inspect contract, source and template separately

Read `/input/case.json` and `/input/task.md`; identify paper/material, template,
optional start deck, exact layout/size/audience/language/time/slide count,
named pages and output contract. Create `/app/work/<case_id>/`; inventory:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
python3 "$S/deckkit.py" inspect /actual/template.pptx --json template_inspection.json
python3 -c "import pptx; from PIL import Image"
```

Record each template layout's `name`, index, placeholder types (`idx`), caption/
title/picture capacities and page aspect. Inspect master/theme parts and all
provided sample pages. If a starting deck exists, inspect it independently and
record content/evidence, picture names and layout bindings before any transfer.
Never identify a template or reference topic merely from wallpaper/thumbnail.

Read all relevant paper text, original figures/tables/captions and supporting
data. Every page planned for the new template receives source `doc`, page/section/
figure/table and verbatim evidence plus notes. Scientific names, signs, units,
actual figures and source caveats must be checked on rendered originals, not
blind OCR text.

### 2. Build a slot-allocation map before copying content

Produce `layout_map.json`: requested page role, exact source/title/claim,
selected actual `layout_name`/`layout_index`, evidence, required image/chart,
position constraints, fallback (if any), notes and minutes. Allocate main
content to the most semantically matching template slot: title slide, section,
one/two-column content, comparison, picture/caption, blank only when no
suitable actual layout exists.

Compress science content for visibility rather than shrinking all fonts or
overfilling a caption placeholder. A template's decorative field is not reason
to add logo, institution, author affiliation or data not given in the source.
Keep inherited font family/color and field boundaries. Ensure caption source
and number remain distinct from page claim/narrative notes.

Write `deck.json` using actual `template`, `request` values, source text paths,
slides/QA, title/claim/notes/minutes/evidence, exact layouts and image/alt/
caption. If source chart data are explicitly provided, editable native
chart categories/series and units can be used; otherwise insert an actual source
figure with unchanged caption and no claim of native plot data editing.

### 3. Generate using actual inheritance

```bash
python3 "$S/deckkit.py" build --spec deck.json --out adapted.pptx
python3 "$S/exportoffice.py" --pptx adapted.pptx --outdir previews \
  --report export_report.json
python3 "$S/validateppt.py" --spec deck.json --pptx adapted.pptx \
  --export-report export_report.json --out validation.json
```

For editing a deck already attached to this same template, create/audit complete
`original_evidence.json`, then use:

```bash
python3 "$S/deckkit.py" adapt --deck existing.pptx --edits edits.json \
  --evidence original_evidence.json --out adapted.pptx
python3 "$S/deckkit.py" diff existing.pptx adapted.pptx --json adaptation_diff.json
```

`adapt` supports specified local fields only, and requires the complete source
map. Its unedited page/notes XML preservation is not global byte-identity of the
whole PPTX. Verify actual part differences and a version/rollback snapshot for
edit tasks; provide an accurate final whole-deck spec for validation.

For migration between different templates, rebuild with actual new template
placeholders as above. Retain original graphics through supported source-file
insertion with their true caption and aspect; object-level classification of
an unsupported embedded SmartArt/OLE/chart must not be invented. Explicitly
list any conversion that needs manual PowerPoint rebuilding in limitations.

### 4. Review real appearance, not just theme XML

Resolve mechanical master/layout/evidence/preview errors and inspect all actual
slide PNGs. Check whether placeholders really control typography and positions,
whether text is too small or reflowed, theme color contrast/background/image
readability, source captions, numbers/characters and note coverage. Check any
font substitution individually and supplied warning against rendering; added
LibreOffice theme parts are a warning to inspect, not proof of template loss.
Compare appropriate pages to the supplied template visually without inventing
missing theme components. Record all remaining differences and revisions.

### 5. Deliver reusable, editable result

Provide PPTX, PDF, all PNG previews, exact `deck.json`, `layout_map.json`,
evidence map, export report, template inspection, validation and visual-review
records. `summary.json` states actual template identifier, selected slot mapping,
preserved local edits, source/uncertainty/limitations and any unconverted
embedded object. `resultkit.py` validates the real files/case identity:

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

A bitmap covering a slide, generic recolored Office deck, or complete theme
flattening is not successful template adaptation. Partial delivery must include
the exact unsupported layout or object and what manual operation remains.
