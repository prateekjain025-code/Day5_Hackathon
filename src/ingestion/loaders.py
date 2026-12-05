"""Step 1: unstructured clinical PDFs, DOCX SOPs and FHIR/JSON -> normalized markdown-ish text.
Sources are read through a BlobStore (local filesystem now; Azure Blob adapter in src/graph/azure.py)."""
import io
import json
from pathlib import Path

from src.tools.phi import redact


class LocalBlobStore:
    """Local stand-in for Azure Blob Storage: <root>/<tenant>/<file>."""

    def __init__(self, root: str | Path):
        self.root = Path(root)

    def list(self, tenant: str) -> list[str]:
        d = self.root / tenant
        return sorted(p.name for p in d.iterdir() if p.is_file()) if d.exists() else []

    def read(self, tenant: str, name: str) -> bytes:
        return (self.root / tenant / name).read_bytes()

    def tenants(self) -> list[str]:
        return sorted(p.name for p in self.root.iterdir() if p.is_dir())


def unwrap(text: str) -> str:
    """Re-join hard-wrapped PDF lines: a line continues the previous one unless the previous line
    ended a sentence, or either line is a header / table row."""
    out: list[str] = []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            out.append(""); continue
        if out and out[-1] and not out[-1].startswith(("#", "|")) and not s.startswith(("#", "|")) \
                and not out[-1].endswith((".", ":", "!", "?")):
            out[-1] += " " + s
        else:
            out.append(s)
    return "\n".join(out)


def load_pdf(data: bytes) -> str:
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(data))
    return unwrap("\n".join((p.extract_text() or "") for p in r.pages))


def load_docx(data: bytes) -> str:
    import docx
    d = docx.Document(io.BytesIO(data))
    lines = []
    for p in d.paragraphs:
        st = (p.style.name or "").lower()
        if st.startswith("heading 1") or st == "title":
            lines.append("# " + p.text)
        elif st.startswith("heading"):
            lines.append("## " + p.text)
        else:
            lines.append(p.text)
    return "\n".join(lines)


def load_fhir(data: bytes) -> str:
    """Flatten FHIR resources into grammar sentences. Patient resources are PHI: only a
    pseudonymous count is retained, never identifiers."""
    b = json.loads(data)
    lines = ["# FHIR Formulary Bundle", "## Medication Knowledge"]
    patients = 0
    for e in b.get("entry", []):
        r = e.get("resource", {})
        rt = r.get("resourceType")
        if rt == "MedicationKnowledge":
            c = (r.get("code", {}).get("coding") or [{}])[0]
            name = c.get("display", "")
            lines.append(f"{name} is coded as RxNorm {c.get('code', '')}.")
            for ci in r.get("contraindication", []):
                lines.append(f"{name} is contraindicated in {ci.get('display', '')}.")
        elif rt == "Patient":
            patients += 1
    lines.append("## Source Notes")
    lines.append(f"The bundle contained {patients} patient resource(s); identifiers were dropped at ingestion.")
    return "\n".join(lines)


def load_document(name: str, data: bytes) -> str:
    ext = name.lower().rsplit(".", 1)[-1]
    text = {"pdf": load_pdf, "docx": load_docx, "json": load_fhir}.get(ext, lambda d: d.decode("utf-8", "ignore"))(data)
    text, _ = redact(text)  # PHI never enters chunks, graph, caches or logs
    return text
