"""Wires the grounded RAG explanation chain to DB-backed evidence chunks.

Uses `_DbHybridRetriever`:
  - Strict `supplier_id` + `run_id` filtering.
  - Criterion synonym expansion so paraphrase queries match relevant chunks.
  - Fuses PostgreSQL FTS (`tsvector`/`ts_rank`) or SQLite keyword scoring with
    cosine vector similarity via Reciprocal Rank Fusion (RRF, k=60).
  - Preserves empty-context guardrail ("Not found in source." with zero LLM calls).

LLM priority:
  1. Gemini (`gemini-2.0-flash`, temperature=0, strict grounding SYSTEM_PROMPT)
  2. `_EchoLLM` (deterministic offline fallback)
"""
from __future__ import annotations

import hashlib
import logging
import math
import re

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import settings
from app.ingest.pipeline import get_latest_run_id
from app.models import EvidenceChunk
from app.rag.chain import RetrievedChunk, build_gemini_llm, explain

logger = logging.getLogger(__name__)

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
_VEC_DIM = 64
_VEC_SIM_THRESHOLD = 0.20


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


def _local_hash_embedding(text_input: str, dim: int = _VEC_DIM) -> list[float]:
    """Deterministic L2-normalized token/trigram feature-hashed vector for
    zero-dependency cosine similarity and RRF fusion."""
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]+", text_input.lower())
    for tok in tokens:
        if tok in STOP_WORDS:
            continue
        features = [tok] + [tok[i : i + 3] for i in range(max(0, len(tok) - 2))]
        for feat in features:
            digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=4).digest()
            idx = int.from_bytes(digest, "little") % dim
            vec[idx] += 1.0
    norm = math.sqrt(sum(v * v for v in vec)) or 1.0
    return [v / norm for v in vec]


def _cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


class _DbHybridRetriever:
    """Supabase PostgreSQL FTS + Vector Cosine Similarity fused via Reciprocal
    Rank Fusion (RRF), with deterministic SQLite support for local dev/tests."""

    def __init__(self, db: Session, run_id: str | None = None, retrieval_strategy: str = "hybrid_rrf"):
        self.db = db
        self.run_id = run_id
        self.retrieval_strategy = retrieval_strategy
        self._is_postgres = bool(db.bind and db.bind.dialect.name == "postgresql")
        if retrieval_strategy == "fts_only":
            self.mode = "postgres_fts_only" if self._is_postgres else "sqlite_fts_only"
        else:
            self.mode = "postgres_hybrid" if self._is_postgres else "sqlite_hybrid_rrf"

    def _load_supplier_chunks(self, supplier_id: str) -> list[EvidenceChunk]:
        q = self.db.query(EvidenceChunk).filter_by(supplier_id=supplier_id)
        if self.run_id is not None:
            q = q.filter(EvidenceChunk.run_id == self.run_id)
        return q.order_by(EvidenceChunk.id.asc()).all()

    def _retrieve_fts_postgres(self, terms: list[str], supplier_id: str, k: int) -> list[RetrievedChunk]:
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

    def _retrieve_fts_sqlite(self, terms: list[str], supplier_id: str, k: int) -> list[RetrievedChunk]:
        if not terms:
            return []
        rows = self._load_supplier_chunks(supplier_id)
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

    def _retrieve_fts(self, terms: list[str], supplier_id: str, k: int) -> list[RetrievedChunk]:
        if self._is_postgres:
            try:
                return self._retrieve_fts_postgres(terms, supplier_id, k)
            except Exception as exc:  # pragma: no cover
                logger.warning("PostgreSQL FTS failed, falling back to keyword match: %s", exc)
        return self._retrieve_fts_sqlite(terms, supplier_id, k)

    def _retrieve_vector(self, expanded_query: str, supplier_id: str, k: int) -> list[RetrievedChunk]:
        rows = self._load_supplier_chunks(supplier_id)
        if not rows:
            return []
        q_vec = _local_hash_embedding(expanded_query)
        scored: list[tuple[float, EvidenceChunk]] = []
        for r in rows:
            c_vec = r.embedding if isinstance(r.embedding, list) and len(r.embedding) == len(q_vec) else _local_hash_embedding(f"{r.content} {r.source_field}")
            sim = _cosine_similarity(q_vec, c_vec)
            if sim >= _VEC_SIM_THRESHOLD:
                scored.append((sim, r))
        scored.sort(key=lambda pair: (pair[0], -pair[1].id), reverse=True)
        return [
            RetrievedChunk(
                content=r.content,
                doc_id=r.doc_id,
                source_field=r.source_field,
                supplier_id=supplier_id,
                chunk_id=r.id,
                score=round(sim, 4),
            )
            for sim, r in scored[:k]
        ]

    def retrieve(self, query: str, supplier_id: str, k: int = 5) -> list[RetrievedChunk]:
        terms = expand_query_terms(query)
        if not terms:
            return []

        fts_hits = self._retrieve_fts(terms, supplier_id, k=max(k * 2, 10))
        if self.retrieval_strategy == "fts_only":
            return fts_hits[:k]

        vec_hits = self._retrieve_vector(" ".join(terms), supplier_id, k=max(k * 2, 10))

        # Empty-context guardrail: if neither FTS nor vector similarity cleared threshold, return []
        if not fts_hits and not vec_hits:
            return []

        # Reciprocal Rank Fusion (RRF, k=60)
        rrf_k = 60.0
        fused_scores: dict[int, float] = {}
        by_id: dict[int, RetrievedChunk] = {}

        for rank, chunk in enumerate(fts_hits, start=1):
            cid = chunk.chunk_id if chunk.chunk_id is not None else hash((chunk.doc_id, chunk.source_field))
            by_id[cid] = chunk
            fused_scores[cid] = fused_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

        for rank, chunk in enumerate(vec_hits, start=1):
            cid = chunk.chunk_id if chunk.chunk_id is not None else hash((chunk.doc_id, chunk.source_field))
            if cid not in by_id:
                by_id[cid] = chunk
            fused_scores[cid] = fused_scores.get(cid, 0.0) + 1.0 / (rrf_k + rank)

        ranked_ids = sorted(fused_scores.keys(), key=lambda cid: fused_scores[cid], reverse=True)[:k]
        return [
            RetrievedChunk(
                content=by_id[cid].content,
                doc_id=by_id[cid].doc_id,
                source_field=by_id[cid].source_field,
                supplier_id=by_id[cid].supplier_id,
                chunk_id=by_id[cid].chunk_id,
                score=round(fused_scores[cid], 4),
            )
            for cid in ranked_ids
        ]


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
    retrieval_strategy: str = "hybrid_rrf",
) -> dict:
    resolved_run = run_id if run_id is not None else get_latest_run_id(db)
    retriever = _DbHybridRetriever(db, run_id=resolved_run, retrieval_strategy=retrieval_strategy)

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
