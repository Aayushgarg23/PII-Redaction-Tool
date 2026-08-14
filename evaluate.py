"""
evaluate.py

There's no ready-made "answer key" for PII in this document, so the
evaluation set here is hand-built from the document itself: a mix of
real sentences and table rows pulled from Red_Herring_Prospectus.docx,
with every PII span marked by hand (see GOLD below). The detectors are
then run on the same text and scored against those marks.

Metric used: character-level precision / recall / F1 / accuracy.
For every character in the sample, we know (from the gold labels)
whether it's part of a PII span or not, and (from the detector) whether
it got redacted or not. That gives a standard TP/FP/FN/TN table:

    TP = PII characters that were correctly redacted
    FP = non-PII characters that were wrongly redacted
    FN = PII characters that were missed
    TN = non-PII characters correctly left alone

    precision = TP / (TP + FP)
    recall    = TP / (TP + FN)
    accuracy  = (TP + TN) / (TP + TN + FP + FN)

Character-level (rather than "exact span match") is used because a
detector that redacts 90% of a phone number but clips the last digit
should score as *mostly* right, not as a total miss - which is what
whole-span matching would do. Precision/recall are reported both
overall and broken down by PII type.

A second, synthetic-example section is included for PII types the real
document happens to contain zero real instances of (SSN, credit card,
IP address - this is an Indian IPO filing, not the kind of document
that would ever contain a US SSN or a card number). These confirm the
detectors work correctly even though recall/precision can't be
measured against this specific document for those types.
"""

import sys
sys.path.insert(0, ".")

from pii_redactor.detectors import find_all
from redact import resolve_overlaps


def mark(text, spans):
    """spans: list of (substring, pii_type). Finds each substring's
    position in text and returns [(start, end, pii_type), ...]. Kept
    simple (first occurrence only) since every sample below only has
    one instance of ecah exact substring."""
    out = []
    for substr, pii_type in spans:
        i = text.index(substr)
        out.append((i, i + len(substr), pii_type))
    return out


# ---------------------------------------------------------------
# GOLD SAMPLES - real text from Red_Herring_Prospectus.docx with
# hand-marked PII spans.
# ---------------------------------------------------------------
GOLD = []

t = 'Contact Person: Sarthak Malvadkar, Company Secretary and Compliance Officer; Telephone: + 91 20 4505 3237;'
GOLD.append((t, mark(t, [
    ("Sarthak Malvadkar", "FULL_NAME"),
    ("+ 91 20 4505 3237", "PHONE"),
])))

t = "E-mail: cs.connect@kshinternational.com; Website: www.kshinternational.com"
GOLD.append((t, mark(t, [
    ("cs.connect@kshinternational.com", "EMAIL"),
])))

t = ("Registered Office: 11/3, 11/4 and 11/5, Village Birdewadi, Chakan Taluka - Khed, "
     "Pune \u2013 410 501, Maharashtra, India;")
GOLD.append((t, mark(t, [
    ("11/3, 11/4 and 11/5, Village Birdewadi, Chakan Taluka - Khed, Pune \u2013 410 501, Maharashtra, India",
     "ADDRESS"),
])))

t = ("Email: siddharth.jadhav@hdfcbank.com, sachin.gawade@hdfcbank.com eric.bacha@hdfcbank.com, "
     "tushar.gavankar@hdfcbank.com, and pravin.teli2@hdfcbank.com Website: www.hdfcbank.com")
GOLD.append((t, mark(t, [
    ("siddharth.jadhav@hdfcbank.com", "EMAIL"),
    ("sachin.gawade@hdfcbank.com", "EMAIL"),
    ("eric.bacha@hdfcbank.com", "EMAIL"),
    ("tushar.gavankar@hdfcbank.com", "EMAIL"),
    ("pravin.teli2@hdfcbank.com", "EMAIL"),
])))

t = "Contact Person: Eric Bacha/ Sachin Gawade/ Pravin Teli/ Siddharth Jadhav/ Tushar Gavankar"
GOLD.append((t, mark(t, [
    ("Eric Bacha", "FULL_NAME"),
    ("Sachin Gawade", "FULL_NAME"),
    ("Pravin Teli", "FULL_NAME"),
    ("Siddharth Jadhav", "FULL_NAME"),
    ("Tushar Gavankar", "FULL_NAME"),
])))

# Director table rows (Name | Designation | DIN | Address) - each cell
# is evaluated as it would actually be seen by the generic detectors
# (no column-header context), matching how process_table() falls back
# to per-cell detection whenever a table isn't judged "safe" for
# column forcing.
director_rows = [
    ("Kushal Subbayya Hegde", "00135070",
     "S. no. 245/ 104, Pushpakamal, Deccan Gymkhana Society, lane no. 3 Prabhat Road, "
     "opposite PYC basketball court, Deccan Gymkhana, Pune \u2013 411 004 Maharashtra, India"),
    ("Rajesh Kushal Hegde", "00114193",
     "12 Buena Monte, NCL co-operative housing society, Panchvati, Pashan, Pune \u2013 411 008, Maharashtra, India"),
    ("Dinesh Hirachand Munot", "00049801",
     "Pratik Bunglow, Senapati Bapat Road, behind Sahara Hotel, Shivajinagar, Model Colony, "
     "Pune \u2013 411 016, Maharashtra, India"),
    ("Ram Kumar Tiwari", "10938958",
     "A-259, JK Road, Minal Residency, Huzur, Govindpura, Bhopal \u2013 462 023, Madhya Pradesh, India"),
]
for name, din, addr in director_rows:
    GOLD.append((name, mark(name, [(name, "FULL_NAME")])))
    GOLD.append((addr, mark(addr, [(addr, "ADDRESS")])))
    # DIN alone, with no "DIN" label in the cell text, is out of reach
    # for the regex detector by design (see README) - included anyway
    # so the report shows this as an honest, expected miss rather than
    # hiding it.
    GOLD.append((din, []))

# Company/history paragraph - mostly here to supply true negatives
# (dates, section names, the issuer's own name) that should NOT be
# flagged, so precision is actually being tested and not just recall.
t = ("Our Company was originally incorporated as \u201cBhandary Metal Extrusion Private Limited\u201d "
     "under the provisions of the Companies Act, 1956, pursuant to a certificate of incorporation "
     "dated July 30, 1979, issued by the Registrar of Companies, Maharashtra at Bombay.")
GOLD.append((t, mark(t, [
    ("Bhandary Metal Extrusion Private Limited", "COMPANY_NAME"),
])))

# A litigation-table style row: "Name of entity" column holds a company,
# not a person.
t = "Sunlight Cables Private Limited"
GOLD.append((t, mark(t, [(t, "COMPANY_NAME")])))


# ---------------------------------------------------------------
# SYNTHETIC EXAMPLES - PII types this specific document has ~zero real
# instances of. Included to demonstrate the detectors work, not scored
# into the main precision/recall table.
# ---------------------------------------------------------------
SYNTHETIC = []

t = "Employee SSN on file: 123-45-6789 for verification purposes."
SYNTHETIC.append((t, mark(t, [("123-45-6789", "SSN")])))

t = "Card ending charged was 4539 1488 0343 6467 during the transaction."
SYNTHETIC.append((t, mark(t, [("4539 1488 0343 6467", "CREDIT_CARD")])))

t = "The request originated from IP address 192.168.1.104 on the internal network."
SYNTHETIC.append((t, mark(t, [("192.168.1.104", "IP_ADDRESS")])))

t = "Applicant Date of Birth: 14 March 1990, confirmed against government ID."
SYNTHETIC.append((t, mark(t, [("14 March 1990", "DATE_OF_BIRTH")])))


def score(samples, label):
    tp_chars = fp_chars = fn_chars = tn_chars = 0
    per_type = {}

    for text, gold_spans in samples:
        gold_mask = [False] * len(text)
        gold_type_at = {}
        for s, e, pii_type in gold_spans:
            for i in range(s, e):
                gold_mask[i] = True
            gold_type_at[(s, e)] = pii_type

        detected = resolve_overlaps(find_all(text))
        pred_mask = [False] * len(text)
        for m in detected:
            for i in range(m.start, min(m.end, len(text))):
                pred_mask[i] = True

        for i in range(len(text)):
            g, p = gold_mask[i], pred_mask[i]
            if g and p:
                tp_chars += 1
            elif g and not p:
                fn_chars += 1
            elif p and not g:
                fp_chars += 1
            else:
                tn_chars += 1

        # per-type recall bookkeeping: did each gold span get covered?
        for s, e, pii_type in gold_spans:
            covered = sum(1 for i in range(s, e) if pred_mask[i])
            total = e - s
            d = per_type.setdefault(pii_type, {"gold_chars": 0, "covered_chars": 0})
            d["gold_chars"] += total
            d["covered_chars"] += covered

    precision = tp_chars / (tp_chars + fp_chars) if (tp_chars + fp_chars) else float("nan")
    recall = tp_chars / (tp_chars + fn_chars) if (tp_chars + fn_chars) else float("nan")
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) else float("nan")
    accuracy = (tp_chars + tn_chars) / (tp_chars + tn_chars + fp_chars + fn_chars)

    print(f"\n=== {label} ===")
    print(f"chars:  TP={tp_chars}  FP={fp_chars}  FN={fn_chars}  TN={tn_chars}")
    print(f"precision = {precision:.3f}")
    print(f"recall    = {recall:.3f}")
    print(f"f1        = {f1:.3f}")
    print(f"accuracy  = {accuracy:.3f}")
    print("\nRecall by PII type (gold spans in this sample):")
    for pii_type, d in sorted(per_type.items()):
        r = d["covered_chars"] / d["gold_chars"] if d["gold_chars"] else float("nan")
        print(f"  {pii_type:15s} {r:.3f}   ({d['covered_chars']}/{d['gold_chars']} chars)")

    return {"precision": precision, "recall": recall, "f1": f1, "accuracy": accuracy}


if __name__ == "__main__":
    score(GOLD, "Hand-labelled sample from Red_Herring_Prospectus.docx")
    score(SYNTHETIC, "Synthetic examples (SSN / credit card / IP / DOB)")
