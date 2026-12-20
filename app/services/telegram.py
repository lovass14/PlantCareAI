from datetime import datetime, timedelta, timezone
from hashlib import sha256
from secrets import token_urlsafe

from sqlalchemy import delete
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import LinkCode, TelegramAccount


def issue_code(db: Session, user_id: int) -> str:
    code = token_urlsafe(24)
    values = {
        "digest": sha256(code.encode()).hexdigest(),
        "expires_at": datetime.now(timezone.utc) + timedelta(minutes=10),
    }
    db.execute(insert(LinkCode).values(user_id=user_id, **values).on_conflict_do_update(
        index_elements=[LinkCode.user_id], set_=values,
    ))
    db.commit()
    return code


def redeem(db: Session, code: str, chat_id: int, handle: str) -> str:
    user_id = db.scalar(delete(LinkCode).where(
        LinkCode.digest == sha256(code.encode()).hexdigest(),
        LinkCode.expires_at > datetime.now(timezone.utc),
    ).returning(LinkCode.user_id))
    if user_id is None:
        return "Ссылка недействительна. Получите новую в настройках PlantCare AI."
    linked = db.scalar(insert(TelegramAccount).values(
        user_id=user_id, chat_id=chat_id, handle=handle,
    ).on_conflict_do_nothing().returning(TelegramAccount.user_id))
    db.commit()
    if linked is None:
        return "Аккаунт уже привязан. Сначала отключите прежнюю привязку в настройках."
    return "Telegram подключён. Напоминания о поливе включены."


def disconnect(db: Session, user_id: int):
    db.execute(delete(LinkCode).where(LinkCode.user_id == user_id))
    db.execute(delete(TelegramAccount).where(TelegramAccount.user_id == user_id))
    db.commit()
