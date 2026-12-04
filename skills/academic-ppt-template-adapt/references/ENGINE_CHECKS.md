# Engine regression checks

## Reproduce

From this skill directory:

```bash
python tests/smoke_test.py
```

The suite uses only temporary synthetic fixtures and removes them afterwards.
It performs no network access and packages no case-specific scientific answer.
A dependency-related skip is reported as `BLOCKED` in the test reason; the test
runner exits nonzero on errors or failures and does not substitute a fake PPTX,
PDF, or PNG.

## Verified local run

On 2026-12-04, the expanded suite completed **24 tests in 9.029 seconds: OK**
with no skips. Runtime: python-pptx 1.0.2, Pillow 12.2.0, pypdf 6.10.2,
LibreOffice 24.2.7.2, and pdftoppm 24.02.0.

The tests cover:

- null and invalid layout selectors, exact name/part selection, duplicate-name
  ambiguity across fake masters, and real saved-PPTX layout-part bindings;
- required real-template input, inherited body run size and paragraph spacing,
  local fitting overrides, and readable-minimum rejection;
- real picture/content caption placeholders, uncropped aspect-preserving image
  insertion, native-chart captions, caption-only edits, and image replacement
  without stale or duplicate captions;
- unsupported multi-slot allocation rejection, notes-only adaptation and diff,
  and stale evidence-map rejection;
- real LibreOffice PDF and pdftoppm PNG export, `pptx_sha256` binding, stale and
  hashless export-report rejection, missing-preview rejection, and a clean full
  `validateppt` flow;
- resultkit requirement echoes and missing values becoming null/unresolved,
  unresolved fields blocking `--strict`, strict success with a valid artifact,
  case-ID mismatch failure, bare-string artifact normalization, and preservation
  of summary/provenance fields.

## Boundaries

These are synthetic regression tests, not certification of arbitrary templates,
scientific claims, visual quality, or Microsoft PowerPoint rendering. The stock
synthetic template cannot exercise every custom master, placeholder, SmartArt,
OLE, animation, or font configuration. Multi-master disambiguation is unit-tested
with fake layout objects; the real PPTX tests use one stock master. Text fitting
uses estimates because effective inherited typography and final line breaking
are renderer-dependent. Real exported previews and source evidence still require
human review.
