from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.llm_factory import check_ollama_health
from app.database import get_db
from app.models.policy import APSettings
from app.models.user import User
from app.schemas.common import APSettingsOut, APSettingsUpdate
from app.services.audit_service import log_audit_event


router = APIRouter(prefix="/api/settings", tags=["settings"])


def _get_or_create_settings(db: Session) -> APSettings:
    row = db.get(APSettings, 1)
    if not row:
        row = APSettings(id=1)
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


@router.get("", response_model=APSettingsOut)
def get_ap_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return _get_or_create_settings(db)


@router.put("", response_model=APSettingsOut)
def update_ap_settings(
    payload: APSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Finance Controller or Admin can alter AP policy thresholds or AI providers.")

    row = _get_or_create_settings(db)
    before = {"llm_provider": row.llm_provider, "llm_model": row.llm_model, "auto_approve_limit": str(row.auto_approve_limit)}
    for k, v in payload.model_dump().items():
        setattr(row, k, v)

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="AP_SETTINGS_UPDATED",
        entity_type="SETTINGS",
        entity_id="1",
        before_state=before,
        after_state={"llm_provider": row.llm_provider, "llm_model": row.llm_model, "auto_approve_limit": str(row.auto_approve_limit)},
    )
    db.commit()
    db.refresh(row)
    return row


@router.get("/providers")
def get_provider_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    row = _get_or_create_settings(db)
    ollama_info = check_ollama_health(row.llm_base_url)
    return {
        "active": {
            "llm_provider": row.llm_provider,
            "llm_model": row.llm_model,
            "embedding_provider": row.embedding_provider,
            "embedding_model": row.embedding_model,
        },
        "ollama": ollama_info,
        "supported_providers": [
            {"id": "ollama", "label": "Ollama (Local / Open-Source)", "default_url": "http://localhost:11434"},
            {"id": "openai", "label": "OpenAI", "default_url": "https://api.openai.com/v1"},
            {"id": "openai_compatible", "label": "OpenAI-Compatible (Groq / OpenRouter / vLLM)", "default_url": "https://openrouter.ai/api/v1"},
        ],
    }
