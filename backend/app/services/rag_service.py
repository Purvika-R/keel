from typing import Any
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.llm_factory import ProviderConfig, get_embeddings_client
from app.models.policy import PolicyChunk, PolicyDocument


def chunk_text(text: str, max_chars: int = 750, overlap: int = 120) -> list[str]:
    """Split policy/contract text into overlapping semantic chunks."""
    clean = text.strip()
    if not clean:
        return []
    if len(clean) <= max_chars:
        return [clean]

    chunks: list[str] = []
    start = 0
    while start < len(clean):
        end = min(len(clean), start + max_chars)
        if end < len(clean):
            nl = clean.rfind("\n", start, end)
            sp = clean.rfind(" ", start, end)
            split_at = max(nl, sp)
            if split_at > start + max_chars // 2:
                end = split_at
        chunk = clean[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end >= len(clean):
            break
        start = max(end - overlap, start + 1)
    return chunks


def embed_text_safe(text: str, provider_cfg: ProviderConfig) -> list[float] | None:
    """Generate a 768d embedding vector via the configured embedding provider."""
    if not text or not text.strip():
        return None
    try:
        client = get_embeddings_client(provider_cfg)
        vec = client.embed_query(text[:6000])
        if len(vec) == 768:
            return vec
        return vec[:768] if len(vec) > 768 else vec + [0.0] * (768 - len(vec))
    except Exception:
        return None


def index_policy_document(db: Session, doc: PolicyDocument, provider_cfg: ProviderConfig) -> int:
    """Chunk and vectorize a policy document into pgvector."""
    db.query(PolicyChunk).filter(PolicyChunk.document_id == doc.id).delete()
    chunks = chunk_text(doc.content)
    created = 0
    for idx, ch in enumerate(chunks):
        vec = embed_text_safe(f"{doc.code} {doc.title}\n{ch}", provider_cfg)
        db.add(
            PolicyChunk(
                document_id=doc.id,
                chunk_index=idx,
                chunk_text=ch,
                embedding=vec,
            )
        )
        created += 1
    db.flush()
    return created


def search_policies_rag(
    db: Session,
    query: str,
    provider_cfg: ProviderConfig,
    top_k: int = 4,
) -> list[dict[str, Any]]:
    """Retrieve most relevant policy chunks via pgvector cosine distance (with keyword fallback)."""
    q_vec = embed_text_safe(query, provider_cfg)
    if q_vec is not None:
        dist_expr = PolicyChunk.embedding.cosine_distance(q_vec)
        rows = db.execute(
            select(PolicyChunk, PolicyDocument, dist_expr.label("distance"))
            .join(PolicyDocument, PolicyChunk.document_id == PolicyDocument.id)
            .where(PolicyDocument.is_active.is_(True), PolicyChunk.embedding.is_not(None))
            .order_by(dist_expr.asc())
            .limit(top_k)
        ).all()
        if rows:
            return [
                {
                    "policy_code": doc.code,
                    "title": doc.title,
                    "category": doc.category,
                    "chunk_text": chunk.chunk_text,
                    "similarity": round(max(0.0, 1.0 - float(distance)), 4),
                }
                for chunk, doc, distance in rows
            ]

    # Keyword fallback only when embedding service is unreachable or unindexed
    terms = [t.lower() for t in query.split() if len(t) >= 3]
    docs = db.scalars(select(PolicyDocument).where(PolicyDocument.is_active.is_(True))).all()
    scored: list[tuple[int, PolicyDocument]] = []
    for doc in docs:
        hay = f"{doc.code} {doc.title} {doc.content}".lower()
        score = sum(1 for t in terms if t in hay)
        if score > 0:
            scored.append((score, doc))
    scored.sort(key=lambda x: x[0], reverse=True)
    return [
        {
            "policy_code": doc.code,
            "title": doc.title,
            "category": doc.category,
            "chunk_text": doc.content[:750],
            "similarity": round(min(0.95, 0.4 + 0.1 * score), 4),
        }
        for score, doc in scored[:top_k]
    ]
