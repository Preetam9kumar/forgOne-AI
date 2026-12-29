"""SQLAlchemy ORM models — Supabase PostgreSQL schema, runnable locally
against SQLite (see app/db.py). Supports append-only ingestion snapshots via
IngestionRun.run_id."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Integer, JSON, String
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)


class IngestionRun(Base):
    """Immutable snapshot metadata for each POST /ingest execution."""
    __tablename__ = "ingestion_runs"
    run_id = Column(String, primary_key=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=False, index=True)
    checksum_sha256 = Column(String, nullable=True)
    source_label = Column(String, nullable=True)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class Product(Base):
    __tablename__ = "products"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    requirements = relationship("Requirement", back_populates="product")


class Requirement(Base):
    __tablename__ = "requirements"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String, ForeignKey("ingestion_runs.run_id"), nullable=True, index=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=False)
    field = Column(String, nullable=False)
    operator = Column(String, nullable=False)  # one of >=, <=, ==, in, contains
    value = Column(JSON, nullable=False)
    mandatory = Column(Boolean, default=True)
    product = relationship("Product", back_populates="requirements")


class Supplier(Base):
    __tablename__ = "suppliers"
    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    location = Column(String)
    facts = relationship("SupplierFact", back_populates="supplier")
    quotations = relationship("Quotation", back_populates="supplier")


class SupplierFact(Base):
    """Structured, computable form of a fact. One (field, source_doc) pair per row —
    multiple rows for the same field with different source_doc/value means conflicting
    source data, which the eligibility engine must surface rather than silently resolve."""
    __tablename__ = "supplier_facts"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String, ForeignKey("ingestion_runs.run_id"), nullable=True, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False)
    field = Column(String, nullable=False)
    value = Column(JSON, nullable=False)
    source_doc = Column(String, nullable=False)
    source_field = Column(String, nullable=False)
    confidence = Column(Float, default=1.0)
    retrieved_at = Column(DateTime, default=utcnow)
    supplier = relationship("Supplier", back_populates="facts")


class Quotation(Base):
    __tablename__ = "quotations"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String, ForeignKey("ingestion_runs.run_id"), nullable=True, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False)
    unit_price = Column(Float)
    currency = Column(String, default="USD")
    moq = Column(Integer)
    lead_time_days = Column(Integer, nullable=True)
    incoterm = Column(String)
    valid_until = Column(String)
    supplier = relationship("Supplier", back_populates="quotations")


class EvidenceChunk(Base):
    """Unstructured/free-text form of evidence for the RAG explanation layer.
    Queried via PostgreSQL full-text search + vector similarity (RRF)."""
    __tablename__ = "evidence_chunks"
    id = Column(Integer, primary_key=True, autoincrement=True)
    run_id = Column(String, ForeignKey("ingestion_runs.run_id"), nullable=True, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False)
    doc_id = Column(String, nullable=False)
    source_field = Column(String, nullable=False)
    content = Column(String, nullable=False)
    embedding = Column(JSON, nullable=True)


class EvaluationRun(Base):
    __tablename__ = "evaluation_runs"
    id = Column(Integer, primary_key=True, autoincrement=True)
    metric = Column(String, nullable=False)
    value = Column(Float, nullable=False)
    notes = Column(String)
    created_at = Column(DateTime, default=utcnow)


class RFQ(Base):
    """Stage 1: Request for Quotation & product specification header."""
    __tablename__ = "rfqs"
    rfq_id = Column(String, primary_key=True)
    product_id = Column(String, ForeignKey("products.id"), nullable=False, index=True)
    title = Column(String, nullable=False)
    target_qty = Column(Integer, nullable=False)
    status = Column(String, default="OPEN", nullable=False)  # DRAFT, OPEN, EVALUATING, IN_REVIEW, AWARDED
    default_weights = Column(JSON, nullable=True)
    created_by = Column(String, default="system", nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class ConflictOverride(Base):
    """Stage 4: Explicit human override for conflicting or missing-data holds."""
    __tablename__ = "conflict_overrides"
    override_id = Column(String, primary_key=True)
    run_id = Column(String, ForeignKey("ingestion_runs.run_id"), nullable=False, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False, index=True)
    field_name = Column(String, nullable=False)
    selected_value = Column(JSON, nullable=False)
    source_doc = Column(String, nullable=True)
    reviewer_name = Column(String, nullable=False)
    reason = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class AuditDecision(Base):
    """Stage 4: Workflow state transitions (SHORTLISTED, APPROVED, REJECTED)."""
    __tablename__ = "audit_decisions"
    decision_id = Column(String, primary_key=True)
    run_id = Column(String, ForeignKey("ingestion_runs.run_id"), nullable=False, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False, index=True)
    status = Column(String, nullable=False)  # PENDING_REVIEW, SHORTLISTED, APPROVED, REJECTED
    reviewer_name = Column(String, nullable=False)
    justification = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)


class PurchaseOrder(Base):
    """Stage 5: Draft/Issued Purchase Order locked to an APPROVED supplier's run_id."""
    __tablename__ = "purchase_orders"
    po_number = Column(String, primary_key=True)  # PO-YYYY-XXXX
    rfq_id = Column(String, ForeignKey("rfqs.rfq_id"), nullable=True, index=True)
    run_id = Column(String, ForeignKey("ingestion_runs.run_id"), nullable=False, index=True)
    supplier_id = Column(String, ForeignKey("suppliers.id"), nullable=False, index=True)
    unit_price = Column(Float, nullable=False)
    quantity = Column(Integer, nullable=False)
    total_amount = Column(Float, nullable=False)
    lead_time_days = Column(Integer, nullable=True)
    incoterm = Column(String, nullable=True)
    status = Column(String, default="DRAFT", nullable=False)  # DRAFT, ISSUED
    created_by = Column(String, nullable=False)
    created_at = Column(DateTime, default=utcnow, nullable=False)
