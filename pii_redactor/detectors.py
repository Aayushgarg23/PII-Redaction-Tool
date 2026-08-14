"""
detectors.py

All the logic that finds PII in a piece of text lives here.
Two kinds of detection are used:

1. Regex rules for things that have a fixed shape - emails, phone
   numbers, IPs, credit cards, SSN/PAN, DOB, addresses.
2. spaCy's NER model for things that don't have a fixed shape - people's
   names and company names.

Each detector returns a list of matches in the same shape:
    (start, end, matched_text, pii_type)
so they can all be merged together later.
"""

import re
import spacy

nlp = spacy.load("en_core_web_sm", disable=["lemmatizer", "textcat"])


class Match:
    def __init__(self, start, end, text, pii_type):
        self.start = start
        self.end = end
        self.text = text
        self.pii_type = pii_type


# ---------------------------------------------------------------
# EMAIL
# ---------------------------------------------------------------
EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def find_emails(text):
    return [Match(m.start(), m.end(), m.group(), "EMAIL") for m in EMAIL_RE.finditer(text)]


# ---------------------------------------------------------------
# PHONE NUMBERS
# This document is full of plain numbers (crore/lakh figures, page
# numbers, registration numbers), so to keep precision reasonable we
# only treat a number as a phone if it has a +91 / 91 country code or
# a "0XX-XXXXXXX" STD-code style prefix. Plain 10-digit numbers with
# no such marker are NOT flagged - documented trade-off in README.
# ---------------------------------------------------------------
PHONE_RE = re.compile(
    r"(?<!\d)\+?\s?91[\s-]?(?:\(?\d{1,5}\)?[\s-]?){1,4}\d{2,4}(?!\d)"
    r"|(?<!\d)0\d{1,4}[\s-]\d{6,8}(?!\d)"
)


def find_phones(text):
    matches = []
    for m in PHONE_RE.finditer(text):
        digit_count = len(re.sub(r"\D", "", m.group()))
        if 10 <= digit_count <= 12:
            matches.append(Match(m.start(), m.end(), m.group(), "PHONE"))
    return matches


# ---------------------------------------------------------------
# IP ADDRESS
# ---------------------------------------------------------------
IP_RE = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")


def find_ips(text):
    return [Match(m.start(), m.end(), m.group(), "IP_ADDRESS") for m in IP_RE.finditer(text)]


# ---------------------------------------------------------------
# SSN + PAN
# The assignment asks for SSNs, which are a US concept. This is an
# Indian document, so there aren't going to be any real SSNs in it -
# the closest Indian equivalent is a PAN number (a permanent,
# individual tax ID). We detect both and label them the same PII
# family so the tool is still useful on Indian documents.
# ---------------------------------------------------------------
SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")


def find_national_ids(text):
    matches = [Match(m.start(), m.end(), m.group(), "SSN") for m in SSN_RE.finditer(text)]
    matches += [Match(m.start(), m.end(), m.group(), "PAN") for m in PAN_RE.finditer(text)]
    return matches


# DIN (Director Identification Number) - not in the assignment's list,
# but in THIS document it's a number that maps 1:1 to one person, same
# as an SSN would. Added it as a bonus category.
DIN_RE = re.compile(r"\bDIN\s*[:\-]?\s*(\d{7,8})\b", re.I)


def find_dins(text):
    matches = []
    for m in DIN_RE.finditer(text):
        matches.append(Match(m.start(1), m.end(1), m.group(1), "DIN"))
    return matches


# ---------------------------------------------------------------
# CREDIT CARD NUMBERS
# 13-19 digit runs, checked against the Luhn algorithm so we don't
# flag every long registration/ISIN number in this financial document.
# ---------------------------------------------------------------
CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")


def luhn_valid(digits):
    nums = [int(d) for d in digits]
    if not (13 <= len(nums) <= 19):
        return False
    total = 0
    parity = len(nums) % 2
    for i, n in enumerate(nums):
        if i % 2 == parity:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


def find_credit_cards(text):
    matches = []
    for m in CARD_RE.finditer(text):
        digits = re.sub(r"\D", "", m.group())
        if luhn_valid(digits):
            matches.append(Match(m.start(), m.end(), m.group(), "CREDIT_CARD"))
    return matches


# ---------------------------------------------------------------
# DATE OF BIRTH
# A date is only redacted as a DOB when it's clearly labelled as one -
# there are hundreds of unrelated dates in this document (incorporation
# dates, board resolutions, etc.) that should stay untouched.
# ---------------------------------------------------------------
DOB_RE = re.compile(
    r"(?:date of birth|d\.?o\.?b\.?|born on)\s*[:\-]?\s*"
    r"(\d{1,2}[\/\-.]\d{1,2}[\/\-.]\d{2,4}|\d{1,2}\s+\w+\s+\d{4})",
    re.I,
)


def find_dobs(text):
    return [Match(m.start(), m.end(), m.group(), "DATE_OF_BIRTH") for m in DOB_RE.finditer(text)]


# ---------------------------------------------------------------
# ADDRESSES
# Look for a labelling keyword (Registered Office / Corporate Office /
# Address / residing at...), then check there's a 6-digit PIN code
# within a short window after it. The PIN code confirms it's an actual
# postal address block, not just a city name mentioned in passing.
# ---------------------------------------------------------------
ADDR_LABEL_RE = re.compile(
    r"(?:Registered Office|Corporate Office|Registered and Corporate Office|Address|"
    r"residing at|resides at)\s*[:\-]?\s*",
    re.I,
)
# Indian PIN codes show up both as "410501" and "410 501" in this
# document, so allow an optional space in the middle.
PIN_RE = re.compile(r"\b\d{3}\s?\d{3}\b")


INDIA_PLACE_RE = re.compile(
    r"\b(india|maharashtra|gujarat|karnataka|tamil nadu|delhi|punjab|haryana|"
    r"rajasthan|uttar pradesh|west bengal|madhya pradesh|bihar|kerala|"
    r"telangana|andhra pradesh|goa|odisha|assam|pune|mumbai|bangalore)\b",
    re.I,
)


def find_addresses(text):
    matches = []
    covered = []

    # labelled addresses: "Registered Office: ... 411 004 ..."
    for label in ADDR_LABEL_RE.finditer(text):
        window = text[label.end(): label.end() + 350]
        pin = PIN_RE.search(window)
        if not pin:
            continue
        tail = window[pin.end(): pin.end() + 60]
        stop = re.search(r"[;\n]|\.(?=\s[A-Z])", tail)
        extra = stop.start() if stop else min(len(tail), 40)
        end = label.end() + pin.end() + extra
        matches.append(Match(label.end(), end, text[label.end():end], "ADDRESS"))
        covered.append((label.end(), end))

    # unlabelled addresses - table cells (e.g. a director's Address
    # column) usually don't repeat the word "Address" since the column
    # header already says it. Fall back to: a PIN code with "India" or
    # a state/city name nearby is a strong enough signal by itself.
    for pin in PIN_RE.finditer(text):
        if any(s <= pin.start() < e for s, e in covered):
            continue
        tail = text[pin.end(): pin.end() + 60]
        if not INDIA_PLACE_RE.search(tail):
            continue
        back = text[max(0, pin.start() - 150): pin.start()]
        cut = max(back.rfind(". "), back.rfind("; "), back.rfind("\n"))
        start = max(0, pin.start() - 150) + (cut + 2 if cut != -1 else 0)
        stop = re.search(r"[;\n]|\.(?=\s[A-Z])", tail)
        extra = stop.start() if stop else min(len(tail), 40)
        end = pin.end() + extra
        matches.append(Match(start, end, text[start:end], "ADDRESS"))
        covered.append((start, end))
    return matches


# ---------------------------------------------------------------
# FULL NAMES + COMPANY NAMES (via spaCy NER)
# ---------------------------------------------------------------
TITLE_RE = re.compile(r"^(Mr\.?|Mrs\.?|Ms\.?|Dr\.?|Shri|Smt\.?)\s+", re.I)

# Names/companies we deliberately don't redact - the issuer company
# itself (the whole document is about it, redacting it everywhere
# would make the document meaningless) plus well-known regulators and
# statutes, which are public institutional facts rather than PII.
DO_NOT_REDACT = [
    re.compile(p, re.I)
    for p in [
        r"^KSH International( Private)?( Limited)?$",
        r"^our Company$",
        r"^the Company$",
        r"^Company$", r"^Companies$",
        r"^SEBI$", r"^RBI$", r"^NSE$", r"^BSE$", r"^ROC$", r"^RoC$",
        r"^Registrar of Companies",
        r"Companies Act", r"SEBI ICDR Regulations", r"Depositories Act",
        r"^SCRA$", r"^SCRR$", r"Stock Exchange$",
    ]
]

# Generic legal/finance words that spaCy's small model frequently
# mis-tags as ORG in this kind of document (headings, defined terms,
# section titles). None of these identify a specific company, so they
# are dropped outright rather than redacted.
ORG_STOPWORDS = {
    "company", "companies", "prospectus", "offer", "regulations", "act",
    "government", "board", "bank", "shareholders", "committee",
    "department", "ministry", "exchange", "depository", "depositories",
    "stock", "market", "red herring prospectus", "draft red herring prospectus",
    "definitions", "abbreviations", "offer document", "issue",
}


def is_protected(name):
    return any(p.search(name.strip()) for p in DO_NOT_REDACT)


# Capitalised legal/financial defined terms that spaCy's small model
# occasionally mistakes for a person's name in this kind of document.
PERSON_STOPWORDS = {
    "offer", "offer for sale", "fresh issue", "issue", "sale", "company",
    "board", "shareholders", "committee", "trust", "family trust",
}


def find_names_and_companies(text, redact_companies=True):
    doc = nlp(text)
    matches = []
    for ent in doc.ents:
        if ent.label_ == "PERSON":
            start, end, span_text = ent.start_char, ent.end_char, ent.text
            title_match = TITLE_RE.match(span_text)
            if title_match:
                start += title_match.end()
                span_text = span_text[title_match.end():]
            clean = span_text.strip()
            if not clean:
                continue
            if clean.lower() in PERSON_STOPWORDS:
                continue
            if clean.isupper():
                continue
            matches.append(Match(start, end, span_text, "FULL_NAME"))
        elif ent.label_ == "ORG" and redact_companies:
            clean = ent.text.strip()
            # Section headings and defined terms are almost always in
            # ALL CAPS in this document and are what spaCy trips up on
            # the most - skip them rather than mangle a heading.
            if clean.isupper():
                continue
            if clean.lower() in ORG_STOPWORDS:
                continue
            if is_protected(clean):
                continue
            matches.append(Match(ent.start_char, ent.end_char, ent.text, "COMPANY_NAME"))
    return matches


def find_all(text, redact_companies=True):
    """Run every detector on a chunk of text and return the raw (unresolved) matches."""
    matches = []
    matches += find_addresses(text)  # do addresses first, they're the widest spans
    matches += find_emails(text)
    matches += find_phones(text)
    matches += find_ips(text)
    matches += find_national_ids(text)
    matches += find_dins(text)
    matches += find_credit_cards(text)
    matches += find_dobs(text)
    matches += find_names_and_companies(text, redact_companies=redact_companies)
    return matches
