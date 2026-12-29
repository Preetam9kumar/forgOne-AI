"""Snapshot runs listing and diffing endpoints for audit reproducibility."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db import get_db
from app.eligibility.engine import EligibilityStatus
from app.models import IngestionRun, Quotation, SupplierFact
from app.services import eligibility_service, ranking_service

router = APIRouter(tags=["runs"])


@router.get("/runs")
def list_runs(limit: int = Query(default=20, ge=1, le=100), db: Session = Depends(get_db)):
    runs = (
        db.query(IngestionRun)
        .order_by(IngestionRun.created_at.desc(), IngestionRun.run_id.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "run_id": r.run_id,
            "product_id": r.product_id,
            "checksum_sha256": r.checksum_sha256,
            "source_label": r.source_label,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in runs
    ]


def _conflicts_for_run(db: Session, run_id: str, product_id: str) -> set[tuple[str, str]]:
    screens = eligibility_service.screen_all(db, product_id=product_id, run_id=run_id)
    conflicts: set[tuple[str, str]] = set()
    for s in screens:
        for c in s["checks"]:
            if c["status"] == EligibilityStatus.CONFLICTING_DATA.value:
                conflicts.add((s["supplier_id"], c["field"]))
    return conflicts


def _metrics_by_supplier(db: Session, run_id: str) -> dict[str, dict]:
    quotes = db.query(Quotation).filter(Quotation.run_id == run_id).all()
    sust_facts = (
        db.query(SupplierFact)
        .filter(SupplierFact.run_id == run_id, SupplierFact.field == "sustainability_score")
        .all()
    )
    sust_map = {f.supplier_id: float(f.value) for f in sust_facts if f.value is not None}
    out: dict[str, dict] = {}
    for q in quotes:
        sust = sust_map.get(q.supplier_id)
        out[q.supplier_id] = {
            "price": q.unit_price,
            "lead_time_days": q.lead_time_days,
            "quality_score": sust,
            "sustainability_score": sust,
        }
    return out


@router.get("/runs/diff")
def diff_runs(
    base_run_id: str | None = Query(default=None, description="Older baseline run_id"),
    compare_run_id: str | None = Query(default=None, description="Newer run_id to compare"),
    db: Session = Depends(get_db),
):
    runs = (
        db.query(IngestionRun)
        .order_by(IngestionRun.created_at.desc(), IngestionRun.run_id.desc())
        .limit(20)
        .all()
    )
    if not compare_run_id and runs:
        compare_run_id = runs[0].run_id
    if not base_run_id and len(runs) >= 2:
        base_run_id = runs[1].run_id
    elif not base_run_id and runs:
        base_run_id = runs[0].run_id

    if not base_run_id or not compare_run_id:
        raise HTTPException(status_code=404, detail="No ingestion runs available to compare.")

    base_run = db.get(IngestionRun, base_run_id)
    compare_run = db.get(IngestionRun, compare_run_id)
    if not base_run or not compare_run:
        raise HTTPException(status_code=404, detail="One or both run_ids not found.")

    product_id = compare_run.product_id
    base_rank_res = ranking_service.rank(db, product_id=product_id, run_id=base_run_id)
    comp_rank_res = ranking_service.rank(db, product_id=product_id, run_id=compare_run_id)

    base_ranked = {r["supplier_id"]: r for r in base_rank_res["ranked"]}
    comp_ranked = {r["supplier_id"]: r for r in comp_rank_res["ranked"]}

    all_sids = sorted(set(base_ranked) | set(comp_ranked))
    rank_changes = []
    for sid in all_sids:
        b = base_ranked.get(sid)
        c = comp_ranked.get(sid)
        b_rank = b["rank"] if b else None
        c_rank = c["rank"] if c else None
        b_score = b["score"] if b else None
        c_score = c["score"] if c else None
        rank_changes.append(
            {
                "supplier_id": sid,
                "base_rank": b_rank,
                "compare_rank": c_rank,
                "rank_delta": (b_rank - c_rank) if (b_rank is not None and c_rank is not None) else None,
                "base_score": b_score,
                "compare_score": c_score,
                "score_delta": round(c_score - b_score, 4) if (b_score is not None and c_score is not None) else None,
            }
        )

    base_metrics = _metrics_by_supplier(db, base_run_id)
    comp_metrics = _metrics_by_supplier(db, compare_run_id)
    metric_deltas = []
    for sid in sorted(set(base_metrics) | set(comp_metrics)):
        bm = base_metrics.get(sid, {})
        cm = comp_metrics.get(sid, {})

        def _delta(key: str):
            bv, cv = bm.get(key), cm.get(key)
            if bv is None or cv is None:
                return None
            return round(cv - bv, 4)

        metric_deltas.append(
            {
                "supplier_id": sid,
                "price_delta": _delta("price"),
                "lead_time_days_delta": _delta("lead_time_days"),
                "quality_score_delta": _delta("quality_score"),
                "sustainability_score_delta": _delta("sustainability_score"),
            }
        )

    base_conflicts = _conflicts_for_run(db, base_run_id, product_id)
    comp_conflicts = _conflicts_for_run(db, compare_run_id, product_id)

    return {
        "base_run_id": base_run_id,
        "compare_run_id": compare_run_id,
        "rank_changes": rank_changes,
        "metric_deltas": metric_deltas,
        "conflicts_added": [{"supplier_id": s, "field": f} for s, f in sorted(comp_conflicts - base_conflicts)],
        "conflicts_resolved": [{"supplier_id": s, "field": f} for s, f in sorted(base_conflicts - comp_conflicts)],
    }
