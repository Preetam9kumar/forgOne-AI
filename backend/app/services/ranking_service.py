"""Adapts eligible suppliers' quotation + fact data into ranking engine input.
Scoped to an ingestion snapshot (`run_id`), defaulting to the latest run."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.ingest.pipeline import get_latest_run_id
from app.models import ConflictOverride, Quotation, SupplierFact
from app.ranking.engine import DEFAULT_SENSITIVITY_SCENARIOS, rank_suppliers, sensitivity_analysis
from app.services.eligibility_service import screen_all


def _eligible_supplier_rows(
    db: Session, product_id: str = "prod-001", run_id: str | None = None
) -> tuple[list[dict], list[dict], str | None]:
    resolved_run = run_id if run_id is not None else get_latest_run_id(db, product_id=product_id)
    screen_results = screen_all(db, product_id, run_id=resolved_run)
    rows = []
    for result in screen_results:
        if not result["eligible"]:
            continue
        sid = result["supplier_id"]
        q_query = db.query(Quotation).filter_by(supplier_id=sid)
        s_query = db.query(SupplierFact).filter_by(supplier_id=sid, field="sustainability_score")
        if resolved_run is not None:
            q_query = q_query.filter(Quotation.run_id == resolved_run)
            s_query = s_query.filter(SupplierFact.run_id == resolved_run)
        q = q_query.first()
        sustainability = s_query.first()
        if q is None:
            continue
        lead_time = q.lead_time_days
        if lead_time is None and resolved_run is not None:
            ov_lt = (
                db.query(ConflictOverride)
                .filter_by(run_id=resolved_run, supplier_id=sid, field_name="lead_time_days")
                .order_by(ConflictOverride.created_at.desc())
                .first()
            )
            if ov_lt is not None and ov_lt.selected_value is not None:
                lead_time = int(ov_lt.selected_value)
        rows.append(
            {
                "supplier_id": sid,
                "price": q.unit_price,
                "lead_time_days": lead_time,
                "quality_score": float(sustainability.value) if sustainability else 3.0,
                "sustainability_score": float(sustainability.value) if sustainability else 3.0,
            }
        )
    return rows, screen_results, resolved_run


def rank(db: Session, weights: dict | None = None, product_id: str = "prod-001", run_id: str | None = None) -> dict:
    rows, screen_results, resolved_run = _eligible_supplier_rows(db, product_id, run_id=run_id)
    ranked_df = rank_suppliers(rows, weights)
    excluded = [r for r in screen_results if not r["eligible"]]
    return {
        "run_id": resolved_run,
        "ranked": ranked_df.reset_index().to_dict(orient="records"),
        "excluded": [
            {
                "supplier_id": r["supplier_id"],
                "supplier_name": r["supplier_name"],
                "reasons": [c["reason"] for c in r["checks"] if c["status"] != "pass"],
            }
            for r in excluded
        ],
    }


def sensitivity(db: Session, product_id: str = "prod-001", run_id: str | None = None) -> dict:
    rows, _, resolved_run = _eligible_supplier_rows(db, product_id, run_id=run_id)
    df = sensitivity_analysis(rows, DEFAULT_SENSITIVITY_SCENARIOS)
    return {
        "run_id": resolved_run,
        "scenarios": list(DEFAULT_SENSITIVITY_SCENARIOS.keys()),
        "ranks": df.reset_index().to_dict(orient="records"),
    }


def baseline(db: Session, product_id: str = "prod-001", run_id: str | None = None) -> dict:
    """Simplest possible baseline: rank eligible suppliers by price alone."""
    rows, _, resolved_run = _eligible_supplier_rows(db, product_id, run_id=run_id)
    ranked_df = rank_suppliers(rows, weights={"price": 1.0})
    return {
        "run_id": resolved_run,
        "method": "price_only_baseline",
        "ranked": ranked_df.reset_index().to_dict(orient="records"),
    }
