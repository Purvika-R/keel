from datetime import datetime, timezone
from decimal import Decimal
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PolicyDocument(Base):
    """AP policies, vendor agreements, and exception precedents for RAG."""

    __tablename__ = "policy_documents"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[str] = mapped_column(String(50), nullable=False, default="AP_POLICY")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    chunks = relationship("PolicyChunk", back_populates="document", cascade="all, delete-orphan")


class PolicyChunk(Base):
    """Vectorized chunk for pgvector cosine retrieval."""

    __tablename__ = "policy_chunks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("policy_documents.id", ondelete="CASCADE"), nullable=False, index=True)
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_text: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(768))

    document = relationship("PolicyDocument", back_populates="chunks")


class APSettings(Base):
    """Runtime-configurable AI provider and deterministic policy thresholds."""

    __tablename__ = "ap_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    llm_provider: Mapped[str] = mapped_column(String(40), nullable=False, default="ollama")
    llm_model: Mapped[str] = mapped_column(String(128), nullable=False, default="qwen2.5:3b")
    llm_base_url: Mapped[str] = mapped_column(String(255), nullable=False, default="http://localhost:11434")
    embedding_provider: Mapped[str] = mapped_column(String(40), nullable=False, default="ollama")
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False, default="nomic-embed-text:latest")

    auto_approve_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("1000.00"))
    manager_approve_limit: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("10000.00"))
    price_variance_pct_tolerance: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False, default=Decimal("2.00"))
    amount_variance_abs_tolerance: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False, default=Decimal("25.00"))
    near_dup_days_window: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    min_ocr_confidence: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0.65"))

    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
