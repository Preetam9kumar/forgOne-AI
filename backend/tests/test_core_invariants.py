"""Core invariant unit tests for ForgeOne AI."""
from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.api.routers.runs import diff_runs
from app.eligibility.engine import (
    EligibilityStatus,
    FactValue,
    Requirement,
    is_eligible,
    screen_supplier,
)
from app.ingest.pipeline import ingest_pack
from app.models import Base
from app.rag.chain import RetrievedChunk, explain
from app.ranking.engine import rank_suppliers
from app.services import eligibility_service, ranking_service
from app.services.explain_service import _DbHybridRetriever


def _make_memory_db():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine)
    return Session()


def test_eligibility_conflict_detection_and_disqualification():
    reqs = [
        Requirement(field="capacity_units_per_month", operator=">=", value=5000, mandatory=True),
        Requirement(field="certification", operator="contains", value="ISO9001", mandatory=True),
    ]
    facts = {
        "capacity_units_per_month": [
            FactValue(value=4000, source_doc="doc_a.pdf", source_field="cap"),
            FactValue(value=6500, source_doc="doc_b.pdf", source_field="cap"),
        ],
        "certification": [
            FactValue(value=["ISO14001"], source_doc="doc_a.pdf", source_field="certs"),
        ],
    }
    results = screen_supplier("crestpoint", reqs, facts)
    assert not is_eligible(results)
    statuses = {r.requirement_field: r.status for r in results}
    assert statuses["capacity_units_per_month"] == EligibilityStatus.CONFLICTING_DATA
    assert statuses["certification"] == EligibilityStatus.FAIL


def test_ranking_normalization_and_score_invariants():
    rows = [
        {"supplier_id": "a", "price": 10.0, "lead_time_days": 30, "quality_score": 4.0, "sustainability_score": 4.0},
        {"supplier_id": "b", "price": 16.0, "lead_time_days": 20, "quality_score": 5.0, "sustainability_score": 5.0},
    ]
    df = rank_suppliers(rows, weights={"price": 0.35, "lead_time_days": 0.25, "quality_score": 0.25, "sustainability_score": 0.15})
    assert len(df) == 2
    assert (df["score"] >= 0.0).all() and (df["score"] <= 1.0).all()
    assert list(df["rank"]) == [1, 2]


def test_empty_context_guardrail_skips_llm_call():
    class EmptyRetriever:
        mode = "test_empty"

        def retrieve(self, query: str, supplier_id: str, k: int = 5) -> list[RetrievedChunk]:
            return []

    class SpyLLM:
        called = False

        def generate(self, system: str, user: str) -> str:
            self.called = True
            return "should not be called"

    llm = SpyLLM()
    result = explain(EmptyRetriever(), llm, supplier_id="eastwind", criterion="quantum_tier")
    assert result["explanation"] == "Not found in source."
    assert result["citations"] == []
    assert result["matched_chunks"] == []
    assert result["matched_chunk_ids"] == []
    assert result["top_score"] == 0.0
    assert llm.called is False


def test_snapshot_reproducibility_and_run_diff():
    db = _make_memory_db()
    pack_v1 = {
        "product": {
            "id": "prod-test",
            "name": "Widget",
            "requirements": [{"field": "capacity_units_per_month", "operator": ">=", "value": 5000, "mandatory": True}],
        },
        "suppliers": [
            {
                "id": "s1",
                "name": "Supplier One",
                "location": "US",
                "facts": [{"field": "capacity_units_per_month", "value": 6000, "source_doc": "v1.pdf", "source_field": "cap"}],
                "quotation": {"unit_price": 10.0, "currency": "USD", "moq": 100, "lead_time_days": 15, "incoterm": "FOB", "valid_until": "2026-12-31"},
                "evidence_text": [
                    {"doc_id": "v1.pdf", "source_field": "cap", "content": "Capacity is 6,000 units per month."}
                ],
            }
        ],
    }
    pack_v2 = {
        "product": pack_v1["product"],
        "suppliers": [
            {
                "id": "s1",
                "name": "Supplier One",
                "location": "US",
                "facts": [{"field": "capacity_units_per_month", "value": 2000, "source_doc": "v2.pdf", "source_field": "cap"}],
                "quotation": {"unit_price": 12.0, "currency": "USD", "moq": 100, "lead_time_days": 20, "incoterm": "FOB", "valid_until": "2026-12-31"},
                "evidence_text": [],
            }
        ],
    }

    r1 = ingest_pack(db, pack_v1, source_label="v1")
    r2 = ingest_pack(db, pack_v2, source_label="v2")
    assert r1["run_id"] != r2["run_id"]

    # Historical snapshot r1 remains eligible; latest snapshot r2 fails capacity >= 5000.
    elig_v1 = eligibility_service.screen(db, "s1", product_id="prod-test", run_id=r1["run_id"])
    elig_v2 = eligibility_service.screen(db, "s1", product_id="prod-test", run_id=r2["run_id"])
    assert elig_v1["eligible"] is True
    assert elig_v2["eligible"] is False

    rank_v1 = ranking_service.rank(db, product_id="prod-test", run_id=r1["run_id"])
    rank_v2 = ranking_service.rank(db, product_id="prod-test", run_id=r2["run_id"])
    assert len(rank_v1["ranked"]) == 1
    assert len(rank_v2["ranked"]) == 0

    # Hybrid RRF retriever returns chunk for r1 and empty for out-of-scope query
    retriever = _DbHybridRetriever(db, run_id=r1["run_id"], retrieval_strategy="hybrid_rrf")
    hits = retriever.retrieve("capacity", supplier_id="s1")
    assert len(hits) == 1
    assert retriever.retrieve("quantum_encryption_tier", supplier_id="s1") == []

    # Snapshot diff captures metric deltas
    diff = diff_runs(base_run_id=r1["run_id"], compare_run_id=r2["run_id"], db=db)
    assert diff["metric_deltas"][0]["price_delta"] == 2.0
    assert diff["metric_deltas"][0]["lead_time_days_delta"] == 5.0
