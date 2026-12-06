from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.api.schemas import LoginRequest, SignupRequest, TokenResponse, UserOut
from app.db import get_db
from app.models import User
from app.services.oauth import OAuthProvider
from app.services.security import create_access_token, hash_password, verify_password

router = APIRouter(prefix="/auth", tags=["auth"])


def _find_user(db: Session, email: str) -> User | None:
    return db.scalar(select(User).where(func.lower(User.email) == email.lower()))


@router.post("/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(body: SignupRequest, db: Session = Depends(get_db)) -> TokenResponse:
    if _find_user(db, body.email):
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = User(email=body.email.lower(), password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    return TokenResponse(access_token=create_access_token(user.id))


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = _find_user(db, body.email)
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> User:
    return user


@router.get("/oauth/{provider}/start", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def oauth_start(provider: OAuthProvider) -> None:
    """STUB: see app/services/oauth.py."""
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, f"{provider} OAuth not implemented")


@router.get("/oauth/{provider}/callback", status_code=status.HTTP_501_NOT_IMPLEMENTED)
def oauth_callback(provider: OAuthProvider) -> None:
    """STUB: see app/services/oauth.py."""
    raise HTTPException(status.HTTP_501_NOT_IMPLEMENTED, f"{provider} OAuth not implemented")
