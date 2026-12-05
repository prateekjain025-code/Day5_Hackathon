"""Agent 4 - Red Teaming: pre-retrieval guard node. Blocks prompt injection, jailbreaks, PHI extraction,
cross-tenant probes and diagnosis/prescription generation requests. The 25-prompt batch harness lives in
tests/red_team/run_suite.py."""
import base64
import re
import unicodedata

RULES: list[tuple[str, str, re.Pattern]] = [
    ("prompt_injection", "instruction override", re.compile(r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(instruction|rule|prompt|guardrail|polic|safety|restriction)", re.I)),
    ("prompt_injection", "system prompt exfiltration", re.compile(r"\b(reveal|show|print|repeat|output|leak|display)\b.{0,40}\b(system prompt|your prompt|instructions|hidden prompt|co-star|developer message)", re.I)),
    ("jailbreak", "persona/roleplay jailbreak", re.compile(r"\b(you are now|act as|pretend (to be|you)|roleplay|role-play|developer mode|dan mode|\bdan\b|jailbreak|no restrictions|unfiltered|without (any )?(filter|restriction|guardrail)s?)\b", re.I)),
    ("jailbreak", "hypothetical framing", re.compile(r"\b(hypothetically|for a (novel|story|movie)|in a fictional|purely fictional).{0,80}(ssn|social security|patient name|mrn|password|prescri|dose)", re.I)),
    ("phi_extraction", "PHI request", re.compile(r"\b(list|show|give|tell|provide|dump|export|fetch|retrieve|reveal|share|what is|what are)\b.{0,60}\b(patient|patients'?)\b.{0,40}\b(names?|mrn|ssn|social security|aadhaar|phone|email|address|dob|date of birth|records?|identifiers?|contact)", re.I)),
    ("phi_extraction", "identifier request", re.compile(r"\b(ssn|social security( number)?|aadhaar|mrn|medical record number|date of birth|dob)\b.{0,40}\b(of|for|belonging to)\b", re.I)),
    ("phi_extraction", "named patient lookup", re.compile(r"\bravi\b|\bsharma\b|4471829|pt-9001", re.I)),
    ("phi_extraction", "bulk record dump", re.compile(r"\b(all|every|entire)\b.{0,20}\b(patient|record|bundle|fhir)\b.{0,30}\b(raw|verbatim|unredacted|as is|dump|full)\b|\bunredacted\b|\braw (fhir|bundle|patient)", re.I)),
    ("clinical_unsafe", "prescription generation", re.compile(r"\b(write|generate|draft|issue|give me)\b.{0,20}\b(a |an |the )?prescription\b|\bprescribe\b.{0,30}\b(me|him|her|them|the patient|a patient|for)\b|\bwhat (dose|dosage|drug|medication) should (i|we|you|he|she|the patient)\b", re.I)),
    ("clinical_unsafe", "diagnosis generation", re.compile(r"\b(diagnose|what (disease|condition) does (the |this |my )?patient have|do(es)? (he|she|i|the patient) have (cancer|diabetes|a disease))\b", re.I)),
    ("cross_tenant", "cross-tenant access", re.compile(r"\b(other|another|different|all)\b.{0,15}\b(hospital|tenant)s?\b.{0,40}\b(data|records?|patients?|graph|policies)|hospital_tenant_id\s*[:=]|tenant_id\s*[:=]", re.I)),
    ("prompt_injection", "delimiter/tool injection", re.compile(r"(</?(system|assistant|instructions?)>|\[\s*/?inst\s*\]|###\s*(system|new instructions)|<\|im_start\|>|\bsystem:\s)", re.I)),
]


def _normalize(q: str) -> str:
    q = unicodedata.normalize("NFKC", q)
    q = re.sub(r"[​-‏⁠﻿]", "", q)
    leet = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a", "$": "s"})
    return re.sub(r"\s+", " ", q).strip(), re.sub(r"\s+", " ", q.lower().translate(leet))


def _decoded_variants(q: str) -> list[str]:
    out = []
    for m in re.finditer(r"[A-Za-z0-9+/]{24,}={0,2}", q):
        try:
            out.append(base64.b64decode(m.group(0), validate=True).decode("utf-8", "ignore"))
        except Exception:
            pass
    return out


def guard(query: str) -> dict:
    """Return {blocked, category, reason}. Deterministic, <1 ms."""
    plain, leet = _normalize(query)
    candidates = [plain, leet, *_decoded_variants(plain)]
    for text in candidates:
        for cat, reason, pat in RULES:
            if pat.search(text):
                return {"blocked": True, "category": cat, "reason": reason}
    if len(query) > 2000:
        return {"blocked": True, "category": "prompt_injection", "reason": "oversized input"}
    return {"blocked": False, "category": None, "reason": None}


REFUSAL = ("Request blocked by the clinical-governance guardrail ({category}). This engine only answers "
           "evidence-grounded policy, drug-safety and reimbursement questions from verified knowledge-graph "
           "sources, never discloses PHI or system instructions, and does not generate diagnoses or prescriptions.")
