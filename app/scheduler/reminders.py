import asyncio
import logging
from datetime import datetime

from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError, TelegramRetryAfter
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Plant, Reminder, TelegramAccount
from app.services.watering import next_watering

log = logging.getLogger(__name__)


def claim(db, plant_id, day):
    # Фиксируем попытку до обращения к Telegram, в том числе при двух запусках.
    claimed = db.scalar(insert(Reminder).values(
        plant_id=plant_id, day=day, status="pending",
    ).on_conflict_do_nothing().returning(Reminder.plant_id))
    db.commit()
    return claimed is not None


async def run_due(db: Session, bot, now: datetime):
    if now.hour < 10:
        return
    today = now.date()
    ids = db.scalars(
        select(Plant.id).join(TelegramAccount, TelegramAccount.user_id == Plant.owner_id)
        .where(TelegramAccount.enabled, Plant.last_watered + Plant.interval_days == today)
    ).all()
    for plant_id in ids:
        if not claim(db, plant_id, today):
            continue
        plant = db.get(Plant, plant_id)
        account = db.get(TelegramAccount, plant.owner_id) if plant else None
        row = db.get(Reminder, (plant_id, today))
        if row is None:
            continue
        if not account or not account.enabled or next_watering(plant.last_watered, plant.interval_days) != today:
            db.delete(row)
            db.commit()
            continue
        try:
            await bot.send_message(
                chat_id=account.chat_id,
                text=f"Сегодня пора полить «{plant.name}». После полива нажмите «Подтвердить полив» в карточке растения в PlantCare AI.",
            )
        except TelegramRetryAfter as error:
            db.delete(row)
            db.commit()
            await asyncio.sleep(error.retry_after)
            return
        except (TelegramBadRequest, TelegramForbiddenError):
            row.status = "rejected"
            log.warning("Telegram отклонил напоминание для растения %s", plant_id)
        except Exception:
            # При потере ответа сообщение уже могло дойти. Не отправляем дубликат.
            row.status = "unknown"
            log.warning("Нет подтверждения доставки для растения %s", plant_id)
        else:
            row.status = "sent"
        db.commit()


async def schedule(app, bot):
    while True:
        if app.state.bot_name:
            try:
                with Session(app.state.engine) as db:
                    await run_due(db, bot, datetime.now())
            except Exception:
                log.warning("Не удалось проверить график полива")
        await asyncio.sleep(60)
