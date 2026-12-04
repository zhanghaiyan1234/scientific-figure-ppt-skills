# Source-bound editable academic PPT engine

These three modules are shared infrastructure for paper-to-slides, template
application, generation/editing, and QA/export skills. They do **not** read a
paper, infer a scientific narrative, or certify that a claim is true. The
calling skill must read the complete supplied source, avoid unsupported outside
facts, and provide claims, evidence, notes, and uncertainty records in JSON.

## Files

- `deckkit.py`: inspect/build/adapt/diff/version/rollback.
- `validateppt.py`: mechanical structure, provenance, numeric-string, template,
  readability, font/crop, and render checks.
- `exportoffice.py`: isolated LibreOffice PDF export and `pdftoppm` PNG previews.
- `tests/smoke_test.py`: synthetic regression tests using a real temporary template and built PPTX; no case answers are packaged. See `ENGINE_CHECKS.md` for the executed scope and boundaries.

Requires `python-pptx` and Pillow. Rendering requires LibreOffice (`libreoffice`
or `soffice`) and `pdftoppm`; `pdfinfo`, `pdftotext`, and `fc-match` enable extra
checks when present.

## Build workflow

```bash
python deckkit.py build --spec deck.json --out output/talk.pptx
python deckkit.py inspect output/talk.pptx --json output/inspection.json
python exportoffice.py --pptx output/talk.pptx --outdir output \
  --report output/export_report.json
python validateppt.py --spec deck.json --pptx output/talk.pptx \
  --export-report output/export_report.json --out output/validation.json
```

A build writes `talk_evidence.json` (schema version 3), including one record per
page, requested/resolved layout name/index and layout part, saved-PPTX
`layout_binding` evidence, claim, evidence, notes/content hashes, image
hash/caption target, native chart data snapshot, fitting decisions, change
records, request timing, and uncertainty. By default the CLI also writes rollback snapshots under
`.talk.deckkit_versions/`. Use `--no-version` only when storage policy forbids
snapshots.

### Spec schema

```json
{
  "synthetic": false,
  "title": "Talk title",
  "template": "/input/actual_master_layout_template.pptx",
  "audience": "reviewers",
  "time_min": 10,
  "slide_count": 6,
  "page_limit": 6,
  "uncertainty": ["Any deck-wide unresolved source ambiguity"],
  "sources": [
    {"doc": "paper.pdf", "text_path": "/work/paper.txt"}
  ],
  "slides": [
    {
      "layout": "title",
      "title": "Source-supported title",
      "subtitle": "Author / venue copied from source",
      "claim": "The single proposition this slide communicates.",
      "notes": "Transition and emphasis; not a repeat of visible bullets.",
      "minutes": 0.5,
      "evidence": {
        "doc": "paper.pdf", "page": 1, "section": "Abstract",
        "figure": null, "table": null,
        "quote": "Verbatim supporting source sentence."
      }
    },
    {
      "layout": "content",
      "layout_name": null,
      "layout_index": null,
      "title": "Result with a native chart",
      "claim": "A claim whose displayed numbers occur in the cited quote/text.",
      "body": ["Short editable point", {"text": "Nested point", "level": 1}],
      "font_size": 18,
      "min_font_size": 16,
      "title_font_size": 44,
      "min_title_font_size": 20,
      "chart": {
        "type": "column",
        "categories": ["A", "B"],
        "series": [{"name": "Source series", "values": [1.2, 3.4]}],
        "title": "Verbatim source quantity",
        "x_axis_title": "Condition",
        "y_axis_title": "Unit copied from source",
        "caption": "Editable native chart; data located in Table 2."
      },
      "notes": "Explain interpretation, transition, and likely question.",
      "minutes": 2,
      "uncertainty": ["Permitted null denotes a missing source value"],
      "evidence": [{
        "doc": "paper.pdf", "page": 8, "section": "Results 3.2",
        "figure": null, "table": "Table 2",
        "quote": "Verbatim text containing 1.2 and 3.4."
      }]
    },
    {
      "layout": "content",
      "title": "Source figure",
      "claim": "A bounded interpretation supported by the cited figure.",
      "body": ["Optional left-hand body point"],
      "image": {
        "path": "/work/Figure3.png",
        "caption": "Figure 3, copied from the supplied source; caption here.",
        "alt_text": "Accessible source-figure description"
      },
      "notes": "Point out what can and cannot be read from this bitmap.",
      "minutes": 1.5,
      "evidence": {"doc": "paper.pdf", "page": 9, "figure": "Figure 3",
                   "quote": "Caption or supporting source sentence."}
    }
  ],
  "qa_slides": []
}
```

`request: {audience, time_min, slide_count, page_limit}` may be used instead of
top-level request fields. `max_slides` and `exact_slides` are accepted aliases;
conflicting top-level and request audience/time values are rejected. QA slides
are full slide objects appended after `slides`, and count toward exact/page and
time limits. Every slide—including title and Q&A—requires a title, one claim,
meaningful notes, and evidence. `minutes` should be explicit on every slide;
missing allocations are warned, and allocated time cannot exceed `time_min`.

`layout` is a logical alias (`title`, `section`, `content`, `two_content`,
`comparison`, `title_only`, `picture`, `blank`). Prefer `layout_name` for an exact
custom template slot, `layout_index` for a known inspected slot, or
`layout_part` for a stable package-part identity. Exact selector precedence is
`layout_part` > `layout_name` > `layout_index`; `layout_master_index` scopes a
name/index when masters contain duplicate names. Explicit JSON `null` for
`layout_name`/`layout_index` means unspecified, not index zero. Ambiguous exact
names and invalid indexes fail rather than guessing. Alias/default fallbacks are
recorded and rejected by template-inheritance validation. Template example
slides are removed without discarding masters/layouts/themes.

For comparison/two-content slots, `bodies` is a non-empty list of
`{"placeholder_idx": 1, "body": [...]}` objects and is mutually exclusive with
`body`; every requested real slot must exist. `caption_placeholder_idx` can
select a caption slot explicitly. Otherwise the builder avoids slots already
used for text/visual geometry and uses a suitable remaining placeholder when
one exists, or a contained figure plus editable caption textbox when none does.
Charts use the same single-caption rule. Font family/color and placeholder
styling remain attached to the template; local size changes are used only for
explicit sizing or fitting body, long titles, subtitles, and captions.

### Source and chart boundaries

- Evidence accepts an object or list. `doc` and at least one locator (`page`,
  `figure`, `table`, `quote`, `section`, `source_text`, or `source_text_path`)
  are required on every slide.
- Quotes should be verbatim. Numbers, units, signs, and qualifiers must not be
  silently replaced by rounded or remembered values.
- Charts are created **only** from the supplied `series` values/points. Supported
  types: `bar`, `column`, `line`, `pie`, and `scatter`. Category counts must
  match. Nulls, NaN, infinity, and entirely empty series are handled explicitly
  or rejected; no curve is reverse-engineered from a bitmap.
- Use `image` for exact source figures. Images are checked with Pillow, contained
  without crop or aspect distortion, given alt text, and assigned a separate
  editable caption. An image and native chart are mutually exclusive per slide.
- Content too long for the readable minimum causes an error requiring a human
  to shorten or split it. The builder never indefinitely shrinks CJK text.
- With `font_size: null` or omitted, body runs and paragraph spacing remain
  inherited when they fit an 18 pt **estimation assumption**; the builder does
  not unconditionally write 18 pt or 4 pt spacing. If that estimate overflows,
  local size/4 pt spacing overrides are applied down to the 16 pt default
  minimum (absolute minimum 14). An explicit numeric `font_size` requests local
  sizing. Titles use a conservative 44 pt fitting estimate with a 20 pt minimum;
  captions never go below 10 pt. python-pptx does not expose every effective
  inherited value, so these are estimates and do not guarantee renderer parity.

For numeric grounding, validation compares displayed numeric tokens with
available text from evidence quotes, `source_text`, `source_text_path`, or
`sources[].text/text_path`. A local text/Markdown/CSV `doc` is read directly; a
local PDF is extracted with `pdftotext`, page-scoped when an integer page is
provided. Missing or mismatching strings produce warnings, not a truth claim.
Units, transformed values, and entailment always require manual review.

## Local adaptation of a supplied deck

Adaptation requires the original per-page evidence map. An arbitrary deck
without one cannot be made source-bound by blindly changing its text; supply
`--evidence existing_evidence.json` after constructing/auditing that map.

```json
{
  "edits": [
    {
      "slide": 2,
      "title": "Locally changed title",
      "body": ["Replacement bullets in the existing placeholder"],
      "notes": "New separated speaker notes for the edited page.",
      "claim": "Updated source-supported page proposition.",
      "evidence": {"doc": "paper.pdf", "page": 4, "quote": "New support."},
      "minutes": 1.0,
      "uncertainty": []
    },
    {
      "slide": 4,
      "image": {
        "path": "/work/replacement.png",
        "shape_name": "deckkit_source_figure",
        "caption": "Replacement source figure with editable caption."
      }
    }
  ]
}
```

```bash
python deckkit.py adapt --deck original.pptx --edits edits.json \
  --out adapted.pptx --evidence original_evidence.json
python deckkit.py diff original.pptx adapted.pptx --json adapt_diff.json
```

Allowed local fields are title, body, notes, caption/image replacement, claim,
evidence, minutes, uncertainty, and fit/placeholder selectors. A caption-only
edit updates the evidence-bound caption object (including a chart caption) and
fails if no unambiguous object exists; it is not silently ignored. A replacement
image targets the first picture unless `shape_name` is supplied and reuses the
evidence-bound caption target. `caption_shape_name` inside an image object or
`caption_placeholder_idx` can disambiguate externally authored decks. Slide
addition, deletion, reordering, arbitrary layout restructuring, and global
redesign are intentionally rejected. Existing figure parts on unedited pages
are retained.

After saving, the adapter restores original raw `ppt/slides/slideN.xml`, their
relationships, and associated notes parts for every unedited page, then compares
SHA256 values and reopens the result. This provides byte-comparable unedited
slide content, not byte-identical whole packages: core metadata, content types,
and package ordering can legitimately change. Same-path adaptation is safe; the
original is snapshotted before replacement. A separate output path is still
recommended for review.

When validating an adapted deck, supply an adapted spec whose titles/claims and
slide order match it. The structural diff and evidence map are available even
before that content audit.

## Diff, versions, and rollback

```bash
python deckkit.py versions --deck adapted.pptx
python deckkit.py rollback --deck adapted.pptx --version v001
python deckkit.py diff original.pptx adapted.pptx
```

`inspect` exposes per-slide text/notes/placeholders/pictures and XML hashes,
master/layout placeholder inventories, theme part hashes/typefaces, slide
count, notes counts, and whole-file SHA256. `diff` reports added/removed/changed
pages, text/notes/layout/picture changes, and theme equality. Notes-only edits
count as changed pages and are labelled `notes_only`. Each version holds
`deck.pptx`, its evidence map when present, and metadata. Rollback first backs
up the current state, then restores the requested PPTX and evidence map.

## Export and validation semantics

LibreOffice uses an isolated temporary profile, timeout, captured diagnostics,
staging, PDF signature/page checks, and an expected PPTX page count. PNGs are
created only from the real PDF using `pdftoppm`, then decoded and counted.
`export_report.json` is `success`, `partial` (real PDF exists but previews fail),
or `failed`; no simulated Pillow slide is passed off as an Office render. The
report records input `pptx_sha256` plus PDF/PNG hashes. Validation rejects a
report without that input hash or whose hash differs from the PPTX being
validated, so stale previews cannot validate a newer deck. Exit status is 0 only
for full success unless `--allow-partial` is explicit.

Validation fails for structural/request/evidence/preview problems and reports
separate warnings for estimated overflow, crop, out-of-bounds shapes, font
substitution, and unconfirmed numeric strings. `--skip-preview-check` is for
intermediate work only. `--pdf` plus `--preview-dir` can be used instead of an
export report. A final deck should have both real PDF and one PNG per slide.
`science_certification` is always false.

## Development verification

Run `python tests/smoke_test.py` from the skill root. The suite creates temporary
synthetic templates, PPTX files, figures and contracts, and removes them after
each test. With python-pptx, Pillow, LibreOffice and pdftoppm installed it
exercises real PPTX building, saved layout bindings, inherited typography,
placeholder captions and edits, notes-only diffs, PDF/PNG export and stale-report
rejection, plus resultkit strict/non-strict contracts. Missing optional runtime
programs produce explicit skipped/BLOCKED tests rather than imitated artifacts.
See `ENGINE_CHECKS.md` for the latest local run. These checks do not certify a
paper's scientific narrative or any arbitrary supplied template. Inspect every
generated PNG in addition to running the applicable mechanical checks.

## Known limits

- python-pptx cannot calculate PowerPoint's final line breaking or detect every
  inherited font/line-spacing rule. LibreOffice may reflow differently from
  Microsoft PowerPoint; preview warnings are prompts for visual review.
- Caption identity is reliable for deckkit evidence-bound captions. For an
  externally authored deck without target/text evidence, prefix/geometry
  heuristics can be ambiguous; supply a caption selector and inspect the edit.
- Validation checks traceability and literal numeric strings, not whether a
  quote entails a claim or whether the experiment is valid.
- Raw unedited-slide preservation applies to slide/notes parts. Changing theme,
  masters, embedded OLE objects, animations, SmartArt, or arbitrary XML is not a
  supported LOCAL edit. Such content is preserved when unedited but not deeply
  certified semantically by this toolkit.
- The test uses fixture values and fixture pixels, never scientific source data.
