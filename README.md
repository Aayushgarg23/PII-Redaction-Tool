# PII Redaction Tool

## Approach
Hybrid detection: **regex** for PII types with a fixed shape (email, phone,
IP, SSN/PAN, credit card via Luhn check, DIN, and address blocks anchored on
a label like "Registered Office:" + a 6-digit PIN code), and **spaCy NER**
(`en_core_web_sm`) for full names and company names, which don't have a
fixed shape. When two detections overlap, a priority order picks the more
"structurally certain" one (e.g. a labelled address wins over a name that
happens to sit inside it). Matches are replaced in-place inside the original
Word runs (not by flattening the paragraph), so bold/italic formatting
survives. Replacement values come from `Faker`, cached so the same original
value always maps to the same fake value everywhere in the document.

For tables (most of the real PII in this document - director names,
DINs, addresses - lives in tables, not prose), the tool first checks if a
table has a genuine short-label header row (e.g. `Name | Designation | DIN |
Address`). If so, whole cells are redacted based on their column, since a
table cell like `00135070` in a `DIN` column doesn't repeat the word "DIN"
the way a sentence would. This check deliberately backs off on any table
that contains financial figures (₹, crore, lakh, etc.) - this document's
cover page packs several different mini-tables into one physical Word table
via merged cells, and blindly reusing row-0's column meaning for every row
below it was overwriting unrelated financial figures with fake phone
numbers during testing. That table now falls back to the generic per-cell
detectors instead.

## Why PAN and DIN were added
The assignment asks for SSNs, which are a US concept. This is an Indian
document, so there are zero real SSNs in it - the closest Indian equivalent
of a personal national ID is a **PAN** number, which the tool also detects
under the same "national ID" family. It also detects **DIN** (Director
Identification Number), which isn't in the assignment's list but 1:1
identifies a specific individual (a company director) in this document.

## Explicit choices on borderline cases (precision vs. recall)
- **The Issuer's own name** ("KSH International Limited") is *not* redacted.
  The whole document is about this company; redacting its own name every
  time would make the output unreadable and isn't the kind of exposure this
  exercise is about (comparable to redacting "Apple" from an Apple 10-K).
  Well-known regulators/exchanges (SEBI, RBI, NSE, BSE) and named statutes
  are excluded for the same reason - they're public institutional facts,
  not personal PII. All *other* company names (banks, law firms,
  subsidiaries, litigation counterparties) are redacted.
- **Bare 10-digit numbers are not treated as phone numbers.** This is a
  numbers-heavy financial filing (share counts, crore/lakh figures,
  registration numbers), so a phone match requires a `+91`/`91` country
  code or an STD-style `0XX-XXXXXXX` prefix. This trades some recall
  (a phone number written with neither marker would be missed) for a
  large precision gain.
- **ALL-CAPS spans are skipped by the NER detector.** spaCy's small model
  produces frequent false positives on this document's ALL-CAPS section
  headings and defined terms (e.g. it tagged "DEFINITIONS AND
  ABBREVIATIONS" and "RED HERRING PROSPECTUS" as company names during
  testing). The trade-off is a real miss: the repeated "OUR PROMOTERS:
  KUSHAL SUBBAYYA HEGDE, ..." banner is genuine PII and is *not* caught
  by NER because it's set in all-caps. The same names are caught wherever
  they appear in normal sentence case elsewhere in the document.

## Known false positives / false negatives
- **False positive:** spaCy occasionally tags a capitalised legal term as
  a name (e.g. "Offer" in "Fresh Issue and Offer for Sale") - a small
  stopword list filters the ones observed during testing, but this is not
  exhaustive.
- **False negative:** a name with no surrounding sentence (e.g. a bare
  director name sitting alone in a table cell with no other context) is
  sometimes missed by spaCy, which leans on sentence context to recognise
  names. See the evaluation report for the measured recall on this.
- **False negative:** a DIN with no literal word "DIN" next to it (e.g. a
  bare `00135070` in a table cell whose only context is its column header)
  is out of reach for the regex detector by design, in tables where the
  column isn't confidently identified as a DIN column.

## Files
- `redact.py` - entry point (`python redact.py input.docx output.docx`)
- `pii_redactor/detectors.py` - all detection logic (regex + spaCy)
- `pii_redactor/fake_data.py` - fake value generation with consistent caching
- `evaluate.py` - evaluation harness (see EVALUATION_REPORT.md)
