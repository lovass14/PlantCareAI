from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import APP_DIR, ROOT, Settings
from app.bot.runtime import telegram_runtime
from app.database import prepare_database
from app.routers.pages import router
from app.routers.accounts import router as accounts
from app.routers.plants import router as plants
from app.routers.analyses import router as analyses
from app.routers.telegram import router as telegram
from app.services.analysis import ImageAnalyzer
from app.services.storage import prepare_photos


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()
    app.state.photo_dir = prepare_photos(settings.photo_dir)
    app.state.analyzer = ImageAnalyzer(ROOT / "ml" / "best.pth")
    engine = prepare_database(str(settings.database_url))
    app.state.engine = engine
    try:
        async with telegram_runtime(app, settings.telegram_bot_token):
            yield
    finally:
        engine.dispose()


app = FastAPI(title="PlantCare AI", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, error: RequestValidationError):
    # Не возвращаем введённый пароль в сообщениях валидации.
    message = "Проверьте заполнение полей"
    if request.url.path.startswith("/api/auth/"):
        message = "Укажите логин и пароль"
    elif request.url.path.startswith("/api/plants"):
        message = "Проверьте название, дату, интервал (1–60 дней) и ссылку на фото"
    return JSONResponse({"detail": message}, status_code=422)


app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")
app.include_router(router)
app.include_router(accounts)
app.include_router(plants)
app.include_router(analyses)
app.include_router(telegram)
