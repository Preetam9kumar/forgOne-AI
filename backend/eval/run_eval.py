"""Empirical RAG Evaluation Harness for ForgeOne AI.

Runs `backend/eval/golden_dataset.json` against BOTH `fts_only` (before) and
`hybrid_rrf` (after: FTS + vector cosine similarity fused with RRF) in either
offline (`_EchoLLM`) or live (`gemini`) mode.

Usage:
    python eval/run_eval.py --mode=offline
    python eval/run_eval.py --mode=gemini
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import SessionLocal, init_db
from app.ingest.pipeline import get_latest_run_id, ingest_from_file
from app.services.explain_service import _DbHybridRetriever, explain_supplier

EVAL_DIR = Path(__file__).resolve().parent
GOLDEN_PATH = EVAL_DIR / "golden_dataset.json"
REPORT_PATH = EVAL_DIR / "latest_report.json"
SAMPLE_PACK_PATH = ROOT / "data" / "sample_challenge_pack.json"


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = int(round((pct / 100.0) * (len(ordered) - 1)))
    return round(ordered[idx], 2)


def _evaluate_strategy(db, cases: list[dict], run_id: str, strategy: str, force_offline: bool, k: int) -> dict:
    retriever = _DbHybridRetriever(db, run_id=run_id, retrieval_strategy=strategy)
    recalls: list[float] = []
    mrrs: list[float] = []
    citation_precisions: list[float] = []
    refusal_hits: list[int] = []
    faithfulness_hits: list[int] = []
    latencies_ms: list[float] = []
    case_results: list[dict] = []

    for case in cases:
        sid = case["supplier_id"]
        criterion = case["criterion"]
        expected = set(case["expected_docs"])
        should_refuse = bool(case["should_refuse"])

        chunks = retriever.retrieve(criterion, supplier_id=sid, k=k)
        retrieved_docs = [c.doc_id for c in chunks]
        retrieved_set = set(retrieved_docs)

        if not should_refuse and expected:
            recall = len(expected & retrieved_set) / len(expected)
            recalls.append(recall)

            rr = 0.0
            for rank_idx, doc in enumerate(retrieved_docs, start=1):
                if doc in expected:
                    rr = 1.0 / rank_idx
                    break
            mrrs.append(rr)
        else:
            recall = 1.0 if not retrieved_docs else 0.0
            rr = 1.0 if not retrieved_docs else 0.0

        t0 = time.perf_counter()
        res = explain_supplier(
            db,
            sid,
            criterion,
            run_id=run_id,
            force_offline=force_offline,
            retrieval_strategy=strategy,
        )
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)

        cited_docs = [c["doc_id"] for c in res.get("citations", [])]
        is_refusal = res.get("explanation", "").strip() == "Not found in source." and len(cited_docs) == 0

        if should_refuse:
            refusal_hits.append(1 if is_refusal else 0)
        else:
            if cited_docs:
                prec = sum(1 for d in cited_docs if d in expected) / len(cited_docs)
                citation_precisions.append(prec)
            else:
                citation_precisions.append(0.0)

        faithful = all(d in retrieved_set for d in cited_docs)
        faithfulness_hits.append(1 if faithful else 0)

        case_results.append(
            {
                "id": case["id"],
                "category": case["category"],
                "supplier_id": sid,
                "criterion": criterion,
                "should_refuse": should_refuse,
                "refused": is_refusal,
                "recall_at_k": round(recall, 4),
                "rr": round(rr, 4),
                "faithful": faithful,
                "latency_ms": round(elapsed_ms, 2),
            }
        )

    metrics = {
        "recall_at_k": round(statistics.mean(recalls), 4) if recalls else 0.0,
        "mrr": round(statistics.mean(mrrs), 4) if mrrs else 0.0,
        "citation_precision": round(statistics.mean(citation_precisions), 4) if citation_precisions else 0.0,
        "refusal_accuracy": round(statistics.mean(refusal_hits), 4) if refusal_hits else 0.0,
        "faithfulness": round(statistics.mean(faithfulness_hits), 4) if faithfulness_hits else 0.0,
        "latency_p50_ms": _percentile(latencies_ms, 50),
        "latency_p95_ms": _percentile(latencies_ms, 95),
    }
    return {"retriever_mode": retriever.mode, "metrics": metrics, "cases": case_results}


def run_evaluation(mode: str = "offline", k: int = 5) -> dict:
    init_db()
    db = SessionLocal()
    try:
        run_id = get_latest_run_id(db)
        if run_id is None:
            summary = ingest_from_file(db, SAMPLE_PACK_PATH)
            run_id = summary["run_id"]

        dataset = json.loads(GOLDEN_PATH.read_text(encoding="utf-8"))
        cases = dataset["cases"]
        force_offline = mode.lower() != "gemini"

        fts_eval = _evaluate_strategy(db, cases, run_id, "fts_only", force_offline, k)
        rrf_eval = _evaluate_strategy(db, cases, run_id, "hybrid_rrf", force_offline, k)

        report = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "mode": mode.lower(),
            "retriever_mode": rrf_eval["retriever_mode"],
            "run_id": run_id,
            "k": k,
            "total_cases": len(cases),
            "metrics": rrf_eval["metrics"],
            "comparison": {
                "fts_only": fts_eval["metrics"],
                "hybrid_rrf": rrf_eval["metrics"],
            },
            "cases": rrf_eval["cases"],
        }
        REPORT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
        return report
    finally:
        db.close()


def print_markdown_table(report: dict) -> None:
    fts = report["comparison"]["fts_only"]
    rrf = report["comparison"]["hybrid_rrf"]
    k = report["k"]
    print(f"\n### RAG Eval Benchmark (`mode={report['mode']}`, `n={report['total_cases']}`)")
    print("\n| Metric | FTS-only (Before) | Hybrid RRF (After) |")
    print("| :--- | :---: | :---: |")
    print(f"| Recall@{k} | `{fts['recall_at_k']:.2%}` | `{rrf['recall_at_k']:.2%}` |")
    print(f"| MRR | `{fts['mrr']:.4f}` | `{rrf['mrr']:.4f}` |")
    print(f"| Citation Precision | `{fts['citation_precision']:.2%}` | `{rrf['citation_precision']:.2%}` |")
    print(f"| Refusal Accuracy | `{fts['refusal_accuracy']:.2%}` | `{rrf['refusal_accuracy']:.2%}` |")
    print(f"| Faithfulness (Cited ⊆ Retrieved) | `{fts['faithfulness']:.2%}` | `{rrf['faithfulness']:.2%}` |")
    print(f"| Latency p50 | `{fts['latency_p50_ms']} ms` | `{rrf['latency_p50_ms']} ms` |")
    print(f"| Latency p95 | `{fts['latency_p95_ms']} ms` | `{rrf['latency_p95_ms']} ms` |\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ForgeOne AI empirical RAG evaluation harness.")
    parser.add_argument("--mode", choices=["offline", "gemini"], default="offline")
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()
    report = run_evaluation(mode=args.mode, k=args.k)
    print_markdown_table(report)
    print(f"Saved report to {REPORT_PATH}")


if __name__ == "__main__":
    main()
