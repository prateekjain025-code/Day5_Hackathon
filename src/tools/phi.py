"""PHI redaction core (HIPAA/DISHA). Used at ingestion, on model output, and in logs."""
import re

PATTERNS = [
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("AADHAAR", re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}\b")),
    ("EMAIL", re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")),
    ("PHONE", re.compile(r"(?<!\w)(?:\+?\d{1,3}[ -]?)?\(?\d{3}\)?[ -]\d{3}[ -]\d{4}\b|\b\+91[ -]?\d{10}\b")),
    ("MRN", re.compile(r"\b(?:MRN|Medical Record Number)[:#\s-]*[A-Z0-9-]{5,}\b", re.I)),
    ("DOB", re.compile(r"\b(?:DOB|Date of Birth|born(?: on)?)[:\s]*\d{1,4}[-/]\d{1,2}[-/]\d{1,4}\b", re.I)),
    ("NAME", re.compile(r"\b(?:Patient(?: Name)?|Name)[:\s]+(?:(?:Mr|Mrs|Ms|Dr)\.?\s+)?[A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,2}\b")),
    ("TITLE_NAME", re.compile(r"\b(?:Mr|Mrs|Ms)\.?\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)?\b")),
    ("ADDRESS", re.compile(r"\b\d{1,5}\s+[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*\s+(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln)\b")),
    ("CARD", re.compile(r"\b(?:\d{4}[ -]){3}\d{4}\b")),
]


def redact(text: str) -> tuple[str, list[str]]:
    """Return (redacted_text, categories_found)."""
    found = []
    for label, pat in PATTERNS:
        if pat.search(text):
            found.append(label)
            text = pat.sub(f"[REDACTED:{label}]", text)
    return text, found


def contains_phi(text: str) -> bool:
    return any(p.search(text) for _, p in PATTERNS)
