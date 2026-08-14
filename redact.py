"""
redact.py

Usage:
    python redact.py Red_Herring_Prospectus.docx redacted_output.docx

What it does:
    1. Opens the docx (both the normal paragraphs and everything inside
       tables - most of the actual PII in this document sits in tables).
    2. For each paragraph, runs the detectors from pii_redactor/detectors.py
       and replaces whatever they find with a fake value from
       pii_redactor/fake_data.py, writing the replacement back into the
       original Word runs (so bold/italic/etc. formatting survives).
    3. Prints a summary of how many of each PII type were redacted.

A small extra: for tables that have an obvious column header like
"Name", "Address" or "DIN" (the director/promoter tables in this
document), the whole cell is redacted using that column's type instead
of relying on the generic detectors. Cell text in a table doesn't
repeat the column header ("Address: ...") the way a normal sentence
would, so the regex address-detector (which looks for that label)
would otherwise miss these cells completely.
"""

import re
import sys
import docx

from pii_redactor.detectors import find_all
from pii_redactor.fake_data import FakeMapper

# how much weight each PII type gets when two detections overlap -
# the more "structurally certain" a match is, the higher its priority
PRIORITY = {
    "ADDRESS": 100,
    "SSN": 95,
    "PAN": 95,
    "CREDIT_CARD": 95,
    "EMAIL": 92,
    "DATE_OF_BIRTH": 90,
    "DIN": 88,
    "PHONE": 85,
    "IP_ADDRESS": 80,
    "FULL_NAME": 70,
    "COMPANY_NAME": 60,
}


def resolve_overlaps(matches):
    """If two detectors both flag overlapping text, keep the higher
    priority one (ties broken by longer span, then earliest start)."""
    matches = sorted(matches, key=lambda m: (-PRIORITY.get(m.pii_type, 0), -(m.end - m.start), m.start))
    kept = []
    taken_ranges = []
    for m in matches:
        overlaps = any(not (m.end <= s or m.start >= e) for s, e in taken_ranges)
        if overlaps:
            continue
        kept.append(m)
        taken_ranges.append((m.start, m.end))
    kept.sort(key=lambda m: m.start)
    return kept


def get_replacement(match, mapper):
    fn = {
        "EMAIL": mapper.email,
        "PHONE": mapper.phone,
        "IP_ADDRESS": mapper.ip,
        "SSN": mapper.ssn,
        "PAN": mapper.pan,
        "DIN": mapper.din,
        "CREDIT_CARD": mapper.credit_card,
        "DATE_OF_BIRTH": mapper.dob,
        "ADDRESS": mapper.address,
        "COMPANY_NAME": mapper.company,
        "FULL_NAME": mapper.name,
    }[match.pii_type]
    return fn(match.text)


def redact_paragraph(paragraph, mapper, stats, redact_companies=True, force_type=None):
    """Redact one paragraph in place, editing its runs directly so the
    original formatting (bold, font, etc.) is kept."""
    runs = paragraph.runs
    if not runs:
        return
    full_text = "".join(r.text for r in runs)
    if not full_text.strip():
        return

    if force_type:
        # whole-cell redaction for a column we already know the type of
        # (e.g. the "Address" column in a directors table)
        replacement = get_replacement_for_type(force_type, full_text, mapper)
        winners = [SimpleMatch(0, len(full_text), full_text, force_type, replacement)]
    else:
        matches = find_all(full_text, redact_companies=redact_companies)
        winners = resolve_overlaps(matches)
        for m in winners:
            m.replacement = get_replacement(m, mapper)

    if not winners:
        return

    for m in winners:
        stats[m.pii_type] = stats.get(m.pii_type, 0) + 1

    # map global char offsets onto each run's original (start, end)
    run_spans = []
    pos = 0
    for r in runs:
        run_spans.append((pos, pos + len(r.text)))
        pos += len(r.text)

    edits_per_run = {i: [] for i in range(len(runs))}
    for m in winners:
        first_run_hit = True
        for i, (s, e) in enumerate(run_spans):
            if m.end <= s or m.start >= e:
                continue
            local_start = max(m.start, s) - s
            local_end = min(m.end, e) - s
            # put the full replacement text in the first run the match
            # touches, and blank out the matched part in the rest
            text_here = m.replacement if first_run_hit else ""
            edits_per_run[i].append((local_start, local_end, text_here))
            first_run_hit = False

    for i, r in enumerate(runs):
        edits = sorted(edits_per_run[i], key=lambda x: x[0], reverse=True)
        text = r.text
        for local_start, local_end, repl in edits:
            text = text[:local_start] + repl + text[local_end:]
        if edits:
            r.text = text


class SimpleMatch:
    def __init__(self, start, end, text, pii_type, replacement):
        self.start, self.end, self.text, self.pii_type = start, end, text, pii_type
        self.replacement = replacement


def get_replacement_for_type(pii_type, text, mapper):
    fn = {
        "ADDRESS": mapper.address,
        "FULL_NAME": mapper.name,
        "DIN": mapper.din,
        "EMAIL": mapper.email,
        "PHONE": mapper.phone,
        "COMPANY_NAME": mapper.company,
    }[pii_type]
    return fn(text)


# Column headers (lowercased) that tell us a whole column should be
# redacted as one type, without needing the generic detectors to fire.
COLUMN_TYPE_HINTS = [
    (("address",), "ADDRESS"),
    (("din",), "DIN"),
    (("entity",), "COMPANY_NAME"),  # "Name of entity" (litigation tables) is a company, not a person
    (("name",), "FULL_NAME"),  # catches "Name", "Name of the Promoter", etc.
    (("email",), "EMAIL"),
    (("telephone", "phone", "contact no"), "PHONE"),
]


def guess_column_type(header_text):
    header = header_text.strip().lower()
    for keywords, pii_type in COLUMN_TYPE_HINTS:
        # word-boundary match - "din" as a substring would otherwise also
        # match unrelated words like "trading" or "funding"
        if any(re.search(r"\b" + re.escape(kw) + r"\b", header) for kw in keywords):
            return pii_type
    return None


FINANCIAL_MARKERS_RE = re.compile(r"₹|crore|lakh|% of|per equity share|face value", re.I)


def table_is_safe_for_column_forcing(table, header_cells):
    """Column-forcing (redact the whole cell based on what its column
    header says) works well for clean, single-purpose tables like the
    director/promoter tables. It's dangerous on this document's cover
    page table, which packs several visually-different sections (office
    details, issue size, promoter shareholding) into one physical docx
    table via merged cells - reusing row-0's column meaning for every
    row below there would overwrite unrelated financial figures with
    made-up phone numbers. So we only allow it when:
      - the header row has short, mostly-distinct labels (not a repeated
        merged-cell artifact), and
      - nothing in the table looks like a financial figure, which is a
        cheap signal that we've wandered into a mixed-content table.
    """
    texts = [c.text.strip() for c in header_cells]
    non_empty = [t for t in texts if t]
    if len(non_empty) < 2 or any(len(t) > 60 for t in non_empty):
        return False
    if len(set(non_empty)) < max(2, len(non_empty) // 2):
        return False  # repeated text -> merged header cells, not real columns

    for row in table.rows:
        for cell in row.cells:
            if FINANCIAL_MARKERS_RE.search(cell.text):
                return False
    return True


def process_table(table, mapper, stats, redact_companies):
    if not table.rows:
        return
    header_cells = table.rows[0].cells
    if table_is_safe_for_column_forcing(table, header_cells):
        column_types = [guess_column_type(c.text) for c in header_cells]
    else:
        column_types = [None] * len(header_cells)
    if not any(column_types):
        column_types = [None] * len(header_cells)

    for row_idx, row in enumerate(table.rows):
        for col_idx, cell in enumerate(row.cells):
            col_type = column_types[col_idx] if col_idx < len(column_types) else None
            # never force-redact the header row itself
            force = col_type if row_idx > 0 else None
            for para in cell.paragraphs:
                redact_paragraph(para, mapper, stats, redact_companies, force_type=force)


def redact_docx(input_path, output_path, redact_companies=True):
    doc = docx.Document(input_path)
    mapper = FakeMapper()
    stats = {}

    for para in doc.paragraphs:
        redact_paragraph(para, mapper, stats, redact_companies)

    for table in doc.tables:
        process_table(table, mapper, stats, redact_companies)

    doc.save(output_path)
    return stats


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print("Usage: python redact.py <input.docx> <output.docx>")
        sys.exit(1)

    input_path, output_path = sys.argv[1], sys.argv[2]
    stats = redact_docx(input_path, output_path)

    print(f"\nRedacted {input_path} -> {output_path}\n")
    print("PII redacted by type:")
    for pii_type, count in sorted(stats.items(), key=lambda x: -x[1]):
        print(f"  {pii_type:15s} {count}")
    print(f"\nTotal redactions: {sum(stats.values())}")
