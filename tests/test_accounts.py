from io import BytesIO
from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from PIL import Image
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.main import app
from app.models import Photo, User
from app.services.accounts import database, passwords
from app.services.storage import owned_photo
from app.services.telegram import redeem
from app.scheduler.reminders import run_due


@pytest.fixture
async def client_db(tmp_path, monkeypatch):
    monkeypatch.setenv("PHOTO_DIR", str(tmp_path))
    async with app.router.lifespan_context(app):
        with app.state.engine.connect() as conn:
            transaction = conn.begin()

            def test_session():
                with Session(conn, join_transaction_mode="create_savepoint") as session:
                    yield session

            app.dependency_overrides[database] = test_session
            try:
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                    yield client, conn
            finally:
                app.dependency_overrides.pop(database)
                transaction.rollback()


def credentials():
    return {"login": uuid4().hex, "password": uuid4().hex}


@pytest.mark.anyio
async def test_reminder_cycle(client_db, monkeypatch):
    client, conn = client_db
    auth = credentials()
    await client.post("/api/auth/register", json=auth)
    today = date.today()
    due = {"name": "Папоротник", "intervalDays": 3, "lastWatered": str(today - timedelta(days=3))}
    plant = (await client.post("/api/plants", json=due)).json()
    path = "/api/plants/" + plant["id"]
    assert (await client.post("/api/telegram/link")).status_code == 503
    monkeypatch.setattr(app.state, "bot_name", "plantcare_test_bot")
    link = (await client.post("/api/telegram/link")).json()["url"]
    code = link.split("?start=")[1]
    chat_id = 10**12 + int(uuid4().hex[:8], 16)
    bot = AsyncMock()
    with Session(conn, join_transaction_mode="create_savepoint") as db:
        assert "подключён" in redeem(db, code, chat_id, "@test")
        assert "недействительна" in redeem(db, code, chat_id, "@test")
        await client.put("/api/telegram", json={"enabled": False})
        await client.post("/api/auth/logout")
        await client.post("/api/auth/login", json=auth)
        settings = (await client.get("/api/telegram")).json()
        assert settings["connected"] and not settings["enabled"]
        moment = datetime.combine(today, time(10))
        await run_due(db, bot, moment)
        assert not any(c.kwargs["chat_id"] == chat_id for c in bot.send_message.await_args_list)
        await client.put("/api/telegram", json={"enabled": True})
        await run_due(db, bot, moment)
        await run_due(db, bot, moment)
        calls = [c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == chat_id]
        assert len(calls) == 1 and due["name"] in calls[0].kwargs["text"]
        updated = (await client.post(path + "/water")).json()
        assert updated["nextWaterDate"] == str(today + timedelta(days=3))
        assert updated["waterings"][0]["day"] == str(today)
        await run_due(db, bot, moment + timedelta(days=3))
        assert sum(c.kwargs["chat_id"] == chat_id for c in bot.send_message.await_args_list) == 2
        await client.post("/api/auth/register", json=credentials())
        assert (await client.post(path + "/water")).status_code == 404
        other = (await client.post("/api/plants", json=due)).json()
        await client.delete("/api/plants/" + other["id"])
        await client.post("/api/auth/login", json=auth)
        assert (await client.get(path)).json()["waterings"] == updated["waterings"]
        assert not (await client.delete("/api/telegram")).json()["connected"]


def test_bot_token_from_environment(monkeypatch):
    token = uuid4().hex
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", token)
    settings = Settings(database_url="postgresql://localhost/test", _env_file=None)
    assert settings.telegram_bot_token.get_secret_value() == token
    assert token not in repr(settings)


@pytest.mark.anyio
async def test_auth(client_db):
    client, conn = client_db
    auth = credentials()
    for invalid in [{}, {"login": "  "}, {"password": " "}, {"login": ""}]:
        body = {**auth, **invalid} if invalid else {}
        response = await client.post("/api/auth/register", json=body)
        assert response.status_code == 422
        assert auth["password"] not in response.text
    result = await client.post("/api/auth/register", json=auth)
    assert result.status_code == 201
    assert "httponly" in result.headers["set-cookie"].lower()
    hashed = conn.scalar(select(User.password_hash).where(User.login == auth["login"]))
    assert hashed != auth["password"]
    assert passwords.verify(hashed, auth["password"])
    assert (await client.post("/api/auth/register", json=auth)).status_code == 409
    assert (await client.get("/api/auth/me")).json() == {"login": auth["login"]}
    assert (await client.post("/api/auth/logout")).status_code == 204
    assert (await client.get("/api/plants")).status_code == 401
    wrong = await client.post("/api/auth/login", json={**auth, "password": "wrong"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "Неверный логин или пароль"
    assert (await client.post("/api/auth/login", json=auth)).status_code == 200


@pytest.mark.anyio
@pytest.mark.parametrize("species", ["Ficus", ""])
async def test_collection(client_db, species):
    client, conn = client_db
    owner = credentials()
    second = credentials()
    base = "/api/plants"
    assert (await client.post("/api/auth/register", json=owner)).status_code == 201
    data = {"name": "Фикус", "intervalDays": 4, "lastWatered": "2028-02-25"}
    if species:
        data["species"] = species
    for invalid in [{"name": " "}, {"intervalDays": 0}, {"lastWatered": "2027-02-29"},
                    {"intervalDays": 61}, {"owner_id": 1}, {"lastWatered": "9999-12-31"}]:
        assert (await client.post(base, json={**data, **invalid})).status_code == 422
    created = await client.post(base, json=data)
    assert created.status_code == 201
    plant = created.json()
    assert plant["species"] == species
    assert plant["nextWaterDate"] == "2028-02-29"
    path = base + "/" + plant["id"]
    assert (await client.get(path)).json() == plant
    await client.post("/api/auth/logout")
    await client.post("/api/auth/register", json=second)
    assert (await client.get(base)).json() == []
    assert (await client.get(path)).status_code == 404
    assert (await client.put(path, json=data)).status_code == 404
    assert (await client.delete(path)).status_code == 404
    with Session(conn, join_transaction_mode="create_savepoint") as db:
        photo = Photo(plant_id=int(plant["id"]), storage_key=uuid4().hex)
        db.add(photo)
        db.flush()
        for account, allowed in [(owner, True), (second, False)]:
            user_id = db.scalar(select(User.id).where(User.login == account["login"]))
            assert (owned_photo(db, user_id, photo.id) is not None) == allowed
    await client.post("/api/auth/logout")
    await client.post("/api/auth/login", json=owner)
    assert (await client.get(base)).json() == [plant]
    updated = await client.put(path, json={**data, "intervalDays": 6, "name": "Фикус 2"})
    assert updated.json()["nextWaterDate"] == "2028-03-02"
    assert (await client.get(path)).json()["name"] == "Фикус 2"
    assert (await client.delete(path)).status_code == 204
    assert (await client.get(base)).json() == []


@pytest.mark.anyio
async def test_photo_history(client_db, tmp_path, monkeypatch):
    client, _ = client_db
    owner = credentials()
    await client.post("/api/auth/register", json=owner)
    plant = await client.post("/api/plants", json={
        "name": "Алоэ", "intervalDays": 7, "lastWatered": "2026-12-01",
    })
    path = "/api/plants/" + plant.json()["id"]

    async def upload(body, mime="image/png"):
        return await client.post(path + "/analyses", content=body, headers={"Content-Type": mime})

    assert (await upload(b"bad")).status_code == 422
    assert (await upload(b"bad", "text/plain")).status_code == 415
    assert (await upload(bytes(10 * 1024 * 1024 + 1))).status_code == 413
    with monkeypatch.context() as patch:
        def unavailable(path):
            raise RuntimeError("test model failure")
        patch.setattr(app.state.analyzer, "analyze", unavailable)
        example = BytesIO()
        Image.new("RGB", (10, 10)).save(example, "PNG")
        assert (await upload(example.getvalue())).status_code == 500
        assert (await client.get("/api/analyses")).json() == []
    assert not list(tmp_path.iterdir())
    for fmt in ("PNG", "JPEG"):
        buf = BytesIO()
        Image.new("RGB", (10, 10)).save(buf, fmt)
        result = await upload(buf.getvalue(), "image/" + fmt.lower())
        assert result.status_code == 201
        item = result.json()
        assert not item["demo"] and item["class_id"] in {"healthy", "spots", "dry"}
        assert item["low_confidence"] == (item["confidence"] < 70)
        assert item["recommendations"]
        assert (await client.get(item["image"])).content == buf.getvalue()
    await client.post("/api/auth/register", json=credentials())
    assert (await client.get("/api/analyses")).json() == []
    assert (await client.get(item["image"])).status_code == 404
    assert (await upload(buf.getvalue(), "image/jpeg")).status_code == 404
    await client.post("/api/auth/login", json=owner)
    history = (await client.get("/api/analyses")).json()
    assert len(history) == 2 and history[0] == item
    assert (await client.delete(path)).status_code == 204
    assert not list(tmp_path.iterdir())


def test_uncertain_prediction():
    from app.services.analysis import describe

    assert describe("spots", 0.69).label == "Состояние не определено"
    assert describe("spots", 0.70).label == "Пятна"


@pytest.mark.anyio
async def test_delivery_timeout(client_db):
    client, conn = client_db
    await client.post("/api/auth/register", json=credentials())
    from app.models import Plant, Reminder, TelegramAccount
    today = date.today()
    plant = (await client.post("/api/plants", json={
        "name": "Алоэ", "intervalDays": 1, "lastWatered": str(today - timedelta(days=1)),
    })).json()
    with Session(conn, join_transaction_mode="create_savepoint") as db:
        pid = int(plant["id"])
        db.add(TelegramAccount(user_id=db.get(Plant, pid).owner_id, chat_id=-pid, handle="test"))
        db.commit()
        bot = AsyncMock()
        bot.send_message.side_effect = TimeoutError()
        await run_due(db, bot, datetime.combine(today, time(11)))
        assert db.get(Reminder, (pid, today)).status == "unknown"
    assert (await client.get("/api/plants")).status_code == 200
