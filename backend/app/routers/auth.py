import time
from collections import defaultdict, deque
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app import audit
from app.deps import Auth, DbSession, check_origin
from app.models import Patient, User, UserSession
from app.schemas import DeactivateIn, LoginIn, MeOut, PatientOut, RegisterIn, UserOut
from app.security import (
    clear_session_cookies,
    create_session,
    hash_password,
    set_session_cookies,
    verify_password,
)

router = APIRouter(prefix="/auth", tags=["auth"])

_FAILED: dict[str, deque[float]] = defaultdict(deque)
_WINDOW, _LIMIT = 900.0, 10


def _throttled(key: str) -> bool:
    q = _FAILED[key]
    now = time.monotonic()
    while q and now - q[0] > _WINDOW:
        q.popleft()
    return len(q) >= _LIMIT


def _me(user: User, patient: Patient | None) -> MeOut:
    return MeOut(user=UserOut.model_validate(user), patient=PatientOut.model_validate(patient) if patient else None)


@router.post("/register", response_model=MeOut, status_code=status.HTTP_201_CREATED)
def register(body: RegisterIn, request: Request, response: Response, db: DbSession) -> MeOut:
    check_origin(request)
    email = body.email.lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)):
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists")
    user = User(email=email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "An account with this email already exists") from None
    patient = Patient(user_id=user.id, display_name=body.display_name, birth_date=body.birth_date, sex=body.sex)
    db.add(patient)
    db.flush()
    token, session = create_session(db, user)
    audit.record(db, "user_registered", user_id=user.id, patient_id=patient.id)
    db.commit()
    set_session_cookies(response, token, session)
    return _me(user, patient)


@router.post("/login", response_model=MeOut)
def login(body: LoginIn, request: Request, response: Response, db: DbSession) -> MeOut:
    check_origin(request)
    email = body.email.lower()
    if _throttled(email):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts. Try again later.")
    user = db.scalar(select(User).where(func.lower(User.email) == email))
    if not verify_password(user.password_hash if user else None, body.password) or user is None:
        _FAILED[email].append(time.monotonic())
        audit.record(db, "login_failed", user_id=user.id if user else None)
        db.commit()
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect email or password")
    if not user.is_active:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been deactivated")
    _FAILED.pop(email, None)
    token, session = create_session(db, user)
    audit.record(db, "login", user_id=user.id)
    db.commit()
    set_session_cookies(response, token, session)
    return _me(user, user.patient)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(auth: Auth, response: Response, db: DbSession) -> None:
    auth.session.revoked_at = datetime.now(UTC)
    audit.record(db, "logout", user_id=auth.user.id)
    db.commit()
    clear_session_cookies(response)


@router.get("/me", response_model=MeOut)
def me(auth: Auth) -> MeOut:
    return _me(auth.user, auth.user.patient)


@router.post("/deactivate", status_code=status.HTTP_204_NO_CONTENT)
def deactivate(body: DeactivateIn, auth: Auth, response: Response, db: DbSession) -> None:
    if not verify_password(auth.user.password_hash, body.password):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Incorrect password")
    auth.user.is_active = False
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == auth.user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )
    audit.record(db, "account_deactivated", user_id=auth.user.id)
    db.commit()
    clear_session_cookies(response)
