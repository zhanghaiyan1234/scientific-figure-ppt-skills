---
name: academic-ppt-generate-edit
description: Generate new academic slide decks or perform source-grounded local edits to a supplied PPTX, including audience/language changes, content compression and supported figure replacement, with real layouts, speaker notes, evidence mapping, version diff and rollback. Do not use for standalone diagrams, statistical digitization or prose-only editing.
---

# Academic PPT generation and editing

Handle a new deck and an actual starting PPTX as **different operations**. New
decks use real template layouts and a page-level claim/evidence plan. Local
edits change only requested pages/fields while retaining unedited slide and
notes parts, meaningful speaker notes, traceable figures and undo history.

## Resources

Read `references/DECK_SCHEMA.md` for build/adapt/diff/versions/rollback,
`references/EVIDENCE.md`, `references/RUNTIME.md`,
`references/VISUAL_QA.md`, and `references/LIMITATIONS.md`.

## Rules

1. Identify operation mode before editing. An actual starting deck implies an
   edit; do not silently rebuild and discard unrelated figures, transitions,
   notes, source links or template parts.
2. Retain source-supported names, numbers, units, qualifiers and limitations.
   Compression removes redundancy and background, not measurements/significance.
   Expansion adds only source-supported method/evidence, not remembered facts.
3. Every page has one claim and evidence. Notes provide transitions, methods
   context and likely questions, separate from visible copy. Exact requested
   audience/language/time/page count override draft preferences.
4. Cite source figures by actual number/panel; redraw/native-chart only if
   real data are supplied and source mapping exists. Never digitize curves from
   screenshots. A different aspect ratio does not justify stretching an image.
5. Preserve the real master/theme/template. Diff edited/unedited pages,
   snapshot versions, check rollback, export real previews and inspect each
   modified/affected page. Do not describe a complete visual reconstruction
   as byte-preserving local adaptation.

## Workflow

### 1. Discover actual operation and constraints

Read `/input/case.json` and `/input/task.md`: audience, language, time/slide
limits, particular changes/pages, source(s), template and any starting PPTX.
Create `/app/work/<case_id>/` and run once:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
python3 -c "import pptx; from PIL import Image"
```

For an actual template run `deckkit.py inspect /actual/template.pptx --json
template_inspection.json`. For an existing deck inspect it separately into
`starting_deck_inspection.json`. Record slide text, source figures/captions,
masters/layout slots and notes before change. Never treat a template and start
PPTX as interchangeable merely because both have `.pptx` extension.

Read the full source material needed for all edited content. Make a page-
evidence ledger with doc/page/section/figure/table/source quote and per-page
claim. For an arbitrary existing deck, construct `original_evidence.json` from
audited content of **every page** (same `slides` records as the engine sidecar),
not changed pages only. `adapt` deliberately requires such a map rather than
blindly accepting unsupported existing text.

### 2A. New academic deck

Plan within fixed audience/time/pages. Write `deck.json` with actual `template`,
request constraints, source-text paths, slides including title/Q&A claims,
minutes, evidence and meaningful notes. Prefer exact `layout_name` or inspected
`layout_index`; a fallback is recorded, not misrepresented as an exact template.
Use source figures with captions/alt text or source-backed native chart data.

```bash
python3 "$S/deckkit.py" build --spec deck.json --out deck.pptx
```

### 2B. Local editing of a starting deck

Write `edits.json` containing only requested `slide`, `title`, `body`,
`notes`, `caption`/`image` (+optional `shape_name`), `claim`, `evidence`,
`minutes`, `uncertainty`, and supported fit/placeholder selectors. `title` replaces
visible existing title; `body` replaces the selected body text, not the entire
page. Existing images use shape-targeted replacement with no crop/aspect
distortion. Delete/reorder/add arbitrary pages or rewrite embedded XML requires
a separate source-grounded reconstruction plan, not a false “local edit”.

```bash
python3 "$S/deckkit.py" adapt --deck starting.pptx --edits edits.json \
  --evidence original_evidence.json --out edited.pptx
python3 "$S/deckkit.py" diff starting.pptx edited.pptx --json edit_diff.json
python3 "$S/deckkit.py" versions --deck edited.pptx
```

Inspect `unchanged_slide_parts_byte_equal`, diff added/removed/changed pages and
notes/source/caption change counts. It preserves unedited slide/notes XML parts
byte-for-byte, not necessarily the entire ZIP core metadata. Make a final full
`deck.json` reflecting the whole adapted deck for `validateppt.py` (real titles/
claims/evidence/time), not a synthetic list of changed pages only.

Test rollback in work, then restore the intended current editing version:

```bash
python3 "$S/deckkit.py" versions --deck edited.pptx
# Use rollback --version <prior> only if reversion is actually requested.
python3 "$S/deckkit.py" rollback --deck edited.pptx --version <prior>
```

Every revision records what/why/before/after/source; version IDs and copies
make failed content/layout experiments recoverable. Do not discard the intended
current version or misreport a rollback test as the final delivered edit.

### 3. Export, evidence and visual checks

```bash
python3 "$S/exportoffice.py" --pptx deck.pptx --outdir previews \
  --report export_report.json
python3 "$S/validateppt.py" --spec deck.json --pptx deck.pptx \
  --export-report export_report.json --out validation.json
```

For an edited deck use `edited.pptx` and its actual evidence sidecar. Inspect
all changed slide PNGs and any slide whose layout/relationships/font rendering
could be affected. Check truncation, CJK/sub/superscripts, figures/captions,
source numbers/units, bullet depth, true template style and note distinction.
Raw XML preservation is supporting evidence, not proof of aesthetics or science.

### 4. Deliver versions honestly

Deliver one intended final PPTX (plus copies of required earlier versions only
if requested), PDF, all slide PNGs, spec, complete evidence mapping, export/
validation/visual-review reports and structural diff. `summary.json` includes
the editing mode, requested and actual changes, source and uncertainty ledger,
limitations, retained version/rollback information and genuine artifact paths.

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

If the starting deck or full source needed for evidence is absent, mark that
gap and any partial artifact accurately. Never replace it with invented context.
