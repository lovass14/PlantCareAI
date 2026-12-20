from argon2.exceptions import VerificationError
from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from app.models import LoginSession, User
from app.schemas.accounts import Credentials
from app.services.accounts import (
    COOKIE, Database, passwords, session_digest, session_user, sign_in,
)

router = APIRouter(prefix="/api/auth")


@router.post("/register", status_code=201)
def register(data: Credentials, db: Database, request: Request, response: Response):
    user = db.scalar(
        insert(User)
        .values(login=data.login, password_hash=passwords.hash(data.password.get_secret_value()))
        .on_conflict_do_nothing(index_elements=[User.login])
        .returning(User)
    )
    if user is None:
        raise HTTPException(409, "Этот логин уже занят")
    return sign_in(db, request, response, user)


@router.post("/login")
def login(data: Credentials, db: Database, request: Request, response: Response):
    user = db.scalar(select(User).where(User.login == data.login))
    error = HTTPException(401, "Неверный логин или пароль")
    if user is None:
        raise error
    try:
        passwords.verify(user.password_hash, data.password.get_secret_value())
    except VerificationError:
        raise error from None
    return sign_in(db, request, response, user)


@router.get("/me")
def me(request: Request, db: Database):
    user = session_user(request, db)
    return {"login": user.login if user else None}


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, db: Database):
    db.execute(delete(LoginSession).where(LoginSession.digest == session_digest(request)))
    db.commit()
    response.delete_cookie(COOKIE)
