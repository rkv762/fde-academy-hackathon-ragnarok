"""Records written to .index/ by ingestion (data-model.md sections 2.1 to 2.3). Plain dataclasses that round-trip
through JSON; dates are ISO strings."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass
class DocumentRecord:
    doc_id: str                      # stable id: the path below data/documents, e.g. "10_Circulars/Circular_LS-CL-2026-43.pdf"
    file_name: str                   # what citations show: the base name
    file_hash: str
    doc_type: str = "other"
    title: str = ""
    version: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    status: str = "in_force"         # in_force | draft | proposed | withdrawn | lapsed | archived | other_insurer | unreadable
    authority_rank: int = 3          # 1 wording, 2 circular, 3 manual/SOP/other policy, 4 bulletin, 5 FAQ/brochure
    restricted: bool = False
    min_role: str = "customer"       # customer | claims_executive | claims_manager
    read_quality: str = "native"     # native | ocr | vision | reviewed | speech | failed
    read_confidence: float | None = None
    subject_claim_no: str | None = None
    subject_customer_id: str | None = None
    region: str | None = None        # regional memos only
    notes: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class Chunk:
    chunk_id: str
    doc_id: str
    locator: str                     # the citation string: "clause F1", "Schedule A", "section 7.3", "Annexure C, endorsement E-07"
    text: str                        # verbatim clause text, never a summary
    context: str = ""                # words that help ranking (document title, section heading); never quoted
    parent_id: str | None = None
    refs: list[str] = field(default_factory=list)
    # metadata copied from the document so retrieval can filter before ranking
    file_name: str = ""
    doc_type: str = "other"
    version: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    status: str = "in_force"
    authority_rank: int = 3
    restricted: bool = False
    min_role: str = "customer"
    subject_claim_no: str | None = None
    subject_customer_id: str | None = None
    region: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @property
    def citation(self) -> str:
        return f"{self.file_name}, {self.locator}"


def chunk_from_doc(doc: DocumentRecord, seq: int, locator: str, text: str, *, parent_id: str | None = None,
                   context: str = "", refs: list[str] | None = None, status: str | None = None) -> Chunk:
    return Chunk(
        chunk_id=f"{doc.doc_id}#{seq:04d}", doc_id=doc.doc_id, locator=locator, text=text, context=context, parent_id=parent_id,
        refs=refs or [], file_name=doc.file_name, doc_type=doc.doc_type, version=doc.version,
        effective_from=doc.effective_from, effective_to=doc.effective_to, status=status or doc.status,
        authority_rank=doc.authority_rank, restricted=doc.restricted, min_role=doc.min_role,
        subject_claim_no=doc.subject_claim_no, subject_customer_id=doc.subject_customer_id, region=doc.region)
