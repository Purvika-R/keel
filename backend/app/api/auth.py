from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.security import create_access_token, verify_password
from app.database import get_db
from app.models.user import User
from app.schemas.common import LoginRequest, TokenResponse, UserOut
from app.services.audit_service import log_audit_event


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account disabled.")

    token = create_access_token(subject=str(user.id), extra_claims={"role": user.role, "email": user.email})
    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=user.email,
        action="USER_LOGIN",
        entity_type="USER",
        entity_id=str(user.id),
    )
    db.commit()
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.get("/personas")
def list_demo_personas(db: Session = Depends(get_db)):
    """Return active AP department roles for persona switching UI (credentials never exposed)."""
    users = db.scalars(select(User).where(User.is_active.is_(True)).order_by(User.approval_limit_usd.asc())).all()
    return [
        {
            "email": u.email,
            "full_name": u.full_name,
            "role": u.role,
            "approval_limit_usd": str(u.approval_limit_usd),
        }
        for u in users
    ]
