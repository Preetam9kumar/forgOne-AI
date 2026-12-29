"""Adapts DB rows into the eligibility engine's plain data types, and back
into JSON-friendly dicts for the API layer. Scoped to an ingestion snapshot
(`run_id`), defaulting to the latest run."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.eligibility.engine import (
    EligibilityStatus,
    FactValue,
    Requirement,
    evaluate_requirement,
    is_eligible,
    screen_supplier,
)
from app.ingest.pipeline import get_latest_run_id
from app.models import ConflictOverride, Product, Requirement as RequirementModel, Supplier, SupplierFact


def _resolve_run_id(db: Session, product_id: str, run_id: str | None) -> str | None:
    return run_id if run_id is not None else get_latest_run_id(db, product_id=product_id)


def _facts_by_field(db: Session, supplier_id: str, run_id: str | None = None) -> dict[str, list[FactValue]]:
    q = db.query(SupplierFact).filter_by(supplier_id=supplier_id)
    if run_id is not None:
        q = q.filter(SupplierFact.run_id == run_id)
    out: dict[str, list[FactValue]] = {}
    for r in q.all():
        out.setdefault(r.field, []).append(
            FactValue(value=r.value, source_doc=r.source_doc, source_field=r.source_field, confidence=r.confidence)
        )
    return out


def _requirements(db: Session, product_id: str, run_id: str | None = None) -> list[Requirement]:
    q = db.query(RequirementModel).filter_by(product_id=product_id)
    if run_id is not None:
        q = q.filter(RequirementModel.run_id == run_id)
    rows = q.all()
    if not rows:
        product = db.get(Product, product_id)
        if product is None:
            return []
        rows = product.requirements
    return [
        Requirement(field=r.field, operator=r.operator, value=r.value, mandatory=r.mandatory)
        for r in rows
    ]


def _overrides_by_field(db: Session, supplier_id: str, run_id: str | None) -> dict[str, ConflictOverride]:
    if run_id is None:
        return {}
    rows = (
        db.query(ConflictOverride)
        .filter_by(supplier_id=supplier_id, run_id=run_id)
        .order_by(ConflictOverride.created_at.asc())
        .all()
    )
    return {r.field_name: r for r in rows}


def screen(db: Session, supplier_id: str, product_id: str = "prod-001", run_id: str | None = None) -> dict | None:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        return None
    resolved_run = _resolve_run_id(db, product_id, run_id)
    requirements = _requirements(db, product_id, resolved_run)
    facts = _facts_by_field(db, supplier_id, resolved_run)
    overrides = _overrides_by_field(db, supplier_id, resolved_run)

    req_by_field = {req.field: req for req in requirements}
    results = screen_supplier(supplier_id, requirements, facts)

    checks_out = []
    final_results = []
    for r in results:
        ov = overrides.get(r.requirement_field)
        if ov is not None and r.status in (EligibilityStatus.CONFLICTING_DATA, EligibilityStatus.INSUFFICIENT_DATA):
            req = req_by_field[r.requirement_field]
            overridden_fact = FactValue(
                value=ov.selected_value,
                source_doc=ov.source_doc or "human_override",
                source_field=f"override:{ov.reviewer_name}",
                confidence=1.0,
            )
            re_eval = evaluate_requirement(supplier_id, req, [overridden_fact])
            final_results.append(re_eval)
            checks_out.append(
                {
                    "field": r.requirement_field,
                    "operator": r.operator,
                    "required_value": r.required_value,
                    "status": re_eval.status.value,
                    "overridden": True,
                    "override_label": "PASS – OVERRIDDEN" if re_eval.status == EligibilityStatus.PASS else "FAIL – OVERRIDDEN",
                    "reason": f"Overridden by {ov.reviewer_name}: {ov.reason} (selected {ov.selected_value!r}; {re_eval.reason})",
                }
            )
        else:
            final_results.append(r)
            checks_out.append(
                {
                    "field": r.requirement_field,
                    "operator": r.operator,
                    "required_value": r.required_value,
                    "status": r.status.value,
                    "overridden": False,
                    "reason": r.reason,
                }
            )

    return {
        "supplier_id": supplier_id,
        "supplier_name": supplier.name,
        "run_id": resolved_run,
        "eligible": is_eligible(final_results),
        "checks": checks_out,
    }


def screen_all(db: Session, product_id: str = "prod-001", run_id: str | None = None) -> list[dict]:
    resolved_run = _resolve_run_id(db, product_id, run_id)
    if resolved_run is not None:
        supplier_ids = [
            row[0]
            for row in db.query(SupplierFact.supplier_id)
            .filter(SupplierFact.run_id == resolved_run)
            .distinct()
            .all()
        ]
    else:
        supplier_ids = [s.id for s in db.query(Supplier).all()]
    return [screen(db, sid, product_id, resolved_run) for sid in sorted(supplier_ids)]
