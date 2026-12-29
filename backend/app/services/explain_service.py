"""Wires the grounded RAG explanation chain to the DB-backed evidence chunks.

Uses `_DbHybridRetriever`:
  - Strict `supplier_id` + `run_id` filtering.
  - Criterion synonym expansion so paraphrase queries match relevant chunks.
  - On PostgreSQL (Supabase): uses `to_tsvector` / `ts_rank` full-text search
    with English stemming.
  - On SQLite (local dev / unit tests): uses deterministic token-overlap
    scoring with the same synonym expansion.

LLM priority:
  1. Gemini (`gemini-2.0-flash`, temperature=0, strict grounding SYSTEM_PROMPT)
  2. `_EchoLLM` (deterministic offline fallback)
"""
from __future__ import annotations

import logging
import re

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.ingest.pipeline import get_latest_run_id
from app.models import EvidenceChunk
from app.rag.chain import RetrievedChunk, build_gemini_llm, explain

logger = logging.getLogger(__name__)

# Domain-specific synonym expansion for criterion/paraphrase retrieval.
CRITERION_SYNONYMS: dict[str, tuple[str, ...]] = {
    "certification": ("certification", "certified", "certifications", "iso9001", "iso14001", "sa8000", "audit", "audited", "tuv", "compliance"),
    "certifications": ("certification", "certified", "certifications", "iso9001", "iso14001", "sa8000", "audit", "audited", "tuv", "compliance"),
    "iso": ("iso9001", "iso14001", "certification", "certified", "audit", "application"),
    "capacity": ("capacity", "units", "month", "shift", "rfq", "production", "volume", "throughput"),
    "capacity_units_per_month": ("capacity", "units", "month", "shift", "rfq", "production", "volume", "throughput"),
    "sustainability": ("sustainability", "sustainable", "solar", "waste", "environmental", "green", "emissions", "esg", "eco"),
    "sustainability_score": ("sustainability", "sustainable", "solar", "waste", "environmental", "green", "emissions", "esg", "eco"),
    "environmental": ("environmental", "sustainability", "solar", "waste", "iso14001", "green"),
    "lead_time": ("lead", "time", "delivery", "days", "turnaround", "shipping"),
    "lead_time_days": ("lead", "time", "delivery", "days", "turnaround", "shipping"),
    "price": ("price", "cost", "pricing", "usd", "quote", "quotation", "unit"),
    "cost": ("price", "cost", "pricing", "usd", "quote", "quotation", "unit"),
    "social": ("sa8000", "social", "accountability", "labor", "ethics"),
}

STOP_WORDS = {"the", "and", "for", "with", "that", "this", "from", "what", "how", "does", "why", "are", "was", "were"}


def expand_query_terms(query: str) -> list[str]:
    """Tokenize and expand query terms using domain synonyms."""
    normalized = query.lower().strip().replace("-", "_")
    raw_tokens = [t for t in re.findall(r"[a-z0-9]+", normalized) if len(t) > 1 and t not in STOP_WORDS]

    expanded: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        t = term.lower().strip()
        if t and t not in seen:
            seen.add(t)
            expanded.append(t)

    # Check exact normalized phrase first.
    phrase_key = "_".join(raw_tokens)
    if phrase_key in CRITERION_SYNONYMS:
        for syn in CRITERION_SYNONYMS[phrase_key]:
            _add(syn)

    for tok in raw_tokens:
        _add(tok)
        if tok in CRITERION_SYNONYMS:
            for syn in CRITERION_SYNONYMS[tok]:
                _add(syn)

    return expanded


class _DbHybridRetriever:
    """Supabase PostgreSQL FTS (`tsvector`/`ts_rank`) + synonym expansion, with
    deterministic SQLite keyword fallback for local development and unit tests."""

    def __init__(self, db: Session, run_id: str | None = None):
        self.db = db
        self.run_id = run_id
        self._is_postgres = bool(db.bind and db.bind.dialect.name == "postgresql")
        self.mode = "postgres_fts_hybrid" if self._is_postgres else "sqlite_fts_keyword"

    def _retrieve_postgres(self, terms: list[str], supplier_id: str, k: int) -> list[RetrievedChunk]:
        ts_query = " | ".join(re.sub(r"[^a-z0-9]", "", t) for t in terms if re.sub(r"[^a-z0-9]", "", t))
        if not ts_query:
            return []

        run_filter = "AND run_id = :run_id" if self.run_id is not None else ""
        sql = text(
            f"""
            SELECT id, supplier_id, doc_id, source_field, content,
                   ts_rank(to_tsvector('english', content || ' ' || source_field), to_tsquery('english', :ts_query)) AS score
            FROM evidence_chunks
            WHERE supplier_id = :supplier_id
              {run_filter}
              AND to_tsvector('english', content || ' ' || source_field) @@ to_tsquery('english', :ts_query)
            ORDER BY score DESC, id ASC
            LIMIT :k
            """
        )
        params: dict = {"supplier_id": supplier_id, "ts_query": ts_query, "k": k}
        if self.run_id is not None:
            params["run_id"] = self.run_id

        rows = self.db.execute(sql, params).mappings().all()
        return [
            RetrievedChunk(
                content=r["content"],
                doc_id=r["doc_id"],
                source_field=r["source_field"],
                supplier_id=r["supplier_id"],
                chunk_id=r["id"],
                score=float(r["score"] or 0.0),
            )
            for r in rows
        ]

    def _retrieve_sqlite(self, terms: list[str], supplier_id: str, k: int) -> list[RetrievedChunk]:
        if not terms:
            return []
        q = self.db.query(EvidenceChunk).filter_by(supplier_id=supplier_id)
        if self.run_id is not None:
            q = q.filter(EvidenceChunk.run_id == self.run_id)
        rows = q.all()

        scored: list[tuple[float, EvidenceChunk]] = []
        for r in rows:
            haystack = f"{r.content} {r.source_field}".lower()
            hits = sum(1 for t in terms if t in haystack)
            if hits > 0:
                score = hits / max(len(terms), 1)
                scored.append((score, r))

        scored.sort(key=lambda pair: (pair[0], -pair[1].id), reverse=True)
        return [
            RetrievedChunk(
                content=r.content,
                doc_id=r.doc_id,
                source_field=r.source_field,
                supplier_id=supplier_id,
                chunk_id=r.id,
                score=round(score, 4),
            )
            for score, r in scored[:k]
        ]

    def retrieve(self, query: str, supplier_id: str, k: int = 5) -> list[RetrievedChunk]:
        terms = expand_query_terms(query)
        if not terms:
            return []
        if self._is_postgres:
            try:
                return self._retrieve_postgres(terms, supplier_id, k)
            except Exception as exc:  # pragma: no cover - graceful fallback
                logger.warning("PostgreSQL FTS failed, falling back to keyword match: %s", exc)
        return self._retrieve_sqlite(terms, supplier_id, k)


class _EchoLLM:
    """Deterministic offline stand-in LLM: states retrieved facts plainly
    instead of paraphrasing."""

    def generate(self, system: str, user: str) -> str:
        lines = [ln for ln in user.split("\n") if ln.strip().startswith("-")]
        if not lines:
            return "Not found in source."
        return " ".join(line.strip("- ").strip() for line in lines)


def explain_supplier(
    db: Session,
    supplier_id: str,
    criterion: str,
    run_id: str | None = None,
    force_offline: bool = False,
) -> dict:
    resolved_run = run_id if run_id is not None else get_latest_run_id(db)
    retriever = _DbHybridRetriever(db, run_id=resolved_run)

    if not force_offline and settings.gemini_enabled:
        try:
            llm = build_gemini_llm()
        except Exception as exc:  # pragma: no cover
            logger.warning("Gemini LLM unavailable, falling back to echo LLM: %s", exc)
            llm = _EchoLLM()
    else:
        llm = _EchoLLM()

    result = explain(retriever, llm, supplier_id, criterion, retriever_used=retriever.mode)
    result["run_id"] = resolved_run
    return result
