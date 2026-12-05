"""Step 1 (cont.): entity-relation triple extraction.
{"head","relation","tail","provenance"} per chunk.
- Claude path (temperature=0.1, structured output) when an API key is configured.
- Deterministic rule path (relation-phrase grammar + table parser) otherwise; also used to
  cross-check the LLM output."""
import re

from pydantic import BaseModel

from src.config import settings
from src.ingestion.chunker import Chunk
from src.ingestion.normalizer import get_resolver
from src.ingestion.ontology import RELATION_PHRASES

_PHRASES = sorted(RELATION_PHRASES, key=len, reverse=True)
_PHRASE_RE = re.compile(r"\b(" + "|".join(re.escape(p) for p in _PHRASES) + r")\b", re.I)
_SENT_SPLIT = re.compile(r"(?<=[A-Za-z\)0-9])\.\s+(?=[A-Z])|\n")


class Triple(BaseModel):
    head: str
    relation: str
    tail: str
    provenance: str  # Chunk_ID


class TripleList(BaseModel):
    triples: list[Triple]


def _split_tail(tail: str) -> list[str]:
    r = get_resolver()
    parts = [p.strip() for p in re.split(r",\s*|\s+and\s+", tail) if p.strip()]
    if len(parts) > 1 and all(r.resolve(p) for p in parts):
        return parts
    return [tail]


def extract_rule_based(chunk: Chunk) -> list[Triple]:
    out: list[Triple] = []
    r = get_resolver()
    lines = chunk.text.split("\n")
    # --- tables: header "Drug | Condition | Adjustment"
    hdr = None
    for ln in lines:
        if ln.startswith("|"):
            cells = [c.strip() for c in ln.strip("|").split("|")]
            if cells and cells[0].lower() == "drug":
                hdr = [c.lower() for c in cells]
            elif hdr and len(cells) >= 2:
                if "contraindicated" in (cells[2].lower() if len(cells) > 2 else ""):
                    rel = "CONTRAINDICATED_IN"
                else:
                    rel = "REQUIRES_DOSE_ADJUSTMENT_IN"
                out.append(Triple(head=cells[0], relation=rel, tail=cells[1], provenance=chunk.chunk_id))
    # --- sentences
    body = "\n".join(l for l in lines[1:] if not l.startswith("|"))
    for sent in _SENT_SPLIT.split(body):
        sent = sent.strip()
        m = _PHRASE_RE.search(sent)
        if not m:
            continue
        rel = RELATION_PHRASES[m.group(1).lower()]
        head = sent[: m.start()].strip()
        tail = sent[m.end():].strip().rstrip(".")
        tail = re.split(r"\s+(?:at|when|during|before|for any|in brand|and must)\s+(?=\S)", tail, maxsplit=1)[0] if rel not in ("INDICATED_FOR", "MANDATES") else tail
        if not head or not tail:
            continue
        for t in _split_tail(tail):
            out.append(Triple(head=head, relation=rel, tail=t, provenance=chunk.chunk_id))
    return out


def extract_llm(chunk: Chunk) -> list[Triple]:
    from src.llm import get_llm
    llm = get_llm(settings.extraction_temp)
    structured = llm.with_structured_output(TripleList)
    prompt = (
        "Extract clinical knowledge-graph triples from the text. relation must be one of: "
        + ", ".join(sorted(set(RELATION_PHRASES.values())))
        + ". head/tail are Drug/Condition/Enzyme/Policy/Outcome names. Never include patient identifiers. "
        f"Set provenance to '{chunk.chunk_id}'.\n\nTEXT:\n{chunk.text}"
    )
    res = structured.invoke(prompt)
    return [t.model_copy(update={"provenance": chunk.chunk_id}) for t in res.triples]


def extract(chunk: Chunk) -> list[Triple]:
    from src.llm import llm_available
    rule = extract_rule_based(chunk)
    if llm_available():
        try:
            llm = extract_llm(chunk)
            seen = {(t.head.lower(), t.relation, t.tail.lower()) for t in llm}
            return llm + [t for t in rule if (t.head.lower(), t.relation, t.tail.lower()) not in seen]
        except Exception:
            return rule
    return rule
