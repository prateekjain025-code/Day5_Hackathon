"""Step 3: canonical medical entity resolution (brand/generic/ICD-10/RxNorm -> one node ID)
plus tiktoken sub-word counting for strict context budgeting."""
import re
from functools import lru_cache

import tiktoken

from src.ingestion.ontology import ENTITIES

_enc = tiktoken.get_encoding("cl100k_base")


def count_tokens(text: str) -> int:
    return len(_enc.encode(text))


def encode(text: str) -> list[int]:
    return _enc.encode(text)


def decode(tokens: list[int]) -> str:
    return _enc.decode(tokens)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower().strip(".,;:()[]\"'"))


class EntityResolver:
    def __init__(self):
        self.meta: dict[str, dict] = {}
        self.alias: dict[str, str] = {}
        for nid, typ, name, aliases in ENTITIES:
            self.meta[nid] = {"id": nid, "type": typ, "name": name, "aliases": aliases}
            for a in [name, *aliases]:
                self.alias[_norm(a)] = nid
        self._sorted = sorted(self.alias, key=len, reverse=True)
        self._patterns = [(a, re.compile(r"(?<![\w-])" + re.escape(a) + r"(?![\w-])")) for a in self._sorted]

    def resolve(self, text: str) -> str | None:
        t = _norm(text)
        if t in self.alias:
            return self.alias[t]
        # "ICD-10 N18.4" or "(N18.4)" style embedded codes
        found = self.find_all(t)
        if len(found) == 1 and len(t) <= len(self.meta[found[0]]["name"]) + 25:
            return found[0]
        return None

    def find_all(self, text: str) -> list[str]:
        """Longest-match-first scan of free text; returns node IDs in order of appearance."""
        t = _norm(text)
        hits: list[tuple[int, str]] = []
        taken: list[tuple[int, int]] = []
        for a, pat in self._patterns:
            for m in pat.finditer(t):
                s, e = m.span()
                if any(s < te and e > ts for ts, te in taken):
                    continue
                taken.append((s, e))
                hits.append((s, self.alias[a]))
        hits.sort()
        seen, out = set(), []
        for _, nid in hits:
            if nid not in seen:
                seen.add(nid)
                out.append(nid)
        return out

    def node_for(self, text: str) -> tuple[str, str, str]:
        """Return (node_id, type, name); unknown surface forms become ENT:<slug> nodes."""
        nid = self.resolve(text)
        if nid:
            m = self.meta[nid]
            return nid, m["type"], m["name"]
        clean = re.sub(r"\s*\(.*?\)\s*", " ", text).strip().strip(".")
        slug = re.sub(r"[^a-z0-9]+", "_", clean.lower()).strip("_")[:60]
        return f"ENT:{slug}", "Entity", clean


@lru_cache(maxsize=1)
def get_resolver() -> EntityResolver:
    return EntityResolver()
