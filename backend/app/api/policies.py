import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.llm_factory import resolve_provider_config
from app.database import get_db
from app.models.policy import APSettings, PolicyDocument
from app.models.user import User
from app.schemas.common import PolicyCreate, PolicyOut
from app.services.audit_service import log_audit_event
from app.services.rag_service import index_policy_document, search_policies_rag


router = APIRouter(prefix="/api/policies", tags=["policies"])


class PolicySearchRequest(BaseModel):
    query: str
    top_k: int = 4


@router.get("", response_model=list[PolicyOut])
def list_policies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(select(PolicyDocument).order_by(PolicyDocument.code.asc())).all()


@router.post("", response_model=PolicyOut)
def create_policy(
    payload: PolicyCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Finance Controller or Admin can add AP policies.")

    existing = db.scalar(select(PolicyDocument).where(PolicyDocument.code == payload.code))
    if existing:
        raise HTTPException(status_code=409, detail=f"Policy code '{payload.code}' already exists.")

    doc = PolicyDocument(**payload.model_dump())
    db.add(doc)
    db.flush()

    settings_row = db.get(APSettings, 1)
    provider_cfg = resolve_provider_config(settings_row)
    chunk_count = index_policy_document(db, doc, provider_cfg)

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="POLICY_CREATED_AND_INDEXED",
        entity_type="POLICY",
        entity_id=str(doc.id),
        after_state={"code": doc.code, "chunks_indexed": chunk_count},
    )
    db.commit()
    db.refresh(doc)
    return doc


@router.post("/search")
def rag_search(
    payload: PolicySearchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings_row = db.get(APSettings, 1)
    provider_cfg = resolve_provider_config(settings_row)
    return {"results": search_policies_rag(db, payload.query, provider_cfg, top_k=payload.top_k)}


@router.post("/reindex")
def reindex_all_policies(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Finance Controller or Admin can reindex RAG policy vectors.")
    settings_row = db.get(APSettings, 1)
    provider_cfg = resolve_provider_config(settings_row)
    docs = db.scalars(select(PolicyDocument).where(PolicyDocument.is_active.is_(True))).all()
    total_chunks = 0
    for doc in docs:
        total_chunks += index_policy_document(db, doc, provider_cfg)
    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="POLICIES_RAG_REINDEXED",
        entity_type="POLICY",
        entity_id="ALL",
        after_state={"documents": len(docs), "chunks_indexed": total_chunks},
    )
    db.commit()
    return {"documents": len(docs), "chunks_indexed": total_chunks}


@router.patch("/{policy_id}", response_model=PolicyOut)
def toggle_policy_active(
    policy_id: uuid.UUID,
    is_active: bool,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Finance Controller or Admin can modify policies.")
    doc = db.get(PolicyDocument, policy_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Policy not found.")
    doc.is_active = is_active
    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="POLICY_STATUS_CHANGED",
        entity_type="POLICY",
        entity_id=str(doc.id),
        after_state={"code": doc.code, "is_active": is_active},
    )
    db.commit()
    db.refresh(doc)
    return doc


@router.delete("/{policy_id}")
def delete_policy(
    policy_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Finance Controller or Admin can remove policies.")
    doc = db.get(PolicyDocument, policy_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Policy not found.")
    code = doc.code
    db.delete(doc)
    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="POLICY_DELETED",
        entity_type="POLICY",
        entity_id=str(policy_id),
        before_state={"code": code},
    )
    db.commit()
    return {"deleted": True}
