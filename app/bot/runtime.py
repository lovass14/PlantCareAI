import asyncio
import logging
from contextlib import asynccontextmanager

from aiogram import Bot
from aiogram.utils.token import TokenValidationError
from sqlalchemy.orm import Session

from app.scheduler.reminders import schedule
from app.services.telegram import redeem

log = logging.getLogger(__name__)


async def poll(app, bot):
    offset = None
    while True:
        try:
            if not app.state.bot_name:
                app.state.bot_name = (await bot.get_me()).username
            updates = await bot.get_updates(offset=offset, timeout=20, allowed_updates=["message"])
            for update in updates:
                offset = update.update_id + 1
                msg = update.message
                if not msg or msg.chat.type != "private" or not msg.text:
                    continue
                command, _, code = msg.text.partition(" ")
                if command.split("@")[0] != "/start":
                    continue
                response = "Откройте настройки PlantCare AI и нажмите «Подключить Telegram-бота»."
                if code:
                    handle = "@" + msg.chat.username if msg.chat.username else msg.chat.first_name or "Telegram"
                    with Session(app.state.engine) as db:
                        response = redeem(db, code.strip(), msg.chat.id, handle)
                await bot.send_message(chat_id=msg.chat.id, text=response)
        except Exception:
            app.state.bot_name = None
            log.warning("Telegram недоступен. Следующая попытка через 30 секунд.")
            await asyncio.sleep(30)


@asynccontextmanager
async def telegram_runtime(app, token):
    app.state.bot_name = None
    bot = None
    if token:
        try:
            bot = Bot(token=token.get_secret_value())
        except TokenValidationError:
            log.warning("Неверный формат TELEGRAM_BOT_TOKEN")
    tasks = [] if not bot else [asyncio.create_task(poll(app, bot)), asyncio.create_task(schedule(app, bot))]
    try:
        yield
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        if bot:
            await bot.session.close()
