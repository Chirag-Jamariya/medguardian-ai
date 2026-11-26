from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import Patient, User, UserSession
from app.security import CSRF_HEADER, SESSION_COOKIE, csrf_matches, hash_token

UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}

DbSession = Annotated[Session, Depends(get_db)]


@dataclass
class AuthContext:
    user: User
    session: UserSession


def check_origin(request: Request) -> None:
    if request.method not in UNSAFE_METHODS:
        return
    origin = request.headers.get("origin")
    if origin is not None and origin.rstrip("/") != get_settings().frontend_origin.rstrip("/"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cross-origin request rejected")


def get_auth(request: Request, db: DbSession) -> AuthContext:
    token = request.cookies.get(SESSION_COOKIE)
    unauthenticated = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not signed in")
    if not token:
        raise unauthenticated
    row = db.execute(
        select(UserSession, User)
        .join(User, User.id == UserSession.user_id)
        .where(UserSession.token_hash == hash_token(token))
    ).one_or_none()
    if row is None:
        raise unauthenticated
    session, user = row
    if session.revoked_at is not None or session.expires_at <= datetime.now(UTC) or not user.is_active:
        raise unauthenticated
    check_origin(request)
    if request.method in UNSAFE_METHODS and not csrf_matches(session.csrf_token, request.headers.get(CSRF_HEADER)):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token")
    return AuthContext(user=user, session=session)


Auth = Annotated[AuthContext, Depends(get_auth)]


def get_patient(auth: Auth, db: DbSession) -> Patient:
    patient = db.scalar(select(Patient).where(Patient.user_id == auth.user.id))
    if patient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No patient profile for this account")
    return patient


CurrentPatient = Annotated[Patient, Depends(get_patient)]
