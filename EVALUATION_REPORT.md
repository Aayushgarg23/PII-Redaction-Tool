# Evaluation Report - PII Redaction Tool

## Why this evaluation approach
There's no existing "answer key" for PII in `Red_Herring_Prospectus.docx`,
so the evaluation set was built by hand: 15 real snippets pulled directly
from the document (cover-page contact block, registered/corporate office
address, bank contact emails and names, four full rows from the director
table, a company-history sentence, one litigation-table entity), with every
PII span marked by hand. The detectors are then run on the exact same text
and scored against those marks. Four synthetic examples cover PII types
(SSN, credit card, IP address, DOB) that this specific document happens to
contain zero real instances of - it's an Indian IPO filing, not the kind of
document that would ever have a US SSN or a card number in it - so recall on
those types can't be measured against real instances, only demonstrated on
constructed ones.

## Metric definition
**Character-level** precision / recall / F1 / accuracy, not whole-span exact
match. For every character in a sample: is it part of a hand-marked PII span
(gold), and did the tool redact it (predicted)?

- `TP` = PII characters correctly redacted
- `FP` = non-PII characters wrongly redacted
- `FN` = PII characters missed
- `TN` = non-PII characters correctly left alone
- `precision = TP / (TP + FP)`, `recall = TP / (TP + FN)`
- `accuracy = (TP + TN) / (TP + TN + FP + FN)`

Character-level scoring was chosen over exact-span match because a detector
that redacts a phone number but clips its last digit is *mostly* right, not
a total miss - which is what strict span matching would score it as.

## Results - hand-labelled sample (real document text)

| Metric | Value |
|---|---|
| Precision | 0.997 |
| Recall | 0.908 |
| F1 | 0.950 |
| Accuracy | 0.935 |

Recall by PII type (share of gold-labelled characters correctly redacted):

| Type | Recall |
|---|---|
| EMAIL | 1.000 |
| PHONE | 1.000 |
| COMPANY_NAME | 1.000 |
| ADDRESS | 0.947 |
| FULL_NAME | 0.625 |

**Precision is very high (0.997)** - almost nothing that shouldn't have been
redacted, was. The one recall gap worth flagging is **FULL_NAME (0.625)**:
spaCy's NER leans on sentence context to recognise a name, and a few of the
director names tested were bare table-cell text with no surrounding
sentence (just the name, alone, in a cell) - those were missed. The same
names are reliably caught wherever they occur inside a normal sentence
elsewhere in the document (e.g. the "Contact Person: Eric Bacha/ Sachin
Gawade/ ..." line scored 1.000). This is a genuine limitation of NER-based
name detection on sparse table content, not a bug - documented in the
README as a known trade-off rather than hidden.

## Results - synthetic examples (SSN / credit card / IP / DOB)

| Metric | Value |
|---|---|
| Precision | 0.778 |
| Recall | 1.000 |
| F1 | 0.875 |

All four types were caught (recall 1.000). Precision on this small sample
is pulled down by the DOB detector, which intentionally redacts the
*label plus the date* together (e.g. "Date of Birth: 14 March 1990") rather
than just the date - so a few extra "label" characters get flagged as
redacted beyond the gold span, which only marked the date itself. This is a
deliberate choice, not an error: redacting the date alone while leaving
"Date of Birth:" sitting right in front of it would still tell a reader
exactly what that fake date represents.

## How this generalises: running the tool on the whole document
On the full `Red_Herring_Prospectus.docx` (1,006 paragraphs + 76 tables),
the tool made 2,594 redactions:

| Type | Count |
|---|---|
| COMPANY_NAME | 1,526 |
| FULL_NAME | 906 |
| EMAIL | 70 |
| PHONE | 48 |
| ADDRESS | 36 |
| DIN | 8 |

COMPANY_NAME and FULL_NAME dominate because this is a 400+ page document
that names dozens of banks, law firms, subsidiaries, and individuals
repeatedly throughout - not because of a detection bug. Two safety checks
were added after visually inspecting an early full-document run
(rendered to PDF and eyeballed page by page) that caught real problems
before they made it into a final version:
1. ALL-CAPS text is excluded from NER, after spaCy tagged section
   headings like "DEFINITIONS AND ABBREVIATIONS" and even the document's
   own title, "RED HERRING PROSPECTUS", as company names in an early run.
2. Table column-forcing (redacting a whole cell based on its column
   header) is disabled for any table that contains a financial figure
   (₹, crore, lakh). Without this, the tool's own column-header heuristic
   mis-fired on the cover page's merged-cell table, overwriting the
   Fresh Issue / Offer for Sale amounts with made-up phone numbers.

## How to reproduce
```
python evaluate.py
```
runs both the hand-labelled sample and the synthetic examples and prints
the tables above.
