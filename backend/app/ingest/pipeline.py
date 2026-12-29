"""Ingests a challenge-pack-shaped JSON file into the database as an
immutable snapshot linked to a unique `ingestion_runs.run_id`.

Historical runs are preserved rather than deleted, so decisions can be
reproduced by passing `?run_id=` to /eligibility, /rankings, or /explain.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from app.ingest.schemas import ChallengePackSchema
from app.models import (
    EvidenceChunk,
    IngestionRun,
    Product,
    Quotation,
    Requirement,
    Supplier,
    SupplierFact,
)
from app.services.explain_service import _local_hash_embedding


def compute_checksum(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_dict_checksum(data: dict) -> str:
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_pack(path: str | Path) -> dict:
    path = Path(path)
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def get_latest_run_id(db: Session, product_id: str | None = None) -> str | None:
    q = db.query(IngestionRun)
    if product_id:
        q = q.filter(IngestionRun.product_id == product_id)
    run = q.order_by(IngestionRun.created_at.desc(), IngestionRun.run_id.desc()).first()
    return run.run_id if run else None


def ingest_pack(
    db: Session,
    pack: dict | ChallengePackSchema,
    checksum_sha256: str | None = None,
    source_label: str | None = None,
) -> dict:
    """Append-only snapshot load: creates a new IngestionRun and stores
    requirements, supplier_facts, quotations, and evidence_chunks under it."""
    if not isinstance(pack, ChallengePackSchema):
        raw_dict = pack
        pack = ChallengePackSchema.model_validate(pack)
    else:
        raw_dict = pack.model_dump()

    checksum = checksum_sha256 or compute_dict_checksum(raw_dict)
    run_id = uuid.uuid4().hex[:12]
    product_data = pack.product

    with db.begin():
        # Upsert Product metadata (preserving existing product row for FK refs).
        product = db.get(Product, product_data.id)
        if product is None:
            product = Product(id=product_data.id, name=product_data.name)
            db.add(product)
            db.flush()
        else:
            product.name = product_data.name

        db.add(
            IngestionRun(
                run_id=run_id,
                product_id=product.id,
                checksum_sha256=checksum,
                source_label=source_label or "api_upload",
            )
        )
        db.flush()

        for r in product_data.requirements:
            db.add(
                Requirement(
                    run_id=run_id,
                    product_id=product.id,
                    field=r.field,
                    operator=r.operator,
                    value=r.value,
                    mandatory=r.mandatory,
                )
            )

        supplier_count, fact_count, chunk_count = 0, 0, 0
        for s in pack.suppliers:
            supplier = db.get(Supplier, s.id)
            if supplier is None:
                supplier = Supplier(id=s.id, name=s.name, location=s.location)
                db.add(supplier)
                db.flush()
            else:
                supplier.name = s.name
                supplier.location = s.location
            supplier_count += 1

            for fact in s.facts:
                db.add(
                    SupplierFact(
                        run_id=run_id,
                        supplier_id=supplier.id,
                        field=fact.field,
                        value=fact.value,
                        source_doc=fact.source_doc,
                        source_field=fact.source_field,
                        confidence=fact.confidence,
                    )
                )
                fact_count += 1

            q = s.quotation
            if q:
                db.add(
                    Quotation(
                        run_id=run_id,
                        supplier_id=supplier.id,
                        unit_price=q.unit_price,
                        currency=q.currency,
                        moq=q.moq,
                        lead_time_days=q.lead_time_days,
                        incoterm=q.incoterm,
                        valid_until=q.valid_until,
                    )
                )

            for chunk in s.evidence_text:
                db.add(
                    EvidenceChunk(
                        run_id=run_id,
                        supplier_id=supplier.id,
                        doc_id=chunk.doc_id,
                        source_field=chunk.source_field,
                        content=chunk.content,
                        embedding=_local_hash_embedding(f"{chunk.content} {chunk.source_field}"),
                    )
                )
                chunk_count += 1

    return {
        "run_id": run_id,
        "product_id": product.id,
        "suppliers_loaded": supplier_count,
        "facts_loaded": fact_count,
        "evidence_chunks_loaded": chunk_count,
        "checksum_sha256": checksum,
        "source_label": source_label or "api_upload",
    }


def ingest_from_file(db: Session, path: str | Path, source_label: str | None = None) -> dict:
    p = Path(path)
    pack = load_pack(p)
    checksum = compute_checksum(p)
    return ingest_pack(db, pack, checksum_sha256=checksum, source_label=source_label or p.name)
