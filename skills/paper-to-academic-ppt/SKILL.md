---
name: paper-to-academic-ppt
description: Turn a supplied scientific paper into an audience-aware, source-grounded editable academic presentation with real template layouts, properly cited visuals, meaningful speaker notes and rendered previews. Use for paper-to-slides or paper presentation tasks; do not use for formal statistical digitization, manuscript polishing, diagram-only tasks or arbitrary local deck editing.
---

# Paper to academic presentation

Translate a **complete paper** into a clear oral argument within the exact
page audience and time constraints. Do not merely summarize chapter headings
or maximize template decoration. Every slide carries a bounded claim, source
locator and notes; the final PPTX and real previews remain editable/reviewable.

## Required resources

Read `references/DECK_SCHEMA.md`, `references/EVIDENCE.md`,
`references/RUNTIME.md`, `references/VISUAL_QA.md`, and
`references/LIMITATIONS.md`.

## Non-negotiable rules

1. Read title/abstract/introduction/methods/results/discussion/limitations,
   figure captions, tables and relevant supplement. Do not invent mechanisms,
   statistical values, panel labels, references, sample counts or rounded effect
   sizes. The claim must stay within the actual study system and design.
2. One specific claim per slide; visible wording is presentation prose, not
   pasted paragraphs or generic headings. Notes add emphasis, transitions,
   interpretation limits and likely questions, not duplicated slide text.
3. Use the actual supplied template master/layout placeholders. Never create a
   default-theme deck and label it template adapted or flatten the template to
   a screenshot. Exact available custom layout slot is preferred over fallback.
4. Use actual paper figures with accurate identifying captions. Use editable
   native charts only with actual supplied numeric data; do not digitize source
   plots from screenshots or imply edited data are source observations.
5. Deliver real PPTX, PDF and PNG previews, evidence map and validation. State
   unsupported content, font/render issues and unresolved fields honestly.

## Efficient workflow

### 1. Contract, materials and template

Read `/input/case.json` and `/input/task.md`; extract `case_id`, exact audience,
language, time, slide count/page limit, paper(s), template, mandatory views and
contract fields. Do not replace fixed constraints with convenient defaults.
Create `/app/work/<case_id>/` then:

```bash
S=/skills/weekly-skill/scripts
python3 "$S/material_probe.py" --root /input --outdir /app/work/<case_id>/material
python3 "$S/deckkit.py" inspect /actual/template.pptx \
  --json /app/work/<case_id>/template_inspection.json
python3 -c "import pptx; from PIL import Image"
```

If the template inspection or dependencies fail, record exact cause; do not call
a separately styled default deck adaptation. Use extracted full-page text plus
original rendered pages for equations, figures and tables. Inspect all source
illustrations at full resolution before selecting them for slides.

### 2. Build an argument and evidence ledger

Make a table `question/gap | actual method | main result | supporting figure/
table | qualifier/uncertainty | audience relevance | candidate slide`. Record
verbatim quote, doc, page/section/figure/table/table cell independently of
layout. Distinguish reported observations from interpretations and proposed
future mechanism. Note excluded evidence and unsupported assumptions explicitly.

Allocate slides and minutes before rendering. A typical arc is: problem and
specific knowledge gap → study design/method sufficient for interpretation →
main result(s) supported by one or two decisive visuals → interpretation with
source bounds → limitations → conclusion. Choose order for this audience and
paper; don't force every heading if page count is small. Q&A/appendices count
toward exact/page/time constraints as the engine specifies. Reserve visuals for
important methods/results and captions/source IDs, not decorative icon tiles.

### 3. Write the deck specification

Use `deck.json` following `DECK_SCHEMA.md`. Set `template` to the actual file,
top-level or `request` audience, exact `time_min`, `slide_count`/`page_limit`,
sources with extracted text paths, global uncertainty. Each slide (including
title and Q&A) needs title, claim, meaningful notes, minutes and evidence.
Put concise editable bullet levels/text in layout placeholders; specify exact
`layout_name` or inspected `layout_index` where known.

Use `image.path` to reference extracted original figure files, `caption` with
actual source figure/panel and `alt_text`. For chart data include category/
series values exactly from the cited table and original quantity/unit caption.
Data and source figure are mutually exclusive on a slide. A bitmask-only plot
can be a cited source figure, not a falsely editable numeric chart. Technical
symbols, superscripts, gene/protein spelling and section-number references need
rendered-page checks rather than OCR assumptions.

### 4. Build, export and validate

```bash
python3 "$S/deckkit.py" build --spec deck.json --out deck.pptx
python3 "$S/exportoffice.py" --pptx deck.pptx --outdir previews \
  --report export_report.json
python3 "$S/validateppt.py" --spec deck.json --pptx deck.pptx \
  --export-report export_report.json --out validation.json
```

Run in `/app/work/<case_id>/`. The builder creates `deck_evidence.json` and
version snapshots. The exporter uses LibreOffice then `pdftoppm`; it reports
partial/fail when real previews cannot be generated rather than simulating a
slide image. Resolve contract/evidence/structure/numeric-string errors first,
then assess font substitutions/overflow warnings and actual render.

View **every slide PNG**, not just the title/contact sheet. Check page claim,
source figure readability, cover crop/aspect, captions, units, real template
spacing/spill, note coverage, result fact(s) against source and conclusions/
limitations. Correct content or layout and re-export. Keep a visual review
ledger per page. A mechanical pass is not certification of scientific truth
or PowerPoint pixel identity across applications.

### 5. Deliver with evidence and change record

Put PPTX, PDF, every slide PNG, deck spec, `deck_evidence.json`, export report,
validation and visual/source ledger in `/app/output/`. Write `summary.json`
with actual status, source roles, uncertainty, limitations, page counts,
artifacts and changes. `resultkit.py` preserves original contract fields while
recording genuinely supplied values and unresolved names.

```bash
python3 "$S/resultkit.py" --case /input/case.json --summary summary.json \
  --out /app/output/result.json --strict
```

Do not claim that source screenshots became editable charts or that slide text
without evidence is established science. Missing full source or renderability
requires a concrete limitation and partial status if necessary.
