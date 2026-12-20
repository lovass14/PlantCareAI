from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from app.models import TelegramAccount
from app.services.accounts import CurrentUser, Database
from app.services.telegram import disconnect, issue_code

router = APIRouter(prefix="/api/telegram")


class Preferences(BaseModel):
    enabled: bool


@router.get("")
def status(request: Request, user: CurrentUser, db: Database):
    account = db.get(TelegramAccount, user.id)
    return {
        "available": bool(request.app.state.bot_name),
        "connected": account is not None,
        "handle": account.handle if account else "",
        "enabled": account.enabled if account else False,
    }


@router.post("/link")
def link(request: Request, user: CurrentUser, db: Database):
    name = request.app.state.bot_name
    if not name:
        raise HTTPException(503, "Бот недоступен. Проверьте настройку Telegram на сервере.")
    if db.get(TelegramAccount, user.id):
        raise HTTPException(409, "Telegram уже подключён")
    return {"url": f"https://t.me/{name}?start={issue_code(db, user.id)}"}


@router.put("")
def preferences(data: Preferences, request: Request, user: CurrentUser, db: Database):
    account = db.get(TelegramAccount, user.id)
    if not account:
        raise HTTPException(409, "Сначала подключите Telegram")
    account.enabled = data.enabled
    db.commit()
    return status(request, user, db)


@router.delete("")
def unlink(request: Request, user: CurrentUser, db: Database):
    disconnect(db, user.id)
    return status(request, user, db)
