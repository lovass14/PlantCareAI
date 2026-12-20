from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe
from typing import Annotated

from argon2 import PasswordHasher
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.models import LoginSession, User

passwords = PasswordHasher()
COOKIE = "plantcare_session"


def database(request: Request):
    with Session(request.app.state.engine) as db:
        yield db


Database = Annotated[Session, Depends(database)]


def session_digest(request: Request) -> str:
    return sha256(request.cookies.get(COOKIE, "").encode()).hexdigest()


def session_user(request: Request, db: Database) -> User | None:
    session = db.get(LoginSession, session_digest(request))
    if not session or session.expires_at <= datetime.now(timezone.utc):
        return None
    return db.get(User, session.user_id)


def current_user(request: Request, db: Database) -> User:
    user = session_user(request, db)
    if user is None:
        raise HTTPException(401, "Войдите в аккаунт")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def sign_in(db: Session, request: Request, response: Response, user: User):
    now = datetime.now(timezone.utc)
    lifetime = timedelta(days=7)
    token = token_urlsafe(32)
    db.execute(delete(LoginSession).where(
        (LoginSession.digest == session_digest(request)) | (LoginSession.expires_at <= now)
    ))
    db.add(LoginSession(
        digest=sha256(token.encode()).hexdigest(),
        user_id=user.id,
        expires_at=now + lifetime,
    ))
    db.commit()
    response.set_cookie(
        COOKIE, token, httponly=True, samesite="strict",
        secure=request.url.scheme == "https", max_age=int(lifetime.total_seconds()),
    )
    return {"login": user.login}
