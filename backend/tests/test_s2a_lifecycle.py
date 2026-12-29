"""End-to-end Source-to-Award (S2A) lifecycle tests:
Create RFQ -> Submit Quote -> Evaluate -> Override Conflict -> Approve Supplier -> Generate Draft PO.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routers.s2a import (
    DecisionCreateRequest,
    DraftMessageRequest,
    OverrideRequest,
    PurchaseOrderCreateRequest,
    QuoteSubmitRequest,
    RfqCreateRequest,
    create_purchase_order,
    create_rfq,
    draft_supplier_message,
    get_purchase_order,
    override_supplier_field,
    record_decision,
    submit_quote,
)
from app.ingest.schemas import RequirementIn
from app.models import Base, SupplierFact
from app.services import eligibility_service, ranking_service


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    return Session()


def test_full_s2a_lifecycle_locks_po_to_approved_run_price():
    db = _make_memory_db()

    # Stage 1: Create RFQ with mandatory certification & capacity gates
    rfq = create_rfq(
        RfqCreateRequest(
            product_id="prod-s2a",
            product_name="CNC Housing",
            title="Q1 CNC Housing Sourcing",
            target_qty=500,
            requirements=[
                RequirementIn(field="certification", operator="contains", value="ISO9001", mandatory=True),
                RequirementIn(field="capacity_units_per_month", operator=">=", value=5000, mandatory=True),
            ],
            created_by="lead_buyer",
        ),
        db=db,
        _={"mode": "none"},
    )
    rfq_id = rfq["rfq_id"]
    assert rfq["status"] == "OPEN"

    # Stage 2: Submit Quote (initially missing lead_time_days and with capacity=6000)
    quote_res = submit_quote(
        rfq_id=rfq_id,
        payload=QuoteSubmitRequest(
            supplier_id="apex",
            supplier_name="Apex Precision",
            location="Austin, TX",
            unit_price=14.50,
            moq=250,
            lead_time_days=20,
            incoterm="FOB",
            certifications=["ISO9001"],
            capacity_units_per_month=6000,
            sustainability_score=4.5,
            source_doc="Apex_Quote.pdf",
            evidence_note="Apex Precision holds ISO9001 and 6,000 units/mo capacity.",
        ),
        db=db,
        _={"mode": "none"},
    )
    run_id = quote_res["run_id"]

    # Inject a conflicting capacity fact on this run_id to simulate multi-doc conflict
    with db.begin():
        db.add(
            SupplierFact(
                run_id=run_id,
                supplier_id="apex",
                field="capacity_units_per_month",
                value=3500,
                source_doc="Apex_Old_Profile.pdf",
                source_field="legacy_capacity",
            )
        )

    # Stage 3: Evaluate -> should fail eligibility due to conflict
    elig_before = eligibility_service.screen(db, "apex", product_id="prod-s2a", run_id=run_id)
    assert elig_before["eligible"] is False

    # Cannot create PO before approval
    with pytest.raises(HTTPException) as exc_info:
        create_purchase_order(
            PurchaseOrderCreateRequest(
                rfq_id=rfq_id,
                run_id=run_id,
                supplier_id="apex",
                quantity=500,
                created_by="buyer",
            ),
            db=db,
            _={"mode": "none"},
        )
    assert exc_info.value.status_code == 400

    # Stage 4: Override conflict -> PASS - OVERRIDDEN
    ov = override_supplier_field(
        supplier_id="apex",
        payload=OverrideRequest(
            run_id=run_id,
            field_name="capacity_units_per_month",
            selected_value=6000,
            source_doc="Apex_Quote.pdf",
            reviewer_name="J. Rivera",
            reason="Verified latest RFQ capacity commitment.",
        ),
        db=db,
        _={"mode": "none"},
    )
    assert ov["status"] == "PASS – OVERRIDDEN"

    elig_after = eligibility_service.screen(db, "apex", product_id="prod-s2a", run_id=run_id)
    assert elig_after["eligible"] is True

    ranks = ranking_service.rank(db, product_id="prod-s2a", run_id=run_id)
    assert len(ranks["ranked"]) == 1
    assert ranks["ranked"][0]["supplier_id"] == "apex"

    # Stage 4: Record APPROVED decision
    dec = record_decision(
        DecisionCreateRequest(
            run_id=run_id,
            supplier_id="apex",
            status="APPROVED",
            reviewer_name="J. Rivera",
            justification="Top ranked after verified capacity override.",
        ),
        db=db,
        _={"mode": "none"},
    )
    assert dec["status"] == "APPROVED"

    # Stage 5: Draft award message (never auto-sent)
    msg = draft_supplier_message(
        supplier_id="apex",
        payload=DraftMessageRequest(run_id=run_id, message_type="award", reviewer_name="J. Rivera"),
        db=db,
        _={"mode": "none"},
    )
    assert msg["auto_sent"] is False
    assert "Apex Precision" in msg["draft"]

    # Stage 5: Generate Draft PO locked to run_id price (14.50 * 500 = 7250.00)
    po = create_purchase_order(
        PurchaseOrderCreateRequest(
            rfq_id=rfq_id,
            run_id=run_id,
            supplier_id="apex",
            quantity=500,
            created_by="J. Rivera",
        ),
        db=db,
        _={"mode": "none"},
    )
    assert po["po_number"].startswith("PO-")
    assert po["unit_price"] == 14.50
    assert po["total_amount"] == 7250.00
    assert po["run_id"] == run_id
    assert po["status"] == "DRAFT"

    # Verify PO retrieval in JSON & CSV
    fetched = get_purchase_order(po["po_number"], format="json", db=db)
    assert fetched["total_amount"] == 7250.00
    csv_resp = get_purchase_order(po["po_number"], format="csv", db=db)
    assert "PO-" in csv_resp.body.decode("utf-8")
