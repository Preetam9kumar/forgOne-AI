"""Source-to-Award (S2A) Lifecycle Endpoints:
Stage 1: RFQs & Requirements (POST /rfqs, GET /rfqs, GET /rfqs/{rfq_id})
Stage 2: Quote Collection & Document Ingest (POST /rfqs/{rfq_id}/quotes, POST /ingest/document)
Stage 4: Conflict Overrides & Audit Decisions (POST /suppliers/{id}/override, POST/GET /decisions)
Stage 5: Grounded Draft Messages & Draft POs (POST /suppliers/{id}/draft-message, POST /purchase-orders, GET /purchase-orders/{po_number})
"""
from __future__ import annotations

import csv
import io
import json
import uuid
from datetime import datetime, timezone
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field, FiniteFloat
from sqlalchemy.orm import Session

from app.api.auth import get_admin_auth
from app.config import settings
from app.db import get_db
from app.ingest.pipeline import get_latest_run_id, ingest_pack
from app.ingest.schemas import ChallengePackSchema, RequirementIn
from app.models import (
    AuditDecision,
    ConflictOverride,
    EvidenceChunk,
    IngestionRun,
    Product,
    PurchaseOrder,
    Quotation,
    Requirement,
    RFQ,
    Supplier,
    SupplierFact,
)
from app.rag.chain import build_gemini_llm
from app.services.explain_service import _EchoLLM

router = APIRouter(tags=["s2a-lifecycle"])
MAX_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB cap


# ---------------------------------------------------------------------------
# Strict Pydantic v2 Schemas (extra="forbid", FiniteFloat)
# ---------------------------------------------------------------------------

class RfqCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_id: str = Field(..., min_length=1, max_length=64)
    product_name: str = Field(..., min_length=1, max_length=160)
    title: str = Field(..., min_length=1, max_length=200)
    target_qty: int = Field(..., ge=1, le=10_000_000)
    requirements: list[RequirementIn] = Field(default_factory=list)
    default_weights: dict[str, FiniteFloat] | None = None
    created_by: str = Field(default="procurement_lead", min_length=1, max_length=100)


class QuoteSubmitRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supplier_id: str = Field(..., min_length=1, max_length=64)
    supplier_name: str = Field(..., min_length=1, max_length=160)
    location: str = Field(default="Global", max_length=120)
    unit_price: FiniteFloat = Field(..., gt=0)
    currency: str = Field(default="USD", min_length=3, max_length=8)
    moq: int = Field(default=100, ge=1)
    lead_time_days: int | None = Field(default=None, ge=1, le=365)
    incoterm: str = Field(default="FOB", max_length=16)
    valid_until: str = Field(default="2026-12-31", max_length=32)
    certifications: list[str] = Field(default_factory=list)
    capacity_units_per_month: int | None = Field(default=None, ge=0)
    sustainability_score: FiniteFloat | None = Field(default=None, ge=0, le=5)
    source_doc: str = Field(default="Supplier_Quote_Submission.pdf", max_length=160)
    evidence_note: str | None = Field(default=None, max_length=2000)


class OverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str | None = None
    field_name: str = Field(..., min_length=1, max_length=80)
    selected_value: Any
    source_doc: str | None = Field(default="human_override", max_length=160)
    reviewer_name: str = Field(..., min_length=1, max_length=100)
    reason: str = Field(..., min_length=3, max_length=500)


class DecisionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str | None = None
    supplier_id: str = Field(..., min_length=1, max_length=64)
    status: Literal["PENDING_REVIEW", "SHORTLISTED", "APPROVED", "REJECTED"]
    reviewer_name: str = Field(..., min_length=1, max_length=100)
    justification: str = Field(..., min_length=3, max_length=1000)


class DraftMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: str | None = None
    message_type: Literal["clarification", "award", "rejection"] = "clarification"
    reviewer_name: str = Field(default="Procurement Team", max_length=100)


class PurchaseOrderCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    rfq_id: str | None = None
    run_id: str | None = None
    supplier_id: str = Field(..., min_length=1, max_length=64)
    quantity: int = Field(..., ge=1, le=10_000_000)
    created_by: str = Field(default="buyer", min_length=1, max_length=100)


# ---------------------------------------------------------------------------
# Stage 1: RFQs & Requirements
# ---------------------------------------------------------------------------

@router.post("/rfqs", status_code=status.HTTP_201_CREATED)
def create_rfq(
    payload: RfqCreateRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(get_admin_auth),
):
    rfq_id = f"RFQ-{datetime.now(timezone.utc).year}-{uuid.uuid4().hex[:6].upper()}"
    with db.begin():
        product = db.get(Product, payload.product_id)
        if product is None:
            product = Product(id=payload.product_id, name=payload.product_name)
            db.add(product)
            db.flush()
        else:
            product.name = payload.product_name

        rfq = RFQ(
            rfq_id=rfq_id,
            product_id=product.id,
            title=payload.title,
            target_qty=payload.target_qty,
            status="OPEN",
            default_weights=payload.default_weights,
            created_by=payload.created_by,
        )
        db.add(rfq)
        db.flush()

    # Seed initial snapshot run for this RFQ's requirements if none exists
    run_summary = None
    if payload.requirements:
        run_summary = ingest_pack(
            db,
            {
                "product": {
                    "id": payload.product_id,
                    "name": payload.product_name,
                    "requirements": [r.model_dump() for r in payload.requirements],
                },
                "suppliers": [],
            },
            source_label=f"rfq:{rfq_id}",
        )

    return {
        "rfq_id": rfq_id,
        "product_id": payload.product_id,
        "product_name": payload.product_name,
        "title": payload.title,
        "target_qty": payload.target_qty,
        "status": "OPEN",
        "run_id": run_summary["run_id"] if run_summary else get_latest_run_id(db, payload.product_id),
    }


@router.get("/rfqs")
def list_rfqs(db: Session = Depends(get_db)):
    rows = db.query(RFQ).order_by(RFQ.created_at.desc()).all()
    return [
        {
            "rfq_id": r.rfq_id,
            "product_id": r.product_id,
            "title": r.title,
            "target_qty": r.target_qty,
            "status": r.status,
            "default_weights": r.default_weights,
            "created_by": r.created_by,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/rfqs/{rfq_id}")
def get_rfq(rfq_id: str, db: Session = Depends(get_db)):
    r = db.get(RFQ, rfq_id)
    if r is None:
        raise HTTPException(status_code=404, detail=f"RFQ '{rfq_id}' not found")
    return {
        "rfq_id": r.rfq_id,
        "product_id": r.product_id,
        "title": r.title,
        "target_qty": r.target_qty,
        "status": r.status,
        "default_weights": r.default_weights,
        "created_by": r.created_by,
        "created_at": r.created_at.isoformat() if r.created_at else None,
        "latest_run_id": get_latest_run_id(db, r.product_id),
    }


# ---------------------------------------------------------------------------
# Stage 2: Quote Collection & Document Ingest
# ---------------------------------------------------------------------------

def _snapshot_suppliers_for_run(db: Session, run_id: str | None) -> list[dict]:
    if not run_id:
        return []
    fact_rows = db.query(SupplierFact).filter_by(run_id=run_id).all()
    quote_rows = db.query(Quotation).filter_by(run_id=run_id).all()
    chunk_rows = db.query(EvidenceChunk).filter_by(run_id=run_id).all()

    sids = sorted({f.supplier_id for f in fact_rows} | {q.supplier_id for q in quote_rows})
    out = []
    for sid in sids:
        sup = db.get(Supplier, sid)
        q = next((x for x in quote_rows if x.supplier_id == sid), None)
        out.append(
            {
                "id": sid,
                "name": sup.name if sup else sid,
                "location": sup.location if sup else "Global",
                "facts": [
                    {
                        "field": f.field,
                        "value": f.value,
                        "source_doc": f.source_doc,
                        "source_field": f.source_field,
                        "confidence": f.confidence,
                    }
                    for f in fact_rows
                    if f.supplier_id == sid
                ],
                "quotation": (
                    {
                        "unit_price": q.unit_price,
                        "currency": q.currency,
                        "moq": q.moq,
                        "lead_time_days": q.lead_time_days,
                        "incoterm": q.incoterm,
                        "valid_until": q.valid_until,
                    }
                    if q
                    else None
                ),
                "evidence_text": [
                    {"doc_id": c.doc_id, "source_field": c.source_field, "content": c.content}
                    for c in chunk_rows
                    if c.supplier_id == sid
                ],
            }
        )
    return out


@router.post("/rfqs/{rfq_id}/quotes", status_code=status.HTTP_201_CREATED)
def submit_quote(
    rfq_id: str,
    payload: QuoteSubmitRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(get_admin_auth),
):
    rfq = db.get(RFQ, rfq_id)
    if rfq is None:
        raise HTTPException(status_code=404, detail=f"RFQ '{rfq_id}' not found")

    product = db.get(Product, rfq.product_id)
    latest_run = get_latest_run_id(db, rfq.product_id)
    reqs = (
        db.query(Requirement).filter_by(product_id=rfq.product_id, run_id=latest_run).all()
        if latest_run
        else db.query(Requirement).filter_by(product_id=rfq.product_id).all()
    )
    existing_suppliers = [
        s for s in _snapshot_suppliers_for_run(db, latest_run) if s["id"] != payload.supplier_id
    ]

    facts = []
    if payload.certifications:
        facts.append(
            {
                "field": "certification",
                "value": payload.certifications,
                "source_doc": payload.source_doc,
                "source_field": "certifications",
            }
        )
    if payload.capacity_units_per_month is not None:
        facts.append(
            {
                "field": "capacity_units_per_month",
                "value": payload.capacity_units_per_month,
                "source_doc": payload.source_doc,
                "source_field": "monthly_capacity",
            }
        )
    if payload.lead_time_days is not None:
        facts.append(
            {
                "field": "lead_time_days",
                "value": payload.lead_time_days,
                "source_doc": payload.source_doc,
                "source_field": "lead_time_days",
            }
        )
    if payload.sustainability_score is not None:
        facts.append(
            {
                "field": "sustainability_score",
                "value": payload.sustainability_score,
                "source_doc": payload.source_doc,
                "source_field": "sustainability_score",
            }
        )

    evidence = []
    if payload.evidence_note:
        evidence.append(
            {
                "doc_id": payload.source_doc,
                "source_field": "quote_notes",
                "content": payload.evidence_note,
            }
        )

    new_supplier = {
        "id": payload.supplier_id,
        "name": payload.supplier_name,
        "location": payload.location,
        "facts": facts,
        "quotation": {
            "unit_price": payload.unit_price,
            "currency": payload.currency,
            "moq": payload.moq,
            "lead_time_days": payload.lead_time_days,
            "incoterm": payload.incoterm,
            "valid_until": payload.valid_until,
        },
        "evidence_text": evidence,
    }

    pack = {
        "product": {
            "id": rfq.product_id,
            "name": product.name if product else rfq.title,
            "requirements": [
                {
                    "field": r.field,
                    "operator": r.operator,
                    "value": r.value,
                    "mandatory": r.mandatory,
                }
                for r in reqs
            ],
        },
        "suppliers": existing_suppliers + [new_supplier],
    }

    with db.begin():
        rfq_row = db.get(RFQ, rfq_id)
        if rfq_row and rfq_row.status == "OPEN":
            rfq_row.status = "EVALUATING"

    summary = ingest_pack(db, pack, source_label=f"quote:{rfq_id}:{payload.supplier_id}")
    return {"rfq_id": rfq_id, "supplier_id": payload.supplier_id, **summary}


@router.post("/ingest/document", status_code=status.HTTP_201_CREATED)
async def ingest_document(
    file: UploadFile = File(...),
    product_id: str = Query(default="prod-001"),
    db: Session = Depends(get_db),
    _: dict = Depends(get_admin_auth),
):
    raw = await file.read()
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 2 MB limit.")

    filename = (file.filename or "upload").lower()
    if filename.endswith(".json"):
        try:
            data = json.loads(raw.decode("utf-8"))
            pack = ChallengePackSchema.model_validate(data)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid ChallengePack JSON: {exc}") from exc
        return ingest_pack(db, pack, source_label=f"doc:{file.filename}")

    if filename.endswith(".csv"):
        try:
            text_data = raw.decode("utf-8-sig")
            reader = csv.DictReader(io.StringIO(text_data))
            suppliers = []
            for row in reader:
                sid = (row.get("supplier_id") or row.get("id") or "").strip()
                if not sid:
                    continue
                certs = [c.strip() for c in (row.get("certifications") or "").split(";") if c.strip()]
                facts = []
                if certs:
                    facts.append({"field": "certification", "value": certs, "source_doc": file.filename, "source_field": "certifications"})
                if row.get("capacity_units_per_month"):
                    facts.append({"field": "capacity_units_per_month", "value": int(row["capacity_units_per_month"]), "source_doc": file.filename, "source_field": "capacity"})
                if row.get("lead_time_days"):
                    facts.append({"field": "lead_time_days", "value": int(row["lead_time_days"]), "source_doc": file.filename, "source_field": "lead_time_days"})
                if row.get("sustainability_score"):
                    facts.append({"field": "sustainability_score", "value": float(row["sustainability_score"]), "source_doc": file.filename, "source_field": "sustainability_score"})

                suppliers.append(
                    {
                        "id": sid,
                        "name": (row.get("supplier_name") or row.get("name") or sid).strip(),
                        "location": (row.get("location") or "Global").strip(),
                        "facts": facts,
                        "quotation": {
                            "unit_price": float(row.get("unit_price") or 0),
                            "currency": (row.get("currency") or "USD").strip(),
                            "moq": int(row.get("moq") or 100),
                            "lead_time_days": int(row["lead_time_days"]) if row.get("lead_time_days") else None,
                            "incoterm": (row.get("incoterm") or "FOB").strip(),
                            "valid_until": (row.get("valid_until") or "2026-12-31").strip(),
                        },
                        "evidence_text": (
                            [{"doc_id": file.filename, "source_field": "notes", "content": row["evidence_text"]}]
                            if row.get("evidence_text")
                            else []
                        ),
                    }
                )
            if not suppliers:
                raise ValueError("CSV contained zero valid supplier rows.")
            product = db.get(Product, product_id)
            latest_run = get_latest_run_id(db, product_id)
            reqs = db.query(Requirement).filter_by(product_id=product_id, run_id=latest_run).all() if latest_run else []
            pack = {
                "product": {
                    "id": product_id,
                    "name": product.name if product else "Imported Product",
                    "requirements": [
                        {"field": r.field, "operator": r.operator, "value": r.value, "mandatory": r.mandatory}
                        for r in reqs
                    ],
                },
                "suppliers": suppliers,
            }
            return ingest_pack(db, pack, source_label=f"csv:{file.filename}")
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"CSV parse failed: {exc}") from exc

    raise HTTPException(status_code=400, detail="Unsupported file type. Upload .json or .csv.")


# ---------------------------------------------------------------------------
# Stage 4: Conflict Overrides & Audit Decisions
# ---------------------------------------------------------------------------

@router.post("/suppliers/{supplier_id}/override", status_code=status.HTTP_201_CREATED)
def override_supplier_field(
    supplier_id: str,
    payload: OverrideRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(get_admin_auth),
):
    sup = db.get(Supplier, supplier_id)
    if sup is None:
        raise HTTPException(status_code=404, detail=f"Supplier '{supplier_id}' not found")
    run_id = payload.run_id or get_latest_run_id(db)
    if not run_id:
        raise HTTPException(status_code=400, detail="No active run_id found.")

    override_id = f"OVR-{uuid.uuid4().hex[:8].upper()}"
    with db.begin():
        db.add(
            ConflictOverride(
                override_id=override_id,
                run_id=run_id,
                supplier_id=supplier_id,
                field_name=payload.field_name,
                selected_value=payload.selected_value,
                source_doc=payload.source_doc,
                reviewer_name=payload.reviewer_name,
                reason=payload.reason,
            )
        )
    return {
        "override_id": override_id,
        "run_id": run_id,
        "supplier_id": supplier_id,
        "field_name": payload.field_name,
        "selected_value": payload.selected_value,
        "status": "PASS – OVERRIDDEN",
        "reviewer_name": payload.reviewer_name,
        "reason": payload.reason,
    }


@router.post("/decisions", status_code=status.HTTP_201_CREATED)
def record_decision(
    payload: DecisionCreateRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(get_admin_auth),
):
    sup = db.get(Supplier, payload.supplier_id)
    if sup is None:
        raise HTTPException(status_code=404, detail=f"Supplier '{payload.supplier_id}' not found")
    run_id = payload.run_id or get_latest_run_id(db)
    if not run_id:
        raise HTTPException(status_code=400, detail="No active run_id found.")

    decision_id = f"DEC-{uuid.uuid4().hex[:8].upper()}"
    with db.begin():
        db.add(
            AuditDecision(
                decision_id=decision_id,
                run_id=run_id,
                supplier_id=payload.supplier_id,
                status=payload.status,
                reviewer_name=payload.reviewer_name,
                justification=payload.justification,
            )
        )
    return {
        "decision_id": decision_id,
        "run_id": run_id,
        "supplier_id": payload.supplier_id,
        "status": payload.status,
        "reviewer_name": payload.reviewer_name,
        "justification": payload.justification,
    }


@router.get("/decisions")
def list_decisions(
    run_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
):
    resolved_run = run_id or get_latest_run_id(db)
    q = db.query(AuditDecision)
    if resolved_run:
        q = q.filter(AuditDecision.run_id == resolved_run)
    rows = q.order_by(AuditDecision.created_at.desc()).all()
    return [
        {
            "decision_id": d.decision_id,
            "run_id": d.run_id,
            "supplier_id": d.supplier_id,
            "status": d.status,
            "reviewer_name": d.reviewer_name,
            "justification": d.justification,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in rows
    ]


# ---------------------------------------------------------------------------
# Stage 5: Grounded Draft Messages & Draft Purchase Orders
# ---------------------------------------------------------------------------

@router.post("/suppliers/{supplier_id}/draft-message")
def draft_supplier_message(
    supplier_id: str,
    payload: DraftMessageRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(get_admin_auth),
):
    sup = db.get(Supplier, supplier_id)
    if sup is None:
        raise HTTPException(status_code=404, detail=f"Supplier '{supplier_id}' not found")
    run_id = payload.run_id or get_latest_run_id(db)
    if not run_id:
        raise HTTPException(status_code=400, detail="No active run_id found.")

    facts = db.query(SupplierFact).filter_by(supplier_id=supplier_id, run_id=run_id).all()
    quote = db.query(Quotation).filter_by(supplier_id=supplier_id, run_id=run_id).first()

    fact_lines = [f"- {f.field}: {f.value} [source: {f.source_doc} / {f.source_field}]" for f in facts]
    if quote:
        fact_lines.append(
            f"- quotation: ${quote.unit_price:.2f} {quote.currency}, MOQ {quote.moq}, lead_time_days={quote.lead_time_days}, incoterm={quote.incoterm}"
        )

    if not fact_lines:
        return {
            "supplier_id": supplier_id,
            "run_id": run_id,
            "message_type": payload.message_type,
            "draft": "Not found in source.",
            "auto_sent": False,
        }

    system_prompt = (
        "You draft concise, professional procurement correspondence for human review ONLY. "
        "Use ONLY the verified facts provided below. Never invent prices, dates, or certifications. "
        "Cite source_doc where relevant. This is a DRAFT — never claim an order is placed."
    )
    user_prompt = (
        f"Supplier: {sup.name} ({supplier_id})\n"
        f"Snapshot Run ID: {run_id}\n"
        f"Message Type: {payload.message_type.upper()}\n"
        f"Sender: {payload.reviewer_name}\n\n"
        f"Verified Facts:\n" + "\n".join(fact_lines)
    )

    if settings.gemini_enabled:
        try:
            draft = build_gemini_llm().generate(system_prompt, user_prompt)
        except Exception:
            draft = (
                f"Subject: [{payload.message_type.upper()}] {sup.name} (Ref: {run_id})\n\n"
                f"Dear {sup.name} Team,\n\n"
                f"Regarding snapshot {run_id}, please review the following verified items:\n"
                + "\n".join(fact_lines)
                + f"\n\nRegards,\n{payload.reviewer_name} (DRAFT — NOT SENT)"
            )
    else:
        # Deterministic _EchoLLM fallback
        _ = _EchoLLM().generate(system_prompt, user_prompt)
        draft = (
            f"Subject: [{payload.message_type.upper()}] {sup.name} (Ref: {run_id})\n\n"
            f"Dear {sup.name} Team,\n\n"
            f"Based on verified records for snapshot {run_id}:\n"
            + "\n".join(fact_lines)
            + f"\n\nRegards,\n{payload.reviewer_name} (DRAFT — NOT SENT)"
        )

    return {
        "supplier_id": supplier_id,
        "run_id": run_id,
        "message_type": payload.message_type,
        "draft": draft,
        "auto_sent": False,
    }


@router.post("/purchase-orders", status_code=status.HTTP_201_CREATED)
def create_purchase_order(
    payload: PurchaseOrderCreateRequest,
    db: Session = Depends(get_db),
    _: dict = Depends(get_admin_auth),
):
    run_id = payload.run_id or get_latest_run_id(db)
    if not run_id:
        raise HTTPException(status_code=400, detail="No active run_id found.")

    latest_decision = (
        db.query(AuditDecision)
        .filter_by(run_id=run_id, supplier_id=payload.supplier_id)
        .order_by(AuditDecision.created_at.desc())
        .first()
    )
    if not latest_decision or latest_decision.status != "APPROVED":
        raise HTTPException(
            status_code=400,
            detail=f"Supplier '{payload.supplier_id}' must have an APPROVED decision on run '{run_id}' before creating a PO.",
        )

    quote = db.query(Quotation).filter_by(run_id=run_id, supplier_id=payload.supplier_id).first()
    if quote is None or quote.unit_price is None:
        raise HTTPException(status_code=404, detail="Approved supplier quotation not found for this run.")

    year = datetime.now(timezone.utc).year
    po_number = f"PO-{year}-{uuid.uuid4().hex[:4].upper()}"
    total_amount = round(float(quote.unit_price) * int(payload.quantity), 2)

    with db.begin():
        po = PurchaseOrder(
            po_number=po_number,
            rfq_id=payload.rfq_id,
            run_id=run_id,
            supplier_id=payload.supplier_id,
            unit_price=float(quote.unit_price),
            quantity=payload.quantity,
            total_amount=total_amount,
            lead_time_days=quote.lead_time_days,
            incoterm=quote.incoterm,
            status="DRAFT",
            created_by=payload.created_by,
        )
        db.add(po)
        if payload.rfq_id:
            rfq = db.get(RFQ, payload.rfq_id)
            if rfq:
                rfq.status = "AWARDED"

    return {
        "po_number": po_number,
        "rfq_id": payload.rfq_id,
        "run_id": run_id,
        "supplier_id": payload.supplier_id,
        "unit_price": float(quote.unit_price),
        "quantity": payload.quantity,
        "total_amount": total_amount,
        "lead_time_days": quote.lead_time_days,
        "incoterm": quote.incoterm,
        "status": "DRAFT",
        "created_by": payload.created_by,
    }


@router.get("/purchase-orders/{po_number}")
def get_purchase_order(
    po_number: str,
    format: Literal["json", "csv"] = Query(default="json"),
    db: Session = Depends(get_db),
):
    po = db.get(PurchaseOrder, po_number)
    if po is None:
        raise HTTPException(status_code=404, detail=f"Purchase Order '{po_number}' not found")

    data = {
        "po_number": po.po_number,
        "rfq_id": po.rfq_id,
        "run_id": po.run_id,
        "supplier_id": po.supplier_id,
        "unit_price": po.unit_price,
        "quantity": po.quantity,
        "total_amount": po.total_amount,
        "lead_time_days": po.lead_time_days,
        "incoterm": po.incoterm,
        "status": po.status,
        "created_by": po.created_by,
        "created_at": po.created_at.isoformat() if po.created_at else None,
    }
    if format == "csv":
        buf = io.StringIO()
        writer = csv.DictWriter(buf, fieldnames=list(data.keys()))
        writer.writeheader()
        writer.writerow(data)
        return Response(
            content=buf.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{po.po_number}.csv"'},
        )
    return data
