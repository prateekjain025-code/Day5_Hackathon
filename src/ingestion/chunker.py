"""Step 2: entity-aware semantic chunking (500 tokens / 50 overlap), preserving section
headers, never splitting markdown tables, with bi-directional chunk<->entity pointers."""
import re
from dataclasses import dataclass, field

from src.config import settings
from src.ingestion.normalizer import count_tokens, encode, decode, get_resolver


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    section: str
    text: str
    tokens: int
    entity_ids: list[str] = field(default_factory=list)  # chunk -> entities (pointer 1)


def _blocks(text: str):
    """Yield (section_header, block_text, is_table) blocks."""
    section = "Document"
    para: list[str] = []
    table: list[str] = []

    def flush_para():
        if para:
            yield_items.append((section, "\n".join(para).strip(), False))
            para.clear()

    def flush_table():
        if table:
            yield_items.append((section, "\n".join(table), True))
            table.clear()

    yield_items: list = []
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("#"):
            flush_para(); flush_table()
            section = s.lstrip("# ").strip()
        elif s.startswith("|"):
            flush_para()
            table.append(s)
        elif not s:
            flush_para(); flush_table()
        else:
            flush_table()
            para.append(s)
    flush_para(); flush_table()
    return yield_items


def chunk_document(doc_id: str, text: str, size: int | None = None, overlap: int | None = None) -> list[Chunk]:
    size = size or settings.chunk_size
    overlap = settings.chunk_overlap if overlap is None else overlap
    resolver = get_resolver()
    chunks: list[Chunk] = []
    cur_section, cur_parts, cur_tokens = None, [], 0

    def emit():
        nonlocal cur_parts, cur_tokens
        if not cur_parts:
            return
        body = "\n".join(cur_parts)
        text_out = f"[{cur_section}]\n{body}"
        cid = f"{doc_id}#c{len(chunks):02d}"
        chunks.append(Chunk(cid, doc_id, cur_section, text_out, count_tokens(text_out),
                            resolver.find_all(body)))
        # overlap: carry the tail tokens (non-table) into the next chunk
        tail = ""
        if overlap and not body.lstrip().startswith("|"):
            toks = encode(body)
            tail = decode(toks[-overlap:]) if len(toks) > overlap else ""
        cur_parts = [tail] if tail else []
        cur_tokens = count_tokens(tail) if tail else 0

    for section, block, is_table in _blocks(text):
        bt = count_tokens(block)
        if section != cur_section:
            emit(); cur_parts, cur_tokens = [], 0  # headers preserved: no cross-section merge
            cur_section = section
        if is_table:
            # tables are atomic; keep with preceding paragraph (dosage + warning) when it fits
            if cur_tokens + bt > size and cur_parts:
                emit()
            cur_parts.append(block); cur_tokens += bt
            continue
        if bt > size:  # split long paragraph on sentence boundaries
            sents = re.split(r"(?<=[a-z\)])\.\s+(?=[A-Z])", block)
            for s in sents:
                st = count_tokens(s)
                if cur_tokens + st > size and cur_parts:
                    emit()
                cur_parts.append(s); cur_tokens += st
        else:
            if cur_tokens + bt > size and cur_parts:
                emit()
            cur_parts.append(block); cur_tokens += bt
    emit()
    return chunks
